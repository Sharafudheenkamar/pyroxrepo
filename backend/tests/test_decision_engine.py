"""Phase 5: resin normalization, OCR preprocessing, hybrid rule engine.

Pure unit tests (no Django DB): adapters are represented by their
typed result objects, exactly the contract the service layer uses.
"""
from __future__ import annotations

import unittest

from PIL import Image

from ai import (
    Detection,
    DetectionResult,
    HybridDecisionService,
    ModelStatus,
    OcrObservation,
    OcrResult,
)
from ai.decision import HEURISTIC_SCORE_LABEL, normalize_polymer_label
from ai.preprocess import MAX_SIDE, MIN_SIDE, preprocess_for_ocr, resize_for_ocr
from ai.resin_codes import find_resin_matches, normalize_declared_resin

BOTTLE = "plastic_bottle"
NON_PLASTIC = "non_plastic_unknown"


def detection(label=BOTTLE, conf=0.9, class_id=0, bbox=(10.0, 10.0, 110.0, 210.0)):
    return Detection(
        class_id=class_id, label=label, confidence=conf, bbox_xyxy=bbox
    )


def yolo_of(*dets, status=ModelStatus.READY, version="best.pt@abc123"):
    return DetectionResult(
        status=status, detections=tuple(dets), model_version=version
    )


def ocr_of(*lines, status=ModelStatus.READY, version="easyocr==1.7.2"):
    observations = tuple(
        OcrObservation(
            raw_text=text,
            confidence=conf,
            crop_ref_xyxy=None,
            line_index=index,
        )
        for index, (text, conf) in enumerate(lines)
    )
    return OcrResult(status=status, observations=observations, model_version=version)


def service(threshold=0.5):
    return HybridDecisionService(
        threshold=threshold, threshold_version="test-v1", rules_version="rules-test"
    )


class ResinCodeTests(unittest.TestCase):
    def test_letter_codes(self):
        for text, code in [
            ("PET", "PET"),
            ("PETE", "PET"),
            ("HDPE", "HDPE"),
            ("PVC", "PVC"),
            ("LDPE", "LDPE"),
            ("PP", "PP"),
            ("PS", "PS"),
        ]:
            matches = find_resin_matches(text)
            self.assertEqual(matches[0].resin_code, code, text)

    def test_word_names_match(self):
        for text, code in [
            ("polypropylene", "PP"),
            ("POLYSTYRENE", "PS"),
            ("Polyvinyl Chloride", "PVC"),
            ("polyethylene terephthalate", "PET"),
        ]:
            matches = find_resin_matches(text)
            self.assertTrue(matches, text)
            self.assertEqual(matches[0].resin_code, code, text)

    def test_app_is_not_pp(self):
        self.assertEqual(find_resin_matches("APP"), [])

    def test_separated_pp_forms(self):
        for text in ("P.P", "P-P", "P P"):
            matches = find_resin_matches(text)
            self.assertTrue(matches, text)
            self.assertEqual(matches[0].resin_code, "PP", text)

    def test_bare_digit_is_not_evidence(self):
        self.assertEqual(find_resin_matches("7"), [])
        self.assertEqual(find_resin_matches("item 3"), [])

    def test_seven_other_matches(self):
        matches = find_resin_matches("7 OTHER")
        self.assertEqual(matches[0].resin_code, "OTHER")
        self.assertEqual(matches[0].match_kind, "digit")

    def test_raw_text_is_never_modified(self):
        raw = "pet bottle, code 1"
        match = find_resin_matches(raw)[0]
        self.assertEqual(match.raw_text, raw)
        self.assertEqual(match.resin_code, "PET")

    def test_alias_recorded_as_note(self):
        match = find_resin_matches("PETE")[0]
        self.assertEqual(match.resin_code, "PET")
        self.assertIn("normalized PETE -> PET", match.notes)

    def test_disagreeing_digit_recorded_not_silently_dropped(self):
        match = find_resin_matches("PET 5")[0]
        self.assertEqual(match.resin_code, "PET")
        self.assertTrue(any("disagrees" in note for note in match.notes))

    def test_corroborating_digit_keeps_clean(self):
        match = find_resin_matches("PET 1")[0]
        self.assertEqual(match.resin_number, 1)
        self.assertFalse(any("disagrees" in note for note in match.notes))

    def test_declared_resin_normalization(self):
        self.assertEqual(normalize_declared_resin("hdpe"), "HDPE")
        self.assertEqual(normalize_declared_resin(" PETE "), "PET")
        self.assertIsNone(normalize_declared_resin("aluminium"))
        self.assertIsNone(normalize_declared_resin(None))


