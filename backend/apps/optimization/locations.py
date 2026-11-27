"""Stage input: collection locations for the optimization pipeline.

Every location comes from a real ``CollectionRequest`` row (sample or
real, never mixed silently -- the caller must pass an explicit
``source``). Quantities keep their provenance: a user-entered estimate
is never relabelled as a measurement, and a location without any
quantity is returned with ``quantity_kg = 0`` and an honest
``quantity_source`` of ``none`` instead of an invented number.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal

from django.db.models import Prefetch

from apps.collection.models import (
    ROUTABLE_STATUSES,
    ClusterAssignment,
    CollectionRequest,
    ClusteringRun,
)

PRIORITY_ORDER = {"low": 0.0, "normal": 1 / 3, "high": 2 / 3, "urgent": 1.0}

SOURCE_CHOICES = ("all", "sample", "real")


class OptimizationInputError(ValueError):
    """User-supplied input for an optimization stage is invalid."""


@dataclass
class Location:
    request_id: int
    code: str
    label: str
    latitude: float
    longitude: float
    quantity_kg: float
    quantity_source: str  # user_entered_estimate | submission_total | none
    composition: dict[str, float]
    contamination_percent: float
    priority: str
    priority_norm: float
    status: str
    is_demo: bool

    def as_dict(self) -> dict:
        return asdict(self)


def _source_filter(source: str) -> dict:
    if source not in SOURCE_CHOICES:
        raise OptimizationInputError(
            f"source must be one of: {', '.join(SOURCE_CHOICES)}."
        )
    if source == "sample":
        return {"is_demo_request": True}
    if source == "real":
        return {"is_demo_request": False}
    return {}


def _label_for(req: CollectionRequest) -> str:
    sub = req.submission
    if sub is not None and sub.location_text:
        return sub.location_text
    if req.note:
        return req.note.splitlines()[0][:60]
    return f"Request #{req.pk}"


def _composition_for(req: CollectionRequest) -> dict[str, float]:
    sub = req.submission
    if sub is None:
        return {}
    comp = sub.composition()
    return {
        slug: float(qty)
        for slug, qty in comp.items()
        if slug in ("hdpe", "pp", "ldpe", "pet") and float(qty) > 0
    }


def collect_locations(
    *,
    source: str = "all",
    cluster_label: int | None = None,
    run: ClusteringRun | None = None,
) -> tuple[list[Location], int]:
    """Return (locations, excluded_no_location) for one data source.

    ``cluster_label`` restricts the result to one DBSCAN cluster of
    ``run`` (the latest run for that source when ``run`` is omitted);
    ``-1`` selects the noise points. Requests without consented
    coordinates are excluded and counted, never guessed.
    """
    qs = CollectionRequest.objects.filter(
        status__in=ROUTABLE_STATUSES
    ).filter(**_source_filter(source))
    qs = qs.select_related("submission").order_by("created_at", "pk")

    excluded_no_location = qs.filter(
        latitude__isnull=True
    ).count() + qs.filter(latitude__isnull=False, longitude__isnull=True).count()

    if cluster_label is not None:
        if run is None:
            run = (
                ClusteringRun.objects.filter(**_run_source_filter(source))
                .order_by("-created_at")
                .first()
            )
            if run is None:
                raise OptimizationInputError(
                    "No DBSCAN run exists for this source yet -- run "
                    "DBSCAN first."
                )
        if not (-1 <= cluster_label <= 10_000):
            raise OptimizationInputError("cluster_label out of range.")
        wanted = set(
            ClusterAssignment.objects.filter(
                run=run, label=cluster_label
            ).values_list("request_id", flat=True)
        )
        qs = qs.filter(pk__in=wanted)

    qs = qs.filter(latitude__isnull=False, longitude__isnull=False)

    locations: list[Location] = []
    for req in qs:
        if req.latitude is None or req.longitude is None:
            continue
        if req.estimated_weight_kg is not None:
            quantity = float(req.estimated_weight_kg)
            quantity_source = "user_entered_estimate"
        elif req.submission is not None and req.submission.total_kg:
            quantity = float(req.submission.total_kg)
            quantity_source = "submission_total"
        else:
            quantity = 0.0
            quantity_source = "none"
        contamination = 0.0
        if req.submission is not None and req.submission.contamination_percent:
            contamination = float(req.submission.contamination_percent)
        locations.append(
            Location(
                request_id=req.pk,
                code=req.code or "",
                label=_label_for(req),
                latitude=float(req.latitude),
                longitude=float(req.longitude),
                quantity_kg=quantity,
                quantity_source=quantity_source,
                composition=_composition_for(req),
                contamination_percent=contamination,
                priority=req.priority,
                priority_norm=PRIORITY_ORDER.get(req.priority, 1 / 3),
                status=req.status,
                is_demo=bool(req.is_demo_request),
            )
        )
    return locations, excluded_no_location


def _run_source_filter(source: str) -> dict:
    if source == "sample":
        return {"source": "sample"}
    if source == "real":
        return {"source": "real"}
    return {}


def latest_clustering_run(source: str = "all") -> ClusteringRun | None:
    return (
        ClusteringRun.objects.filter(**_run_source_filter(source))
        .order_by("-created_at")
        .first()
    )


def cluster_summary(run: ClusteringRun) -> dict:
    """Per-cluster counts/quantities computed from persisted rows."""
    assignments = ClusterAssignment.objects.filter(run=run).select_related(
        "request"
    )
    clusters: dict[int, dict] = {}
    noise: list[dict] = []
    for asg in assignments:
        req = asg.request
        quantity = (
            float(req.estimated_weight_kg)
            if req.estimated_weight_kg is not None
            else 0.0
        )
        entry = {
            "request_id": req.pk,
            "code": req.code or "",
            "quantity_kg": quantity,
            "has_estimate": req.estimated_weight_kg is not None,
        }
        if asg.label == -1:
            noise.append(entry)
            continue
        bucket = clusters.setdefault(
            asg.label,
            {
                "label": asg.label,
                "request_count": 0,
                "total_quantity_kg": 0.0,
                "requests_without_estimate": 0,
                "members": [],
            },
        )
        bucket["request_count"] += 1
        bucket["total_quantity_kg"] += quantity
        if not entry["has_estimate"]:
            bucket["requests_without_estimate"] += 1
        bucket["members"].append(entry)

    ordered = [clusters[k] for k in sorted(clusters)]
    for bucket in ordered:
        bucket["total_quantity_kg"] = round(bucket["total_quantity_kg"], 2)
    return {
        "run_id": run.pk,
        "eps_m": float(run.eps_m),
        "eps_km": float(run.eps_m) / 1000.0,
        "min_samples": run.min_samples,
        "source": run.source,
        "eligible_count": run.eligible_count,
        "excluded_no_location": run.excluded_no_location,
        "cluster_count": len(ordered),
        "noise_count": run.noise_count,
        "clusters": ordered,
        "noise": noise,
        "created_at": run.created_at.isoformat(),
    }
