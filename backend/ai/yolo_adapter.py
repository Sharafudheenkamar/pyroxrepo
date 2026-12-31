"""YOLO11 object detector adapter (Phase 4).

All Ultralytics access goes through this adapter so view/service code
never imports ``ultralytics`` directly and a model swap only touches
``backend/ai/``.

Status policy (checked in order):

===========================  =========================================
Situation                     Status
===========================  =========================================
``YOLO_WEIGHTS_PATH`` empty   ``not_configured``
primary/fallback file absent  ``not_trained``
ultralytics not importable    ``not_configured``
weights on disk               ``ready`` (until loading/inference fails)
model load raises             ``error`` (actual exception logged)
inference raises              ``error`` (actual exception logged)
model exposes no classes      ``insufficient_data``
===========================  =========================================

``best.pt`` is the primary model. ``last.pt`` is used only when the
primary file is missing; the fallback is logged. The Ultralytics model is
loaded lazily once per detector instance and cached for later requests;
the service layer keeps one shared detector instance.

Non-ready results always carry an empty detection list and
``provenance="none"`` -- this adapter never fabricates predictions.
"""
from __future__ import annotations

import hashlib
import importlib.util
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .types import (
    Detection,
    DetectionResult,
    ModelStatus,
    unavailable_result,
)

logger = logging.getLogger(__name__)

DEFAULT_CONFIDENCE = 0.25


def _ultralytics_available() -> bool:
    """Spec check only (no import cost); patched by tests."""
    try:
        return importlib.util.find_spec("ultralytics") is not None
    except (ImportError, ValueError):  # pragma: no cover - defensive
        return False


def _backend_root() -> Path:
    """Absolute backend root, never the process working directory."""
    try:
        from django.conf import settings

        return Path(settings.BASE_DIR)
    except Exception:  # ImproperlyConfigured: standalone scripts/tests
        return Path(__file__).resolve().parent.parent


