"""Phase 5: EasyOCR adapter -- status policy and observation mapping.

The real easyocr package (and its model downloads) is never required:
status is forced with ``_easyocr_available`` patches and inference is
injected via ``reader_factory``.
"""
from __future__ import annotations

import unittest
from unittest import mock

from django.test import SimpleTestCase, override_settings
from PIL import Image

from ai import EasyOcrAdapter, ModelStatus, OcrResult
from ai.ocr_adapter import OcrObservation, _map_poly_to_source
from ai.preprocess import PreprocessedRegion


class FakeReader:
    def __init__(self, entries=None, error=None) -> None:
        self._entries = entries or []
        self._error = error
        self.calls = []

    def readtext(self, image):
        self.calls.append(image)
        if self._error is not None:
            raise self._error
        return self._entries


def solid(size=(200, 200), color=(120, 90, 60)) -> Image.Image:
    return Image.new("RGB", size, color)


class StatusTests(unittest.TestCase):
    def test_without_easyocr_and_factory_status_is_not_configured(self):
        with mock.patch("ai.ocr_adapter._easyocr_available", return_value=False):
            adapter = EasyOcrAdapter()
            self.assertIs(adapter.status, ModelStatus.NOT_CONFIGURED)
            result = adapter.read(solid())
        self.assertIs(result.status, ModelStatus.NOT_CONFIGURED)
        self.assertEqual(result.observations, ())
        self.assertEqual(result.provenance, "none")
        self.assertIn("easyocr is not installed", result.detail)
        # Crucially: OCR absence is stated, never used as evidence.
        self.assertIn("never blocks classification", result.detail)

    def test_with_factory_status_is_ready(self):
        adapter = EasyOcrAdapter(reader_factory=lambda langs: FakeReader())
        self.assertIs(adapter.status, ModelStatus.READY)
        self.assertIsNone(adapter.status_detail())

    def test_disabled_by_setting_is_not_configured_and_reads_nothing(self):
        with override_settings(OCR_ENABLED=False):
            adapter = EasyOcrAdapter(reader_factory=lambda langs: FakeReader())
            self.assertIs(adapter.status, ModelStatus.NOT_CONFIGURED)
            detail = adapter.status_detail()
            result = adapter.read(solid())
        self.assertIn("OCR_ENABLED=false", detail)
        self.assertIs(result.status, ModelStatus.NOT_CONFIGURED)
        self.assertEqual(result.observations, ())
        self.assertEqual(result.provenance, "none")

    def test_model_version_for_injected_reader(self):
        adapter = EasyOcrAdapter(reader_factory=lambda langs: FakeReader())
        self.assertEqual(adapter.model_version, "easyocr(injected-reader)")


