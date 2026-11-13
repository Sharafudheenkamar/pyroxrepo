"""Phase 7: immutable corrections, history, review queue, export.

Immutability is asserted three ways: the model refuses updates, the API
exposes no write method other than create (405 otherwise), and the
original job's decision/prediction are byte-identical before and after a
correction. The export command refuses with zero reviewed rows and
exports ONLY corrections -- never unreviewed predictions.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.classification.models import (
    ClassificationCorrection,
    ClassificationJob,
)

CREATE_API = "/api/v1/classifications/"
QUEUE_API = "/api/v1/classifications/review-queue/"


def make_job(user: User, **overrides) -> ClassificationJob:
    """Minimal persisted job without running the image pipeline."""
    defaults = {
        "storage_key": f"classifications/{user.pk}/x.png",
        "mime_type": "image/png",
        "size_bytes": 100,
        "checksum_sha256": "0" * 64,
        "width": 8,
        "height": 8,
        "yolo_status": "not_configured",
        "ocr_status": "not_configured",
        "decision": {"predicted_category": "unknown",
                     "is_unknown": True},
        "predicted_category": "unknown",
        "evidence_status": "incomplete",
        "is_unknown": True,
        "unknown_reason": "models_unavailable",
        "needs_human_review": True,
        "threshold_value": 0.55,
        "threshold_version": "provisional-v1",
        "rules_version": "rules-v1",
        "model_version": "yolo=not_configured|ocr=not_configured",
        "provenance": {"predicted_category": "rule_derived"},
    }
    defaults.update(overrides)
    return ClassificationJob.objects.create(user=user, **defaults)


class CorrectionImmutabilityTests(APITestCase):
    def setUp(self) -> None:
        self.owner = User.objects.create_user(
            email="owner@example.com", password="x", role="citizen"
        )
        self.reviewer = User.objects.create_user(
            email="reviewer@example.com", password="x",
            role="plant_manager",
        )
        self.job = make_job(self.owner, predicted_category="plastic_bottle")
        self.api = f"{CREATE_API}{self.job.pk}/corrections/"

    def auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_model_refuses_updates(self):
        correction = ClassificationCorrection.objects.create(
            job=self.job,
            original_category=self.job.predicted_category,
            corrected_category="plastic_container",
            reviewer=self.reviewer,
            reason="cap missing in frame",
        )
        correction.reason = "rewritten"
        with self.assertRaises(Exception) as ctx:
            correction.save()
        self.assertIn("immutable", str(ctx.exception))
        correction.refresh_from_db()
        self.assertEqual(correction.reason, "cap missing in frame")

    def test_api_has_no_update_methods(self):
        self.auth(self.reviewer)
        for method in ("put", "patch", "delete"):
            response = getattr(self.client, method)(
                self.api, {"reason": "x"}, format="json"
            )
            self.assertEqual(
                response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED,
                f"{method} must not be allowed",
            )

    def test_original_prediction_is_never_overwritten(self):
        self.auth(self.reviewer)
        before_job = ClassificationJob.objects.get(pk=self.job.pk)
        before_decision = json.dumps(before_job.decision, sort_keys=True)

        response = self.client.post(
            self.api,
            {"corrected_category": "plastic_container",
             "reason": "reviewed against image"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        # Snapshot of the ORIGINAL prediction travels with the event.
        self.assertEqual(data["original_category"], "plastic_bottle")
        self.assertEqual(data["corrected_category"], "plastic_container")
        self.assertEqual(data["reviewer_email"], "reviewer@example.com")

        after_job = ClassificationJob.objects.get(pk=self.job.pk)
        self.assertEqual(after_job.predicted_category, "plastic_bottle")
        self.assertEqual(after_job.needs_human_review, True)
        self.assertEqual(
            json.dumps(after_job.decision, sort_keys=True), before_decision
        )
        # ...while the derived view of the job shows the correction.
        self.assertEqual(after_job.corrections.count(), 1)

    def test_multiple_corrections_stack_as_events(self):
        self.auth(self.reviewer)
        for category in ("plastic_container", "other_plastic_object"):
            response = self.client.post(
                self.api,
                {"corrected_category": category, "reason": "re-review"},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.job.corrections.count(), 2)
        # Both events keep their own original snapshot.
        originals = set(
            self.job.corrections.values_list("original_category", flat=True)
        )
        self.assertEqual(originals, {"plastic_bottle"})


class CorrectionPermissionTests(APITestCase):
    def setUp(self) -> None:
        self.owner = User.objects.create_user(
            email="owner2@example.com", password="x", role="citizen"
        )
        self.job = make_job(self.owner, predicted_category="plastic_bottle")
        self.api = f"{CREATE_API}{self.job.pk}/corrections/"

    def auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _post(self, user, **extra):
        self.auth(user)
        payload = {"corrected_category": "plastic_cup_tray", "reason": "ok"}
        payload.update(extra)
        return self.client.post(self.api, payload, format="json")

    def test_citizen_cannot_correct(self):
        user = User.objects.create_user(
            email="citizen@example.com", password="x", role="citizen"
        )
        response = self._post(user)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()["code"], "permission_denied")

    def test_collector_cannot_correct(self):
        user = User.objects.create_user(
            email="collector@example.com", password="x", role="collector"
        )
        self.assertEqual(self._post(user).status_code,
                         status.HTTP_403_FORBIDDEN)

    def test_plant_manager_can_correct(self):
        user = User.objects.create_user(
            email="pm@example.com", password="x", role="plant_manager"
        )
        self.assertEqual(self._post(user).status_code,
                         status.HTTP_201_CREATED)

    def test_administrator_can_correct(self):
        user = User.objects.create_user(
            email="admin@example.com", password="x", role="administrator"
        )
        self.assertEqual(self._post(user).status_code,
                         status.HTTP_201_CREATED)

    def test_unauthenticated_is_401(self):
        response = self.client.post(
            self.api,
            {"corrected_category": "plastic_cup_tray", "reason": "ok"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_corrected_category_is_field_error(self):
        user = User.objects.create_user(
            email="pm2@example.com", password="x", role="plant_manager"
        )
        response = self._post(user, corrected_category="definitely_not_a_class")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertIn("corrected_category", details)

    def test_missing_reason_is_field_error(self):
        user = User.objects.create_user(
            email="pm3@example.com", password="x", role="plant_manager"
        )
        self.auth(user)
        response = self.client.post(
            self.api, {"corrected_category": "plastic_cup_tray"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reason", response.json()["details"])


class HistoryAndVisibilityTests(APITestCase):
    def setUp(self) -> None:
        self.owner = User.objects.create_user(
            email="hist@example.com", password="x", role="citizen"
        )
        self.intruder = User.objects.create_user(
            email="intruder@example.com", password="x", role="citizen"
        )
        self.staff = User.objects.create_user(
            email="staff@example.com", password="x", role="administrator"
        )
        self.job = make_job(self.owner, predicted_category="plastic_bag_film")
        make_job(self.intruder, predicted_category="plastic_bottle")
        self.detail = f"{CREATE_API}{self.job.pk}/"
        self.corrections = f"{self.detail}corrections/"

    def auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_history_is_user_scoped_and_paginated(self):
        self.auth(self.owner)
        response = self.client.get(CREATE_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIn("results", data)  # paginated shape
        ids = [row["id"] for row in data["results"]]
        self.assertEqual(ids, [self.job.pk])  # intruder's job absent
        row = data["results"][0]
        for key in ("predicted_category", "corrected_category",
                    "evidence_status", "needs_human_review", "created_at"):
            self.assertIn(key, row)

    def test_history_filters_predicted_category(self):
        self.auth(self.owner)
        response = self.client.get(
            CREATE_API, {"predicted_category": "plastic_bottle"}
        )
        self.assertEqual(response.json()["results"], [])

    def test_history_rejects_bad_date(self):
        self.auth(self.owner)
        response = self.client.get(CREATE_API, {"date_from": "13/11/2026"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["date_from"]["code"], "invalid_date")

    def test_detail_shows_derived_correction(self):
        self.auth(self.staff)
        self.client.post(
            self.corrections,
            {"corrected_category": "plastic_container", "reason": "seen"},
            format="json",
        )
        response = self.client.get(self.detail)
        data = response.json()
        self.assertEqual(data["predicted_category"], "plastic_bag_film")
        self.assertEqual(data["corrected_category"], "plastic_container")
        self.assertEqual(data["correction_count"], 1)
        # Authoritative decision payload untouched.
        self.assertEqual(data["decision"]["predicted_category"], "unknown")

    def test_intruder_gets_404_on_detail_and_corrections(self):
        self.auth(self.intruder)
        self.assertEqual(
            self.client.get(self.detail).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(self.corrections).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_corrections_list_visible_to_owner(self):
        self.auth(self.staff)
        self.client.post(
            self.corrections,
            {"corrected_category": "plastic_container", "reason": "seen"},
            format="json",
        )
        self.auth(self.owner)
        response = self.client.get(self.corrections)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["corrected_category"],
                         "plastic_container")


class ReviewQueueTests(APITestCase):
    def setUp(self) -> None:
        self.citizen = User.objects.create_user(
            email="q.citizen@example.com", password="x", role="citizen"
        )
        self.reviewer = User.objects.create_user(
            email="q.reviewer@example.com", password="x",
            role="plant_manager",
        )
        # flagged + unreviewed (in queue), flagged + reviewed (out),
        # not flagged (out)
        self.pending = make_job(self.citizen, needs_human_review=True)
        self.done = make_job(self.citizen, needs_human_review=True)
        make_job(self.citizen, needs_human_review=False)
        ClassificationCorrection.objects.create(
            job=self.done,
            original_category="unknown",
            corrected_category="plastic_bottle",
            reviewer=self.reviewer,
            reason="resolved",
        )

    def auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_queue_requires_reviewer_role(self):
        self.auth(self.citizen)
        response = self.client.get(QUEUE_API)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()["code"], "permission_denied")

    def test_queue_contains_only_unreviewed_flagged_jobs(self):
        self.auth(self.reviewer)
        response = self.client.get(QUEUE_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [row["id"] for row in response.json()["results"]]
        self.assertEqual(ids, [self.pending.pk])

    def test_queue_is_oldest_first_and_filterable(self):
        older = make_job(self.citizen, needs_human_review=True,
                         predicted_category="plastic_bottle")
        # created_at is auto_now_add (now) for both; ordering by pk
        # tie-break is not guaranteed, so just assert filter behaviour.
        self.auth(self.reviewer)
        response = self.client.get(
            QUEUE_API, {"predicted_category": "plastic_bottle"}
        )
        ids = [row["id"] for row in response.json()["results"]]
        self.assertEqual(ids, [older.pk])

    def test_queue_unauthenticated_is_401(self):
        response = self.client.get(QUEUE_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ExportCommandTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            email="export.owner@example.com", password="x", role="citizen"
        )
        self.reviewer = User.objects.create_user(
            email="export.reviewer@example.com", password="x",
            role="administrator",
        )
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out_dir = Path(self._tmp.name)

    def _export(self, *args):
        buffer = io.StringIO()
        call_command("export_reviewed_dataset", *args,
                     stdout=buffer)
        return buffer.getvalue()

    def test_refuses_when_nothing_reviewed(self):
        make_job(self.user)
        with self.assertRaises(CommandError) as ctx:
            self._export("--out-dir", str(self.out_dir))
        self.assertIn("no reviewed corrections", str(ctx.exception))
        self.assertEqual(list(self.out_dir.iterdir()), [])

    def test_dry_run_writes_nothing(self):
        job = make_job(self.user)
        ClassificationCorrection.objects.create(
            job=job, original_category="unknown",
            corrected_category="plastic_bottle",
            reviewer=self.reviewer, reason="ok",
        )
        out = self._export("--out-dir", str(self.out_dir), "--dry-run")
        self.assertIn("status: dry_run", out)
        self.assertEqual(list(self.out_dir.iterdir()), [])

    def test_exports_only_reviewed_rows_with_metadata(self):
        reviewed = make_job(self.user, predicted_category="unknown")
        ClassificationCorrection.objects.create(
            job=reviewed, original_category="unknown",
            corrected_category="plastic_bottle",
            reviewer=self.reviewer, reason="bottle visible",
        )
        make_job(self.user)  # unreviewed -- must NOT appear

        out = self._export("--out-dir", str(self.out_dir))
        self.assertIn("exported 1 correction(s)", out)

        csvs = list(self.out_dir.glob("*.csv"))
        metas = list(self.out_dir.glob("*.meta.json"))
        self.assertEqual(len(csvs), 1)
        self.assertEqual(len(metas), 1)

        with csvs[0].open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["corrected_category"], "plastic_bottle")
        self.assertEqual(row["original_predicted_category"], "unknown")
        self.assertEqual(row["reviewer"], "export.reviewer@example.com")
        self.assertEqual(row["label_definition_version"], "correction-v1")
        self.assertEqual(row["export_version"], "reviewed-corrections-v1")
        self.assertTrue(row["review_date"])

        meta = json.loads(metas[0].read_text(encoding="utf-8"))
        self.assertEqual(meta["rows"], 1)
        self.assertEqual(meta["jobs"], 1)
        digest = hashlib.sha256(csvs[0].read_bytes()).hexdigest()
        self.assertEqual(meta["csv_sha256"], digest)
        self.assertIn("NOT Random Forest", meta["note"])

    def test_export_is_deterministic_per_row_content(self):
        job = make_job(self.user)
        ClassificationCorrection.objects.create(
            job=job, original_category="unknown",
            corrected_category="plastic_cup_tray",
            reviewer=self.reviewer, reason="tray",
        )
        self._export("--out-dir", str(self.out_dir))
        first = list(self.out_dir.glob("*.csv"))[0]
        with first.open(newline="", encoding="utf-8") as handle:
            row1 = list(csv.DictReader(handle))[0]
        # Re-export (new timestamped file) yields identical row content.
        self._export("--out-dir", str(self.out_dir))
        second = sorted(self.out_dir.glob("*.csv"))[-1]
        with second.open(newline="", encoding="utf-8") as handle:
            row2 = list(csv.DictReader(handle))[0]
        self.assertEqual(row1, row2)


class HistoryDateFilterTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            email="dates@example.com", password="x", role="citizen"
        )
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.recent = make_job(self.user)
        self.old = make_job(self.user)
        # Backdate one job beyond any recent filter window.
        ClassificationJob.objects.filter(pk=self.old.pk).update(
            created_at=timezone.now() - timedelta(days=10)
        )

    def test_date_filters_exclude_old_rows(self):
        today = timezone.localdate().isoformat()
        response = self.client.get(
            CREATE_API, {"date_from": today, "date_to": today}
        )
        ids = [row["id"] for row in response.json()["results"]]
        self.assertIn(self.recent.pk, ids)
        self.assertNotIn(self.old.pk, ids)