def resolve_weights_path(path: str | None) -> Path | None:
    """Resolve a configured YOLO path against the backend root.

    Relative paths are backend-relative by contract (``ml/artefacts/...``
    -> ``backend/ml/artefacts/...``). For backward compatibility only, a
    path that exists under the repository root but not under the backend
    root is still accepted; this keeps an older ``.env`` working while
    preferring the backend's own model directory.
    """
    if not path or not path.strip():
        return None
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    base = _backend_root()
    resolved = (base / candidate).resolve()
    if resolved.is_file():
        return resolved
    repo_candidate = (base.parent / candidate).resolve()
    if repo_candidate.is_file():
        logger.warning(
            "YOLO path %s is not under the backend root; using legacy "
            "repository-root path %s",
            resolved,
            repo_candidate,
        )
        return repo_candidate
    return resolved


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
        fallback_path: str | None = None,
    ) -> None:
        # ``None`` means "read from Django settings on first use".
        self._weights_path = weights_path
        self._fallback_path = fallback_path
        self._confidence = confidence
        self._predictor_factory = predictor_factory
        self._class_names = class_names
        self._predictor: Any | None = None
        self._version_cache: str | None = None
        self._version_path: str | None = None
        self._load_error: str | None = None
        self._fallback_logged = False
        # The cached model is shared by concurrent requests; serialize
        # first-load and inference so one instance is created once.
        self._lock = threading.RLock()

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
    def fallback_path(self) -> str:
        if self._fallback_path is None:
            try:
                from django.conf import settings

                self._fallback_path = str(
                    getattr(settings, "YOLO_FALLBACK_WEIGHTS_PATH", "") or ""
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._fallback_path = ""
        return self._fallback_path

    @property
    def resolved_weights_path(self) -> Path | None:
        """Primary weights file, or ``last.pt`` only if primary is absent."""
        primary = resolve_weights_path(self.weights_path)
        if primary is None:
            return None
        if primary.is_file():
            return primary
        fallback = resolve_weights_path(self.fallback_path)
        if fallback is not None and fallback.is_file():
            if not self._fallback_logged:
                logger.warning(
                    "Primary YOLO weights not found at %s; using fallback %s",
                    primary,
                    fallback,
                )
                self._fallback_logged = True
            return fallback
        return primary

    @property
    def model_name(self) -> str | None:
        path = self.resolved_weights_path
        return path.name if path is not None else None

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
        path = self.resolved_weights_path
        if path is None:
            return ModelStatus.NOT_CONFIGURED
        if not path.is_file():
            return ModelStatus.NOT_TRAINED
        if self._load_error is not None:
            return ModelStatus.ERROR
        if self._predictor_factory is None and not _ultralytics_available():
            return ModelStatus.NOT_CONFIGURED
        return ModelStatus.READY

    def status_detail(self) -> str | None:
        """Human-readable reason for a non-ready status (None when ready)."""
        status = self.status
        if status is ModelStatus.READY:
            return None
        if status is ModelStatus.ERROR:
            return self._load_error
        path = self.resolved_weights_path
        if status is ModelStatus.NOT_CONFIGURED:
            if path is None:
                return (
                    "YOLO weights path is not configured "
                    "(set YOLO_WEIGHTS_PATH to a trained .pt file)"
                )
            return (
                "ultralytics is not installed; inference is unavailable "
                "(install the backend vision dependencies)"
            )
        if status is ModelStatus.NOT_TRAINED:
            fallback = self.fallback_path.strip() or "(not configured)"
            return (
                f"weights file not found: {path} "
                "(model has not been trained yet); "
                f"fallback not found: {fallback}"
            )
        return None  # pragma: no cover - INSUFFICIENT_DATA set per call

    @property
    def model_version(self) -> str | None:
        """Traceable version string: weight file name + actual SHA-256.

        The hash is computed from the file on disk, never copied from
        ``run_metadata.json``: a replaced/copied weights file must not
        inherit a stale version (this happened when the shipped
        seven-class polymer weights replaced the earlier baseline).
        """
        path = self.resolved_weights_path
        if path is None:
            return None
        path_key = str(path)
        if self._version_cache is not None and self._version_path == path_key:
            return self._version_cache
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            version = f"{path.name}@{digest[:12]}"
        except OSError:  # pragma: no cover - file disappeared after status
            version = path.name
        self._version_cache = version
        self._version_path = path_key
        return version

    @property
    def class_names(self) -> dict[int, str]:
        """Class-index -> label map from the loaded model (zero-based)."""
        predictor = self._get_predictor()
        names = getattr(predictor, "names", None) or {}
        try:
            return {int(key): str(value) for key, value in names.items()}
        except (AttributeError, TypeError, ValueError):  # pragma: no cover
            return {}

    def reload(self) -> None:
        """Drop the cached predictor so the next call reloads from disk."""
        with self._lock:
            self._predictor = None
            self._load_error = None
            self._version_cache = None
            self._version_path = None
            self._fallback_logged = False

    # --- inference -----------------------------------------------------
    def _get_predictor(self) -> Any:
        if self._predictor is not None:
            return self._predictor
        with self._lock:
            if self._predictor is not None:
                return self._predictor
            path = self.resolved_weights_path
            if path is None:
                raise FileNotFoundError("YOLO weights path is not configured")
            logger.info("Loading YOLO model from %s", path)
            try:
                if self._predictor_factory is not None:
                    predictor = self._predictor_factory(str(path))
                else:  # pragma: no cover - only with ultralytics installed
                    from ultralytics import YOLO

                    predictor = YOLO(str(path))
            except Exception as exc:  # noqa: BLE001 - report the real error
                self._load_error = (
                    f"model load failed: {type(exc).__name__}: {exc}"
                )
                logger.exception("Failed to load YOLO model from %s", path)
                raise
            self._predictor = predictor
            names = getattr(predictor, "names", None)
            if isinstance(names, dict):
                logger.info(
                    "YOLO model loaded from %s (classes: %s)",
                    path,
                    {int(key): str(value) for key, value in names.items()},
                )
            else:  # pragma: no cover - unusual predictor shape
                logger.info("YOLO model loaded from %s", path)
            return predictor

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
        except Exception:  # noqa: BLE001 - _load_error already logged
            return unavailable_result(
                ModelStatus.ERROR,
                self._load_error
                or "model load failed: the weights file could not be loaded",
                self.model_version,
            )

        try:
            # The cached model instance is shared by concurrent requests;
            # serialize inference so an Ultralytics predictor is never
            # used by two requests at the same time.
            with self._lock:
                results = predictor.predict(
                    source=image, conf=self.confidence, verbose=False
                )
        except Exception as exc:  # noqa: BLE001 - honest failure, no fabrication
            logger.exception("YOLO inference failed")
            return unavailable_result(
                ModelStatus.ERROR,
                f"inference failed: {type(exc).__name__}: {exc}",
                self.model_version,
            )
        try:
            return self._map_results(results, predictor, image)
        except Exception as exc:  # noqa: BLE001 - never crash the request
            logger.exception("YOLO result mapping failed")
            return unavailable_result(
                ModelStatus.ERROR,
                f"result mapping failed: {type(exc).__name__}: {exc}",
                self.model_version,
            )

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