class ReadingTests(unittest.TestCase):
    def _adapter(self, entries) -> tuple[EasyOcrAdapter, FakeReader]:
        reader = FakeReader(entries=entries)
        adapter = EasyOcrAdapter(
            languages=["en"], reader_factory=lambda langs: reader
        )
        return adapter, reader

    def test_reads_lines_with_confidence_and_crop_reference(self):
        adapter, reader = self._adapter(
            [( [[10, 10], [90, 10], [90, 40], [10, 40]], "PET bottle", 0.91 )]
        )
        result = adapter.read(solid())
        self.assertIs(result.status, ModelStatus.READY)
        self.assertEqual(len(result.observations), 1)
        obs = result.observations[0]
        self.assertIsInstance(obs, OcrObservation)
        self.assertEqual(obs.raw_text, "PET bottle")
        self.assertAlmostEqual(obs.confidence, 0.91)
        self.assertEqual(len(reader.calls), 1)
        # crop reference maps processed -> source pixels (no crop, no
        # resize for a 200px image) and lands at the polygon.
        x1, y1, x2, y2 = obs.crop_ref_xyxy
        self.assertAlmostEqual(x1, 10, delta=2)
        self.assertAlmostEqual(y1, 10, delta=2)
        self.assertAlmostEqual(x2, 90, delta=2)
        self.assertAlmostEqual(y2, 40, delta=2)

    def test_region_crops_are_preprocessed_and_offset(self):
        adapter, reader = self._adapter(
            [([[0, 0], [50, 0], [50, 20], [0, 20]], "HDPE", 0.8)]
        )
        result = adapter.read(solid(), regions=[(100.0, 100.0, 180.0, 180.0)])
        self.assertIn("crop", result.preprocessing_steps)
        obs = result.observations[0]
        # Coordinates come back in SOURCE image space, not crop space.
        x1, y1, _, _ = obs.crop_ref_xyxy
        self.assertGreaterEqual(x1, 99)
        self.assertGreaterEqual(y1, 99)

    def test_low_confidence_lines_are_dropped(self):
        adapter, _ = self._adapter(
            [([[0, 0], [10, 0], [10, 10], [0, 10]], "PET", 0.05)]
        )
        result = adapter.read(solid())
        self.assertEqual(result.observations, ())
        self.assertIs(result.status, ModelStatus.READY)

    def test_blank_lines_are_dropped(self):
        adapter, _ = self._adapter(
            [([[0, 0], [10, 0], [10, 10], [0, 10]], "   ", 0.9)]
        )
        result = adapter.read(solid())
        self.assertEqual(result.observations, ())

    def test_reader_failure_reports_error_not_fake_output(self):
        adapter = EasyOcrAdapter(
            reader_factory=lambda langs: FakeReader(
                error=RuntimeError("model download failed")
            )
        )
        result = adapter.read(solid())
        self.assertIs(result.status, ModelStatus.ERROR)
        self.assertEqual(result.observations, ())
        self.assertEqual(result.provenance, "none")
        self.assertIn("model download failed", result.detail)

    def test_to_dict_is_json_safe(self):
        import json

        adapter, _ = self._adapter(
            [([[10, 10], [90, 10], [90, 40], [10, 40]], "PET", 0.91)]
        )
        payload = adapter.read(solid()).to_dict()
        json.dumps(payload)  # must not raise
        self.assertEqual(payload["status"], "ready")
        self.assertEqual(payload["provenance"], "model_predicted")
        self.assertEqual(payload["observations"][0]["raw_text"], "PET")

    def test_max_regions_bounds_the_work(self):
        adapter = EasyOcrAdapter(
            reader_factory=lambda langs: FakeReader(), max_regions=2
        )
        regions = [(0.0, 0.0, 10.0, 10.0)] * 10
        adapter.read(solid(), regions=regions)
        # 10 regions given, capped at 2 reads (+0 because regions exist).
        reader = adapter._reader
        self.assertEqual(len(reader.calls), 2)


class MappingTests(unittest.TestCase):
    def test_poly_outside_image_is_clamped(self):
        region = PreprocessedRegion(
            image=solid(), steps=(), offset=(0.0, 0.0), scale=(1.0, 1.0)
        )
        box = _map_poly_to_source(
            [[-50, -50], [500, -50], [500, 500], [-50, 500]], region, (200, 200)
        )
        self.assertEqual(box, (0.0, 0.0, 200.0, 200.0))

    def test_scaled_region_maps_back(self):
        # processed image is half the source size -> scale 2x.
        region = PreprocessedRegion(
            image=solid((100, 100)), steps=("resize",), offset=(10.0, 20.0),
            scale=(2.0, 2.0),
        )
        box = _map_poly_to_source(
            [[10, 10], [50, 10], [50, 40], [10, 40]], region, (400, 400)
        )
        self.assertEqual(box, (30.0, 40.0, 110.0, 100.0))


class SettingsTests(SimpleTestCase):
    def test_languages_come_from_settings_when_not_given(self):
        with override_settings(OCR_LANGUAGES=["fr", "en"]):
            adapter = EasyOcrAdapter(reader_factory=lambda langs: FakeReader())
            self.assertEqual(adapter.languages, ("fr", "en"))


if __name__ == "__main__":
    unittest.main()
