"""Phase 7: dashboard analytics -- every number must match the DB.

Fixtures are seeded with KNOWN values and the assertions compare the
API output against hand-computed expectations, so a hardcoded or stale
number can never pass (MASTER section 5.10). Measured vs self-reported
weight must stay separated at every level.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.classification.models import ClassificationCorrection
from apps.waste.models import ReportStatus, WasteCategory, WasteReport

from tests.test_corrections import make_job

SUMMARY_API = "/api/v1/analytics/summary/"
TRENDS_API = "/api/v1/analytics/trends/"


def make_report(user, **overrides) -> WasteReport:
    defaults = {
        "description": "fixture report",
        "condition": "unknown",
        "contamination": "unknown",
        "weight_source": "unknown",
    }
    defaults.update(overrides)
    return WasteReport.objects.create(owner=user, **defaults)


class SummaryTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            email="dash@example.com", password="x", role="citizen"
        )
        self.reviewer = User.objects.create_user(
            email="dash.rev@example.com", password="x",
            role="plant_manager",
        )
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # --- seeded reports with hand-checkable numbers --------------
        bottles = WasteCategory.objects.create(name="Plastic bottles",
                                               slug="bottles")
        films = WasteCategory.objects.create(name="Films", slug="films")
        # 3 reports: measured 2.5 kg (resolved), entered 1.25 kg
        # (submitted), unknown-weight (under review)
        self.measured = make_report(
            self.user, category=bottles, status=ReportStatus.RESOLVED,
            weight_value="2.5", weight_unit="kg", weight_kg="2.500",
            weight_source="scale_measured",
        )
        self.entered = make_report(
            self.user, category=films, status=ReportStatus.SUBMITTED,
            weight_value="1250", weight_unit="g", weight_kg="1.250",
            weight_source="user_entered",
        )
        self.no_weight = make_report(
            self.user, status=ReportStatus.UNDER_REVIEW,
            weight_source="unknown",
        )

        # --- seeded classifications + one correction ------------------
        job = make_job(self.user, predicted_category="plastic_bottle",
                       needs_human_review=True, is_unknown=False)
        make_job(self.user, predicted_category="plastic_bottle",
                 needs_human_review=False, is_unknown=False)
        make_job(self.user, predicted_category="unknown",
                 needs_human_review=True)
        ClassificationCorrection.objects.create(
            job=job, original_category="unknown",
            corrected_category="plastic_bottle",
            reviewer=self.reviewer, reason="visible bottle",
        )

    def test_requires_authentication(self):
        self.client.credentials()
        response = self.client.get(SUMMARY_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_report_counts_match_seed(self):
        response = self.client.get(SUMMARY_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        reports = data["reports"]
        self.assertEqual(reports["total"], 3)
        self.assertEqual(reports["by_status"]["resolved"], 1)
        self.assertEqual(reports["by_status"]["submitted"], 1)
        self.assertEqual(reports["by_status"]["under_review"], 1)
        self.assertEqual(reports["by_status"]["rejected"], 0)
        self.assertEqual(
            reports["by_category"],
            [
                {"category": "Films", "count": 1},
                {"category": "Plastic bottles", "count": 1},
            ],
        )
        self.assertEqual(reports["uncategorised"], 1)

    def test_weight_keeps_measured_and_entered_separate(self):
        data = self.client.get(SUMMARY_API).json()
        weight = data["weight"]
        # Hand-computed: 2.500 measured + 1.250 entered = 3.750 total
        self.assertAlmostEqual(weight["total_reported_kg"], 3.75, places=3)
        self.assertAlmostEqual(
            weight["by_source_kg"]["scale_measured"], 2.5, places=3
        )
        self.assertAlmostEqual(
            weight["by_source_kg"]["user_entered"], 1.25, places=3
        )
        self.assertAlmostEqual(weight["by_source_kg"]["unknown"], 0.0,
                               places=3)
        self.assertEqual(weight["reports_with_weight"], 2)
        # Status split: the resolved report holds the measured weight.
        self.assertAlmostEqual(
            weight["by_status_kg"]["resolved"], 2.5, places=3
        )
        self.assertAlmostEqual(
            weight["by_status_kg"]["submitted"], 1.25, places=3
        )
        self.assertIn("measured", weight["note"])

    def test_classification_and_correction_counts_match_seed(self):
        data = self.client.get(SUMMARY_API).json()
        classifications = data["classifications"]
        self.assertEqual(classifications["total"], 3)
        self.assertEqual(
            classifications["by_predicted_category"]["plastic_bottle"], 2
        )
        self.assertEqual(
            classifications["by_predicted_category"]["unknown"], 1
        )
        self.assertEqual(classifications["unknown_count"], 1)
        self.assertEqual(classifications["needs_human_review_count"], 2)
        self.assertEqual(classifications["corrected_count"], 1)
        corrections = data["corrections"]
        self.assertEqual(corrections["total"], 1)
        self.assertEqual(
            corrections["by_corrected_category"]["plastic_bottle"], 1
        )

    def test_integrity_flags_state_live_aggregation(self):
        data = self.client.get(SUMMARY_API).json()
        self.assertFalse(data["integrity"]["hardcoded_values"])
        self.assertIn("live ORM aggregation", data["integrity"]["source"])

    def test_date_filter_excludes_out_of_range_rows(self):
        old = make_report(self.user, weight_value="9",
                          weight_unit="kg", weight_kg="9.000",
                          weight_source="scale_measured")
        WasteReport.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=40)
        )
        today = timezone.localdate().isoformat()
        data = self.client.get(
            SUMMARY_API, {"date_from": today, "date_to": today}
        ).json()
        self.assertEqual(data["reports"]["total"], 3)
        self.assertAlmostEqual(data["weight"]["total_reported_kg"], 3.75,
                               places=3)
        # ...and without the filter the old report shows up.
        unfiltered = self.client.get(SUMMARY_API).json()
        self.assertEqual(unfiltered["reports"]["total"], 4)
        self.assertAlmostEqual(
            unfiltered["weight"]["total_reported_kg"], 12.75, places=3
        )

    def test_invalid_date_is_field_error(self):
        response = self.client.get(SUMMARY_API, {"date_from": "nov 2026"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["date_from"]["code"], "invalid_date")

    def test_inverted_range_is_field_error(self):
        response = self.client.get(
            SUMMARY_API,
            {"date_from": "2026-11-13", "date_to": "2026-11-01"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["date_to"]["code"], "invalid_range"
        )

    def test_empty_database_returns_honest_zeros(self):
        WasteReport.objects.all().delete()
        from apps.classification.models import ClassificationJob

        ClassificationJob.objects.all().delete()
        data = self.client.get(SUMMARY_API).json()
        self.assertEqual(data["reports"]["total"], 0)
        self.assertEqual(data["classifications"]["total"], 0)
        self.assertEqual(data["corrections"]["total"], 0)
        self.assertEqual(data["weight"]["total_reported_kg"], 0.0)
        self.assertEqual(data["reports"]["by_status"]["submitted"], 0)


class TrendsTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            email="trends@example.com", password="x", role="citizen"
        )
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_series_is_zero_filled_and_matches_seed(self):
        make_report(self.user)
        make_report(self.user)
        make_job(self.user)
        response = self.client.get(TRENDS_API, {"days": "7"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["days"], 7)
        self.assertEqual(len(data["series"]), 7)
        today = timezone.localdate().isoformat()
        last = data["series"][-1]
        self.assertEqual(last["date"], today)
        self.assertEqual(last["reports"], 2)
        self.assertEqual(last["classifications"], 1)
        # Earlier days in the window are explicit zeros, not missing.
        self.assertEqual(data["series"][0]["reports"], 0)
        self.assertEqual(data["totals"]["reports"], 2)
        self.assertEqual(data["totals"]["classifications"], 1)
        self.assertFalse(data["integrity"]["hardcoded_values"])

    def test_default_window_is_30_days(self):
        data = self.client.get(TRENDS_API).json()
        self.assertEqual(data["days"], 30)
        self.assertEqual(len(data["series"]), 30)

    def test_bad_days_is_field_error(self):
        for bad in ("abc", "0", "9999"):
            response = self.client.get(TRENDS_API, {"days": bad})
            self.assertEqual(response.status_code,
                             status.HTTP_400_BAD_REQUEST, bad)
            details = response.json()["details"]
            self.assertIn("days", details)

    def test_requires_authentication(self):
        self.client.credentials()
        response = self.client.get(TRENDS_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
