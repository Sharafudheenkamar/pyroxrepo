"""FAISS plant recommendation tests (academic spec section 13).

Scenario coverage (spec section 13, 22 scenarios -- mapped below):

1.  Vector generation: shared 13-dim schema, binary material dims,
    clipped [0,1] operational dims, identical dimension on both sides.
2.  Content hash: stable for identical rows, changes when data changes.
3.  Index creation: a REAL ``faiss.IndexFlatL2`` (never relabeled SQL).
4.  Index search: raw squared-L2 distances in ascending order.
5.  Empty index returns [] honestly (no invented neighbours).
6.  Rebuild on content change (add / remove / modify a plant).
7.  Persistence: index + sidecar survive a process restart (reload).
8.  Guards: dimension mismatch and NaN queries raise ValueError.
9.  Eligibility: unapproved plant excluded (pending / rejected).
10. Eligibility: inactive plant excluded.
11. Eligibility: not-accepting plant excluded.
12. Eligibility: material unspecified / explicitly rejected excluded.
13. Eligibility: below minimum quantity excluded.
14. Eligibility: exceeds batch capacity excluded.
15. Eligibility: insufficient available capacity excluded.
16. Eligibility: contamination over the registered limit excluded
    (the W004 no-match behaviour).
17. Eligibility: haversine radius / missing origin (never FAISS).
18. Full recommendation: 6-step trace, method id, faiss.used=True,
    weights sum to 1, top-3 with raw L2 + explanations.
19. No-match message when nothing is eligible.
20. W001-W007 sample wastes evaluated DYNAMICALLY (no hardcoded
    expected plant ids).
21. API: faiss-recommend (submission id + IDOR guard + inline
    composition), faiss-index status, waste-submission CRUD.
22. Workflow: request create, duplicate prevention, plant
    accept/reject/schedule/complete, demo notice, approval gating and
    deactivation rebuild; legacy recommend endpoint untouched.
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import date
from decimal import Decimal

import numpy as np
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from ai.faiss_adapter import (
    FEATURE_SCHEMA,
    PLANT_FEATURE_DIMENSION,
    PLASTIC_SLUGS,
    FaissPlantIndex,
    content_hash,
    plant_feature_vector,
    waste_feature_vector,
)
from apps.plants.faiss_service import (
    FAISS_METHOD,
    NO_MATCH_MESSAGE,
    RANKING_WEIGHTS,
    index_status,
    recommend,
)
from apps.plants.models import (
    CapacityProvenance,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
    PlantApprovalStatus,
    PlantOperatingStatus,
)
from apps.waste.models import WasteCategory, WasteSubmission

User = get_user_model()

FAISS_RECOMMEND_API = "/api/v1/plants/faiss-recommend/"
FAISS_INDEX_API = "/api/v1/plants/faiss-index/"
SUBMISSIONS_API = "/api/v1/waste-submissions/"
REQUESTS_API = "/api/v1/collection-requests/"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def make_user(email: str, role: str = "citizen") -> User:
    return User.objects.create_user(
        email=email, password="Passw0rd!", role=role
    )


def make_category(slug: str) -> WasteCategory:
    category, _ = WasteCategory.objects.get_or_create(
        slug=slug, defaults={"name": slug.upper()}
    )
    return category


def make_plant(
    name: str,
    *,
    lat: str = "11.258800",
    lon: str = "75.780400",
    materials: list[str] | None = None,
    approval: str = PlantApprovalStatus.APPROVED,
    status_value: str = PlantOperatingStatus.ACTIVE,
    accepting: bool = True,
    min_kg: str = "50",
    batch_kg: str = "1000",
    daily_kg: str = "1000",
    contamination: str = "10",
    radius: str | None = "30",
    service: bool = True,
    is_demo: bool = False,
    **extra,
) -> Plant:
    plant = Plant.objects.create(
        name=name,
        latitude=Decimal(lat),
        longitude=Decimal(lon),
        operating_status=status_value,
        approval_status=approval,
        accepting_requests=accepting,
        min_waste_kg=Decimal(min_kg),
        batch_capacity_kg=Decimal(batch_kg),
        daily_capacity_kg=Decimal(daily_kg),
        max_contamination_percent=Decimal(contamination),
        collection_radius_km=Decimal(radius) if radius is not None else None,
        provides_collection_service=service,
        is_demo=is_demo,
        **extra,
    )
    for slug in materials or []:
        PlantAcceptedMaterial.objects.create(
            plant=plant,
            category=make_category(slug),
            is_accepted=True,
        )
    return plant


def make_snapshot(plant: Plant, available: str) -> CapacitySnapshot:
    return CapacitySnapshot.objects.create(
        plant=plant,
        snapshot_date=date.today(),
        available_kg=Decimal(available),
        provenance=CapacityProvenance.USER_ENTERED,
    )


def make_submission(
    owner: User,
    *,
    code: str = "",
    composition: dict[str, str] | None = None,
    contamination: str = "3",
    lat: str | None = "11.258800",
    lon: str | None = "75.780400",
    location: str = "Kozhikode",
    collection_required: bool = True,
    **extra,
) -> WasteSubmission:
    values = {f"{slug}_kg": Decimal("0") for slug in PLASTIC_SLUGS}
    for slug, kg in (composition or {"hdpe": "100"}).items():
        values[f"{slug}_kg"] = Decimal(kg)
    return WasteSubmission.objects.create(
        created_by=owner,
        code=code,
        contamination_percent=Decimal(contamination),
        location_text=location,
        latitude=Decimal(lat) if lat else None,
        longitude=Decimal(lon) if lon else None,
        collection_required=collection_required,
        **values,
        **extra,
    )


def eligible_names(trace: dict) -> set[str]:
    return {
        r["plant"]["name"]
        for r in trace["steps"]["step6_final_ranking"]["results"]
    }


def excluded_codes(trace: dict) -> set[str]:
    step4 = trace["steps"]["step4_eligibility_filtering"]
    return {
        reason["code"]
        for entry in step4["excluded_plants"]
        for reason in entry["reasons"]
    }


def excluded_reasons_for(trace: dict, plant_name: str) -> set[str]:
    step4 = trace["steps"]["step4_eligibility_filtering"]
    for entry in step4["excluded_plants"]:
        if entry["plant_name"] == plant_name:
            return {r["code"] for r in entry["reasons"]}
    return set()


# ---------------------------------------------------------------------------
# 1-2: feature vectors + content hash
# ---------------------------------------------------------------------------
class FeatureVectorTests(TestCase):
    def test_vectors_share_dimension_and_schema(self):
        plant = plant_feature_vector(
            accepts={"hdpe", "pp"},
            min_waste_kg=50,
            batch_capacity_kg=1000,
            available_kg=500,
            max_contamination_percent=10,
            collection_radius_km=30,
            provides_collection_service=True,
        )
        waste = waste_feature_vector(
            present={"hdpe"},
            total_kg=100,
            contamination_percent=3,
            collection_required=True,
        )
        self.assertEqual(plant.shape[0], PLANT_FEATURE_DIMENSION)
        self.assertEqual(waste.shape[0], PLANT_FEATURE_DIMENSION)
        self.assertEqual(plant.shape, waste.shape)
        self.assertEqual(PLANT_FEATURE_DIMENSION, 13)
        self.assertEqual(len(FEATURE_SCHEMA), 13)

    def test_material_dimensions_are_binary_flags(self):
        plant = plant_feature_vector(
            accepts={"hdpe", "pvc"},
            min_waste_kg=0,
            batch_capacity_kg=0,
            available_kg=0,
            max_contamination_percent=0,
            collection_radius_km=0,
            provides_collection_service=False,
        )
        self.assertEqual(plant[0], 1.0)  # hdpe accepted
        self.assertEqual(plant[1], 0.0)  # pp not accepted
        self.assertEqual(plant[6], 1.0)  # pvc accepted
        waste = waste_feature_vector(
            present={"pp"},
            total_kg=0,
            contamination_percent=0,
            collection_required=False,
        )
        self.assertEqual(waste[0], 0.0)
        self.assertEqual(waste[1], 1.0)

    def test_operational_dimensions_clipped_to_unit_interval(self):
        plant = plant_feature_vector(
            accepts=set(),
            min_waste_kg=99999,
            batch_capacity_kg=99999,
            available_kg=99999,
            max_contamination_percent=250,
            collection_radius_km=9999,
            provides_collection_service=True,
        )
        self.assertTrue(np.all(plant >= 0.0))
        self.assertTrue(np.all(plant <= 1.0))
        waste = waste_feature_vector(
            present={"hdpe"},
            total_kg=99999,
            contamination_percent=150,
            collection_required=True,
        )
        self.assertTrue(np.all(waste >= 0.0))
        self.assertTrue(np.all(waste <= 1.0))

    def test_content_hash_stable_and_sensitive(self):
        a = (1, np.ones(13, dtype=np.float32))
        b = (2, np.ones(13, dtype=np.float32))
        self.assertEqual(content_hash([a, b]), content_hash([b, a]))
        c = (1, np.ones(13, dtype=np.float32) * 0.5)
        self.assertNotEqual(content_hash([a, b]), content_hash([a, c]))


# ---------------------------------------------------------------------------
# 3-8: the FAISS index itself
# ---------------------------------------------------------------------------
class FaissIndexTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-test-")
        self.index = FaissPlantIndex(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _vec(seed: float) -> np.ndarray:
        row = np.full(PLANT_FEATURE_DIMENSION, seed, dtype=np.float32)
        return np.clip(row, 0.0, 1.0)

    def test_creates_real_indexflatl2(self):
        import faiss

        status_data = self.index.ensure([(1, self._vec(0.1))])
        self.assertTrue(status_data["rebuilt"])
        self.assertEqual(status_data["count"], 1)
        loaded = faiss.read_index(f"{self.tmp}/plants.faiss")
        self.assertIsInstance(loaded, faiss.IndexFlatL2)

    def test_search_returns_raw_l2_ascending(self):
        self.index.ensure(
            [(1, self._vec(0.1)), (2, self._vec(0.9)), (3, self._vec(0.5))]
        )
        hits = self.index.search(self._vec(0.1), k=3)
        self.assertEqual([pid for pid, _ in hits], [1, 3, 2])
        distances = [d for _, d in hits]
        self.assertEqual(distances, sorted(distances))
        # Raw squared L2 of an identical row is 0, never a percentage.
        self.assertAlmostEqual(distances[0], 0.0, places=6)

    def test_empty_index_returns_no_hits(self):
        self.index.ensure([])
        self.assertEqual(self.index.search(self._vec(0.1), k=5), [])
        self.assertTrue(self.index.status()["empty"])

    def test_rebuild_on_content_change(self):
        self.index.ensure([(1, self._vec(0.1))])
        first = self.index.status()
        # Same content -> no rebuild.
        again = self.index.ensure([(1, self._vec(0.1))])
        self.assertFalse(again["rebuilt"])
        # Changed vector (e.g. new capacity snapshot) -> rebuild.
        changed = self.index.ensure([(1, self._vec(0.2)), (2, self._vec(0.3))])
        self.assertTrue(changed["rebuilt"])
        self.assertEqual(changed["count"], 2)
        self.assertNotEqual(first["content_hash"], changed["content_hash"])
        # Removed plant -> rebuild shrinks the index.
        shrunk = self.index.ensure([(1, self._vec(0.2))])
        self.assertTrue(shrunk["rebuilt"])
        self.assertEqual(shrunk["count"], 1)
        self.assertEqual([pid for pid, _ in self.index.search(self._vec(0.2), 5)], [1])

    def test_persistence_across_instances(self):
        self.index.ensure([(7, self._vec(0.4))])
        reopened = FaissPlantIndex(self.tmp)
        self.assertEqual(reopened.status()["count"], 1)
        hits = reopened.search(self._vec(0.4), k=1)
        self.assertEqual(hits[0][0], 7)

    def test_dimension_mismatch_raises(self):
        self.index.ensure([(1, self._vec(0.1))])
        with self.assertRaises(ValueError):
            self.index.search(np.ones(5, dtype=np.float32), k=1)

    def test_nan_query_raises(self):
        self.index.ensure([(1, self._vec(0.1))])
        bad = np.full(PLANT_FEATURE_DIMENSION, np.nan, dtype=np.float32)
        with self.assertRaises(ValueError):
            self.index.search(bad, k=1)

    def test_invalid_vector_skipped_not_indexed(self):
        bad = np.full(PLANT_FEATURE_DIMENSION, np.nan, dtype=np.float32)
        result = self.index.ensure([(1, self._vec(0.1)), (2, bad)])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["skipped_invalid"], 1)


# ---------------------------------------------------------------------------
# 9-17: eligibility filtering (before FAISS)
# ---------------------------------------------------------------------------
class EligibilityTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-elig-")
        self.override = override_settings(FAISS_INDEX_DIR=self.tmp)
        self.override.enable()
        self.citizen = make_user("elig.citizen@example.com")
        self.plant = make_plant(
            "Eligible Plant",
            materials=["hdpe", "pp"],
            lat="11.258800",
            lon="75.780400",
        )
        make_snapshot(self.plant, "500")

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _recommend(self, **kwargs) -> dict:
        defaults = dict(
            composition={"hdpe": Decimal("100")},
            total_kg=Decimal("100"),
            contamination_percent=Decimal("3"),
            latitude=Decimal("11.258800"),
            longitude=Decimal("75.780400"),
            location_text="Kozhikode",
            collection_required=True,
        )
        defaults.update(kwargs)
        return recommend(**defaults)

    def test_unapproved_plant_excluded(self):
        make_plant(
            "Pending Plant",
            materials=["hdpe"],
            approval=PlantApprovalStatus.PENDING,
        )
        make_plant(
            "Rejected Plant",
            materials=["hdpe"],
            approval=PlantApprovalStatus.REJECTED,
        )
        trace = self._recommend()
        self.assertIn(
            "approval_pending",
            excluded_reasons_for(trace, "Pending Plant"),
        )
        self.assertIn(
            "approval_rejected",
            excluded_reasons_for(trace, "Rejected Plant"),
        )
        self.assertNotIn("Pending Plant", eligible_names(trace))

    def test_inactive_plant_excluded(self):
        make_plant(
            "Paused Plant",
            materials=["hdpe"],
            status_value=PlantOperatingStatus.PAUSED,
        )
        trace = self._recommend()
        self.assertIn(
            "plant_inactive", excluded_reasons_for(trace, "Paused Plant")
        )

    def test_not_accepting_plant_excluded(self):
        make_plant("Silent Plant", materials=["hdpe"], accepting=False)
        trace = self._recommend()
        self.assertIn(
            "not_accepting_requests",
            excluded_reasons_for(trace, "Silent Plant"),
        )

    def test_unspecified_and_rejected_materials_excluded(self):
        # No row at all for pp -> unspecified.
        no_row = make_plant("No Row Plant", materials=["hdpe"])
        make_snapshot(no_row, "500")
        # Explicit rejection row for pp.
        rejected = make_plant("Rejecting Plant", materials=["hdpe"])
        make_snapshot(rejected, "500")
        PlantAcceptedMaterial.objects.create(
            plant=rejected,
            category=make_category("pp"),
            is_accepted=False,
        )
        trace = self._recommend(
            composition={"hdpe": Decimal("60"), "pp": Decimal("40")},
            total_kg=Decimal("100"),
        )
        self.assertIn(
            "material_unspecified",
            excluded_reasons_for(trace, "No Row Plant"),
        )
        self.assertIn(
            "material_not_accepted",
            excluded_reasons_for(trace, "Rejecting Plant"),
        )

    def test_below_minimum_quantity_excluded(self):
        small = make_plant("Min Qty Plant", materials=["hdpe"], min_kg="500")
        make_snapshot(small, "900")
        trace = self._recommend()  # 100 kg < 500 kg minimum
        self.assertIn(
            "below_minimum_quantity",
            excluded_reasons_for(trace, "Min Qty Plant"),
        )

    def test_exceeds_batch_capacity_excluded(self):
        tiny = make_plant("Batch Plant", materials=["hdpe"], batch_kg="80")
        make_snapshot(tiny, "500")
        trace = self._recommend()  # 100 kg > 80 kg batch
        self.assertIn(
            "exceeds_batch_capacity",
            excluded_reasons_for(trace, "Batch Plant"),
        )

    def test_insufficient_available_capacity_excluded(self):
        full = make_plant("Full Plant", materials=["hdpe"])
        make_snapshot(full, "40")  # 40 < 100 kg requested
        trace = self._recommend()
        self.assertIn(
            "insufficient_available_capacity",
            excluded_reasons_for(trace, "Full Plant"),
        )
        # No snapshot at all -> capacity_unknown, never assumed.
        unsnapshotted = make_plant("No Snapshot Plant", materials=["hdpe"])
        trace = self._recommend()
        self.assertIn(
            "capacity_unknown",
            excluded_reasons_for(trace, "No Snapshot Plant"),
        )

    def test_contamination_over_limit_excluded(self):
        strict = make_plant(
            "Strict Plant", materials=["hdpe", "pp"], contamination="10"
        )
        make_snapshot(strict, "500")
        trace = self._recommend(
            composition={"hdpe": Decimal("100"), "pp": Decimal("100")},
            total_kg=Decimal("200"),
            contamination_percent=Decimal("12"),
        )
        self.assertIn(
            "contamination_exceeded",
            excluded_reasons_for(trace, "Strict Plant"),
        )
        # Nothing eligible -> honest no-match, no invented result.
        self.assertTrue(trace["steps"]["step6_final_ranking"]["no_match"])
        self.assertEqual(
            trace["steps"]["step6_final_ranking"]["no_match_message"],
            NO_MATCH_MESSAGE,
        )

    def test_haversine_radius_and_missing_origin(self):
        far = make_plant(
            "Far Plant",
            materials=["hdpe"],
            lat="8.524100",  # ~300 km from Kozhikode
            lon="76.936600",
            radius="30",
        )
        make_snapshot(far, "500")
        no_radius = make_plant(
            "No Radius Plant", materials=["hdpe"], radius=None
        )
        make_snapshot(no_radius, "500")

        trace = self._recommend()
        self.assertIn(
            "outside_collection_radius",
            excluded_reasons_for(trace, "Far Plant"),
        )
        self.assertIn(
            "radius_unspecified",
            excluded_reasons_for(trace, "No Radius Plant"),
        )

        # No coordinates -> origin_missing (radius unverifiable), and
        # no distance is invented for the survivors.
        trace_no_origin = self._recommend(latitude=None, longitude=None)
        self.assertIn(
            "origin_missing",
            excluded_reasons_for(trace_no_origin, "Eligible Plant"),
        )
        step5 = trace_no_origin["steps"]["step5_faiss_search"]
        self.assertFalse(step5["search_error"])


# ---------------------------------------------------------------------------
# 18-19: full recommendation trace + ranking honesty
# ---------------------------------------------------------------------------
class RecommendTraceTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-trace-")
        self.override = override_settings(FAISS_INDEX_DIR=self.tmp)
        self.override.enable()
        self.citizen = make_user("trace.citizen@example.com")
        self.near = make_plant(
            "Near Plant",
            materials=["hdpe", "pp"],
            lat="11.258800",
            lon="75.780400",
            radius="30",
        )
        make_snapshot(self.near, "800")
        self.mid = make_plant(
            "Mid Plant",
            materials=["hdpe", "pp"],
            lat="11.051000",  # ~39 km away
            lon="76.071000",
            radius="50",
        )
        make_snapshot(self.mid, "400")

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _recommend(self, **kwargs) -> dict:
        defaults = dict(
            composition={"hdpe": Decimal("100"), "pp": Decimal("50")},
            total_kg=Decimal("150"),
            contamination_percent=Decimal("3"),
            latitude=Decimal("11.258800"),
            longitude=Decimal("75.780400"),
            location_text="Kozhikode",
            collection_required=True,
        )
        defaults.update(kwargs)
        return recommend(**defaults)

    def test_six_step_trace_with_honest_faiss_flags(self):
        trace = self._recommend()
        self.assertEqual(trace["method"], FAISS_METHOD)
        self.assertTrue(trace["faiss"]["used"])
        self.assertEqual(trace["faiss"]["index_type"], "IndexFlatL2")
        self.assertTrue(trace["faiss"]["raw_distances"])
        self.assertEqual(
            list(trace["steps"]),
            [
                "step1_waste_input",
                "step2_feature_extraction",
                "step3_plant_vector_index",
                "step4_eligibility_filtering",
                "step5_faiss_search",
                "step6_final_ranking",
            ],
        )
        # Real index over the approved corpus.
        step3 = trace["steps"]["step3_plant_vector_index"]
        self.assertEqual(step3["indexed_plants"], 2)
        self.assertEqual(step3["dimension"], 13)
        # Query vector served for inspection.
        step2 = trace["steps"]["step2_feature_extraction"]
        self.assertEqual(len(step2["query_vector"]), 13)

    def test_weights_sum_to_one_and_are_served(self):
        self.assertAlmostEqual(sum(RANKING_WEIGHTS.values()), 1.0, places=6)
        trace = self._recommend()
        step6 = trace["steps"]["step6_final_ranking"]
        self.assertEqual(step6["weights"], RANKING_WEIGHTS)
        self.assertIn("formula", step6)

    def test_top_ranking_with_raw_l2_and_explanations(self):
        trace = self._recommend()
        results = trace["steps"]["step6_final_ranking"]["results"]
        self.assertLessEqual(len(results), 3)
        self.assertGreaterEqual(len(results), 1)
        # Nearer plant must rank first (same materials, closer origin).
        self.assertEqual(results[0]["plant"]["name"], "Near Plant")
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for rank, item in enumerate(results, start=1):
            self.assertEqual(item["rank"], rank)
            # Raw L2 (never a percentage) + explanations.
            self.assertIsInstance(item["l2_distance"], float)
            self.assertGreaterEqual(item["l2_distance"], 0.0)
            self.assertLessEqual(item["l2_distance"], 100.0)
            self.assertTrue(item["explanations"])
            self.assertTrue(item["explanations"][0])

    def test_no_match_message_when_nothing_eligible(self):
        Plant.objects.update(
            approval_status=PlantApprovalStatus.PENDING
        )
        trace = self._recommend()
        step6 = trace["steps"]["step6_final_ranking"]
        self.assertTrue(step6["no_match"])
        self.assertEqual(step6["no_match_message"], NO_MATCH_MESSAGE)
        self.assertEqual(step6["results"], [])

    def test_faiss_search_intersects_eligible_set(self):
        # Add an approved-but-ineligible plant: it may be RETRIEVED by
        # the index (it is in the corpus) but must never be ranked.
        ineligible = make_plant(
            "Zero Capacity Plant", materials=["hdpe", "pp"]
        )
        make_snapshot(ineligible, "1")
        trace = self._recommend()
        step5 = trace["steps"]["step5_faiss_search"]
        retrieved_ids = {h["plant_id"] for h in step5["retrieved"]}
        self.assertIn(ineligible.pk, retrieved_ids)
        step4 = trace["steps"]["step4_eligibility_filtering"]
        self.assertNotIn(ineligible.pk, step4["eligible_ids"])
        for item in trace["steps"]["step6_final_ranking"]["results"]:
            self.assertNotEqual(item["plant"]["id"], ineligible.pk)


# ---------------------------------------------------------------------------
# 20: sample wastes evaluated dynamically (W001-W007 semantics)
# ---------------------------------------------------------------------------
class SampleWasteTests(TestCase):
    """The seven sample wastes of the spec, evaluated dynamically.

    Expected plant identities are NEVER hardcoded: assertions check the
    BEHAVIOUR (eligibility counts, no-match on contamination, ranked
    subset consistency) against whatever plants exist in the test DB.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-samples-")
        self.override = override_settings(FAISS_INDEX_DIR=self.tmp)
        self.override.enable()
        self.citizen = make_user("samples.citizen@example.com")

        # A small corpus around Kozhikode covering the behaviours.
        self.p_general = make_plant(
            "General HDPE/PP Plant",
            materials=["hdpe", "pp"],
            lat="11.258800",
            lon="75.780400",
            radius="30",
        )
        make_snapshot(self.p_general, "900")
        self.p_ldpe = make_plant(
            "LDPE Film Plant",
            materials=["hdpe", "pp", "ldpe"],
            lat="11.051000",
            lon="76.071000",
            radius="50",
        )
        make_snapshot(self.p_ldpe, "400")
        self.p_pvc = make_plant(
            "PVC Specialist Plant",
            materials=["pvc", "hdpe", "pp"],
            lat="11.270000",
            lon="75.760000",
            radius="30",
        )
        make_snapshot(self.p_pvc, "350")
        self.p_strict = make_plant(
            "Strict Quality Plant",
            materials=["hdpe", "pp"],
            contamination="8",
            lat="11.260000",
            lon="75.790000",
            radius="30",
        )
        make_snapshot(self.p_strict, "500")

        self.samples = {
            "W001": {"hdpe": "100", "pp": "50"},
            "W002": {"hdpe": "200"},
            "W003": {"pp": "100", "ldpe": "100"},
            "W004": {"hdpe": "100", "pp": "100"},  # 12% contamination
            "W005": {"hdpe": "400", "pp": "300"},
            "W006": {"hdpe": "100", "pp": "50", "pvc": "20"},
            "W007": {"pvc": "200"},
        }

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, code: str, contamination: str) -> dict:
        submission = make_submission(
            self.citizen,
            code=code,
            composition=self.samples[code],
            contamination=contamination,
        )
        from apps.plants.faiss_service import recommend_for_submission

        return recommend_for_submission(submission)

    def test_all_seven_samples_evaluate_dynamically(self):
        behaviours = {
            "W001": ("3", True),   # mixed HDPE/PP, clean -> matches
            "W002": ("4", True),   # HDPE-only -> matches
            "W003": ("5", True),   # PP/LDPE -> matches
            "W004": ("12", False), # contaminated -> NO MATCH
            "W005": ("2", True),   # large clean batch -> matches
            "W006": ("2", True),   # PVC-containing -> matches
            "W007": ("2", True),   # PVC-only -> PVC plant matches
        }
        for code, (contamination, expect_results) in behaviours.items():
            with self.subTest(code=code):
                trace = self._run(code, contamination)
                step6 = trace["steps"]["step6_final_ranking"]
                step4 = trace["steps"]["step4_eligibility_filtering"]
                if expect_results:
                    self.assertFalse(step6["no_match"], code)
                    self.assertGreaterEqual(len(step6["results"]), 1, code)
                    # Every recommended plant must be in the eligible
                    # set AND accept every present plastic.
                    eligible_ids = set(step4["eligible_ids"])
                    for item in step6["results"]:
                        self.assertIn(item["plant"]["id"], eligible_ids)
                        present = set(
                            trace["steps"]["step1_waste_input"][
                                "present_plastics"
                            ]
                        )
                        self.assertTrue(
                            present.issubset(
                                set(item["plant"]["accepted_plastics"])
                            )
                        )
                else:
                    self.assertTrue(step6["no_match"], code)
                    self.assertEqual(step6["results"], [])
                    self.assertEqual(
                        step6["no_match_message"], NO_MATCH_MESSAGE
                    )

    def test_pvc_only_sample_prefers_pvc_plant(self):
        trace = self._run("W007", "2")
        results = trace["steps"]["step6_final_ranking"]["results"]
        names = [r["plant"]["name"] for r in results]
        # The only PVC-capable eligible plant must be recommended.
        self.assertIn("PVC Specialist Plant", names)
        # And a non-PVC-only plant without explicit pvc acceptance can
        # never appear (unspecified material row).
        self.assertNotIn("General HDPE/PP Plant", names)

    def test_high_contamination_sample_matches_nothing(self):
        trace = self._run("W004", "12")
        step4 = trace["steps"]["step4_eligibility_filtering"]
        self.assertEqual(step4["eligible"], 0)
        self.assertEqual(
            trace["steps"]["step6_final_ranking"]["no_match_message"],
            NO_MATCH_MESSAGE,
        )
        # The strict plant's exclusion reason is explicit.
        self.assertIn(
            "contamination_exceeded",
            excluded_reasons_for(trace, "Strict Quality Plant"),
        )


