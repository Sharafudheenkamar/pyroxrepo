"""EasyOCR adapter (Phase 5) -- a separate, uncertain evidence source.

Policy (docs/AI_ML_IMPLEMENTATION_PLAN.md section 4, MASTER 5.4):

* OCR text is evidence, never truth: raw text + confidence are kept
  verbatim and resin normalization happens separately
  (``backend/ai/resin_codes.py``).
* OCR **absence is never negative evidence** -- the consumer
  (``HybridDecisionService``) treats a missing OCR result as "no OCR
  evidence", not as "not this polymer".
* ``easyocr`` is imported lazily; without it (or with
  ``OCR_ENABLED=false``) the adapter reports ``not_configured`` and OCR
  simply contributes nothing. YOLO detection runs independently. Tests
  inject a ``reader_factory`` so no download/model is ever needed.

Region coordinates returned by EasyOCR are relative to the
preprocessed region; they are mapped back to source-image pixels via
``PreprocessedRegion.to_source`` so stored crops reference the original
image.
"""
from __future__ import annotations

import importlib.util
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image

from .preprocess import preprocess_for_ocr
from .types import ModelStatus

logger = logging.getLogger(__name__)

DEFAULT_CONFIDENCE_FLOOR = 0.2
DEFAULT_LANGUAGES = ("en",)


def _easyocr_available() -> bool:
    """Spec check only (no import cost); patched by tests."""
    try:
        return importlib.util.find_spec("easyocr") is not None
    except (ImportError, ValueError):  # pragma: no cover - defensive
        return False


def _to_reader_input(image: Image.Image) -> Any:
    """numpy array when numpy exists (real easyocr path), else PIL.

    numpy ships with easyocr, so this only matters for injected test
    readers in minimal environments.
    """
    try:
        import numpy as np  # type: ignore
    except ImportError:  # pragma: no cover - test environments
        return image
    return np.asarray(image)


@dataclass(frozen=True)
class OcrObservation:
    """One raw OCR line with its confidence and crop reference."""

    raw_text: str
    confidence: float
    # Crop reference: source-image pixel box the text was read from
    # (None = the whole image). The crop itself is reproducible from
    # the source image, so no second binary is stored.
    crop_ref_xyxy: tuple[float, float, float, float] | None
    line_index: int

    def to_dict(self) -> dict:
        return {
            "raw_text": self.raw_text,
            "confidence": round(self.confidence, 6),
            "crop_ref_xyxy": (
                [round(value, 2) for value in self.crop_ref_xyxy]
                if self.crop_ref_xyxy
                else None
            ),
            "line_index": self.line_index,
        }


@dataclass(frozen=True)
class OcrResult:
    """Outcome of one OCR pass (status-aware like DetectionResult)."""

    status: ModelStatus
    observations: tuple[OcrObservation, ...] = ()
    model_version: str | None = None
    preprocessing_steps: tuple[str, ...] = ()
    detail: str | None = None

    @property
    def provenance(self) -> str:
        return "model_predicted" if self.status is ModelStatus.READY else "none"

    @property
    def is_ready(self) -> bool:
        return self.status is ModelStatus.READY

    def to_dict(self) -> dict:
        return {
            "status": str(self.status),
            "provenance": self.provenance,
            "model_version": self.model_version,
            "preprocessing_steps": list(self.preprocessing_steps),
            "detail": self.detail,
            "observations": [obs.to_dict() for obs in self.observations],
        }


def _unavailable(
    status: ModelStatus, detail: str, version: str | None = None
) -> OcrResult:
    return OcrResult(status=status, model_version=version, detail=detail)