class PreprocessTests(unittest.TestCase):
    def test_oversized_image_is_downscaled(self):
        image = Image.new("RGB", (4000, 300), (120, 40, 200))
        out = resize_for_ocr(image)
        self.assertLessEqual(max(out.size), MAX_SIDE)

    def test_tiny_image_is_upscaled(self):
        image = Image.new("RGB", (10, 8), (10, 10, 10))
        out = resize_for_ocr(image)
        self.assertGreaterEqual(min(out.size), MIN_SIDE)

    def test_pipeline_records_steps_and_maps_coordinates(self):
        image = Image.new("RGB", (200, 200), (90, 60, 30))
        region = preprocess_for_ocr(image, (50.0, 60.0, 150.0, 160.0))
        self.assertIn("crop", region.steps)
        # (0, 0) in processed space maps back to the crop origin.
        self.assertEqual(region.to_source(0, 0), (50.0, 60.0))

    def test_no_bbox_pipeline_covers_full_image(self):
        image = Image.new("RGB", (100, 80), (5, 5, 5))
        region = preprocess_for_ocr(image)
        self.assertEqual(region.offset, (0.0, 0.0))
        x, y = region.to_source(10, 10)
        self.assertAlmostEqual(x, 10, delta=1)
        self.assertAlmostEqual(y, 10, delta=1)

    def test_palette_mode_is_converted(self):
        image = Image.new("P", (60, 60), 3)
        region = preprocess_for_ocr(image)
        self.assertIn("convert_mode", region.steps)
        self.assertEqual(region.image.mode, "RGB")

    def test_degenerate_bbox_returns_full_image(self):
        image = Image.new("RGB", (70, 70), (1, 2, 3))
        from ai.preprocess import crop_region

        out = crop_region(image, (80.0, 80.0, 90.0, 90.0))
        self.assertEqual(out.size, image.size)


class PolymerLabelTests(unittest.TestCase):
    """The shipped YOLO weights expose numbered polymer classes."""

    def test_numbered_labels_normalize_to_resin_codes(self):
        for label, code in [
            ("1-PET", "PET"),
            ("2-HDPE", "HDPE"),
            ("3-PVC", "PVC"),
            ("4-LDPE", "LDPE"),
            ("5-PP", "PP"),
            ("6-PS", "PS"),
            ("7-OTHER", "OTHER"),
            ("other_plastic_object", "OTHER"),
        ]:
            self.assertEqual(normalize_polymer_label(label), code, label)

    def test_object_and_non_plastic_labels_are_not_polymers(self):
        for label in ("plastic_bottle", "plastic_bag_film", "non_plastic_unknown"):
            self.assertIsNone(normalize_polymer_label(label), label)

    def test_numbered_polymer_prediction_is_usable(self):
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(label="1-PET", class_id=0, conf=0.8)),
            ocr=ocr_of(),
        )
        self.assertEqual(decision.yolo_class, "1-PET")
        self.assertEqual(decision.visual_polymer_code, "PET")
        self.assertEqual(decision.predicted_category, "PET")
        self.assertEqual(decision.evidence_status, "incomplete")
        self.assertFalse(decision.is_unknown)

    def test_class_five_is_ps_not_non_plastic(self):
        """Class id 5 is 6-PS in the shipped map, never "non-plastic"."""
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(label="6-PS", class_id=5, conf=0.8)),
            ocr=ocr_of(),
        )
        self.assertEqual(decision.predicted_category, "PS")
        self.assertFalse(decision.is_unknown)

    def test_numbered_polymer_with_agreeing_ocr_is_consistent(self):
        decision = service().decide(
            yolo=yolo_of(detection(label="5-PP", class_id=4, conf=0.9)),
            ocr=ocr_of(("PP", 0.8)),
        )
        self.assertEqual(decision.predicted_category, "PP")
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertFalse(decision.is_unknown)

    def test_visual_other_uses_readable_resin_code(self):
        decision = service().decide(
            yolo=yolo_of(detection(label="7-OTHER", class_id=6, conf=0.8)),
            ocr=ocr_of(("PET", 0.9)),
        )
        self.assertEqual(decision.predicted_category, "PET")
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertFalse(decision.is_unknown)

    def test_visual_polymer_vs_ocr_conflict(self):
        decision = service().decide(
            yolo=yolo_of(detection(label="1-PET", class_id=0, conf=0.9)),
            ocr=ocr_of(("PP", 0.9)),
        )
        self.assertEqual(decision.evidence_status, "conflicting")
        self.assertTrue(decision.is_unknown)
        self.assertIn("visual PET vs OCR PP", decision.detail)

    def test_visual_polymer_vs_declared_conflict(self):
        decision = service().decide(
            yolo=yolo_of(detection(label="1-PET", class_id=0, conf=0.9)),
            ocr=ocr_of(),
            declared_resin="HDPE",
        )
        self.assertEqual(decision.evidence_status, "conflicting")
        self.assertIn("visual PET vs declared HDPE", decision.detail)


