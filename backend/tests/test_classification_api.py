"""Phase 5: classification API -- job -> evidence -> decision persisted.

Adapters are injected at the service seam (``services.get_default_detector``
/ ``services.get_default_ocr_adapter``) so runs are deterministic; other
tests verify the real default adapters and the honest unavailable states.
"""
from __future__ import annotations

import io
from unittest import mock

from PIL import Image
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from ai import Detection, DetectionResult, ModelStatus, OcrObservation, OcrResult
from apps.classification.models import ClassificationJob
from tests.test_waste_reports import MediaIsolatedTestCase, png_bytes

API = "/api/v1/classifications/"


def fake_detector():
    """YOLO stand-in: one confident plastic_bottle."""
    result = DetectionResult(
        status=ModelStatus.READY,
        detections=(
            Detection(
                class_id=0,
                label="plastic_bottle",
                confidence=0.92,
                bbox_xyxy=(12.0, 18.0, 200.0, 380.0),
            ),
        ),
        model_version="best.pt@deadbeef",
    )
    detector = mock.Mock()
    detector.predict.return_value = result
    return detector


def fake_ocr_status(status, detail=None):
    """OCR stand-in that reports an explicit availability state."""
    result = OcrResult(status=status, detail=detail)
    adapter = mock.Mock()
    adapter.read.return_value = result
    return adapter


def fake_ocr(lines=(("PET bottle", 0.87),)):
    result = OcrResult(
        status=ModelStatus.READY,
        observations=tuple(
            OcrObservation(
                raw_text=text,
                confidence=conf,
                crop_ref_xyxy=(12.0, 18.0, 200.0, 380.0),
                line_index=index,
            )
            for index, (text, conf) in enumerate(lines)
        ),
        model_version="easyocr==1.7.2",
        preprocessing_steps=("crop", "contrast"),
        detail="1 line(s) read from 1 region(s)",
    )
    adapter = mock.Mock()
    adapter.read.return_value = result
    return adapter


