"""Classification pipeline: validate -> store -> detect -> OCR -> decide.

Phase 5 wiring ("job -> evidence -> decision"). Every step records its
own honest status; an unavailable model contributes *no* evidence but
the job still persists with the reason (never a fabricated result).
"""
from __future__ import annotations

import io
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from PIL import Image

from ai import EasyOcrAdapter, HybridDecisionService, YoloDetector
from apps.waste.services import ImageValidationError, validate_image_upload

from .models import ClassificationJob


def store_classification_image(user, image) -> str:
    """Persist validated bytes under classifications/<user>/ (private).

    Returns the storage key; caller removes it if persistence fails.
    """
    storage = FileSystemStorage()
    key = f"classifications/{user.pk}/{uuid.uuid4().hex}{image.extension}"
    return storage.save(key, ContentFile(image.data))


def run_classification(
    *,
    user,
    uploaded,
    declared_resin: str | None = None,
    detector=None,
    ocr_adapter=None,
    decision_service=None,
) -> ClassificationJob:
    """Run the full pipeline for one uploaded image and persist it.

    ``detector`` / ``ocr_adapter`` / ``decision_service`` are injectable
    for tests; production code uses the settings-driven defaults.
    """
    validated = validate_image_upload(uploaded)
    storage_key = store_classification_image(user, validated)
    try:
        image = Image.open(io.BytesIO(validated.data))

        active_detector = detector or YoloDetector()
        yolo_result = active_detector.predict(image)

        regions = None
        if yolo_result.is_ready and yolo_result.detections:
            regions = [detection.bbox_xyxy for detection in yolo_result.detections]

        active_ocr = ocr_adapter or EasyOcrAdapter()
        ocr_result = active_ocr.read(image, regions=regions)

        service = decision_service or HybridDecisionService()
        decision = service.decide(
            yolo=yolo_result,
            ocr=ocr_result,
            declared_resin=declared_resin,
        )

        detections = [
            {
                "class_id": detection.class_id,
                "label": detection.label,
                "confidence": round(detection.confidence, 6),
                "bbox_xyxy": [
                    round(value, 2) for value in detection.bbox_xyxy
                ],
            }
            for detection in yolo_result.detections
        ]

        return ClassificationJob.objects.create(
            user=user,
            storage_key=storage_key,
            mime_type=validated.mime_type,
            size_bytes=validated.size_bytes,
            checksum_sha256=validated.checksum_sha256,
            width=validated.width,
            height=validated.height,
            yolo_status=str(yolo_result.status),
            ocr_status=str(ocr_result.status),
            yolo_detections=detections,
            ocr_observations=[obs.to_dict() for obs in ocr_result.observations],
            ocr_preprocessing=list(ocr_result.preprocessing_steps),
            decision=decision.to_dict(),
            predicted_category=decision.predicted_category,
            evidence_status=decision.evidence_status,
            is_unknown=decision.is_unknown,
            unknown_reason=decision.unknown_reason or "",
            needs_human_review=decision.needs_human_review,
            threshold_value=decision.threshold_value,
            threshold_version=decision.threshold_version,
            rules_version=decision.rules_version,
            model_version=decision.model_version,
            provenance=decision.provenance,
        )
    except Exception:
        # Never leave an orphan binary behind when the job could not be
        # written (FileSystemStorage.delete is a no-op if missing).
        FileSystemStorage().delete(storage_key)
        raise


__all__ = [
    "ImageValidationError",
    "run_classification",
    "store_classification_image",
]