class DecisionConsistentTests(unittest.TestCase):
    def test_visual_and_ocr_agree(self):
        decision = service().decide(
            yolo=yolo_of(detection(conf=0.9)),
            ocr=ocr_of(("PET bottle", 0.88)),
        )
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertEqual(decision.predicted_category, BOTTLE)
        self.assertEqual(decision.yolo_class, BOTTLE)
        self.assertAlmostEqual(decision.yolo_confidence, 0.9)
        self.assertEqual(decision.ocr_resin_code, "PET")
        self.assertEqual(decision.ocr_text, "PET bottle")
        self.assertAlmostEqual(decision.ocr_confidence, 0.88)
        self.assertFalse(decision.is_unknown)
        self.assertFalse(decision.needs_human_review)
        self.assertEqual(decision.recommendation, "accept")
        self.assertIsNone(decision.unknown_reason)

    def test_confidence_and_provenance_fields(self):
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(conf=0.9)),
            ocr=ocr_of(("PET", 0.8)),
        )
        # No calibrated method exists -> always None, never faked.
        self.assertIsNone(decision.classification_confidence)
        # Heuristic blend is labelled and kept separate from raw values.
        self.assertAlmostEqual(decision.heuristic_score, 0.6 * 0.9 + 0.4 * 0.8)
        self.assertEqual(decision.heuristic_score_label, HEURISTIC_SCORE_LABEL)
        self.assertIn("uncalibrated", decision.heuristic_score_label)
        self.assertEqual(decision.provenance["yolo"], "model_predicted")
        self.assertEqual(decision.provenance["ocr"], "model_predicted")
        self.assertEqual(decision.provenance["predicted_category"], "rule_derived")
        # Threshold + versions recorded for reproducibility (5.6).
        self.assertEqual(decision.threshold_value, 0.5)
        self.assertEqual(decision.threshold_version, "test-v1")
        self.assertEqual(decision.rules_version, "rules-test")
        self.assertTrue(decision.threshold_provisional)
        self.assertIn("yolo=best.pt@abc123", decision.model_version)

    def test_visual_plus_declared_resin_is_consistent(self):
        decision = service().decide(
            yolo=yolo_of(detection(conf=0.8)),
            ocr=ocr_of(),
            declared_resin="PETE",
        )
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertEqual(decision.ocr_resin_code, None)  # no OCR involved
        self.assertFalse(decision.is_unknown)
        self.assertEqual(decision.provenance["declared_resin"], "user_entered")


class DecisionPartialEvidenceTests(unittest.TestCase):
    def test_visual_only_is_incomplete_but_usable(self):
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(conf=0.8)), ocr=ocr_of()
        )
        self.assertEqual(decision.evidence_status, "incomplete")
        self.assertFalse(decision.is_unknown)
        self.assertFalse(decision.needs_human_review)
        # OCR absence is explicitly NOT negative evidence.
        self.assertIn("not evidence against any polymer", decision.detail)

    def test_visual_only_below_threshold_is_unknown(self):
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(conf=0.3)), ocr=ocr_of()
        )
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "low_confidence")
        self.assertTrue(decision.needs_human_review)
        self.assertEqual(decision.recommendation, "human_review")

    def test_ocr_only_keeps_code_but_category_unknown(self):
        decision = service().decide(
            yolo=yolo_of(), ocr=ocr_of(("HDPE container", 0.85))
        )
        self.assertEqual(decision.evidence_status, "incomplete")
        self.assertEqual(decision.ocr_resin_code, "HDPE")
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "missing_visual_evidence")
        self.assertEqual(decision.predicted_category, "unknown")
        self.assertTrue(decision.needs_human_review)

    def test_ocr_text_without_code_is_still_recorded(self):
        decision = service().decide(yolo=yolo_of(), ocr=ocr_of(("hello", 0.7)))
        self.assertEqual(decision.ocr_text, "hello")
        self.assertIsNone(decision.ocr_resin_code)
        self.assertTrue(decision.is_unknown)


