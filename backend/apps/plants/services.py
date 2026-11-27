"""Rules-based plant recommendation (Phase 9, MASTER section 5.12).

Method ``rules-filter-ranker-v1`` -- filter FIRST, rank LAST:

1. **Operating status** -- only plants whose status is ``active``
   can receive material.
2. **Material compatibility** -- the plant must have an EXPLICIT
   accepted row for the requested ``WasteCategory``. An explicit
   ``is_accepted=False`` row rejects; NO row is UNSPECIFIED and is
   excluded (compatibility is never assumed).
3. **Availability** -- the latest ``CapacitySnapshot`` must exist,
   show ``available_kg > 0``, and (when a weight is requested) cover
   it. Plants that fail any stage are returned under ``excluded``
   with machine-readable reasons so the caller can explain the
   outcome either way.
4. **Distance ranking** -- only over survivors, and only when the
   caller supplied an origin; haversine (great-circle), never raw
   degree arithmetic. Without an origin results are ordered by name
   and ``distance_km`` is ``null`` (no distance is invented).

FAISS assessment (D-018): NOT used. There is no embedding corpus or
vector index behind plant/material profiles, and this lookup is a
direct filter + haversine rank -- claiming FAISS is necessary here
would be dishonest complexity. The response says so explicitly.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Prefetch, QuerySet

from apps.collection.models import EARTH_RADIUS_M  # ONE shared constant
from apps.waste.models import WasteCategory

from .models import (
    Plant,
    PlantAcceptedMaterial,
)
from .serializers import CapacitySnapshotSerializer, PlantSerializer

#: Documented method identifier served with every recommendation.
RECOMMENDER_METHOD = "rules-filter-ranker-v1"

#: Honest FAISS assessment served with every recommendation.
FAISS_ASSESSMENT: dict[str, Any] = {
    "used": False,
    "reason": (
        "No embedding corpus or vector index exists for plant/material "
        "profiles; a transparent rules filter + haversine rank answers "
        "this lookup directly. FAISS is deferred until a justified, "
        "documented embedding exists (decision D-018) and would not be "
        "claimed as necessary for this kind of nearest-neighbour lookup."
    ),
}

#: Human-readable description of each stage, served for transparency.
FILTER_STAGES: list[str] = [
    "operating_status == active",
    "explicit accepted material row for the requested category "
    "(absent row = unspecified = excluded)",
    "latest capacity snapshot exists, available_kg > 0, and covers "
    "the requested weight when given",
    "distance ranking (haversine) over survivors -- only when an "
    "origin was supplied",
]

REASON_STATUS = "operating_status"
REASON_MATSPEC = "material_unspecified"
REASON_MATREJ = "material_rejected"
REASON_CAPUNK = "capacity_unknown"
REASON_CAPFULL = "capacity_full"
REASON_CAPSHORT = "insufficient_capacity"
REASON_MATSOK = "material_accepted"
REASON_CAPOK = "capacity_available"
REASON_ACTIVE = "plant_active"
REASON_DIST = "distance"


def _reason(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def haversine_km(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Great-circle distance in kilometres (same constant as Phase 8)."""
    from math import asin, cos, radians, sin, sqrt

    phi1, phi2 = radians(lat1), radians(lat2)
    d_phi = radians(lat2 - lat1)
    d_lambda = radians(lon2 - lon1)
    a = (
        sin(d_phi / 2) ** 2
        + cos(phi1) * cos(phi2) * sin(d_lambda / 2) ** 2
    )
    return (2 * asin(sqrt(a)) * EARTH_RADIUS_M) / 1000.0