# ---------------------------------------------------------------------------
# 21: API endpoints (recommend, index status, submissions, IDOR)
# ---------------------------------------------------------------------------
class FaissApiTests(APITestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-api-")
        self.override = override_settings(FAISS_INDEX_DIR=self.tmp)
        self.override.enable()
        self.citizen = make_user("api.citizen@example.com")
        self.other = make_user("api.other@example.com")
        self.admin = make_user("api.admin@example.com", "administrator")
        self.plant = make_plant(
            "API Plant", materials=["hdpe", "pp"], is_demo=True
        )
        make_snapshot(self.plant, "500")

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_recommend_by_submission_id(self):
        submission = make_submission(
            self.citizen, composition={"hdpe": "100", "pp": "50"}
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            FAISS_RECOMMEND_API, {"submission": submission.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["method"], FAISS_METHOD)
        self.assertTrue(data["faiss"]["used"])
        self.assertEqual(
            data["steps"]["step6_final_ranking"]["results"][0]["plant"][
                "name"
            ],
            "API Plant",
        )

    def test_recommend_submission_idor_returns_404(self):
        submission = make_submission(
            self.other, composition={"hdpe": "100"}
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            FAISS_RECOMMEND_API, {"submission": submission.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_recommend_inline_composition(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            FAISS_RECOMMEND_API,
            {
                "composition": {"hdpe": 80, "pp": 20},
                "contamination_percent": "2",
                "latitude": "11.258800",
                "longitude": "75.780400",
                "location_text": "Kozhikode",
                "collection_required": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data["faiss"]["used"])
        self.assertEqual(data["counts"]["recommended"], 1)

    def test_recommend_requires_exactly_one_input(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            FAISS_RECOMMEND_API, {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.post(
            FAISS_RECOMMEND_API,
            {"submission": 1, "composition": {"hdpe": 1}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unknown_plastic_type_rejected(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            FAISS_RECOMMEND_API,
            {"composition": {"unicorn_plastic": 10}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_index_status_endpoint(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(FAISS_INDEX_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["dimension"], 13)
        self.assertEqual(data["index_type"], "faiss.IndexFlatL2")
        self.assertEqual(data["approved_plants"], 1)
        self.assertEqual(data["index"]["count"], 1)

    def test_unauthenticated_rejected(self):
        response = self.client.post(
            FAISS_RECOMMEND_API, {"composition": {"hdpe": 1}}, format="json"
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_submission_create_and_read_scoping(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            SUBMISSIONS_API,
            {
                "hdpe_kg": "120.5",
                "pp_kg": "30",
                "contamination_percent": "4",
                "location_text": "Kozhikode",
                "latitude": "11.258800",
                "longitude": "75.780400",
                "collection_required": True,
                "prefill_source": "manual",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        # total_kg is recomputed, never client-supplied.
        self.assertEqual(Decimal(data["total_kg"]), Decimal("150.50"))

        # Another citizen cannot read it (404, no existence leak).
        self.client.force_authenticate(self.other)
        detail = self.client.get(f"{SUBMISSIONS_API}{data['id']}/")
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_submission_empty_composition_rejected(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            SUBMISSIONS_API,
            {"location_text": "X", "prefill_source": "manual"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_submission_coordinates_must_be_paired(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            SUBMISSIONS_API,
            {
                "hdpe_kg": "10",
                "location_text": "X",
                "latitude": "11.2",
                "prefill_source": "manual",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_yolo_prefill_requires_actual_detector_output(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            SUBMISSIONS_API,
            {
                "hdpe_kg": "10",
                "location_text": "X",
                "prefill_source": "yolo",  # but no yolo_prefill given
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_legacy_recommend_endpoint_untouched(self):
        """The old rules recommender keeps its honest FAISS assessment."""
        self.client.force_authenticate(self.citizen)
        response = self.client.get(
            "/api/v1/plants/recommend/",
            {"material": "hdpe", "latitude": "11.2588",
             "longitude": "75.7804", "weight_kg": "100"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["method"], "rules-filter-ranker-v1")
        self.assertFalse(data["faiss"]["used"])

    def test_index_status_service_counts(self):
        make_plant(
            "Pending API Plant",
            materials=["hdpe"],
            approval=PlantApprovalStatus.PENDING,
        )
        data = index_status()
        self.assertEqual(data["registered_plants"], 2)
        self.assertEqual(data["approved_plants"], 1)
        self.assertEqual(data["index"]["count"], 1)


# ---------------------------------------------------------------------------
# 22: approval gating, deactivation rebuild, request workflow, demo notice
# ---------------------------------------------------------------------------
class FaissWorkflowTests(APITestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="faiss-flow-")
        self.override = override_settings(FAISS_INDEX_DIR=self.tmp)
        self.override.enable()
        self.citizen = make_user("flow.citizen@example.com")
        self.admin = make_user("flow.admin@example.com", "administrator")
        self.manager = make_user("flow.manager@example.com", "plant_manager")
        self.plant = make_plant(
            "Workflow Plant",
            materials=["hdpe", "pp"],
            is_demo=True,
        )
        make_snapshot(self.plant, "500")

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _submission(self) -> WasteSubmission:
        return make_submission(
            self.citizen, composition={"hdpe": "100", "pp": "50"}
        )

    def _create_request(self, submission, plant=None):
        self.client.force_authenticate(self.citizen)
        payload = {"submission": submission.pk}
        if plant is not None:
            payload["plant"] = plant.pk
        return self.client.post(REQUESTS_API, payload, format="json")

    def test_approval_endpoint_is_admin_only(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            f"/api/v1/plants/{self.plant.pk}/approval/",
            {"approval_status": "approved"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unapproved_plant_leaves_index_after_deactivation(self):
        # Approved -> indexed.
        data = index_status()
        self.assertEqual(data["index"]["count"], 1)
        # Reject the registration -> content change -> rebuild without it.
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"/api/v1/plants/{self.plant.pk}/approval/",
            {"approval_status": "rejected"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.plant.refresh_from_db()
        self.assertEqual(self.plant.approval_status, "rejected")
        data = index_status()
        self.assertEqual(data["approved_plants"], 0)
        self.assertEqual(data["index"]["count"], 0)

    def test_deactivating_plant_rebuilds_index_and_excludes(self):
        # Deactivate (operating status) -> still in index corpus? No:
        # corpus is APPROVED plants; eligibility excludes inactive ones.
        self.client.force_authenticate(self.admin)
        self.plant.operating_status = PlantOperatingStatus.PAUSED
        self.plant.save(update_fields=["operating_status", "updated_at"])
        submission = self._submission()
        response = self.client.post(
            FAISS_RECOMMEND_API, {"submission": submission.pk}, format="json"
        )
        data = response.json()
        self.assertEqual(data["counts"]["eligible"], 0)
        self.assertTrue(data["steps"]["step6_final_ranking"]["no_match"])
        codes = excluded_codes(data)
        self.assertIn("plant_inactive", codes)

    def test_request_create_links_submission_and_plant(self):
        submission = self._submission()
        response = self._create_request(submission, self.plant)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertEqual(data["submission"], submission.pk)
        self.assertEqual(data["plant"], self.plant.pk)
        self.assertTrue(data["is_demo_request"])
        # Defaults copied from the submission (user-entered estimate).
        self.assertEqual(Decimal(data["estimated_weight_kg"]), Decimal("150.00"))
        self.assertTrue(data["location_consent"])

    def test_duplicate_request_blocked(self):
        submission = self._submission()
        first = self._create_request(submission, self.plant)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        second = self._create_request(submission, self.plant)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            second.json()["details"]["submission"]["code"],
            "duplicate_request",
        )
        # After rejection a retry is allowed (spec section 7).
        self.client.force_authenticate(self.admin)
        self.client.post(
            f"{REQUESTS_API}{first.json()['id']}/plant-action/",
            {"action": "reject", "note": "capacity"},
            format="json",
        )
        retry = self._create_request(submission, self.plant)
        self.assertEqual(retry.status_code, status.HTTP_201_CREATED)

    def test_plant_action_state_machine_and_demo_notice(self):
        submission = self._submission()
        created = self._create_request(submission, self.plant)
        pk = created.json()["id"]

        self.client.force_authenticate(self.manager)
        # accept -> accepted
        response = self.client.post(
            f"{REQUESTS_API}{pk}/plant-action/",
            {"action": "accept"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["status"], "accepted")
        self.assertTrue(data["demo_notice"])  # demo plant, no real action

        # schedule -> scheduled
        response = self.client.post(
            f"{REQUESTS_API}{pk}/plant-action/",
            {"action": "schedule"},
            format="json",
        )
        self.assertEqual(response.json()["status"], "scheduled")

        # reject is allowed from scheduled too (state machine).
        response = self.client.post(
            f"{REQUESTS_API}{pk}/plant-action/",
            {"action": "reject", "note": "changed plan"},
            format="json",
        )
        self.assertEqual(response.json()["status"], "rejected")

        # Rejected is terminal.
        response = self.client.post(
            f"{REQUESTS_API}{pk}/plant-action/",
            {"action": "accept"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_plant_action_complete_from_assigned(self):
        submission = self._submission()
        created = self._create_request(submission, self.plant)
        pk = created.json()["id"]

        self.client.force_authenticate(self.manager)
        for action, expected in [
            ("accept", "accepted"),
            ("schedule", "scheduled"),
        ]:
            response = self.client.post(
                f"{REQUESTS_API}{pk}/plant-action/",
                {"action": action},
                format="json",
            )
            self.assertEqual(response.json()["status"], expected)

        # Assign (dispatcher) -> assigned, then complete -> in_progress
        # -> completed (two audited transitions).
        response = self.client.post(
            f"{REQUESTS_API}{pk}/assign/",
            {"collector_id": make_user(
                "flow.collector@example.com", "collector"
            ).pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        response = self.client.post(
            f"{REQUESTS_API}{pk}/plant-action/",
            {"action": "complete"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["status"], "completed")

    def test_plant_action_requires_linked_plant(self):
        submission = self._submission()
        created = self._create_request(submission, plant=None)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            f"{REQUESTS_API}{created.json()['id']}/plant-action/",
            {"action": "accept"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_request_without_plant_is_not_demo(self):
        submission = self._submission()
        response = self._create_request(submission, plant=None)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.json()["is_demo_request"])
