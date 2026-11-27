"""FAISS-backed plant recommendation with eligibility filtering
(spec sections 6 and 11, added 2026-11-20).

Pipeline (filter FIRST, then FAISS, then rank):

1. **Waste input** -- composition (8 plastics, kg), total, contamination,
   collection location/coordinates, collection requirement.
2. **Feature extraction** -- ``ai.faiss_adapter.waste_feature_vector``
   builds the 13-dim query vector in the SAME schema as plant vectors.
3. **Plant vector index** -- ``ai.faiss_adapter.FaissPlantIndex`` holds
   a real ``faiss.IndexFlatL2`` over APPROVED plants; it rebuilds
   automatically (content hash) whenever plant data changes.
4. **Eligibility filtering** -- mandatory conditions (materials, min
   quantity, batch capacity, available capacity, contamination,
   collection radius via HAVERSINE, active, accepting, approved) are
   checked in plain Python BEFORE any similarity result is trusted.
   Ineligible plants are reported with machine-readable reasons.
5. **FAISS search** -- the query vector is searched against the index;
   retrieved rows are intersected with the eligible id set (an
   ineligible plant can never appear in the final list).
6. **Final ranking** -- a documented weighted score over the raw L2
   distance, material fit, capacity headroom, haversine proximity,
   collection availability and pickup charge; the top 3 are returned
   with per-plant explanations. L2 is always reported RAW (never as a
   percentage or "accuracy").

The legacy ``recommend_plants()`` rules endpoint (services.py) is
untouched; both methods coexist and each serves its honest method id.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db.models import Prefetch, QuerySet

from ai.faiss_adapter import (
    FEATURE_SCHEMA,
    PLANT_FEATURE_DIMENSION,
    FaissPlantIndex,
    plant_feature_vector,
    waste_feature_vector,
)
from apps.waste.models import PLASTIC_SLUGS, WasteSubmission

from .models import (
    Plant,
    PlantAcceptedMaterial,
    PlantApprovalStatus,
    PlantOperatingStatus,
)
from .services import haversine_km

#: Documented method identifier for this recommender.
FAISS_METHOD = "faiss-indexflatl2-v1"

#: Ranking weights (sum = 1.0) -- served in every response.
RANKING_WEIGHTS: dict[str, float] = {
    "faiss_similarity": 0.35,
    "material_fit": 0.15,
    "capacity_headroom": 0.20,
    "proximity": 0.20,
    "collection": 0.05,
    "cost": 0.05,
}

#: Fixed normalization already documented in ai/faiss_adapter.py.
_PICKUP_CHARGE_SCALE = Decimal("100")  # cost_factor = 1/(1+charge/100)

NO_MATCH_MESSAGE = (
    "No eligible plant met every mandatory condition for this waste "
    "submission (materials, quantity, capacity, contamination, "
    "collection radius, status, approval)."
)


def _reason(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _index() -> FaissPlantIndex:
    return FaissPlantIndex(settings.FAISS_INDEX_DIR)


def _plant_queryset() -> QuerySet:
    return Plant.objects.prefetch_related(
        Prefetch(
            "accepted_materials",
            queryset=PlantAcceptedMaterial.objects.select_related("category"),
        ),
        "capacity_snapshots",
    ).order_by("name", "id")


def _accepted_slugs(plant: Plant) -> set[str]:
    return {
        row.category.slug
        for row in plant.accepted_materials.all()
        if row.is_accepted
    }


def _material_row(plant: Plant, slug: str) -> PlantAcceptedMaterial | None:
    for row in plant.accepted_materials.all():
        if row.category.slug == slug:
            return row
    return None


def _batch_capacity_kg(plant: Plant) -> Decimal | None:
    """Registered per-batch capacity, falling back to daily capacity."""
    if plant.batch_capacity_kg is not None:
        return plant.batch_capacity_kg
    return plant.daily_capacity_kg


def _index_rows(plants: list[Plant]) -> list[tuple[int, Any]]:
    """(plant_id, feature vector) rows for the APPROVED corpus."""
    rows: list[tuple[int, Any]] = []
    for plant in plants:
        if plant.approval_status != PlantApprovalStatus.APPROVED:
            continue
        snapshot = plant.latest_capacity_snapshot()
        rows.append(
            (
                plant.pk,
                plant_feature_vector(
                    accepts=_accepted_slugs(plant),
                    min_waste_kg=float(plant.min_waste_kg or 0),
                    batch_capacity_kg=float(_batch_capacity_kg(plant) or 0),
                    available_kg=float(
                        snapshot.available_kg if snapshot else 0
                    ),
                    max_contamination_percent=float(
                        plant.max_contamination_percent or 0
                    ),
                    collection_radius_km=float(
                        plant.collection_radius_km or 0
                    ),
                    provides_collection_service=(
                        plant.provides_collection_service
                    ),
                ),
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Step 4: eligibility filtering (mandatory, before FAISS)
# ---------------------------------------------------------------------------
def _eligibility(
    plant: Plant,
    *,
    present: set[str],
    total_kg: Decimal,
    contamination_percent: Decimal,
    collection_required: bool,
    origin: tuple[float, float] | None,
) -> tuple[list[dict[str, str]], float | None]:
    """Check every mandatory condition. Returns (reasons, distance_km).

    An empty ``reasons`` list means ELIGIBLE. ``distance_km`` is the
    haversine distance when both sides have coordinates, else None.
    """
    reasons: list[dict[str, str]] = []

    # 9. Admin approval (only approved plants are recommendable).
    if plant.approval_status == PlantApprovalStatus.PENDING:
        reasons.append(
            _reason(
                "approval_pending",
                "Plant registration is awaiting admin approval.",
            )
        )
    elif plant.approval_status == PlantApprovalStatus.REJECTED:
        reasons.append(
            _reason(
                "approval_rejected",
                "Plant registration was rejected by an administrator.",
            )
        )

    # 8. Operating status.
    if plant.operating_status != PlantOperatingStatus.ACTIVE:
        reasons.append(
            _reason(
                "plant_inactive",
                f"Plant operating status is "
                f"'{plant.operating_status}', not 'active'.",
            )
        )

    # 8. Accepting new requests.
    if not plant.accepting_requests:
        reasons.append(
            _reason(
                "not_accepting_requests",
                "Plant is not accepting new collection requests.",
            )
        )

    # 1. Material compatibility: every submitted plastic must have an
    #    EXPLICIT accept row (absent row = unspecified, never assumed).
    missing: list[str] = []
    rejected: list[str] = []
    for slug in sorted(present):
        row = _material_row(plant, slug)
        if row is None:
            missing.append(slug)
        elif not row.is_accepted:
            rejected.append(slug)
    if rejected:
        reasons.append(
            _reason(
                "material_not_accepted",
                "Plant explicitly rejects: " + ", ".join(rejected) + ".",
            )
        )
    if missing:
        reasons.append(
            _reason(
                "material_unspecified",
                "No recorded acceptance for: "
                + ", ".join(missing)
                + " (unspecified compatibility cannot be assumed).",
            )
        )

    # 2. Minimum accepted quantity.
    if plant.min_waste_kg is not None and total_kg < plant.min_waste_kg:
        reasons.append(
            _reason(
                "below_minimum_quantity",
                f"Total {total_kg} kg is below the plant minimum of "
                f"{plant.min_waste_kg} kg.",
            )
        )

    # 3. Maximum batch capacity.
    batch = _batch_capacity_kg(plant)
    if batch is None:
        reasons.append(
            _reason(
                "batch_capacity_unspecified",
                "No batch/daily capacity registered -- batch fit "
                "cannot be verified.",
            )
        )
    elif total_kg > batch:
        reasons.append(
            _reason(
                "exceeds_batch_capacity",
                f"Total {total_kg} kg exceeds the plant batch capacity "
                f"of {batch} kg.",
            )
        )

    # 4. Available capacity (latest snapshot, provenance preserved).
    snapshot = plant.latest_capacity_snapshot()
    if snapshot is None:
        reasons.append(
            _reason(
                "capacity_unknown",
                "No capacity snapshot recorded -- availability is "
                "unknown and is not guessed.",
            )
        )
    elif snapshot.available_kg < total_kg:
        reasons.append(
            _reason(
                "insufficient_available_capacity",
                f"Available {snapshot.available_kg} kg "
                f"[{snapshot.provenance}] is less than the requested "
                f"{total_kg} kg.",
            )
        )

    # 5. Contamination tolerance (limit must be registered to verify).
    if plant.max_contamination_percent is None:
        reasons.append(
            _reason(
                "contamination_limit_unspecified",
                "No maximum contamination registered -- quality fit "
                "cannot be verified.",
            )
        )
    elif contamination_percent > plant.max_contamination_percent:
        reasons.append(
            _reason(
                "contamination_exceeded",
                f"Contamination {contamination_percent}% exceeds the "
                f"plant limit of {plant.max_contamination_percent}%.",
            )
        )

    # 6. Geography: haversine (NEVER FAISS) when collection is needed.
    #    The Yes/No collection-service flag is a RANKING signal, not a
    #    hard filter (spec 6D rule 6 checks the radius); coverage must
    #    be registered to be verified.
    distance_km: float | None = None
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
    if collection_required:
        if origin is None:
            reasons.append(
                _reason(
                    "origin_missing",
                    "Collection is required but the submission has no "
                    "coordinates -- the radius cannot be verified.",
                )
            )
        elif plant.collection_radius_km is None:
            reasons.append(
                _reason(
                    "radius_unspecified",
                    "No collection radius registered -- coverage "
                    "cannot be verified.",
                )
            )
        elif distance_km is not None and distance_km > float(
            plant.collection_radius_km
        ):
            reasons.append(
                _reason(
                    "outside_collection_radius",
                    f"Collection point is {distance_km} km away, "
                    f"outside the {plant.collection_radius_km} km "
                    f"radius.",
                )
            )

    return reasons, distance_km


# ---------------------------------------------------------------------------
# Steps 1-3, 5-6: full recommendation trace
# ---------------------------------------------------------------------------
def recommend(
    *,
    composition: dict[str, Decimal],
    total_kg: Decimal,
    contamination_percent: Decimal,
    latitude: Decimal | None,
    longitude: Decimal | None,
    location_text: str,
    collection_required: bool,
    top_n: int = 3,
    submission_code: str | None = None,
) -> dict[str, Any]:
    """Run the full FAISS pipeline and return the 6-step trace."""
    present = {
        slug
        for slug in PLASTIC_SLUGS
        if composition.get(slug, Decimal("0")) > 0
    }
    origin: tuple[float, float] | None = None
    if latitude is not None and longitude is not None:
        origin = (float(latitude), float(longitude))

    # Step 1: waste input (echo of the real stored/submitted values).
    step1 = {
        "code": submission_code,
        "composition_kg": {
            slug: str(composition.get(slug, Decimal("0")))
            for slug in PLASTIC_SLUGS
        },
        "present_plastics": sorted(present),
        "total_kg": str(total_kg),
        "contamination_percent": str(contamination_percent),
        "location_text": location_text,
        "latitude": str(latitude) if latitude is not None else None,
        "longitude": str(longitude) if longitude is not None else None,
        "collection_required": collection_required,
        "quantity_source": "user_entered",
    }

    # Step 2: query vector in the shared schema.
    query = waste_feature_vector(
        present=present,
        total_kg=float(total_kg),
        contamination_percent=float(contamination_percent),
        collection_required=collection_required,
    )
    step2 = {
        "dimension": PLANT_FEATURE_DIMENSION,
        "query_vector": [round(float(v), 6) for v in query.tolist()],
        "rows": [
            {
                "index": i,
                "name": FEATURE_SCHEMA[i]["name"],
                "value": round(float(query[i]), 6),
            }
            for i in range(PLANT_FEATURE_DIMENSION)
        ],
        "schema": FEATURE_SCHEMA,
        "explanation": (
            "Dimensions 0-7 are binary presence flags for the eight "
            "plastics; dimensions 8-12 are the total quantity, "
            "contamination and collection demand normalized by fixed "
            "scales. Plant vectors use the identical schema."
        ),
    }

    # Step 3: index state (index corpus = APPROVED plants).
    plants = list(_plant_queryset())
    approved = [p for p in plants if p.approval_status == PlantApprovalStatus.APPROVED]
    rows = _index_rows(plants)
    index = _index()
    index_status = index.ensure(rows)
    step3 = {
        "registered_plants": len(plants),
        "approved_plants": len(approved),
        "active_plants": sum(
            1
            for p in plants
            if p.operating_status == PlantOperatingStatus.ACTIVE
        ),
        "accepting_plants": sum(1 for p in plants if p.accepting_requests),
        "indexed_plants": index_status["count"],
        "dimension": PLANT_FEATURE_DIMENSION,
        "index_type": "faiss.IndexFlatL2",
        "index_status": index_status,
    }

    # Step 4: eligibility filtering (BEFORE any FAISS result counts).
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for plant in plants:
        reasons, distance_km = _eligibility(
            plant,
            present=present,
            total_kg=total_kg,
            contamination_percent=contamination_percent,
            collection_required=collection_required,
            origin=origin,
        )
        entry = {
            "plant_id": plant.pk,
            "plant_name": plant.name,
            "is_demo": plant.is_demo,
            "distance_km": distance_km,
            "reasons": reasons,
        }
        if reasons:
            excluded.append(entry)
        else:
            entry["plant"] = plant
            eligible.append(entry)
    step4 = {
        "before_filtering": len(plants),
        "eligible": len(eligible),
        "excluded": len(excluded),
        "eligible_ids": [e["plant_id"] for e in eligible],
        "excluded_plants": excluded,
        "rules": [
            "approved by admin",
            "operating_status == active",
            "accepting new requests",
            "explicit accept row for EVERY submitted plastic",
            "total >= minimum waste quantity",
            "total <= batch capacity",
            "available capacity >= total (latest snapshot)",
            "contamination <= registered limit",
            "haversine distance <= collection radius when collection "
            "is required",
        ],
    }

    # Step 5: real FAISS search over the index, intersected with the
    # eligible set (k = whole index so no eligible plant is missed).
    retrieved: list[dict[str, Any]] = []
    eligible_by_id = {e["plant_id"]: e for e in eligible}
    hits: list[tuple[int, float]] = []
    search_error: str | None = None
    if index_status["count"] > 0:
        try:
            hits = index.search(query, k=index_status["count"])
        except ValueError as exc:  # dimension/NaN guard
            search_error = str(exc)
    for plant_id, l2 in hits:
        entry = eligible_by_id.get(plant_id)
        retrieved.append(
            {
                "plant_id": plant_id,
                "l2_distance": round(l2, 6),
                "eligible": entry is not None,
            }
        )
    eligible_retrieved = {
        pid: l2 for pid, l2 in hits if pid in eligible_by_id
    }
    # An eligible plant missing from the (complete) index would be a
    # consistency bug -- surface it honestly instead of hiding it.
    not_retrieved = [
        e["plant_id"] for e in eligible if e["plant_id"] not in eligible_retrieved
    ]
    step5 = {
        "query_vector": step2["query_vector"],
        "k": index_status["count"],
        "retrieved": retrieved,
        "eligible_retrieved": len(eligible_retrieved),
        "eligible_not_retrieved": not_retrieved,
        "search_error": search_error,
        "empty_index": index_status["count"] == 0,
        "distance_note": (
            "l2_distance is the RAW squared Euclidean distance from "
            "faiss.IndexFlatL2 -- not a percentage and not an "
            "accuracy score."
        ),
    }

    # Step 6: transparent weighted ranking over eligible hits only.
    results: list[dict[str, Any]] = []
    for entry in eligible:
        plant: Plant = entry["plant"]
        plant_id = entry["plant_id"]
        l2 = eligible_retrieved.get(plant_id)
        if l2 is None:
            continue  # not retrieved (already reported in step 5)
        snapshot = plant.latest_capacity_snapshot()
        available = snapshot.available_kg if snapshot else Decimal("0")

        faiss_similarity = 1.0 / (1.0 + l2)
        material_fit = 1.0  # guaranteed by eligibility (all accepted)
        headroom = (
            float((available - total_kg) / available)
            if available > 0
            else 0.0
        )
        proximity = (
            1.0 / (1.0 + entry["distance_km"])
            if entry["distance_km"] is not None
            else 0.0
        )
        collection_factor = 1.0 if plant.provides_collection_service else 0.5
        charge = plant.pickup_charge or Decimal("0")
        cost_factor = float(
            Decimal("1")
            / (Decimal("1") + charge / _PICKUP_CHARGE_SCALE)
        )

        components = {
            "faiss_similarity": round(faiss_similarity, 6),
            "material_fit": material_fit,
            "capacity_headroom": round(headroom, 6),
            "proximity": round(proximity, 6),
            "collection": collection_factor,
            "cost": round(cost_factor, 6),
        }
        score = (
            RANKING_WEIGHTS["faiss_similarity"] * faiss_similarity
            + RANKING_WEIGHTS["material_fit"] * material_fit
            + RANKING_WEIGHTS["capacity_headroom"] * headroom
            + RANKING_WEIGHTS["proximity"] * proximity
            + RANKING_WEIGHTS["collection"] * collection_factor
            + RANKING_WEIGHTS["cost"] * cost_factor
        )

        explanations = [
            f"Accepts every submitted plastic: "
            f"{', '.join(sorted(present))}.",
            f"FAISS L2 distance {round(l2, 6)} (raw) in the "
            f"{PLANT_FEATURE_DIMENSION}-dim shared feature space.",
            f"Available capacity {available} kg "
            f"[{snapshot.provenance if snapshot else 'unknown'}] "
            f"covers the {total_kg} kg batch "
            f"(headroom factor {round(headroom, 3)}).",
        ]
        if entry["distance_km"] is not None:
            explanations.append(
                f"{entry['distance_km']} km straight-line (haversine) "
                f"from the collection point."
            )
        else:
            explanations.append(
                "Distance unknown (no coordinates) -- proximity "
                "scores 0."
            )
        if plant.provides_collection_service:
            explanations.append(
                "Provides collection service"
                + (
                    f" within {plant.collection_radius_km} km."
                    if plant.collection_radius_km is not None
                    else "."
                )
            )
        else:
            explanations.append(
                "No collection service registered (not required by "
                "this submission)."
            )
        if charge > 0:
            explanations.append(f"Pickup charge: INR {charge}.")
        else:
            explanations.append("No pickup charge registered.")
        if plant.is_demo:
            explanations.append(
                "DEMO PLANT -- fictional academic record, not a real "
                "collection commitment."
            )

        results.append(
            {
                "rank": 0,  # assigned after sorting
                "plant": _public_plant(plant, snapshot),
                "distance_km": entry["distance_km"],
                "l2_distance": round(l2, 6),
                "score": round(score, 6),
                "components": components,
                "explanations": explanations,
            }
        )

    results.sort(
        key=lambda r: (-r["score"], r["plant"]["name"], r["plant"]["id"])
    )
    for rank, item in enumerate(results[:top_n], start=1):
        item["rank"] = rank
    results = results[:top_n]

    no_match = not results
    step6 = {
        "weights": RANKING_WEIGHTS,
        "formula": (
            "score = 0.35*faiss_similarity + 0.15*material_fit + "
            "0.20*capacity_headroom + 0.20*proximity + "
            "0.05*collection + 0.05*cost, where "
            "faiss_similarity = 1/(1+L2), material_fit = accepted/"
            "submitted (1.0 for every eligible plant), "
            "capacity_headroom = (available-total)/available, "
            "proximity = 1/(1+haversine_km), collection = 1.0 if the "
            "plant provides collection else 0.5, cost = "
            "1/(1+pickup_charge/100)."
        ),
        "recommended": len(results),
        "results": results,
        "no_match": no_match,
        "no_match_message": NO_MATCH_MESSAGE if no_match else None,
        "top_n": top_n,
    }

    return {
        "method": FAISS_METHOD,
        "faiss": {
            "used": True,
            "library": "faiss-cpu",
            "index_type": "IndexFlatL2",
            "dimension": PLANT_FEATURE_DIMENSION,
            "raw_distances": True,
        },
        "schema": FEATURE_SCHEMA,
        "steps": {
            "step1_waste_input": step1,
            "step2_feature_extraction": step2,
            "step3_plant_vector_index": step3,
            "step4_eligibility_filtering": step4,
            "step5_faiss_search": step5,
            "step6_final_ranking": step6,
        },
        "counts": {
            "registered": len(plants),
            "eligible": len(eligible),
            "excluded": len(excluded),
            "indexed": index_status["count"],
            "recommended": len(results),
        },
    }


def recommend_for_submission(
    submission: WasteSubmission, *, top_n: int = 3
) -> dict[str, Any]:
    """Run the pipeline for a stored submission (spec section 11)."""
    return recommend(
        composition=submission.composition(),
        total_kg=submission.total_kg,
        contamination_percent=submission.contamination_percent,
        latitude=submission.latitude,
        longitude=submission.longitude,
        location_text=submission.location_text,
        collection_required=submission.collection_required,
        top_n=top_n,
        submission_code=submission.code or None,
    )


def index_status() -> dict[str, Any]:
    """FAISS indexing status for the admin dashboard (spec section 9).

    Refreshes the index (idempotent content-hash rebuild) so the shown
    counts always match the current approved-plant data.
    """
    plants = list(_plant_queryset())
    approved = [
        p for p in plants if p.approval_status == PlantApprovalStatus.APPROVED
    ]
    status = _index().ensure(_index_rows(plants))
    return {
        "method": FAISS_METHOD,
        "registered_plants": len(plants),
        "approved_plants": len(approved),
        "active_plants": sum(
            1
            for p in plants
            if p.operating_status == PlantOperatingStatus.ACTIVE
        ),
        "accepting_plants": sum(1 for p in plants if p.accepting_requests),
        "dimension": PLANT_FEATURE_DIMENSION,
        "index_type": "faiss.IndexFlatL2",
        "index": status,
    }


def _public_plant(plant: Plant, snapshot) -> dict[str, Any]:
    """Plant fields safe to expose in recommendations (no private
    contact details -- spec section 15)."""
    return {
        "id": plant.pk,
        "name": plant.name,
        "city": plant.city,
        "district": plant.district,
        "state": plant.state,
        "address": plant.address,
        "location_label": ", ".join(
            part
            for part in (plant.city, plant.district, plant.state, plant.address)
            if part
        )
        or str(plant.address or ""),
        "accepted_plastics": sorted(_accepted_slugs(plant)),
        "min_waste_kg": str(plant.min_waste_kg) if plant.min_waste_kg is not None else None,
        "batch_capacity_kg": str(_batch_capacity_kg(plant))
        if _batch_capacity_kg(plant) is not None
        else None,
        "daily_capacity_kg": str(plant.daily_capacity_kg)
        if plant.daily_capacity_kg is not None
        else None,
        "available_kg": str(snapshot.available_kg) if snapshot else None,
        "capacity_provenance": snapshot.provenance if snapshot else None,
        "max_contamination_percent": str(plant.max_contamination_percent)
        if plant.max_contamination_percent is not None
        else None,
        "collection_radius_km": str(plant.collection_radius_km)
        if plant.collection_radius_km is not None
        else None,
        "provides_collection_service": plant.provides_collection_service,
        "pickup_charge": str(plant.pickup_charge)
        if plant.pickup_charge is not None
        else None,
        "accepts_mixed_plastic": plant.accepts_mixed_plastic,
        "operating_status": plant.operating_status,
        "is_demo": plant.is_demo,
    }


__all__ = [
    "FAISS_METHOD",
    "NO_MATCH_MESSAGE",
    "RANKING_WEIGHTS",
    "index_status",
    "recommend",
    "recommend_for_submission",
]
