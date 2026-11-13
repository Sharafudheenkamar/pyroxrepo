"""Phase 11: end-to-end API journeys over the critical flows.

Each test walks a complete user journey through the real API surface
(register -> report -> classification status, collection lifecycle,
plant recommendation, EcoCredit posting, forecast + carbon estimate)
and asserts only what the server actually returned -- including the
honest model statuses (never a fabricated prediction).
"""
from __future__ import annotations

import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase
from PIL import Image

REGISTER_API = "/api/v1/auth/register/"
LOGIN_API = "/api/v1/auth/login/"
ME_API = "/api/v1/me/"
REPORTS_API = "/api/v1/waste-reports/"
CLASSIFY_API = "/api/v1/classifications/"
REQUESTS_API = "/api/v1/collection-requests/"
PLANTS_API = "/api/v1/plants/"
CREDITS_ACCOUNT_API = "/api/v1/credits/account/"
CREDITS_TX_API = "/api/v1/credits/transactions/"
CREDITS_TX_CREATE_API = "/api/v1/credits/transactions/create/"
CREDITS_RULES_API = "/api/v1/credits/rules/"
FORECASTS_API = "/api/v1/predictions/forecasts/"
METHODOLOGIES_API = "/api/v1/carbon/methodologies/"
ESTIMATE_API = "/api/v1/carbon/estimates/"
PREDICTIONS_API = "/api/v1/predictions/"

User = get_user_model()


def png_bytes(width: int = 16, height: int = 16) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (12, 200, 60)).save(buf, format="PNG")
    return buf.getvalue()


