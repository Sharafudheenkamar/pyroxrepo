"""Typed results for AI/ML inference in PyroX.

Provenance and honesty rules (MASTER_PROMPT safety rules):

* Every result states where it came from; model outputs are always
  labelled ``model_predicted``.
* A model that is not trained/configured reports an explicit status
  (``not_configured`` / ``not_trained`` / ``insufficient_data``) with an
  empty detection list -- never a fabricated prediction.
* Combined scores that are not calibrated are labelled by the caller
  as a heuristic score; raw per-box confidences are passed through
  unchanged from the model.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

PROVENANCE_MODEL = "model_predicted"
PROVENANCE_NONE = "none"


class ModelStatus(StrEnum):
    """Explicit availability state of an inference model."""

    NOT_CONFIGURED = "not_configured"
    NOT_TRAINED = "not_trained"
    INSUFFICIENT_DATA = "insufficient_data"
    READY = "ready"
    ERROR = "error"


@dataclass(frozen=True)
class Detection:
    """One predicted object in image pixel coordinates."""

    class_id: int
    label: str
    confidence: float
    # (x1, y1, x2, y2) in pixels, top-left origin.
    bbox_xyxy: tuple[float, float, float, float]


@dataclass(frozen=True)
class DetectionResult:
    """Outcome of one inference call.

    ``detections`` is empty for every non-``ready`` status; callers must
    check ``status`` before treating detections as model output.
    """

    status: ModelStatus
    detections: tuple[Detection, ...] = ()
    model_version: str | None = None
    # (width, height) of the input image in pixels, when known.
    image_size: tuple[int, int] | None = None
    detail: str | None = None

    @property
    def provenance(self) -> str:
        """Model output only exists when the model actually ran."""
        if self.status is ModelStatus.READY:
            return PROVENANCE_MODEL
        return PROVENANCE_NONE

    @property
    def is_ready(self) -> bool:
        return self.status is ModelStatus.READY

    def to_dict(self) -> dict:
        """JSON-safe representation for API responses / audit records."""
        return {
            "status": str(self.status),
            "provenance": self.provenance,
            "model_version": self.model_version,
            "image_size": list(self.image_size) if self.image_size else None,
            "detail": self.detail,
            "detections": [
                {
                    "class_id": detection.class_id,
                    "label": detection.label,
                    "confidence": round(detection.confidence, 6),
                    "bbox_xyxy": [round(value, 2) for value in detection.bbox_xyxy],
                }
                for detection in self.detections
            ],
        }


def unavailable_result(
    status: ModelStatus, detail: str, model_version: str | None = None
) -> DetectionResult:
    """Standard shape for every "model did not run" outcome."""
    if status is ModelStatus.READY:  # pragma: no cover - programming guard
        raise ValueError("unavailable_result requires a non-ready status")
    return DetectionResult(status=status, model_version=model_version, detail=detail)