class ClassificationApiTests(MediaIsolatedTestCase):
    def post_classify(self, image=..., **extra):
        if image is ...:
            image = png_bytes(64, 64)
        data = dict(extra)
        if image is not None:
            data["image"] = self.upload(image, name="classify.png")
        return self.client.post(API, data, format="multipart")

    # --- contract / validation ---------------------------------------
    def test_requires_authentication(self):
        response = self.post_classify()
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_requires_image_field(self):
        user = self.make_user("cls1@example.com")
        self.auth(user)
        response = self.post_classify(image=None)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertEqual(data["code"], "validation_error")
        self.assertIn("image", data["details"])

    def test_invalid_image_is_rejected_with_stable_code(self):
        user = self.make_user("cls2@example.com")
        self.auth(user)
        response = self.post_classify(image=b"definitely not an image")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["image"]["code"], "invalid_image")

    # --- default (unconfigured) pipeline: honest unavailable states ---
    def test_unconfigured_models_persist_honest_incomplete_job(self):
        user = self.make_user("cls3@example.com")
        self.auth(user)
        # Force the not_configured branch explicitly: settings now default
        # YOLO_WEIGHTS_PATH to ml/artifacts/... (config/settings.py), so
        # this test must not depend on whether training produced a file.
        with (
            override_settings(YOLO_WEIGHTS_PATH=""),
            mock.patch(
                "ai.ocr_adapter._easyocr_available", return_value=False
            ),
        ):
            response = self.post_classify()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()

        self.assertEqual(data["yolo_status"], "not_configured")
        self.assertEqual(data["ocr_status"], "not_configured")
        self.assertEqual(data["yolo_detections"], [])
        self.assertEqual(data["ocr_observations"], [])

        decision = data["decision"]
        self.assertEqual(decision["evidence_status"], "incomplete")
        self.assertTrue(decision["is_unknown"])
        self.assertTrue(
            decision["unknown_reason"].startswith("models_unavailable")
        )
        self.assertEqual(decision["recommendation"], "manual_intake")
        self.assertEqual(decision["provenance"]["yolo"], "none")
        self.assertEqual(decision["provenance"]["ocr"], "none")
        self.assertIsNone(decision["classification_confidence"])
        self.assertEqual(decision["threshold_version"], "provisional-v1")
        self.assertTrue(decision["threshold_provisional"])
        self.assertIn("not a no-detection", decision["detail"])

        # ...and the same decision is actually persisted.
        job = ClassificationJob.objects.get(pk=data["id"])
        self.assertEqual(job.decision["unknown_reason"], decision["unknown_reason"])
        self.assertEqual(job.user, user)
        self.assertEqual(len(job.checksum_sha256), 64)  # sha256 hex

    def test_missing_weights_file_reports_not_trained(self):
        """Weights path configured but no file yet -> not_trained.

        This is the state while training runs (and the honest state until
        it finishes); the pipeline must degrade to an incomplete decision,
        never a fabricated prediction.
        """
        user = self.make_user("cls5@example.com")
        self.auth(user)
        with (
            override_settings(
                YOLO_WEIGHTS_PATH="/nonexistent/pyrox/best.pt",
                YOLO_FALLBACK_WEIGHTS_PATH="/nonexistent/pyrox/last.pt",
            ),
            mock.patch(
                "ai.ocr_adapter._easyocr_available", return_value=False
            ),
        ):
            response = self.post_classify()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()

        self.assertEqual(data["yolo_status"], "not_trained")
        self.assertEqual(data["ocr_status"], "not_configured")
        self.assertEqual(data["yolo_detections"], [])
        decision = data["decision"]
        self.assertEqual(decision["evidence_status"], "incomplete")
        self.assertTrue(decision["is_unknown"])
        self.assertEqual(decision["provenance"]["yolo"], "none")

    # --- full pipeline with injected evidence -------------------------
    def test_detection_available_and_ocr_reported_separately(self):
        """A ready YOLO model must not be hidden by unavailable OCR."""
        user = self.make_user("cls_det@example.com")
        self.auth(user)
        result = DetectionResult(
            status=ModelStatus.READY,
            detections=(
                Detection(
                    class_id=0,
                    label="1-PET",
                    confidence=0.91,
                    bbox_xyxy=(10.0, 10.0, 100.0, 200.0),
                ),
            ),
            model_version="best.pt@deadbeef",
        )
        detector = mock.Mock()
        detector.predict.return_value = result
        detector.model_name = "best.pt"
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=detector,
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr_status(
                    ModelStatus.NOT_CONFIGURED,
                    "easyocr is not installed; OCR evidence is unavailable",
                ),
            ),
        ):
            response = self.post_classify()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()

        self.assertTrue(data["detection_available"])
        self.assertFalse(data["ocr_available"])
        self.assertEqual(data["detection_model"], "best.pt")
        self.assertAlmostEqual(data["detection_confidence"], 0.91)
        self.assertIsNone(data["yolo_detail"])
        self.assertIn("easyocr", data["ocr_detail"])
        self.assertEqual(data["predicted_category"], "PET")
        self.assertEqual(data["yolo_status"], "ready")
        self.assertEqual(data["ocr_status"], "not_configured")
        self.assertEqual(data["yolo_detections"][0]["label"], "1-PET")
        self.assertAlmostEqual(data["decision"]["yolo_confidence"], 0.91)
        # OCR absence is never negative evidence: the YOLO result stands.
        self.assertFalse(data["is_unknown"])
        self.assertIn("visual-only", data["decision"]["detail"])

    def test_yolo_load_failure_reports_detail_and_manual_intake(self):
        user = self.make_user("cls_load@example.com")
        self.auth(user)
        result = DetectionResult(
            status=ModelStatus.ERROR,
            model_version="best.pt@deadbeef",
            detail="model load failed: OSError: corrupt weights",
        )
        detector = mock.Mock()
        detector.predict.return_value = result
        detector.model_name = "best.pt"
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=detector,
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr_status(ModelStatus.NOT_CONFIGURED),
            ),
        ):
            response = self.post_classify()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()

        self.assertFalse(data["detection_available"])
        self.assertEqual(data["detection_model"], "best.pt")
        self.assertIsNone(data["detection_confidence"])
        self.assertIn("corrupt weights", data["yolo_detail"])
        self.assertEqual(data["yolo_status"], "error")
        self.assertEqual(data["predicted_category"], "unknown")
        decision = data["decision"]
        self.assertEqual(decision["evidence_status"], "incomplete")
        self.assertTrue(decision["is_unknown"])
        self.assertTrue(decision["unknown_reason"].startswith("models_unavailable"))
        self.assertEqual(decision["recommendation"], "manual_intake")

    def test_consistent_evidence_is_persisted(self):
        user = self.make_user("cls4@example.com")
        self.auth(user)
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=fake_detector(),
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr(),
            ),
        ):
            response = self.post_classify(declared_resin="PET")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()

        self.assertEqual(data["yolo_status"], "ready")
        self.assertEqual(data["ocr_status"], "ready")
        self.assertTrue(data["detection_available"])
        self.assertTrue(data["ocr_available"])
        self.assertEqual(data["detection_model"], "best.pt")
        self.assertAlmostEqual(data["detection_confidence"], 0.92)
        self.assertEqual(data["predicted_category"], "plastic_bottle")
        self.assertEqual(data["evidence_status"], "consistent")
        self.assertFalse(data["is_unknown"])
        self.assertFalse(data["needs_human_review"])

        decision = data["decision"]
        self.assertEqual(decision["yolo_class"], "plastic_bottle")
        self.assertAlmostEqual(decision["yolo_confidence"], 0.92)
        self.assertEqual(decision["ocr_text"], "PET bottle")
        self.assertEqual(decision["ocr_resin_code"], "PET")
        self.assertAlmostEqual(decision["ocr_confidence"], 0.87)
        self.assertEqual(decision["model_version"], "yolo=best.pt@deadbeef|ocr=easyocr==1.7.2")
        self.assertIsNone(decision["classification_confidence"])
        self.assertIn("heuristic", decision["heuristic_score_label"])
        self.assertEqual(decision["provenance"]["yolo"], "model_predicted")
        self.assertEqual(decision["provenance"]["ocr"], "model_predicted")

        # Raw evidence arrays persisted exactly as produced.
        self.assertEqual(len(data["yolo_detections"]), 1)
        self.assertEqual(data["yolo_detections"][0]["label"], "plastic_bottle")
        self.assertEqual(data["ocr_observations"][0]["raw_text"], "PET bottle")
        self.assertEqual(data["ocr_preprocessing"], ["crop", "contrast"])

        job = ClassificationJob.objects.get(pk=data["id"])
        self.assertEqual(job.decision["evidence_status"], "consistent")
        self.assertEqual(job.yolo_detections[0]["confidence"], 0.92)
        self.assertEqual(job.ocr_observations[0]["confidence"], 0.87)
        # Evidence binary stored privately + reported without any path.
        self.assertTrue(job.storage_key.startswith("classifications/"))
        self.assertTrue(data["has_image"])
        self.assertNotIn("storage_key", data)

    def test_conflicting_declared_resin_routes_to_review(self):
        user = self.make_user("cls5@example.com")
        self.auth(user)
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=fake_detector(),
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr(),
            ),
        ):
            response = self.post_classify(declared_resin="PS")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        decision = response.json()["decision"]
        self.assertEqual(decision["evidence_status"], "conflicting")
        self.assertTrue(decision["is_unknown"])
        self.assertEqual(decision["unknown_reason"], "conflicting_evidence")
        self.assertTrue(decision["needs_human_review"])
        self.assertEqual(decision["recommendation"], "human_review")

    def test_one_job_persisted_per_request(self):
        user = self.make_user("cls6@example.com")
        self.auth(user)
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=fake_detector(),
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr(),
            ),
        ):
            self.post_classify()
            self.post_classify()
        self.assertEqual(ClassificationJob.objects.count(), 2)

    def test_failed_validation_persists_no_job_and_no_orphan_file(self):
        user = self.make_user("cls7@example.com")
        self.auth(user)
        response = self.post_classify(image=b"nope")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ClassificationJob.objects.count(), 0)
        self.assertEqual(self.media_files(), [])


