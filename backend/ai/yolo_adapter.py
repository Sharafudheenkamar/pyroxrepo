"""YOLO11 object detector adapter (Phase 4).

All Ultralytics access goes through this adapter so view/service code
never imports ``ultralytics`` directly and a model swap only touches
``backend/ai/``.

Status policy (checked in order):

===========================  =========================================
Situation                     Status
===========================  =========================================
``YOLO_WEIGHTS_PATH`` empty   ``not_configured``
weights path set, file absent ``not_trained``
ultralytics not importable    ``not_configured``
weights on disk               ``ready`` (until inference fails)
inference raises              ``error``
model exposes no classes      ``insufficient_data``
===========================  =========================================

Non-ready results always carry an empty detection list and
``provenance="none"`` -- this adapter never fabricates predictions.
"""
from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .types import (
    Detection,
    DetectionResult,
    ModelStatus,
    unavailable_result,
)

DEFAULT_CONFIDENCE = 0.25


def _ultralytics_available() -> bool:
    """Spec check only (no import cost); patched by tests."""
    try:
        return importlib.util.find_spec("ultralytics") is not None
    except (ImportError, ValueError):  # pragma: no cover - defensive
        return False


def _as_list(values: Any) -> list:
    """Convert torch tensors / numpy arrays / lists to a plain list.

    Uses ``.tolist()`` when present (torch, numpy) and falls back to
    ``list()`` for plain sequences, so unit tests can inject either.
    """
    if values is None:
        return []
    tolist = getattr(values, "tolist", None)
    if callable(tolist):
        values = tolist()
    return list(values)


def _image_size(image: Any) -> tuple[int, int] | None:
    size = getattr(image, "size", None)
    if isinstance(size, tuple) and len(size) == 2 and all(
        isinstance(value, int) for value in size
    ):
        return size  # Pillow: (width, height)
    shape = getattr(image, "shape", None)
    if shape is not None and len(shape) >= 2:
        try:
            return int(shape[1]), int(shape[0])  # numpy/HWC -> (width, height)
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return None
    return None


