"""Phase 9: plant profiles, availability and explainable recommendation.

Honesty rules asserted here (MASTER section 5.12):

* availability is NEVER invented -- it is rule-derived from the
  latest CapacitySnapshot, which records its provenance; a plant
  without a snapshot is excluded as `capacity_unknown`, not assumed
  full or empty;
* material compatibility must be an EXPLICIT row -- absent rows are
  `material_unspecified` (never guessed), explicit `is_accepted=False`
  rows reject;
* filtering (status -> compatibility -> availability) happens BEFORE
  distance ranking, distance is haversine and only present when an
  origin was supplied (otherwise `distance_km` is null and results
  are honestly labelled as not distance-ranked);
* every recommendation response serves the method id and the honest
  FAISS assessment (`used: false` with the reason, D-018);
* plant CRUD is administrator-only; capacity snapshots are
  administrator/plant_manager; reads are any authenticated user.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.plants.models import (
    CapacityProvenance,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
    PlantOperatingStatus,
)
from apps.plants.services import (
    FAISS_ASSESSMENT,
    RECOMMENDER_METHOD,
    haversine_km,
)
from apps.predictions.models import FuelProductionPrediction
from apps.waste.models import WasteCategory

PLANTS_API = "/api/v1/plants/"
RECOMMEND_API = "/api/v1/plants/recommend/"
PRODUCTION_API = "/api/v1/plants/production/"

User = get_user_model()


def make_user(email: str, role: str = "citizen") -> User:
    return User.objects.create_user(
        email=email, password="Passw0rd!", role=role
    )


def make_category(slug: str, name: str | None = None) -> WasteCategory:
    # Migration 0002 seeds the seven resin categories -- reuse them.
    category, _ = WasteCategory.objects.get_or_create(
        slug=slug, defaults={"name": name or slug.upper()}
    )
    return category


def make_plant(
    name: str,
    *,
    lat: str = "6.500000",
    lon: str = "3.400000",
    status_value: str = PlantOperatingStatus.ACTIVE,
    **extra,
) -> Plant:
    return Plant.objects.create(
        name=name,
        latitude=Decimal(lat),
        longitude=Decimal(lon),
        operating_status=status_value,
        **extra,
    )


def snapshot(
    plant: Plant,
    available: str,
    *,
    total: str | None = None,
    when: date | None = None,
    provenance: str = CapacityProvenance.USER_ENTERED,
    recorder: User | None = None,
) -> CapacitySnapshot:
    return CapacitySnapshot.objects.create(
        plant=plant,
        snapshot_date=when or timezone.localdate(),
        available_kg=Decimal(available),
        total_kg=Decimal(total) if total is not None else None,
        provenance=provenance,
        recorded_by=recorder,
    )


class PlantModelTests(TestCase):
    """Model-level invariants (no HTTP)."""

    def test_latest_snapshot_orders_by_date_then_recorded_at(self):
        plant = make_plant("P1")
        older = snapshot(plant, "10", when=date(2026, 11, 1))
        newer = snapshot(plant, "25", when=date(2026, 11, 12))
        same_day_later = snapshot(plant, "7", when=date(2026, 11, 12))
        plant = Plant.objects.get(pk=plant.pk)
        self.assertEqual(
            plant.latest_capacity_snapshot().pk, same_day_later.pk
        )
        # Same date -> the later recorded reading wins; once it is
        # gone the earlier same-day reading becomes latest.
        same_day_later.delete()
        plant = Plant.objects.get(pk=plant.pk)
        self.assertEqual(plant.latest_capacity_snapshot().pk, newer.pk)
        newer.delete()
        plant = Plant.objects.get(pk=plant.pk)
        self.assertEqual(plant.latest_capacity_snapshot().pk, older.pk)

    def test_snapshot_save_refuses_available_above_total(self):
        plant = make_plant("P2")
        with self.assertRaises(ValidationError) as ctx:
            snapshot(plant, "120", total="100")
        self.assertIn("available_kg", ctx.exception.error_dict)
        self.assertEqual(
            ctx.exception.error_dict["available_kg"][0].code,
            "exceeds_total",
        )

    def test_snapshot_save_refuses_negative_available(self):
        plant = make_plant("P3")
        with self.assertRaises(ValidationError):
            snapshot(plant, "-1")

    def test_accepted_material_unique_per_plant(self):
        plant = make_plant("P4")
        cat = make_category("pet")
        PlantAcceptedMaterial.objects.create(plant=plant, category=cat)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlantAcceptedMaterial.objects.create(
                plant=plant, category=cat
            )

    def test_is_open_reflects_operating_status(self):
        plant = make_plant("P5")
        self.assertTrue(plant.is_open)
        plant.operating_status = PlantOperatingStatus.MAINTENANCE
        self.assertFalse(plant.is_open)

    def test_no_snapshot_yields_none_and_unknown(self):
        plant = make_plant("P6")
        self.assertIsNone(plant.latest_capacity_snapshot())


class PlantPermissionTests(APITestCase):
    """Role gates on plant CRUD."""

    def setUp(self):
        self.admin = make_user("admin.plant@example.com", "administrator")
        self.manager = make_user(
            "manager.plant@example.com", "plant_manager"
        )
        self.citizen = make_user("citizen.plant@example.com", "citizen")
        self.plant = make_plant("Alpha Plant")

    def test_anonymous_list_is_401(self):
        response = self.client.get(PLANTS_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_citizen_can_list_and_read(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(PLANTS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.json()["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Alpha Plant")
        detail = self.client.get(f"{PLANTS_API}{self.plant.pk}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

    def test_citizen_cannot_create(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            PLANTS_API,
            {"name": "Rogue", "latitude": "1.0", "longitude": "2.0"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_plant_manager_cannot_create_plants(self):
        # CRUD is administrator-only; managers only record capacity.
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            PLANTS_API,
            {"name": "Mgr Plant", "latitude": "1.0", "longitude": "2.0"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_create_returns_profile(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            PLANTS_API,
            {
                "name": "Beta Plant",
                "latitude": "6.600000",
                "longitude": "3.500000",
                "operating_status": "active",
                "daily_capacity_kg": "1500.00",
                "receiving_constraints": "Gate open 08:00-16:00.",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["name"], "Beta Plant")
        self.assertEqual(body["accepted_materials"], [])
        self.assertIsNone(body["latest_capacity"])
        self.assertFalse(body["has_capacity_data"])

    def test_admin_patch_and_citizen_patch(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            f"{PLANTS_API}{self.plant.pk}/",
            {"operating_status": "paused"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["operating_status"], "paused")

        self.client.force_authenticate(self.citizen)
        denied = self.client.patch(
            f"{PLANTS_API}{self.plant.pk}/",
            {"operating_status": "closed"},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_admin_only_and_404_for_unknown(self):
        self.client.force_authenticate(self.citizen)
        denied = self.client.delete(f"{PLANTS_API}{self.plant.pk}/")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        gone = self.client.delete(f"{PLANTS_API}{self.plant.pk}/")
        self.assertEqual(gone.status_code, status.HTTP_204_NO_CONTENT)
        missing = self.client.get(f"{PLANTS_API}999999/")
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_filters_by_status_and_material(self):
        closed = make_plant(
            "Closed Plant",
            status_value=PlantOperatingStatus.CLOSED,
        )
        pet = make_category("pet")
        PlantAcceptedMaterial.objects.create(
            plant=self.plant, category=pet
        )
        self.client.force_authenticate(self.citizen)

        by_status = self.client.get(
            PLANTS_API, {"operating_status": "closed"}
        )
        self.assertEqual(
            [r["id"] for r in by_status.json()["results"]],
            [closed.pk],
        )

        by_material = self.client.get(PLANTS_API, {"material": "pet"})
        self.assertEqual(
            [r["id"] for r in by_material.json()["results"]],
            [self.plant.pk],
        )


class PlantMaterialsTests(APITestCase):
    """Explicit accept/reject rows: replace-all semantics + gates."""

    def setUp(self):
        self.admin = make_user("admin.mat@example.com", "administrator")
        self.citizen = make_user("citizen.mat@example.com", "citizen")
        self.plant = make_plant("Mat Plant")
        self.pet = make_category("pet")
        self.hdpe = make_category("hdpe")

    def _url(self) -> str:
        return f"{PLANTS_API}{self.plant.pk}/materials/"

    def test_get_returns_rows(self):
        PlantAcceptedMaterial.objects.create(
            plant=self.plant, category=self.pet, is_accepted=True
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "pet")
        self.assertEqual(rows[0]["category_name"], "PET")

    def test_put_replaces_the_entire_set(self):
        old = PlantAcceptedMaterial.objects.create(
            plant=self.plant, category=self.pet, is_accepted=True
        )
        self.client.force_authenticate(self.admin)
        response = self.client.put(
            self._url(),
            {
                "materials": [
                    {"category": "hdpe", "is_accepted": False,
                     "notes": "no rigid HDPE"},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "hdpe")
        self.assertFalse(rows[0]["is_accepted"])
        self.assertFalse(
            PlantAcceptedMaterial.objects.filter(pk=old.pk).exists()
        )

    def test_put_requires_admin(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.put(
            self._url(), {"materials": []}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_put_unknown_category_is_400(self):
        self.client.force_authenticate(self.admin)
        response = self.client.put(
            self._url(),
            {"materials": [{"category": "nope"}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()["code"], "validation_error")

    def test_put_duplicate_category_is_400(self):
        self.client.force_authenticate(self.admin)
        response = self.client.put(
            self._url(),
            {
                "materials": [
                    {"category": "pet"},
                    {"category": "pet"},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["materials"]["code"], "duplicate_category")

    def test_put_empty_list_clears_rows(self):
        PlantAcceptedMaterial.objects.create(
            plant=self.plant, category=self.pet
        )
        self.client.force_authenticate(self.admin)
        response = self.client.put(
            self._url(), {"materials": []}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), [])
        self.assertFalse(
            PlantAcceptedMaterial.objects.filter(plant=self.plant).exists()
        )


class CapacitySnapshotTests(APITestCase):
    """Recording availability: roles + provenance + invariants."""

    def setUp(self):
        self.admin = make_user("admin.cap@example.com", "administrator")
        self.manager = make_user(
            "manager.cap@example.com", "plant_manager"
        )
        self.citizen = make_user("citizen.cap@example.com", "citizen")
        self.plant = make_plant("Cap Plant")

    def _url(self) -> str:
        return f"{PLANTS_API}{self.plant.pk}/capacity-snapshots/"

    def test_history_ordered_newest_first(self):
        snapshot(self.plant, "10", when=date(2026, 11, 1))
        snapshot(self.plant, "20", when=date(2026, 11, 13))
        self.client.force_authenticate(self.citizen)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        dates = [
            r["snapshot_date"] for r in response.json()["results"]
        ]
        self.assertEqual(dates, ["2026-11-13", "2026-11-01"])

    def test_plant_manager_records_snapshot_with_provenance(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            self._url(),
            {
                "available_kg": "400.00",
                "total_kg": "1000.00",
                "provenance": "measured",
                "note": "scale reading",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["provenance"], "measured")
        # No name set on the account -> recorded_by_name is the email.
        self.assertEqual(body["recorded_by_name"], self.manager.email)
        row = CapacitySnapshot.objects.get(pk=body["id"])
        self.assertEqual(row.recorded_by_id, self.manager.pk)

    def test_provenance_defaults_to_user_entered(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            self._url(), {"available_kg": "50.00"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            response.json()["provenance"],
            CapacityProvenance.USER_ENTERED,
        )

    def test_citizen_cannot_record_snapshot(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            self._url(), {"available_kg": "5.00"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_available_above_total_is_400_with_contract(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            self._url(),
            {"available_kg": "200.00", "total_kg": "100.00"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        self.assertEqual(
            body["details"]["available_kg"]["code"], "exceeds_total"
        )

    def test_negative_available_is_400(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            self._url(), {"available_kg": "-5.00"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_snapshot_for_unknown_plant_is_404(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"{PLANTS_API}999999/capacity-snapshots/",
            {"available_kg": "5.00"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class RecommendValidationTests(APITestCase):
    """Input validation on GET /plants/recommend/."""

    def setUp(self):
        self.citizen = make_user("citizen.rec@example.com", "citizen")
        self.client.force_authenticate(self.citizen)

    def test_anonymous_is_401(self):
        anon = type(self.client)()
        response = anon.get(RECOMMEND_API, {"material": "pet"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_missing_material_is_400_required(self):
        response = self.client.get(RECOMMEND_API)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        self.assertEqual(body["details"]["material"]["code"], "required")

    def test_unknown_material_is_400_unknown(self):
        response = self.client.get(RECOMMEND_API, {"material": "unobtainium"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["material"]["code"], "unknown"
        )

    def test_latitude_without_longitude_is_400(self):
        make_category("pet")
        response = self.client.get(
            RECOMMEND_API, {"material": "pet", "latitude": "6.5"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["latitude"]["code"],
            "origin_pair_required",
        )

    def test_bad_latitude_is_400(self):
        make_category("pet")
        response = self.client.get(
            RECOMMEND_API,
            {"material": "pet", "latitude": "91", "longitude": "3.4"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["latitude"]["code"], "invalid"
        )

    def test_non_positive_weight_is_400(self):
        make_category("pet")
        response = self.client.get(
            RECOMMEND_API, {"material": "pet", "weight_kg": "0"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["weight_kg"]["code"], "invalid"
        )

    def test_non_numeric_weight_is_400(self):
        make_category("pet")
        response = self.client.get(
            RECOMMEND_API, {"material": "pet", "weight_kg": "lots"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["weight_kg"]["code"], "invalid"
        )


class RecommendBehaviourTests(APITestCase):
    """Filter order, explanation payloads and honest metadata."""

    def setUp(self):
        self.citizen = make_user("citizen.beh@example.com", "citizen")
        self.client.force_authenticate(self.citizen)
        self.pet = make_category("pet")

    def _get(self, **params):
        params.setdefault("material", "pet")
        response = self.client.get(RECOMMEND_API, params)
        self.assertEqual(
            response.status_code, status.HTTP_200_OK, response.json()
        )
        return response.json()

    def test_empty_database_is_honest_not_empty_promises(self):
        body = self._get()
        self.assertEqual(body["method"], RECOMMENDER_METHOD)
        self.assertFalse(body["faiss"]["used"])
        self.assertEqual(body["faiss"], FAISS_ASSESSMENT)
        self.assertEqual(body["results"], [])
        self.assertEqual(body["excluded"], [])
        self.assertEqual(
            body["counts"],
            {"considered": 0, "recommended": 0, "excluded": 0},
        )
        self.assertIsNone(body["origin"])
        self.assertIn("not distance-ranked", body["ranking"])

    def test_compatibility_filter_excludes_unspecified_and_rejected(self):
        ok = make_plant("A accepts pet")
        make_plant("B unspecified")
        make_plant("C rejects pet")
        PlantAcceptedMaterial.objects.create(
            plant=ok, category=self.pet, is_accepted=True
        )
        rejected = Plant.objects.get(name="C rejects pet")
        PlantAcceptedMaterial.objects.create(
            plant=rejected, category=self.pet, is_accepted=False
        )
        snapshot(ok, "100")

        body = self._get()
        names = [r["plant"]["name"] for r in body["results"]]
        self.assertEqual(names, ["A accepts pet"])
        excluded = {r["plant"]["name"]: r for r in body["excluded"]}
        self.assertIn("B unspecified", excluded)
        self.assertIn(
            "material_unspecified",
            [c["code"] for c in excluded["B unspecified"]["reasons"]],
        )
        self.assertIn("C rejects pet", excluded)
        self.assertIn(
            "material_rejected",
            [c["code"] for c in excluded["C rejects pet"]["reasons"]],
        )

    def test_availability_filters_unknown_full_and_short(self):
        enough = make_plant("Enough capacity")
        unknown = make_plant("No snapshot")
        full = make_plant("Full plant")
        short = make_plant("Short plant")
        closed = make_plant(
            "Closed plant",
            status_value=PlantOperatingStatus.CLOSED,
        )
        for plant in (enough, unknown, full, short, closed):
            PlantAcceptedMaterial.objects.create(
                plant=plant, category=self.pet
            )
        snapshot(enough, "50", total="100")
        snapshot(full, "0", total="100")
        snapshot(short, "5", total="100")

        body = self._get(weight_kg="10")
        names = [r["plant"]["name"] for r in body["results"]]
        self.assertEqual(names, ["Enough capacity"])
        excluded = {r["plant"]["name"]: r for r in body["excluded"]}
        codes = {
            name: [c["code"] for c in row["reasons"]]
            for name, row in excluded.items()
        }
        self.assertIn("capacity_unknown", codes["No snapshot"])
        self.assertIn("capacity_full", codes["Full plant"])
        self.assertIn("insufficient_capacity", codes["Short plant"])
        self.assertIn("operating_status", codes["Closed plant"])
        # The short-capacity message names the actual numbers.
        short_reason = next(
            c["message"]
            for c in excluded["Short plant"]["reasons"]
            if c["code"] == "insufficient_capacity"
        )
        self.assertIn("10", short_reason)
        self.assertIn("5", short_reason)

    def test_capacity_payload_carries_provenance(self):
        plant = make_plant("Provenanced")
        PlantAcceptedMaterial.objects.create(
            plant=plant, category=self.pet
        )
        snapshot(plant, "80", total="200",
                 provenance=CapacityProvenance.MEASURED)
        body = self._get()
        cap = body["results"][0]["capacity"]
        self.assertEqual(cap["provenance"], "measured")
        self.assertEqual(cap["available_kg"], "80.00")
        self.assertEqual(cap["total_kg"], "200.00")
        self.assertEqual(cap["snapshot_date"],
                         timezone.localdate().isoformat())

    def test_excluded_collects_every_failure_reason(self):
        plant = make_plant(
            "Double failure",
            status_value=PlantOperatingStatus.CLOSED,
        )
        # No material row AND closed -> both reasons reported.
        body = self._get()
        self.assertEqual(len(body["excluded"]), 1)
        codes = [c["code"] for c in body["excluded"][0]["reasons"]]
        self.assertIn("operating_status", codes)
        self.assertIn("material_unspecified", codes)

    def test_distance_ranks_survivors_nearest_first(self):
        near = make_plant("Near", lat="6.501000", lon="3.401000")
        far = make_plant("Far", lat="6.600000", lon="3.500000")
        mid = make_plant("Mid", lat="6.510000", lon="3.410000")
        for plant in (near, far, mid):
            PlantAcceptedMaterial.objects.create(
                plant=plant, category=self.pet
            )
            snapshot(plant, "500")

        body = self._get(latitude="6.500000", longitude="3.400000")
        names = [r["plant"]["name"] for r in body["results"]]
        self.assertEqual(names, ["Near", "Mid", "Far"])
        distances = [r["distance_km"] for r in body["results"]]
        self.assertTrue(all(d is not None for d in distances))
        self.assertEqual(distances, sorted(distances))
        self.assertEqual(
            {r["distance_source"] for r in body["results"]},
            {"haversine"},
        )
        self.assertEqual(
            body["origin"],
            {"latitude": "6.500000", "longitude": "3.400000"},
        )
        # "Near" is ~0.157 km away; assert the magnitude is right for
        # a great-circle step at this latitude (not degree-Euclidean).
        self.assertAlmostEqual(distances[0], 0.157, delta=0.02)
        self.assertGreater(distances[2], 10.0)

    def test_without_origin_distances_are_null_and_not_ranked(self):
        b = make_plant("Bravo", lat="6.900000", lon="3.900000")
        a = make_plant("Alpha", lat="6.100000", lon="3.100000")
        for plant in (a, b):
            PlantAcceptedMaterial.objects.create(
                plant=plant, category=self.pet
            )
            snapshot(plant, "50")
        body = self._get()
        self.assertIsNone(body["origin"])
        self.assertIn("not distance-ranked", body["ranking"])
        names = [r["plant"]["name"] for r in body["results"]]
        self.assertEqual(names, ["Alpha", "Bravo"])  # name order
        self.assertTrue(
            all(r["distance_km"] is None for r in body["results"])
        )
        self.assertTrue(
            all(r["distance_source"] is None for r in body["results"])
        )

    def test_recommended_results_explain_themselves(self):
        plant = make_plant("Explained")
        PlantAcceptedMaterial.objects.create(
            plant=plant, category=self.pet
        )
        snapshot(plant, "40", provenance=CapacityProvenance.MEASURED)
        body = self._get(latitude="6.500000", longitude="3.400000")
        codes = [c["code"] for c in body["results"][0]["reasons"]]
        self.assertIn("plant_active", codes)
        self.assertIn("material_accepted", codes)
        self.assertIn("capacity_available", codes)
        self.assertIn("distance", codes)
        # Stage list documents the filter-before-rank order.
        self.assertEqual(len(body["stages"]), 4)
        self.assertIn("haversine", body["stages"][3])

    def test_weight_filter_passes_when_capacity_covers_it(self):
        plant = make_plant("Weighted ok")
        PlantAcceptedMaterial.objects.create(
            plant=plant, category=self.pet
        )
        snapshot(plant, "50")
        body = self._get(weight_kg="49.99")
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["requested_weight_kg"], "49.99")

    def test_counts_match_payload(self):
        ok = make_plant("Only ok")
        PlantAcceptedMaterial.objects.create(
            plant=ok, category=self.pet
        )
        snapshot(ok, "10")
        make_plant("Not ok")
        body = self._get()
        self.assertEqual(body["counts"]["considered"], 2)
        self.assertEqual(body["counts"]["recommended"],
                         len(body["results"]))
        self.assertEqual(body["counts"]["excluded"],
                         len(body["excluded"]))


class HaversineHelperTests(TestCase):
    """The shared distance helper must be great-circle, not degrees."""

    def test_zero_distance(self):
        self.assertEqual(haversine_km(6.5, 3.4, 6.5, 3.4), 0.0)

    def test_one_degree_longitude_at_equator_is_about_111km(self):
        self.assertAlmostEqual(
            haversine_km(0.0, 0.0, 0.0, 1.0), 111.19, delta=0.1
        )

    def test_longitude_step_shrinks_with_latitude(self):
        # On a sphere 1 degree of LATITUDE is constant everywhere;
        # it is the LONGITUDE step that shrinks towards the poles
        # (cos phi). Treating degrees as Euclidean would fail here.
        equator = haversine_km(0.0, 0.0, 0.0, 1.0)
        polar = haversine_km(60.0, 0.0, 60.0, 1.0)
        self.assertLess(polar, equator)
        self.assertAlmostEqual(polar / equator, 0.5000, delta=0.01)


# ==========================================================================
# Phase 10: ACTUAL production records + administrator verification
# ==========================================================================
class ProductionRecordTests(APITestCase):
    """Recording actual production and verifying it (backend-enforced).

    Recording never verifies; verification is administrator-only and
    idempotent; a linked prediction must belong to the SAME plant so
    predicted-vs-actual always compares two honest, separate rows.
    """

    def setUp(self):
        from apps.plants.models import ActualProductionRecord

        self.RecordModel = ActualProductionRecord
        self.admin = make_user("admin.production@example.com", "administrator")
        self.manager = make_user(
            "manager.production@example.com", "plant_manager"
        )
        self.citizen = make_user("citizen.production@example.com")
        self.plant = make_plant("Production Plant A")
        self.other_plant = make_plant("Production Plant B")

    def _payload(self, **extra):
        payload = {
            "plant": self.plant.pk,
            "produced_at": "2026-11-01",
            "feedstock_kg": "100.00",
            "oil_yield_kg": "45.500",
            "provenance": "measured",
        }
        payload.update(extra)
        return payload

    def test_citizen_cannot_record_production(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            PRODUCTION_API, self._payload(), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.RecordModel.objects.count(), 0)

    def test_manager_records_actual_production_unverified(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            PRODUCTION_API, self._payload(), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertFalse(body["verified"])  # recording never verifies
        self.assertIsNone(body["verified_at"])
        self.assertEqual(body["recorded_by_email"], self.manager.email)
        self.assertEqual(body["provenance"], "measured")

    def test_one_record_per_plant_day(self):
        self.client.force_authenticate(self.manager)
        first = self.client.post(
            PRODUCTION_API, self._payload(), format="json"
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        duplicate = self.client.post(
            PRODUCTION_API, self._payload(), format="json"
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.RecordModel.objects.count(), 1)

    def test_linked_prediction_must_belong_to_same_plant(self):
        prediction = FuelProductionPrediction.objects.create(
            plant=self.other_plant,
            predicted_oil_yield_kg=Decimal("40.000"),
            model_version="xgb=test",
            created_by=self.admin,
        )
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            PRODUCTION_API,
            self._payload(prediction=prediction.pk),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("prediction", response.json()["details"])
        self.assertEqual(self.RecordModel.objects.count(), 0)

    def test_verification_is_admin_only_and_idempotent(self):
        self.client.force_authenticate(self.manager)
        created = self.client.post(
            PRODUCTION_API, self._payload(), format="json"
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        pk = created.json()["id"]

        # A plant manager may RECORD but never VERIFY.
        manager_verify = self.client.post(f"{PRODUCTION_API}{pk}/verify/")
        self.assertEqual(
            manager_verify.status_code, status.HTTP_403_FORBIDDEN
        )
        # Neither may a citizen.
        self.client.force_authenticate(self.citizen)
        citizen_verify = self.client.post(f"{PRODUCTION_API}{pk}/verify/")
        self.assertEqual(
            citizen_verify.status_code, status.HTTP_403_FORBIDDEN
        )

        self.client.force_authenticate(self.admin)
        verified = self.client.post(f"{PRODUCTION_API}{pk}/verify/")
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        body = verified.json()
        self.assertTrue(body["verified"])
        self.assertEqual(body["record"]["verified_by_email"], self.admin.email)
        first_stamp = body["verified_at"]
        self.assertIsNotNone(first_stamp)

        # Idempotent: a second verify returns the SAME stamp, no
        # double verification rows.
        again = self.client.post(f"{PRODUCTION_API}{pk}/verify/")
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(again.json()["verified_at"], first_stamp)
        self.assertEqual(
            self.RecordModel.objects.filter(verified=True).count(), 1
        )