def recommend_plants(
    *,
    material: WasteCategory,
    latitude: Decimal | None = None,
    longitude: Decimal | None = None,
    weight_kg: Decimal | None = None,
) -> dict[str, Any]:
    """Filter plants by compatibility + availability, then rank by
    distance. Returns ranked ``results``, explained ``excluded`` rows
    and the honest method/FAISS metadata."""
    plants = _plant_queryset()
    results: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    origin = None
    if latitude is not None and longitude is not None:
        origin = (float(latitude), float(longitude))

    for plant in plants:
        plant_data = PlantSerializer(plant).data
        reasons: list[dict[str, str]] = []

        # Stage 1: operating status.
        if not plant.is_open:
            reasons.append(
                _reason(
                    REASON_STATUS,
                    f"Plant operating status is "
                    f"'{plant.operating_status}', not 'active'.",
                )
            )
        else:
            reasons.append(
                _reason(REASON_ACTIVE, "Plant is active and receiving.")
            )

        # Stage 2: material compatibility (explicit rows only).
        row = _material_row(plant, material)
        if row is None:
            reasons.append(
                _reason(
                    REASON_MATSPEC,
                    f"No recorded decision for material "
                    f"'{material.slug}' -- compatibility is "
                    f"unspecified, so it cannot be assumed.",
                )
            )
        elif row.is_accepted:
            reasons.append(
                _reason(
                    REASON_MATSOK,
                    f"Plant explicitly accepts '{material.slug}'.",
                )
            )
        else:
            note = f" ({row.notes})" if row.notes else ""
            reasons.append(
                _reason(
                    REASON_MATREJ,
                    f"Plant explicitly rejects '{material.slug}'.{note}",
                )
            )

        # Stage 3: availability from the LATEST snapshot (rule).
        snapshot = plant.latest_capacity_snapshot()
        capacity_data = None
        if snapshot is None:
            reasons.append(
                _reason(
                    REASON_CAPUNK,
                    "No capacity snapshot recorded -- availability "
                    "is unknown and is not guessed.",
                )
            )
        else:
            # Full serializer payload (id, provenance, recorder) so
            # clients can render the source of the number.
            capacity_data = CapacitySnapshotSerializer(snapshot).data
            available = snapshot.available_kg
            if available <= 0:
                reasons.append(
                    _reason(
                        REASON_CAPFULL,
                        f"Latest snapshot ({snapshot.snapshot_date}) "
                        f"shows 0 kg available"
                        + (
                            f" [provenance: {snapshot.provenance}]"
                            if snapshot.provenance
                            else ""
                        )
                        + ".",
                    )
                )
            elif weight_kg is not None and available < weight_kg:
                reasons.append(
                    _reason(
                        REASON_CAPSHORT,
                        f"Requested {weight_kg} kg exceeds the "
                        f"{available} kg recorded available on "
                        f"{snapshot.snapshot_date} "
                        f"[provenance: {snapshot.provenance}].",
                    )
                )
            else:
                reasons.append(
                    _reason(
                        REASON_CAPOK,
                        f"Latest snapshot ({snapshot.snapshot_date}) "
                        f"records {available} kg available "
                        f"[provenance: {snapshot.provenance}].",
                    )
                )

        failed = any(
            r["code"]
            in {
                REASON_STATUS,
                REASON_MATSPEC,
                REASON_MATREJ,
                REASON_CAPUNK,
                REASON_CAPFULL,
                REASON_CAPSHORT,
            }
            for r in reasons
        )
        if failed:
            excluded.append({"plant": plant_data, "reasons": reasons})
            continue

        distance_km = None
        if origin is not None:
            distance_km = round(
                haversine_km(
                    origin[0],
                    origin[1],
                    float(plant.latitude),
                    float(plant.longitude),
                ),
                3,
            )
            reasons.append(
                _reason(
                    REASON_DIST,
                    f"{distance_km} km straight-line (haversine) "
                    f"from the supplied origin.",
                )
            )

        results.append(
            {
                "plant": plant_data,
                "distance_km": distance_km,
                "distance_source": "haversine" if origin else None,
                "capacity": capacity_data,
                "reasons": reasons,
            }
        )

    if origin is not None:
        results.sort(
            key=lambda r: (
                r["distance_km"]
                if r["distance_km"] is not None
                else float("inf"),
                r["plant"]["name"],
                r["plant"]["id"],
            )
        )
        ranking = "distance (haversine) ascending"
    else:
        results.sort(key=lambda r: (r["plant"]["name"], r["plant"]["id"]))
        ranking = "name (no origin supplied -- not distance-ranked)"

    excluded.sort(key=lambda r: (r["plant"]["name"], r["plant"]["id"]))

    return {
        "method": RECOMMENDER_METHOD,
        "stages": FILTER_STAGES,
        "faiss": dict(FAISS_ASSESSMENT),
        "material": material.slug,
        "requested_weight_kg": (
            str(weight_kg) if weight_kg is not None else None
        ),
        "origin": (
            {"latitude": str(latitude), "longitude": str(longitude)}
            if origin is not None
            else None
        ),
        "ranking": ranking,
        "counts": {
            "considered": len(plants),
            "recommended": len(results),
            "excluded": len(excluded),
        },
        "results": results,
        "excluded": excluded,
    }


def _plant_queryset() -> QuerySet:
    return Plant.objects.prefetch_related(
        Prefetch(
            "accepted_materials",
            queryset=PlantAcceptedMaterial.objects.select_related(
                "category"
            ),
        ),
        "capacity_snapshots",
    ).order_by("name", "id")


def _material_row(
    plant: Plant, material: WasteCategory
) -> PlantAcceptedMaterial | None:
    for row in plant.accepted_materials.all():
        if row.category_id == material.id:
            return row
    return None


def parse_weight(raw: Any) -> Decimal | None:
    """Validate an optional requested weight (> 0, <= 1e6)."""
    if raw is None or raw == "":
        return None
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("weight_kg must be a number.") from exc
    if value <= 0 or value > Decimal("1000000"):
        raise ValueError("weight_kg must be greater than 0.")
    return value


def parse_coordinate(raw: Any, *, kind: str) -> Decimal | None:
    """Validate an optional latitude/longitude (decimal degrees)."""
    if raw is None or raw == "":
        return None
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{kind} must be a number.") from exc
    limit = Decimal("90") if kind == "latitude" else Decimal("180")
    if value < -limit or value > limit:
        raise ValueError(f"{kind} must be between -{limit} and {limit}.")
    return value


def verify_production_record(record, *, verifier):
    """Administrator verification of an ACTUAL production record.

    Idempotent: an already-verified record is returned unchanged (no
    double stamps). Verification is what allows the row to feed
    verified carbon savings and issuable credit estimates -- recording
    alone never verifies (Phase 10 honesty rule).
    """
    from django.utils import timezone

    if record.verified:
        return record
    record.verified = True
    record.verified_by = verifier
    record.verified_at = timezone.now()
    record.save(
        update_fields=["verified", "verified_by", "verified_at", "updated_at"]
    )
    return record


__all__ = [
    "FAISS_ASSESSMENT",
    "FILTER_STAGES",
    "RECOMMENDER_METHOD",
    "haversine_km",
    "parse_coordinate",
    "parse_weight",
    "recommend_plants",
    "verify_production_record",
]