class YoloDetector:
    """Lazy, status-aware YOLO detector.

    ``predictor_factory(weights_path)`` may be injected so tests (and
    future alternative backends) never need Ultralytics installed.
    """

    def __init__(
        self,
        weights_path: str | None = None,
        confidence: float | None = None,
        predictor_factory: Callable[[str], Any] | None = None,
        class_names: dict[int, str] | None = None,
    ) -> None:
        # ``None`` means "read from Django settings on first use".
        self._weights_path = weights_path
        self._confidence = confidence
        self._predictor_factory = predictor_factory
        self._class_names = class_names
        self._predictor: Any | None = None
        self._version_cache: str | None = None

    # --- configuration -------------------------------------------------
    @property
    def weights_path(self) -> str:
        if self._weights_path is None:
            try:
                from django.conf import settings

                self._weights_path = str(
                    getattr(settings, "YOLO_WEIGHTS_PATH", "") or ""
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._weights_path = ""
        return self._weights_path

    @property
    def confidence(self) -> float:
        if self._confidence is None:
            try:
                from django.conf import settings

                self._confidence = float(
                    getattr(
                        settings, "YOLO_CONFIDENCE_THRESHOLD", DEFAULT_CONFIDENCE
                    )
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._confidence = DEFAULT_CONFIDENCE
        return self._confidence

    # --- status --------------------------------------------------------
    @property
    def status(self) -> ModelStatus:
        path = self.weights_path.strip()
        if not path:
            return ModelStatus.NOT_CONFIGURED
        if not Path(path).is_file():
            return ModelStatus.NOT_TRAINED
        if self._predictor_factory is None and not _ultralytics_available():
            return ModelStatus.NOT_CONFIGURED
        return ModelStatus.READY

    def status_detail(self) -> str | None:
        """Human-readable reason for a non-ready status (None when ready)."""
        status = self.status
        if status is ModelStatus.READY:
            return None
        path = self.weights_path.strip()
        if status is ModelStatus.NOT_CONFIGURED:
            if not path:
                return (
                    "YOLO weights path is not configured "
                    "(set YOLO_WEIGHTS_PATH to a trained .pt file)"
                )
            return "ultralytics is not installed; inference is unavailable"
        if status is ModelStatus.NOT_TRAINED:
            return (
                f"weights file not found: {path} "
                "(model has not been trained yet)"
            )
        return None  # pragma: no cover - ERROR/INSUFFICIENT_DATA set per call

    @property
    def model_version(self) -> str | None:
        """Traceable version string: weight file name (+ metadata hash)."""
        path = self.weights_path.strip()
        if not path:
            return None
        if self._version_cache is not None:
            return self._version_cache
        weight = Path(path)
        version = weight.name
        # Ultralytics puts run_metadata.json one level ABOVE the weights/
        # subdirectory; hand-placed fixtures keep it next to the file.
        # Same-dir first so existing layouts/tests keep working.
        for metadata_path in (
            weight.parent / "run_metadata.json",
            weight.parent.parent / "run_metadata.json",
        ):
            if not metadata_path.is_file():
                continue
            try:
                data = json.loads(metadata_path.read_text(encoding="utf-8"))
                artifacts = data.get("artifacts") or {}
                entry = artifacts.get(weight.name) or {}
                digest = entry.get("sha256") or data.get("config_sha256")
                if isinstance(digest, str) and digest:
                    version = f"{weight.name}@{digest[:12]}"
                    break
            except (OSError, ValueError):  # pragma: no cover - defensive
                pass
        self._version_cache = version
        return version

    # --- inference -----------------------------------------------------
    def _get_predictor(self) -> Any:
        if self._predictor is None:
            if self._predictor_factory is not None:
                self._predictor = self._predictor_factory(self.weights_path)
            else:  # pragma: no cover - exercised only with ultralytics installed
                from ultralytics import YOLO

                self._predictor = YOLO(self.weights_path)
        return self._predictor

    def predict(self, image: Any) -> DetectionResult:
        """Run detection on a Pillow image (or anything Ultralytics accepts).

        Never raises for model problems: every failure path returns a
        ``DetectionResult`` with an explicit non-ready status.
        """
        status = self.status
        if status is not ModelStatus.READY:
            return unavailable_result(
                status, self.status_detail() or "", self.model_version
            )

        try:
            predictor = self._get_predictor()
            results = predictor.predict(
                source=image, conf=self.confidence, verbose=False
            )
        except Exception as exc:  # noqa: BLE001 - honest failure, no fabrication
            return unavailable_result(
                ModelStatus.ERROR,
                f"inference failed: {type(exc).__name__}: {exc}",
                self.model_version,
            )
        return self._map_results(results, predictor, image)

    def _map_results(
        self, results: Any, predictor: Any, image: Any
    ) -> DetectionResult:
        version = self.model_version
        if isinstance(results, (list, tuple)):
            result = results[0] if results else None
        else:
            result = results

        names = self._resolve_names(predictor, result)
        if not names:
            return unavailable_result(
                ModelStatus.INSUFFICIENT_DATA,
                "model exposes no class names (no trained classes recorded)",
                version,
            )

        image_size = _image_size(image)
        boxes = getattr(result, "boxes", None) if result is not None else None
        if boxes is None:
            return DetectionResult(
                status=ModelStatus.READY,
                detections=(),
                model_version=version,
                image_size=image_size,
                detail="model returned no box tensor (no objects found)",
            )

        class_ids = _as_list(getattr(boxes, "cls", None))
        confidences = _as_list(getattr(boxes, "conf", None))
        coords = _as_list(getattr(boxes, "xyxy", None))

        detections: list[Detection] = []
        count = min(len(class_ids), len(confidences), len(coords))
        for index in range(count):
            raw_box = _as_list(coords[index])
            if len(raw_box) != 4:  # pragma: no cover - defensive
                continue
            class_id = int(class_ids[index])
            detections.append(
                Detection(
                    class_id=class_id,
                    label=str(names.get(class_id, f"class_{class_id}")),
                    confidence=float(confidences[index]),
                    bbox_xyxy=tuple(float(value) for value in raw_box),  # type: ignore[arg-type]
                )
            )

        return DetectionResult(
            status=ModelStatus.READY,
            detections=tuple(detections),
            model_version=version,
            image_size=image_size,
            detail=(
                f"{len(detections)} object(s) with confidence >= "
                f"{self.confidence:.2f}"
            ),
        )

    def _resolve_names(self, predictor: Any, result: Any) -> dict[int, str]:
        for source in (
            getattr(predictor, "names", None),
            getattr(result, "names", None),
            self._class_names,
        ):
            if source:
                try:
                    return {int(key): str(value) for key, value in source.items()}
                except (AttributeError, TypeError, ValueError):  # pragma: no cover
                    continue
        return {}