class ClassificationDetailPermissionTests(MediaIsolatedTestCase):
    def _create_job(self, email: str):
        user = self.make_user(email)
        with (
            mock.patch(
                "apps.classification.services.get_default_detector",
                return_value=fake_detector(),
            ),
            mock.patch(
                "apps.classification.services.get_default_ocr_adapter",
                return_value=fake_ocr(),
            ),
        ):
            self.auth(user)
            response = self.post_classify()
        assert response.status_code == 201, response.content
        return user, response.json()

    def post_classify(self):
        return self.client.post(
            API,
            {"image": self.upload(png_bytes(32, 32), name="p.png")},
            format="multipart",
        )

    def test_owner_can_read_detail_and_image(self):
        user, data = self._create_job("own@example.com")
        detail = self.client.get(f"{API}{data['id']}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.json()["evidence_status"], "consistent")

        image = self.client.get(f"{API}{data['id']}/image/")
        self.assertEqual(image.status_code, status.HTTP_200_OK)
        self.assertEqual(image["Content-Type"], "image/png")
        self.assertEqual(image["X-Content-Type-Options"], "nosniff")
        # Round-trip really is the stored bytes.
        body = b"".join(image.streaming_content)
        with Image.open(io.BytesIO(body)) as img:
            self.assertEqual(img.format, "PNG")

    def test_other_citizen_gets_404_not_leaked_detail(self):
        _, data = self._create_job("hidden@example.com")
        other = self.make_user("intruder@example.com")
        self.auth(other)
        self.assertEqual(
            self.client.get(f"{API}{data['id']}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(f"{API}{data['id']}/image/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_admin_can_read_any_detail(self):
        _, data = self._create_job("citizen@example.com")
        admin = self.make_user("ops@example.com", role="administrator")
        self.auth(admin)
        response = self.client.get(f"{API}{data['id']}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.json()["needs_human_review"] is False)

    def test_unauthenticated_detail_is_401(self):
        _, data = self._create_job("anon@example.com")
        self.clear_auth()
        self.assertEqual(
            self.client.get(f"{API}{data['id']}/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


class PipelineErrorCleanupTests(MediaIsolatedTestCase):
    def test_unexpected_pipeline_error_removes_stored_binary(self):
        user = self.make_user("boom@example.com")
        self.auth(user)
        # The exception escapes DRF on purpose; keep the client from
        # re-raising it so we can assert the 500 + cleanup behaviour.
        self.client.raise_request_exception = False
        with mock.patch(
            "apps.classification.services.HybridDecisionService",
            side_effect=RuntimeError("rule engine exploded"),
        ):
            response = self.client.post(
                API,
                {"image": self.upload(png_bytes(), name="x.png")},
                format="multipart",
            )
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        data = response.json()
        self.assertEqual(data["code"], "server_error")
        # No internals leak through the error shape.
        self.assertNotIn("rule engine exploded", response.content.decode())
        self.assertEqual(ClassificationJob.objects.count(), 0)
        self.assertEqual(self.media_files(), [])


if __name__ == "__main__":
    import unittest

    unittest.main()