class EasyOcrAdapter:
    """Status-aware EasyOCR wrapper.

    ``regions`` (source-image pixel boxes) are preprocessed and read
    individually so text inside detections is read at a useful scale;
    with no regions the whole image is read once.
    """

    def __init__(
        self,
        languages: Sequence[str] | None = None,
        reader_factory: Callable[[Sequence[str]], Any] | None = None,
        confidence_floor: float = DEFAULT_CONFIDENCE_FLOOR,
        max_regions: int = 8,
    ) -> None:
        self._languages = tuple(languages) if languages else None
        self._reader_factory = reader_factory
        self.confidence_floor = confidence_floor
        self.max_regions = max_regions
        self._reader: Any | None = None
        self._version: str | None = None
        self._lock = threading.RLock()

    @property
    def enabled(self) -> bool:
        """OCR_ENABLED setting (default true); absence never blocks YOLO."""
        try:
            from django.conf import settings

            return bool(getattr(settings, "OCR_ENABLED", True))
        except Exception:  # ImproperlyConfigured: standalone scripts
            return True

    @property
    def languages(self) -> tuple[str, ...]:
        if self._languages is None:
            configured = None
            try:
                from django.conf import settings

                configured = getattr(settings, "OCR_LANGUAGES", None)
            except Exception:  # ImproperlyConfigured: standalone scripts
                configured = None
            if not configured:
                configured = list(DEFAULT_LANGUAGES)
            self._languages = tuple(str(code) for code in configured)
        return self._languages

    @property
    def status(self) -> ModelStatus:
        if not self.enabled:
            return ModelStatus.NOT_CONFIGURED
        if self._reader_factory is None and not _easyocr_available():
            return ModelStatus.NOT_CONFIGURED
        return ModelStatus.READY

    def status_detail(self) -> str | None:
        if self.status is ModelStatus.READY:
            return None
        if not self.enabled:
            return (
                "OCR is disabled by OCR_ENABLED=false; plastic detection "
                "continues without printed-resin evidence."
            )
        return (
            "easyocr is not installed; OCR evidence is unavailable "
            "(install ml/requirements.txt). OCR absence alone never "
            "blocks classification."
        )

    @property
    def model_version(self) -> str | None:
        if self._version is not None:
            return self._version
        if self._reader_factory is not None:
            self._version = "easyocr(injected-reader)"
            return self._version
        try:
            from importlib.metadata import version

            self._version = f"easyocr=={version('easyocr')}"
        except Exception:  # noqa: BLE001 - metadata may be missing
            self._version = "easyocr(unversioned)"
        return self._version

    def _get_reader(self) -> Any:
        if self._reader is not None:
            return self._reader
        with self._lock:
            if self._reader is None:
                logger.info("Loading EasyOCR reader (languages=%s)", self.languages)
                try:
                    if self._reader_factory is not None:
                        self._reader = self._reader_factory(self.languages)
                    else:  # pragma: no cover - needs easyocr installed
                        import easyocr

                        self._reader = easyocr.Reader(list(self.languages))
                except Exception:  # noqa: BLE001 - reported by read()
                    logger.exception("Failed to load EasyOCR reader")
                    raise
                logger.info("EasyOCR reader loaded")
        return self._reader

    def read(
        self, image: Image.Image, regions: Sequence[tuple] | None = None
    ) -> OcrResult:
        """Read text from the whole image or from detection regions."""
        status = self.status
        if status is not ModelStatus.READY:
            return _unavailable(status, self.status_detail() or "", None)

        version = self.model_version
        try:
            with self._lock:
                reader = self._get_reader()
                boxes = list(regions or [])[: self.max_regions] or [None]
                observations: list[OcrObservation] = []
                steps_seen: list[str] = []
                line_index = 0
                for box in boxes:
                    region = preprocess_for_ocr(image, box)
                    for step in region.steps:
                        if step not in steps_seen:
                            steps_seen.append(step)
                    entries = reader.readtext(_to_reader_input(region.image))
                    for poly, text, confidence in entries:
                        conf = float(confidence)
                        if conf < self.confidence_floor:
                            continue
                        raw_text = str(text)
                        if not raw_text.strip():
                            continue
                        observations.append(
                            OcrObservation(
                                raw_text=raw_text,
                                confidence=conf,
                                crop_ref_xyxy=_map_poly_to_source(
                                    poly, region, image.size
                                ),
                                line_index=line_index,
                            )
                        )
                        line_index += 1
            return OcrResult(
                status=ModelStatus.READY,
                observations=tuple(observations),
                model_version=version,
                preprocessing_steps=tuple(steps_seen),
                detail=(
                    f"{len(observations)} line(s) read from "
                    f"{len(boxes)} region(s)"
                ),
            )
        except Exception as exc:  # noqa: BLE001 - honest failure, no fabrication
            logger.exception("EasyOCR read failed")
            return _unavailable(
                ModelStatus.ERROR,
                f"OCR failed: {type(exc).__name__}: {exc}",
                version,
            )


def _map_poly_to_source(poly, region, image_size) -> tuple[float, float, float, float]:
    """EasyOCR polygon (processed space) -> source-image xyxy, clamped."""
    points = [(float(p[0]), float(p[1])) for p in poly]
    mapped = [region.to_source(x, y) for x, y in points]
    xs = [point[0] for point in mapped]
    ys = [point[1] for point in mapped]
    width, height = image_size
    x1 = max(0.0, min(min(xs), width))
    x2 = max(0.0, min(max(xs), width))
    y1 = max(0.0, min(min(ys), height))
    y2 = max(0.0, min(max(ys), height))
    return (x1, y1, x2, y2)
