"""Numeric precision: over-precise GPS/weight input is ROUNDED, not rejected.

Regression for the citizen-facing bug: device GPS fixes carry 12+ decimal
places, and plain DRF ``DecimalField`` validation rejected them with
"Ensure that there are no more than 6 decimal places." (HTTP 400), so
collection-request and waste-report uploads failed for a value that was
perfectly valid.

Rounding must NEVER mask genuinely invalid data: out-of-range and
below-minimum values still fail with 400 (apps/core/fields.py).
"""
from __future__ import annotations

from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from apps.collection.models import CollectionRequest
from apps.plants.models import Plant
from apps.plants.serializers import PlantWriteSerializer
from apps.waste.models import WasteReport
from tests.test_collection import REQUESTS_API, make_user
from tests.test_waste_reports import MediaIsolatedTestCase


def error_messages(details: dict, field: str) -> list[str]:
    """Field errors arrive as a list (DRF) or {code, message} (model
    ``full_clean`` mapping); normalise to plain strings for assertions."""
    value = details.get(field)
    if value is None:
        return []
    if isinstance(value, dict):
        return [str(value.get("message", value))]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


class CollectionRequestRoundingTests(APITestCase):
    """POST /api/v1/collection-requests/ with real-device precision."""

    def setUp(self) -> None:
        self.citizen = make_user("round.citizen@example.com")

    def _post(self, payload: dict):
        self.client.force_authenticate(self.citizen)
        return self.client.post(REQUESTS_API, payload, format="json")

    def test_high_precision_gps_is_rounded_and_accepted(self):
        response = self._post(
            {
                "note": "device gps fix",
                "location_consent": True,
                "latitude": "17.441067481999999",
                "longitude": "-99.1234567890123",
                "location_accuracy_m": "3.6789012",
                "estimated_weight_kg": "12.345678",
            }
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        body = response.json()

        self.assertEqual(Decimal(str(body["latitude"])), Decimal("17.441067"))
        self.assertEqual(Decimal(str(body["longitude"])), Decimal("-99.123457"))
        self.assertEqual(Decimal(str(body["location_accuracy_m"])), Decimal("3.7"))
        self.assertEqual(Decimal(str(body["estimated_weight_kg"])), Decimal("12.35"))

        stored = CollectionRequest.objects.get()
        self.assertEqual(stored.latitude, Decimal("17.441067"))
        self.assertEqual(stored.longitude, Decimal("-99.123457"))
        self.assertEqual(stored.location_accuracy_m, Decimal("3.7"))
        self.assertEqual(stored.estimated_weight_kg, Decimal("12.35"))

    def test_out_of_range_latitude_is_still_rejected(self):
        # Rounding may not smuggle an invalid coordinate past validation.
        response = self._post(
            {
                "note": "bad fix",
                "location_consent": True,
                "latitude": "91.1234567890123",
                "longitude": "-99.1234567890123",
            }
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        messages = error_messages(response.json()["details"], "latitude")
        self.assertTrue(
            any("less than or equal" in m for m in messages), messages
        )
        self.assertFalse(CollectionRequest.objects.exists())

    def test_estimate_rounding_below_minimum_is_still_rejected(self):
        # 0.004 kg rounds to 0.00, which fails the model's 0.01 minimum.
        response = self._post(
            {"note": "tiny", "estimated_weight_kg": "0.004"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        messages = error_messages(response.json()["details"], "estimated_weight_kg")
        self.assertTrue(any("0.01" in m for m in messages), messages)
        self.assertFalse(CollectionRequest.objects.exists())


class WasteReportRoundingTests(MediaIsolatedTestCase):
    """Multipart waste-report create/PATCH with device precision."""

    def setUp(self):
        super().setUp()
        self.owner = self.make_user("round.owner@example.com")
        self.auth(self.owner)

    def test_high_precision_fields_rounded_on_create(self):
        response = self.post_report(
            description="Precision regression",
            location_consent="true",
            latitude="51.507400987654321",
            longitude="-0.127800123456789",
            location_accuracy_m="4.6666666",
            weight_value="500.123456",
            weight_unit="g",
            weight_source="scale_measured",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.json())
        body = response.json()

        self.assertEqual(Decimal(str(body["latitude"])), Decimal("51.507401"))
        self.assertEqual(Decimal(str(body["longitude"])), Decimal("-0.127800"))
        self.assertEqual(Decimal(str(body["location_accuracy_m"])), Decimal("4.7"))
        self.assertEqual(Decimal(str(body["weight_value"])), Decimal("500.123"))

        stored = WasteReport.objects.get()
        self.assertEqual(stored.latitude, Decimal("51.507401"))
        self.assertEqual(stored.longitude, Decimal("-0.127800"))
        self.assertEqual(stored.location_accuracy_m, Decimal("4.7"))
        self.assertEqual(stored.weight_value, Decimal("500.123"))

    def test_high_precision_patch_is_rounded(self):
        created = self.post_report(description="patch me")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        report_id = created.json()["id"]

        response = self.client.patch(
            f"/api/v1/waste-reports/{report_id}/",
            {
                "location_consent": True,
                "latitude": "19.4326078901234567",
                "longitude": "-99.133208987654321",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.json())
        body = response.json()
        self.assertEqual(Decimal(str(body["latitude"])), Decimal("19.432608"))
        self.assertEqual(Decimal(str(body["longitude"])), Decimal("-99.133209"))

        stored = WasteReport.objects.get(pk=report_id)
        self.assertEqual(stored.latitude, Decimal("19.432608"))
        self.assertEqual(stored.longitude, Decimal("-99.133209"))

    def test_out_of_range_coordinate_is_still_rejected(self):
        response = self.post_report(
            description="bad coords",
            location_consent="true",
            latitude="-123.456789012345",
            longitude="12.0",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        messages = error_messages(response.json()["details"], "latitude")
        self.assertTrue(any("-90" in m for m in messages), messages)


class PlantWriteRoundingTests(APITestCase):
    """Admin plant payload (same over-precision bug class)."""

    def test_high_precision_coordinates_and_capacity_rounded(self):
        serializer = PlantWriteSerializer(
            data={
                "name": "Rounded Plant",
                "latitude": "19.4326078901234567",
                "longitude": "-99.133208987654321",
                "daily_capacity_kg": "1500.123456",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        plant = serializer.save()
        self.addCleanup(plant.delete)
        self.assertEqual(plant.latitude, Decimal("19.432608"))
        self.assertEqual(plant.longitude, Decimal("-99.133209"))
        self.assertEqual(plant.daily_capacity_kg, Decimal("1500.12"))

    def test_out_of_range_coordinate_is_still_rejected(self):
        serializer = PlantWriteSerializer(
            data={
                "name": "Bad Plant",
                "latitude": "91.1234567890123",
                "longitude": "3.4",
            }
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("latitude", serializer.errors)
        self.assertFalse(Plant.objects.filter(name="Bad Plant").exists())
