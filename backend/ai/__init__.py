"""PyroX AI service adapters (thin, typed, status-aware).

Every model in the system is reached through an adapter in this
package; Django views/services never import ultralytics/easyocr/
sklearn directly. Unavailable models report explicit statuses
(``not_configured`` / ``not_trained`` / ``insufficient_data``) instead
of fabricated output (MASTER_PROMPT safety rules).
"""
from .decision import HybridDecision, HybridDecisionService
from .ocr_adapter import EasyOcrAdapter, OcrObservation, OcrResult
from .rf_adapter import RandomForestAdapter
from .types import Detection, DetectionResult, ModelStatus
from .yolo_adapter import YoloDetector

__all__ = [
    "Detection",
    "DetectionResult",
    "EasyOcrAdapter",
    "HybridDecision",
    "HybridDecisionService",
    "ModelStatus",
    "OcrObservation",
    "OcrResult",
    "RandomForestAdapter",
    "YoloDetector",
]
