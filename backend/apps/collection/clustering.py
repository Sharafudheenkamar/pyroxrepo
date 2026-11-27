"""Geographic DBSCAN clustering (MASTER_PROMPT section 5.11).

Rules honoured here:

* Distances are GREAT-CIRCLE (haversine) metres. Coordinates are
  converted to radians and fed to sklearn DBSCAN with
  ``metric='haversine'`` -- degrees are NEVER treated as planar
  Euclidean units.
* Requests without consented coordinates are excluded and counted, not
  guessed into a cluster.
* DBSCAN noise points (label -1) become NO batch -- a single request
  is honestly left unbatched instead of being forced into one.
* Every run records its parameters (eps, min_samples, earth radius,
  counts) so batches are reproducible.
"""
from __future__ import annotations

import math
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from .models import (
    EARTH_RADIUS_M,
    ROUTABLE_STATUSES,
    Batch,
    ClusteringRun,
    ClusterAssignment,
    CollectionRequest,
)


class ClusteringUnavailable(Exception):
    """scikit-learn is not installed in this environment (503, honest)."""


def haversine_m(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    radius_m: float = EARTH_RADIUS_M,
) -> float:
    """Great-circle distance in metres between two WGS84 points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius_m * math.asin(math.sqrt(a))


def _mean(values: list[Decimal], places: str = "0.000001") -> Decimal:
    if not values:
        return Decimal("0")
    total = sum(values, Decimal("0"))
    return (total / len(values)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


SOURCE_ALL = "all"
SOURCE_SAMPLE = "sample"
SOURCE_REAL = "real"
SOURCE_CHOICES = (SOURCE_ALL, SOURCE_SAMPLE, SOURCE_REAL)


def _source_filter_kwargs(source: str) -> dict:
    """ORM kwargs narrowing a queryset to one data source."""
    if source == SOURCE_SAMPLE:
        return {"is_demo_request": True}
    if source == SOURCE_REAL:
        return {"is_demo_request": False}
    return {}


@transaction.atomic
def run_clustering(
    *,
    eps_m: float | None = None,
    min_samples: int | None = None,
    created_by,
    source: str = SOURCE_ALL,
) -> ClusteringRun:
    """Cluster open requests with consented coordinates into batches.

    ``eps_m`` / ``min_samples`` default to the documented settings;
    both are validated before anything is written. The whole run is
    atomic: either the run + batches + links all exist, or nothing
    does.

    ``source`` (added 2026-11-20 for the optimization dashboard) scopes
    the run so sample/demo and real requests never get silently mixed:

    * ``all`` (default -- existing behaviour unchanged) clusters every
      open request and re-batches ALL of them;
    * ``sample`` clusters only ``is_demo_request=True`` requests and
      only re-batches those (real batches are left untouched);
    * ``real`` clusters only non-demo requests.

    Every eligible request (including noise, label ``-1``) gets a
    ``ClusterAssignment`` row so the UI can colour markers and list
    noise without re-running the algorithm. Historical runs keep their
    own assignment rows -- assignments are per-run, never overwritten.
    """
    if source not in SOURCE_CHOICES:
        raise ValueError(
            f"source must be one of {', '.join(SOURCE_CHOICES)}."
        )
    eps = float(
        eps_m
        if eps_m is not None
        else settings.COLLECTION_DBSCAN_EPS_M
    )
    samples = int(
        min_samples
        if min_samples is not None
        else settings.COLLECTION_DBSCAN_MIN_SAMPLES
    )
    if not 0 < eps <= 100_000:
        raise ValueError("eps_m must be in (0, 100000].")
    if not 2 <= samples <= 100:
        raise ValueError("min_samples must be in [2, 100].")

    open_qs = CollectionRequest.objects.filter(status__in=ROUTABLE_STATUSES)
    if source == SOURCE_SAMPLE:
        open_qs = open_qs.filter(is_demo_request=True)
    elif source == SOURCE_REAL:
        open_qs = open_qs.filter(is_demo_request=False)
    eligible = list(
        open_qs.filter(latitude__isnull=False, longitude__isnull=False)
        .order_by("created_at", "pk")
        .only("id", "latitude", "longitude", "estimated_weight_kg")
    )
    excluded_no_location = (
        open_qs.filter(Q(latitude__isnull=True) | Q(longitude__isnull=True))
        .count()
    )

    # A new run re-batches the requests IN SCOPE: clear their previous
    # links first so stale batches can never linger. With source="all"
    # that is every open request (the pre-existing behaviour); with a
    # scoped source the other population's batches are left intact so
    # demo and real runs never clobber each other.
    CollectionRequest.objects.filter(
        batch__isnull=False, **_source_filter_kwargs(source)
    ).update(batch=None)

    run = ClusteringRun.objects.create(
        eps_m=Decimal(str(eps)),
        min_samples=samples,
        earth_radius_m=Decimal(str(EARTH_RADIUS_M)),
        eligible_count=len(eligible),
        excluded_no_location=excluded_no_location,
        batch_count=0,
        noise_count=0,
        source=source,
        created_by=created_by,
    )

    if not eligible:
        return run

    try:
        from sklearn.cluster import DBSCAN
    except ImportError as exc:  # pragma: no cover - env-dependent
        raise ClusteringUnavailable(
            "scikit-learn is required for geographic clustering but is "
            "not installed in this environment."
        ) from exc

    radians = [
        [
            math.radians(float(row.latitude)),
            math.radians(float(row.longitude)),
        ]
        for row in eligible
    ]
    labels = DBSCAN(
        eps=eps / EARTH_RADIUS_M,
        min_samples=samples,
        metric="haversine",
        algorithm="ball_tree",
    ).fit_predict(radians)

    # Persist the raw per-request labels (incl. -1 noise) for the UI.
    ClusterAssignment.objects.bulk_create(
        [
            ClusterAssignment(
                run=run, request=row, label=int(label)
            )
            for row, label in zip(eligible, labels, strict=True)
        ],
        batch_size=500,
    )

    noise_count = sum(1 for label in labels if label == -1)
    batch_by_label: dict[int, list[CollectionRequest]] = {}
    for row, label in zip(eligible, labels, strict=True):
        if label == -1:
            continue  # noise: honestly left unbatched
        batch_by_label.setdefault(int(label), []).append(row)

    for cluster_index, label in enumerate(sorted(batch_by_label)):
        members = batch_by_label[label]
        # Documented choice: centroid = arithmetic mean of degrees
        # (adequate for the small areas these batches cover).
        centroid_lat = _mean([m.latitude for m in members])
        centroid_lon = _mean([m.longitude for m in members])
        estimates = [
            m.estimated_weight_kg
            for m in members
            if m.estimated_weight_kg is not None
        ]
        batch = Batch.objects.create(
            run=run,
            cluster_index=cluster_index,
            centroid_latitude=centroid_lat,
            centroid_longitude=centroid_lon,
            request_count=len(members),
            total_estimated_weight_kg=sum(estimates, Decimal("0")),
            requests_without_estimate=len(members) - len(estimates),
        )
        CollectionRequest.objects.filter(
            id__in=[m.id for m in members]
        ).update(batch=batch)

    run.batch_count = len(batch_by_label)
    run.noise_count = noise_count
    run.save(update_fields=["batch_count", "noise_count"])
    return run
