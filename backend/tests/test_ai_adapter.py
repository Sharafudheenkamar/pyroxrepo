"""Phase 4: backend/ai YOLO adapter -- status policy and honest results.

No fabricated predictions: every non-ready path must return an empty
detection list with an explicit status and provenance ``none``.
Predictor execution is injected (``predictor_factory``), so these tests
never require ultralytics/torch to be installed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from ai import Detection, DetectionResult, ModelStatus, YoloDetector
from ai.yolo_adapter import _as_list, _image_size, resolve_weights_path


class FakeTensor:
    """Mimics torch/numpy arrays: only exposes ``.tolist()``."""

    def __init__(self, data) -> None:
        self._data = data

    def tolist(self):
        return self._data


class FakeBoxes:
    def __init__(self, cls, conf, xyxy) -> None:
        self.cls = cls
        self.conf = conf
        self.xyxy = xyxy


class FakePredictor:
    def __init__(self, results=None, names=None, error=None) -> None:
        self.names = names
        self._results = results
        self._error = error
        self.calls: list[dict] = []

    def predict(self, source=None, conf=None, verbose=False):
        self.calls.append({"source": source, "conf": conf, "verbose": verbose})
        if self._error is not None:
            raise self._error
        return self._results


class FakeImage:
    """Pillow-like image stand-in with (width, height)."""

    size = (64, 48)


def one_box_result(names, tensor_like=True):
    if tensor_like:
        boxes = FakeBoxes(
            cls=FakeTensor([0.0, 2.0]),
            conf=FakeTensor([0.91, 0.42]),
            xyxy=FakeTensor([[10.0, 20.0, 110.0, 220.0], [5.0, 6.0, 50.0, 60.0]]),
        )
    else:
        boxes = FakeBoxes(
            cls=[1.0],
            conf=[0.77],
            xyxy=[[1.0, 2.0, 3.0, 4.0]],
        )
    return [SimpleNamespace(boxes=boxes, names=names)]


class StatusTests(SimpleTestCase):
    def test_empty_weights_path_is_not_configured(self):
        detector = YoloDetector(weights_path="")
        self.assertIs(detector.status, ModelStatus.NOT_CONFIGURED)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.NOT_CONFIGURED)
        self.assertEqual(result.detections, ())
        self.assertEqual(result.provenance, "none")
        self.assertIn("YOLO_WEIGHTS_PATH", result.detail)

    def test_missing_weights_file_is_not_trained(self):
        with TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "best.pt")
        detector = YoloDetector(weights_path=missing, fallback_path="")
        self.assertIs(detector.status, ModelStatus.NOT_TRAINED)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.NOT_TRAINED)
        self.assertEqual(result.detections, ())
        self.assertEqual(result.provenance, "none")
        self.assertIn("not been trained", result.detail)

    def test_missing_ultralytics_is_not_configured(self):
        with TemporaryDirectory() as tmp:
            weights = Path(tmp) / "best.pt"
            weights.write_bytes(b"fake-weights")
            with mock.patch(
                "ai.yolo_adapter._ultralytics_available", return_value=False
            ):
                detector = YoloDetector(weights_path=str(weights))
                self.assertIs(detector.status, ModelStatus.NOT_CONFIGURED)
                result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.NOT_CONFIGURED)
        self.assertIn("ultralytics is not installed", result.detail)

    def test_weights_plus_dependency_reports_ready(self):
        with TemporaryDirectory() as tmp:
            weights = Path(tmp) / "best.pt"
            weights.write_bytes(b"fake-weights")
            with mock.patch(
                "ai.yolo_adapter._ultralytics_available", return_value=True
            ):
                detector = YoloDetector(weights_path=str(weights))
                self.assertIs(detector.status, ModelStatus.READY)
                self.assertIsNone(detector.status_detail())

    def test_settings_defaults_are_read_lazily(self):
        with override_settings(YOLO_WEIGHTS_PATH="", YOLO_CONFIDENCE_THRESHOLD=0.5):
            detector = YoloDetector()
            self.assertEqual(detector.weights_path, "")
            self.assertEqual(detector.confidence, 0.5)
            self.assertIs(detector.status, ModelStatus.NOT_CONFIGURED)

    def test_model_version_hashes_actual_weight_file(self):
        with TemporaryDirectory() as tmp:
            weights = Path(tmp) / "best.pt"
            weights.write_bytes(b"fake-weights")
            expected = hashlib.sha256(b"fake-weights").hexdigest()[:12]
            with mock.patch(
                "ai.yolo_adapter._ultralytics_available", return_value=True
            ):
                detector = YoloDetector(weights_path=str(weights))
                self.assertEqual(detector.model_version, f"best.pt@{expected}")

    def test_model_version_ignores_stale_run_metadata_hash(self):
        """A replaced weights file must not inherit an old metadata hash."""
        with TemporaryDirectory() as tmp:
            weights = Path(tmp) / "best.pt"
            weights.write_bytes(b"fake-weights")
            metadata = {
                "trained_at": "2026-11-13T00:00:00+00:00",
                "artifacts": {"best.pt": {"sha256": "abc123def456789"}},
            }
            (Path(tmp) / "run_metadata.json").write_text(
                json.dumps(metadata), encoding="utf-8"
            )
            expected = hashlib.sha256(b"fake-weights").hexdigest()[:12]
            with mock.patch(
                "ai.yolo_adapter._ultralytics_available", return_value=True
            ):
                detector = YoloDetector(weights_path=str(weights))
                self.assertEqual(detector.model_version, f"best.pt@{expected}")
                self.assertNotIn("abc123def456", detector.model_version)

    def test_primary_weights_are_preferred_over_fallback(self):
        with TemporaryDirectory() as tmp:
            best = Path(tmp) / "best.pt"
            last = Path(tmp) / "last.pt"
            best.write_bytes(b"best")
            last.write_bytes(b"last")
            detector = YoloDetector(
                weights_path=str(best), fallback_path=str(last)
            )
            self.assertEqual(detector.resolved_weights_path, best.resolve())
            self.assertEqual(detector.model_name, "best.pt")
            self.assertTrue(detector.model_version.startswith("best.pt@"))

    def test_missing_primary_falls_back_to_last_weights(self):
        with TemporaryDirectory() as tmp:
            best = Path(tmp) / "best.pt"
            last = Path(tmp) / "last.pt"
            last.write_bytes(b"last-weights")
            with mock.patch(
                "ai.yolo_adapter._ultralytics_available", return_value=True
            ):
                detector = YoloDetector(
                    weights_path=str(best), fallback_path=str(last)
                )
                with self.assertLogs("ai.yolo_adapter", level="WARNING") as logs:
                    self.assertIs(detector.status, ModelStatus.READY)
                self.assertEqual(detector.model_name, "last.pt")
                self.assertTrue(
                    any("fallback" in line for line in logs.output)
                )

    def test_relative_paths_resolve_against_backend_root(self):
        from django.conf import settings

        resolved = resolve_weights_path("ml/artefacts/models/best.pt")
        self.assertIsNotNone(resolved)
        self.assertEqual(
            resolved,
            (Path(settings.BASE_DIR) / "ml/artefacts/models/best.pt").resolve(),
        )


class PredictionTests(SimpleTestCase):
    def setUp(self) -> None:
        # Persistent for the whole test: the detector re-checks the
        # weights file on every status evaluation.
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        weights = Path(self._tmp.name) / "best.pt"
        weights.write_bytes(b"fake-weights")
        self.weights_path = str(weights)

    def _ready_detector(self, predictor) -> YoloDetector:
        return YoloDetector(
            weights_path=self.weights_path,
            predictor_factory=lambda _path: predictor,
        )

    def test_ready_prediction_maps_boxes(self):
        predictor = FakePredictor(
            results=one_box_result({0: "plastic_bottle", 2: "plastic_bag_film"}),
            names={0: "plastic_bottle", 2: "plastic_bag_film"},
        )
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())

        self.assertIs(result.status, ModelStatus.READY)
        self.assertEqual(result.provenance, "model_predicted")
        self.assertEqual(len(result.detections), 2)
        first = result.detections[0]
        self.assertIsInstance(first, Detection)
        self.assertEqual(first.label, "plastic_bottle")
        self.assertEqual(first.class_id, 0)
        self.assertAlmostEqual(first.confidence, 0.91)
        self.assertEqual(first.bbox_xyxy, (10.0, 20.0, 110.0, 220.0))
        self.assertEqual(result.image_size, (64, 48))
        self.assertTrue(result.model_version.startswith("best.pt@"))
        # conf threshold and image were forwarded to the predictor
        self.assertEqual(len(predictor.calls), 1)
        self.assertIsInstance(predictor.calls[0]["source"], FakeImage)
        self.assertEqual(predictor.calls[0]["conf"], 0.25)

    def test_plain_python_lists_map_too(self):
        predictor = FakePredictor(
            results=one_box_result({1: "plastic_container"}, tensor_like=False)
        )
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.READY)
        self.assertEqual(len(result.detections), 1)
        self.assertEqual(result.detections[0].label, "plastic_container")
        self.assertEqual(result.detections[0].bbox_xyxy, (1.0, 2.0, 3.0, 4.0))

    def test_unknown_class_id_gets_neutral_label(self):
        predictor = FakePredictor(
            results=one_box_result({0: "plastic_bottle"}),
            names={0: "plastic_bottle"},
        )
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())
        # one_box_result (tensor) has class ids 0 and 2; only 0 is named
        self.assertEqual(result.detections[1].label, "class_2")

    def test_inference_exception_returns_error_status(self):
        predictor = FakePredictor(error=RuntimeError("CUDA boom"))
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.ERROR)
        self.assertEqual(result.detections, ())
        self.assertEqual(result.provenance, "none")
        self.assertIn("CUDA boom", result.detail)

    def test_model_without_names_reports_insufficient_data(self):
        predictor = FakePredictor(
            results=[SimpleNamespace(boxes=None, names={})], names={}
        )
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.INSUFFICIENT_DATA)
        self.assertEqual(result.detections, ())
        self.assertEqual(result.provenance, "none")

    def test_no_boxes_returns_ready_empty_result(self):
        predictor = FakePredictor(
            results=[SimpleNamespace(boxes=None, names={0: "plastic_bottle"})],
            names={0: "plastic_bottle"},
        )
        detector = self._ready_detector(predictor)
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.READY)
        self.assertEqual(result.detections, ())
        self.assertEqual(result.provenance, "model_predicted")

    def test_factory_failure_returns_error_not_exception(self):
        def broken_factory(_path):
            raise OSError("weights unreadable")

        detector = YoloDetector(
            weights_path=self.weights_path, predictor_factory=broken_factory
        )
        result = detector.predict(FakeImage())
        self.assertIs(result.status, ModelStatus.ERROR)
        self.assertIn("weights unreadable", result.detail)
        # The load failure is remembered (actual error, no vague status).
        self.assertIs(detector.status, ModelStatus.ERROR)
        self.assertIn("weights unreadable", detector.status_detail())

    def test_model_is_loaded_once_and_reused(self):
        predictor = FakePredictor(
            results=one_box_result({0: "1-PET"}),
            names={0: "1-PET"},
        )
        calls: list[str] = []

        def factory(path):
            calls.append(path)
            return predictor

        detector = YoloDetector(
            weights_path=self.weights_path, predictor_factory=factory
        )
        detector.predict(FakeImage())
        detector.predict(FakeImage())
        detector.predict(FakeImage())
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(predictor.calls), 3)

    def test_seven_class_map_is_zero_based(self):
        names = {
            0: "1-PET",
            1: "2-HDPE",
            2: "3-PVC",
            3: "4-LDPE",
            4: "5-PP",
            5: "6-PS",
            6: "7-OTHER",
        }
        boxes = FakeBoxes(
            cls=FakeTensor([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]),
            conf=FakeTensor([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3]),
            xyxy=FakeTensor([[0, 0, 1, 1]] * 7),
        )
        predictor = FakePredictor(
            results=[SimpleNamespace(boxes=boxes, names=names)], names=names
        )
        detector = self._ready_detector(predictor)

        self.assertEqual(detector.class_names, names)
        result = detector.predict(FakeImage())
        self.assertEqual(
            [(d.class_id, d.label) for d in result.detections],
            list(names.items()),
        )


class HelperTests(SimpleTestCase):
    def test_as_list_handles_tensors_lists_and_none(self):
        self.assertEqual(_as_list(FakeTensor([1.0, 2.0])), [1.0, 2.0])
        self.assertEqual(_as_list([1, 2]), [1, 2])
        self.assertEqual(_as_list(None), [])

    def test_image_size_from_pillow_and_array_shapes(self):
        self.assertEqual(_image_size(FakeImage()), (64, 48))

        class ArrayLike:
            shape = (10, 20, 3)

        self.assertEqual(_image_size(ArrayLike()), (20, 10))
        self.assertIsNone(_image_size(object()))

    def test_result_to_dict_is_json_safe(self):
        result = DetectionResult(
            status=ModelStatus.READY,
            detections=(
                Detection(
                    class_id=0,
                    label="plastic_bottle",
                    confidence=0.912345678,
                    bbox_xyxy=(10.0, 20.0, 110.0, 220.0),
                ),
            ),
            model_version="best.pt",
            image_size=(64, 48),
        )
        payload = result.to_dict()
        json.dumps(payload)  # must not raise
        self.assertEqual(payload["status"], "ready")
        self.assertEqual(payload["provenance"], "model_predicted")
        self.assertEqual(payload["detections"][0]["confidence"], 0.912346)

    def test_unavailable_result_refuses_ready_status(self):
        from ai.types import unavailable_result

        with self.assertRaises(ValueError):
            unavailable_result(ModelStatus.READY, "nope")