class CitizenReportingJourneyTests(APITestCase):
    """Register -> login -> report with image -> history -> honest
    classification status."""

    def test_full_reporting_and_classification_journey(self):
        # 1. Self-registration always yields a citizen.
        registered = self.client.post(
            REGISTER_API,
            {
                "email": "journey@example.com",
                "password": "JourneyPass2026",
                "first_name": "Journey",
                "last_name": "User",
                "role": "administrator",  # must be ignored
            },
            format="json",
        )
        self.assertEqual(
            registered.status_code, status.HTTP_201_CREATED, registered.data
        )
        self.assertEqual(registered.json()["role"], "citizen")

        # 2. Login issues tokens.
        login = self.client.post(
            LOGIN_API,
            {"email": "journey@example.com", "password": "JourneyPass2026"},
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK, login.data)
        token = login.json()["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # 3. Profile reads back.
        me = self.client.get(ME_API)
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.json()["email"], "journey@example.com")

        # 4. Submit a waste report with a real image upload.
        report = self.client.post(
            REPORTS_API,
            {
                "description": "Two PET bottles by the gate",
                "image": SimpleUploadedFile(
                    "photo.png", png_bytes(), content_type="image/png"
                ),
            },
            format="multipart",
        )
        self.assertEqual(
            report.status_code, status.HTTP_201_CREATED, report.data
        )
        report_id = report.json()["id"]

        # 5. History + owner detail.
        history = self.client.get(REPORTS_API)
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertIn(
            report_id,
            [row["id"] for row in history.json()["results"]],
        )
        detail = self.client.get(f"{REPORTS_API}{report_id}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

        # 6. Classification reports the REAL adapter state -- with no
        #    trained PyroX YOLO artifact this is not_configured and no
        #    prediction is ever invented.
        classified = self.client.post(
            CLASSIFY_API,
            {
                "image": SimpleUploadedFile(
                    "classify.png", png_bytes(32, 32),
                    content_type="image/png",
                ),
            },
            format="multipart",
        )
        self.assertEqual(
            classified.status_code, status.HTTP_201_CREATED, classified.data
        )
        body = classified.json()
        self.assertIn(
            body["yolo_status"],
            {"not_configured", "not_trained", "ready"},
        )
        if body["yolo_status"] != "ready":
            self.assertFalse(body.get("detections"))


class CollectionJourneyTests(APITestCase):
    """Citizen creates a consented request -> reads it back -> cancels
    -> the status timeline shows both events."""

    def test_request_lifecycle_journey(self):
        citizen = User.objects.create_user(
            email="collect@example.com", password="Passw0rd!", role="citizen"
        )
        self.client.force_authenticate(citizen)

        created = self.client.post(
            REQUESTS_API,
            {
                "note": "bags by the gate",
                "priority": "high",
                "location_consent": True,
                "latitude": "6.524400",
                "longitude": "3.379200",
                "estimated_weight_kg": "12.50",
            },
            format="json",
        )
        self.assertEqual(
            created.status_code, status.HTTP_201_CREATED, created.data
        )
        request_id = created.json()["id"]
        self.assertEqual(created.json()["status"], "requested")

        detail = self.client.get(f"{REQUESTS_API}{request_id}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertTrue(detail.json()["has_location"])

        cancelled = self.client.post(
            f"{REQUESTS_API}{request_id}/transition/",
            {"to_status": "cancelled", "note": "no longer needed"},
            format="json",
        )
        self.assertEqual(
            cancelled.status_code, status.HTTP_200_OK, cancelled.data
        )
        self.assertEqual(cancelled.json()["status"], "cancelled")

        events = self.client.get(f"{REQUESTS_API}{request_id}/events/")
        self.assertEqual(events.status_code, status.HTTP_200_OK)
        timeline = events.json()["results"] if isinstance(
            events.json(), dict
        ) else events.json()
        to_statuses = [row["to_status"] for row in timeline]
        self.assertIn("requested", to_statuses)
        self.assertIn("cancelled", to_statuses)


class PlantRecommendJourneyTests(APITestCase):
    """Admin builds a plant profile -> citizen gets an explainable,
    filter-before-rank recommendation."""

    def test_profile_to_recommendation_journey(self):
        admin = User.objects.create_user(
            email="plant.admin@example.com",
            password="Passw0rd!",
            role="administrator",
        )
        citizen = User.objects.create_user(
            email="plant.citizen@example.com", password="Passw0rd!"
        )

        self.client.force_authenticate(admin)
        plant = self.client.post(
            PLANTS_API,
            {
                "name": "Journey Pyro Plant",
                "latitude": "6.524400",
                "longitude": "3.379200",
                "operating_status": "active",
            },
            format="json",
        )
        self.assertEqual(
            plant.status_code, status.HTTP_201_CREATED, plant.data
        )
        plant_id = plant.json()["id"]

        materials = self.client.put(
            f"{PLANTS_API}{plant_id}/materials/",
            {
                "materials": [
                    {"category": "pet", "is_accepted": True},
                    {"category": "hdpe", "is_accepted": False},
                ]
            },
            format="json",
        )
        self.assertEqual(materials.status_code, status.HTTP_200_OK)

        snapshot = self.client.post(
            f"{PLANTS_API}{plant_id}/capacity-snapshots/",
            {"available_kg": "500.00", "total_kg": "1000.00",
             "provenance": "measured"},
            format="json",
        )
        self.assertEqual(
            snapshot.status_code, status.HTTP_201_CREATED, snapshot.data
        )

        self.client.force_authenticate(citizen)
        recommended = self.client.get(
            f"{PLANTS_API}recommend/",
            {"material": "pet", "latitude": "6.500000",
             "longitude": "3.400000"},
        )
        self.assertEqual(
            recommended.status_code, status.HTTP_200_OK, recommended.data
        )
        body = recommended.json()
        self.assertEqual(body["method"], "rules-filter-ranker-v1")
        self.assertFalse(body["faiss"]["used"])
        top = body["results"][0]
        self.assertEqual(top["plant"]["id"], plant_id)
        codes = [reason["code"] for reason in top["reasons"]]
        self.assertIn("material_accepted", codes)
        self.assertIn("capacity_available", codes)

        rejected = self.client.get(
            f"{PLANTS_API}recommend/", {"material": "hdpe"}
        )
        self.assertEqual(rejected.status_code, status.HTTP_200_OK)
        excluded_ids = [
            row["plant"]["id"] for row in rejected.json()["excluded"]
        ]
        self.assertIn(plant_id, excluded_ids)


class EcoCreditJourneyTests(APITestCase):
    """Admin approves a formula -> rule-derived posting -> citizen
    reads balance and ledger with provenance."""

    def test_rule_to_ledger_journey(self):
        admin = User.objects.create_user(
            email="credit.admin@example.com",
            password="Passw0rd!",
            role="administrator",
        )
        citizen = User.objects.create_user(
            email="credit.citizen@example.com", password="Passw0rd!"
        )

        self.client.force_authenticate(admin)
        rule = self.client.post(
            CREDITS_RULES_API,
            {"name": "Journey credit", "factor": "2.0000"},
            format="json",
        )
        self.assertEqual(
            rule.status_code, status.HTTP_201_CREATED, rule.data
        )
        rule_id = rule.json()["id"]
        self.assertFalse(rule.json()["is_active"])

        approved = self.client.post(f"{CREDITS_RULES_API}{rule_id}/approve/")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertTrue(approved.json()["is_active"])

        posted = self.client.post(
            CREDITS_TX_CREATE_API,
            {
                "user_id": citizen.pk,
                "rule_id": rule_id,
                "quantity_kg": "5.0000",
                "idempotency_key": "journey-1",
            },
            format="json",
        )
        self.assertEqual(
            posted.status_code, status.HTTP_201_CREATED, posted.data
        )
        self.assertEqual(posted.json()["amount"], "10.0000")  # 2 * 5
        self.assertEqual(posted.json()["provenance"], "rule_derived")

        # The citizen sees exactly their balance and their own row.
        self.client.force_authenticate(citizen)
        account = self.client.get(CREDITS_ACCOUNT_API)
        self.assertEqual(account.json()["balance"], "10.0000")
        ledger = self.client.get(CREDITS_TX_API)
        rows = ledger.json()["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["idempotency_key"], "journey-1")
        self.assertEqual(rows[0]["provenance"], "rule_derived")


class ForecastCarbonJourneyTests(APITestCase):
    """Manager runs a baseline forecast -> admin configures carbon
    methodology -> citizen gets a fully-sourced estimate."""

    def test_forecast_and_carbon_journey(self):
        admin = User.objects.create_user(
            email="fc.admin@example.com",
            password="Passw0rd!",
            role="administrator",
        )
        manager = User.objects.create_user(
            email="fc.manager@example.com",
            password="Passw0rd!",
            role="plant_manager",
        )
        citizen = User.objects.create_user(
            email="fc.citizen@example.com", password="Passw0rd!"
        )

        # plant_manager runs the forecast over the real persisted series.
        self.client.force_authenticate(manager)
        forecast = self.client.post(
            FORECASTS_API,
            {"target": "waste_reports_per_day", "days": 30,
             "horizon_days": 7},
            format="json",
        )
        self.assertEqual(
            forecast.status_code, status.HTTP_201_CREATED, forecast.data
        )
        self.assertEqual(forecast.json()["methodology"], "baseline-naive-v1")
        self.assertEqual(forecast.json()["provenance"], "rule_derived")

        # Admin configures + approves the carbon methodology.
        self.client.force_authenticate(admin)
        methodology = self.client.post(
            METHODOLOGIES_API,
            {
                "name": "Journey baseline",
                "version": "v1",
                "baseline": "Open landfill of the same weight.",
                "boundaries": "Gate-to-gate; transport excluded.",
                "emission_factor_kg_co2e_per_kg": "1.200000",
                "factor_source": "Journey factor set v1",
                "geography": "Test region",
            },
            format="json",
        )
        self.assertEqual(
            methodology.status_code,
            status.HTTP_201_CREATED,
            methodology.data,
        )
        mid = methodology.json()["id"]
        approved = self.client.post(f"{METHODOLOGIES_API}{mid}/approve/")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)

        # Citizen reads readiness and gets a sourced estimate.
        self.client.force_authenticate(citizen)
        predictions = self.client.get(PREDICTIONS_API)
        carbon = {
            row["id"]: row
            for row in predictions.json()["predictions"]
        }["carbon_savings"]
        self.assertEqual(carbon["status"], "configured")

        estimate = self.client.post(
            ESTIMATE_API, {"weight_kg": "20"}, format="json"
        )
        self.assertEqual(
            estimate.status_code, status.HTTP_200_OK, estimate.data
        )
        body = estimate.json()
        self.assertEqual(body["kg_co2e"], "24.0000")  # 20 * 1.2
        self.assertEqual(body["provenance"], "rule_derived")
        self.assertEqual(
            body["methodology"]["emission_factor_kg_co2e_per_kg"],
            "1.200000",
        )
        self.assertEqual(body["methodology"]["factor_source"],
                         "Journey factor set v1")


class AnonymousDenialTests(APITestCase):
    """Every critical endpoint refuses anonymous access (401) -- the
    backend is the only enforcement layer."""

    def test_anonymous_denied_everywhere(self):
        gets = [
            ME_API,
            REPORTS_API,
            REQUESTS_API,
            PLANTS_API,
            f"{PLANTS_API}recommend/?material=pet",
            CREDITS_ACCOUNT_API,
            CREDITS_TX_API,
            CREDITS_RULES_API,
            PREDICTIONS_API,
            "/api/v1/system/model-status/",
            FORECASTS_API,
            METHODOLOGIES_API,
            "/api/v1/analytics/summary/",
            "/api/v1/analytics/trends/",
        ]
        for path in gets:
            response = self.client.get(path)
            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
                f"{path} -> {response.status_code}",
            )

        posts = [
            REPORTS_API,
            REQUESTS_API,
            CREDITS_TX_CREATE_API,
            FORECASTS_API,
            ESTIMATE_API,
            METHODOLOGIES_API,
        ]
        for path in posts:
            response = self.client.post(path, {}, format="json")
            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
                f"{path} -> {response.status_code}",
            )