class DecisionConflictAndUnknownTests(unittest.TestCase):
    def test_declared_vs_ocr_conflict(self):
        decision = service().decide(
            yolo=yolo_of(detection(conf=0.9)),
            ocr=ocr_of(("PET bottle", 0.8)),
            declared_resin="PP",
        )
        self.assertEqual(decision.evidence_status, "conflicting")
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "conflicting_evidence")
        self.assertTrue(decision.needs_human_review)
        self.assertEqual(decision.recommendation, "human_review")
        self.assertIn("declared PP vs OCR PET", decision.detail)

    def test_non_plastic_visual_vs_resin_marking_conflicts(self):
        decision = service().decide(
            yolo=yolo_of(
                detection(label=NON_PLASTIC, class_id=5, conf=0.85)
            ),
            ocr=ocr_of(("PET", 0.9)),
        )
        self.assertEqual(decision.evidence_status, "conflicting")
        self.assertTrue(decision.is_unknown)
        self.assertIn("non_plastic_unknown", decision.detail)

    def test_no_detection_when_models_ran_and_found_nothing(self):
        decision = service().decide(yolo=yolo_of(), ocr=ocr_of())
        self.assertEqual(decision.evidence_status, "no_detection")
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "no_evidence")
        self.assertEqual(decision.recommendation, "collect_additional_evidence")

    def test_unavailable_models_are_not_reported_as_no_detection(self):
        decision = service().decide(
            yolo=yolo_of(status=ModelStatus.NOT_CONFIGURED),
            ocr=ocr_of(status=ModelStatus.NOT_CONFIGURED),
        )
        self.assertEqual(decision.evidence_status, "incomplete")
        self.assertTrue(decision.unknown_reason.startswith("models_unavailable"))
        self.assertEqual(decision.recommendation, "manual_intake")
        self.assertIn("not a no-detection", decision.detail)
        self.assertEqual(decision.provenance["yolo"], "none")
        self.assertEqual(decision.provenance["ocr"], "none")

    def test_corroboration_rescues_low_visual_confidence(self):
        # Visual alone (0.4 < 0.5) would be unknown, but agreeing OCR
        # at/above the threshold corroborates it -- and 5.6 still
        # requires *some* source at or above the threshold.
        decision = service(threshold=0.5).decide(
            yolo=yolo_of(detection(conf=0.4)), ocr=ocr_of(("PET", 0.7))
        )
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertFalse(decision.is_unknown)

    def test_weak_agreeing_sources_are_still_unknown(self):
        decision = service(threshold=0.9).decide(
            yolo=yolo_of(detection(conf=0.4)), ocr=ocr_of(("PET", 0.7))
        )
        self.assertEqual(decision.evidence_status, "consistent")
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "low_confidence")

    def test_no_evidence_at_all_is_unknown(self):
        decision = service().decide(yolo=None, ocr=None)
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.evidence_status, "incomplete")
        self.assertTrue(decision.unknown_reason.startswith("models_unavailable"))


class ManualReviewTests(unittest.TestCase):
    def test_manual_confirmation_wins(self):
        decision = service().decide(
            yolo=yolo_of(detection(conf=0.4)),
            ocr=ocr_of(("PET", 0.6)),
            manual_category="plastic_container",
            manual_resin="PET",
        )
        self.assertEqual(decision.evidence_status, "manual_review")
        self.assertEqual(decision.predicted_category, "plastic_container")
        self.assertEqual(decision.manual_resin_code, "PET")
        self.assertFalse(decision.is_unknown)
        self.assertFalse(decision.needs_human_review)
        self.assertEqual(decision.recommendation, "confirmed")
        self.assertEqual(
            decision.provenance["predicted_category"], "human_confirmed"
        )

    def test_manual_resin_never_overwrites_ocr_evidence(self):
        decision = service().decide(
            yolo=yolo_of(detection(conf=0.4)),
            ocr=ocr_of(("PP label", 0.6)),
            manual_category="plastic_container",
            manual_resin="PET",
        )
        self.assertEqual(decision.ocr_resin_code, "PP")  # OCR's own reading
        self.assertEqual(decision.manual_resin_code, "PET")  # human's own

    def test_manual_without_category_is_still_unknown(self):
        decision = service().decide(
            yolo=None, ocr=None, manual_resin="PET"
        )
        self.assertEqual(decision.evidence_status, "manual_review")
        self.assertTrue(decision.is_unknown)
        self.assertEqual(decision.unknown_reason, "manual_category_missing")


class DecisionSerializationTests(unittest.TestCase):
    def test_to_dict_is_json_safe_and_has_all_55_fields(self):
        import json

        decision = service().decide(
            yolo=yolo_of(detection(conf=0.9)),
            ocr=ocr_of(("PET bottle", 0.88)),
        )
        payload = decision.to_dict()
        json.dumps(payload)  # must not raise
        required = [
            "predicted_category",
            "yolo_class",
            "yolo_confidence",
            "ocr_text",
            "ocr_resin_code",
            "ocr_confidence",
            "evidence_status",
            "classification_confidence",
            "is_unknown",
            "unknown_reason",
            "model_version",
            "recommendation",
            "needs_human_review",
        ]
        for field in required:
            self.assertIn(field, payload, field)


if __name__ == "__main__":
    unittest.main()
