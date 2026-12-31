"""Classification pipeline: validate -> store -> detect -> OCR -> decide.

Phase 5 wiring ("job -> evidence -> decision"). Every step records its
own honest status; an unavailable model contributes *no* evidence but
the job still persists with the reason (never a fabricated result).

YOLO is the primary plastic detector. OCR is an optional, independent
evidence source: it can be disabled/missing without disabling detection.
The default adapters are cached (one Ultralytics model per process) so a
photo upload does not reload ``best.pt`` on every request.
"""
from __future__ import annotations

import io
import logging
import uuid
from functools import lru_cache

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from PIL import Image

from ai import (
    EasyOcrAdapter,
    HybridDecisionService,
    ModelStatus,
    OcrResult,
    YoloDetector,
)
from apps.waste.services import ImageValidationError, validate_image_upload

from .models import ClassificationJob

logger = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def _cached_detector(
    weights_path: str, confidence: float, fallback_path: str
) -> YoloDetector:
    """Build once per configuration; reused for later requests."""
    logger.info(
        "Initializing shared YOLO detector (weights=%s, fallback=%s)",
        weights_path or "(not configured)",
        fallback_path or "(not configured)",
    )
    return YoloDetector(
        weights_path=weights_path,
        confidence=confidence,
        fallback_path=fallback_path,
    )


def get_default_detector() -> YoloDetector:
    """Process-wide YOLO detector (lazy model load, cached instance)."""
    return _cached_detector(
        str(getattr(settings, "YOLO_WEIGHTS_PATH", "") or ""),
        float(getattr(settings, "YOLO_CONFIDENCE_THRESHOLD", 0.25)),
        str(getattr(settings, "YOLO_FALLBACK_WEIGHTS_PATH", "") or ""),
    )


@lru_cache(maxsize=4)
def _cached_ocr(languages: tuple[str, ...]) -> EasyOcrAdapter:
    logger.info("Initializing shared OCR adapter (languages=%s)", languages)
    return EasyOcrAdapter(languages=languages)


def get_default_ocr_adapter() -> EasyOcrAdapter:
    """Process-wide OCR adapter; optional and independent from YOLO."""
    languages = tuple(getattr(settings, "OCR_LANGUAGES", None) or ("en",))
    return _cached_ocr(languages)


def clear_inference_cache() -> None:
    """Drop cached adapters (tests / explicit reload after model swap)."""
    _cached_detector.cache_clear()
    _cached_ocr.cache_clear()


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
    for tests; production code uses the cached settings-driven defaults.
    """
    validated = validate_image_upload(uploaded)
    storage_key = store_classification_image(user, validated)
    try:
        image = Image.open(io.BytesIO(validated.data))

        active_detector = detector or get_default_detector()
        yolo_result = active_detector.predict(image)

        regions = None
        if yolo_result.is_ready and yolo_result.detections:
            regions = [detection.bbox_xyxy for detection in yolo_result.detections]

        # OCR must never be able to disable or crash YOLO detection.
        active_ocr = ocr_adapter or get_default_ocr_adapter()
        try:
            ocr_result = active_ocr.read(image, regions=regions)
        except Exception as exc:  # noqa: BLE001 - optional evidence source
            logger.exception(
                "OCR adapter crashed for classification user=%s; "
                "continuing with YOLO evidence only",
                user.pk,
            )
            ocr_result = OcrResult(
                status=ModelStatus.ERROR,
                detail=f"OCR crashed: {type(exc).__name__}: {exc}",
            )

        service = decision_service or HybridDecisionService()
        decision = service.decide(
            yolo=yolo_result,
            ocr=ocr_result,
            declared_resin=declared_resin,
        )

        if yolo_result.is_ready:
            logger.info(
                "classification user=%s yolo=ready model=%s detections=%d",
                user.pk,
                yolo_result.model_version,
                len(yolo_result.detections),
            )
        else:
            logger.warning(
                "classification user=%s yolo=%s detail=%s",
                user.pk,
                yolo_result.status,
                yolo_result.detail,
            )
        logger.info(
            "classification user=%s ocr=%s detail=%s",
            user.pk,
            ocr_result.status,
            ocr_result.detail,
        )

        yolo_model_name = getattr(active_detector, "model_name", None)
        if not isinstance(yolo_model_name, str) or not yolo_model_name:
            yolo_model_name = None
        if not yolo_model_name and yolo_result.model_version:
            yolo_model_name = str(yolo_result.model_version).split("@", 1)[0]

        # Extra adapter-level status lives in the persisted decision JSON
        # (no schema change). The API exposes it through derived fields.
        decision_payload = {
            **decision.to_dict(),
            "yolo_status": str(yolo_result.status),
            "yolo_detail": yolo_result.detail,
            "yolo_model": yolo_result.model_version,
            "yolo_model_name": yolo_model_name,
            "ocr_status": str(ocr_result.status),
            "ocr_detail": ocr_result.detail,
            "ocr_model": ocr_result.model_version,
            "detection_available": yolo_result.is_ready,
            "ocr_available": ocr_result.is_ready,
        }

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

        logger.info(
            "classification user=%s decision=%s unknown=%s evidence=%s",
            user.pk,
            decision.predicted_category,
            decision.is_unknown,
            decision.evidence_status,
        )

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
            decision=decision_payload,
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
    "clear_inference_cache",
    "get_default_detector",
    "get_default_ocr_adapter",
    "run_classification",
    "store_classification_image",
]
