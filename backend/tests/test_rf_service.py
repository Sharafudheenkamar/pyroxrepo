"""Phase 6: RandomForestAdapter statuses + honest rule fallback.

Artifact paths are isolated per test (``RF_ARTIFACT_DIR`` override) so
nothing here can ever pick up a real artifact. The "ready" path trains
a tiny scikit-learn forest on synthetic fixture rows purely to prove the
serving plumbing; it is NOT presented as a PyroX model or accuracy
claim. With no artifact the adapter must report ``not_trained`` and
serve only the clearly labelled rule-derived assessment.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import joblib
from django.test import override_settings

from ai.rf_adapter import DISCLAIMER, RandomForestAdapter


class RuleFallbackTests(unittest.TestCase):
    """no artifact -> not_trained + rule_derived verdicts."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.adapter = RandomForestAdapter(artifact_dir=self.tmp)

    def assess(self, **features):
        return self.adapter.assess(features)

    def test_status_is_not_trained_without_artifacts(self):
        status = self.adapter.status()
        self.assertEqual(status["status"], "not_trained")
        self.assertIn("rule_derived", status["detail"])
        self.assertEqual(status["target"], "suitability_label")
        self.assertEqual(
            status["target_classes"],
            ["accepted", "requires_sorting", "not_accepted"],
        )
        self.assertIsNone(status["model_version"])

    def test_rule_assessment_is_labelled_rule_derived(self):
        result = self.assess(
            polymer_type_confirmed="PET",
            contamination_level="low",
            mixed_material="no",
        )
        self.assertEqual(result["model_status"], "not_trained")
        self.assertEqual(result["suitability_label"], "accepted")
        self.assertEqual(result["provenance"], "rule_derived")
        self.assertEqual(result["rules_version"], "rf-rules-v1")
        self.assertIsNone(result["probability"])  # never a fake confidence
        self.assertFalse(result["needs_human_review"])
        self.assertEqual(result["disclaimer"], DISCLAIMER)

    def test_high_contamination_is_not_accepted(self):
        result = self.assess(
            polymer_type_confirmed="HDPE",
            contamination_level="high",
            mixed_material="no",
        )
        self.assertEqual(result["suitability_label"], "not_accepted")
        self.assertEqual(result["provenance"], "rule_derived")

    def test_mixed_material_requires_sorting(self):
        result = self.assess(
            polymer_type_confirmed="PP",
            contamination_level="none",
            mixed_material="yes",
        )
        self.assertEqual(result["suitability_label"], "requires_sorting")
        self.assertIn("separated", result["reason"])

    def test_non_plastic_polymer_is_not_accepted(self):
        result = self.assess(
            polymer_type_confirmed="glass",
            contamination_level="low",
            mixed_material="no",
        )
        self.assertEqual(result["suitability_label"], "not_accepted")

    def test_medium_contamination_requires_sorting(self):
        result = self.assess(
            polymer_type_confirmed="PET",
            contamination_level="medium",
            mixed_material="no",
        )
        self.assertEqual(result["suitability_label"], "requires_sorting")

    def test_unknown_polymer_returns_null_with_human_review(self):
        result = self.assess(
            polymer_type_confirmed="unknown",
            contamination_level="low",
            mixed_material="no",
        )
        self.assertIsNone(result["suitability_label"])
        self.assertTrue(result["needs_human_review"])
        self.assertIn("insufficient_input", result["reason"])

    def test_missing_contamination_returns_null(self):
        result = self.assess(polymer_type_confirmed="PET")
        self.assertIsNone(result["suitability_label"])
        self.assertTrue(result["needs_human_review"])
        self.assertIn("contamination_level missing", result["reason"])

    def test_unrecognised_contamination_never_defaults_to_accepted(self):
        result = self.assess(
            polymer_type_confirmed="PET",
            contamination_level="slightly-murky",
            mixed_material="no",
        )
        self.assertIsNone(result["suitability_label"])
        self.assertTrue(result["needs_human_review"])
        self.assertIn("unrecognized", result["reason"])


class ArtifactGateTests(unittest.TestCase):
    """Belt-and-braces: artifacts that violate the data gate are refused."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _write_artifacts(self, training_rows: int, model_object=None):
        (self.tmp / "run_metadata.json").write_text(
            json.dumps(
                {
                    "status": "trained",
                    "training_rows": training_rows,
                    "model_version": f"rf=test|rows={training_rows}",
                    "trained_at": "2026-11-13T00:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        joblib.dump(
            model_object if model_object is not None else {"dummy": True},
            self.tmp / "model.joblib",
        )
        (self.tmp / "encoder.json").write_text(
            json.dumps({"version": "rf-encoder-v1", "numeric": {},
                        "categorical": {}}),
            encoding="utf-8",
        )

    def test_under_trained_artifact_reports_insufficient_data(self):
        self._write_artifacts(training_rows=10)
        adapter = RandomForestAdapter(artifact_dir=self.tmp)
        status = adapter.status()
        self.assertEqual(status["status"], "insufficient_data")
        self.assertEqual(status["training_rows"], 10)
        # ...and the model is never served: rules take over.
        result = adapter.assess(
            {
                "polymer_type_confirmed": "PET",
                "contamination_level": "low",
                "mixed_material": "no",
            }
        )
        self.assertEqual(result["provenance"], "rule_derived")
        self.assertEqual(result["model_status"], "insufficient_data")

    def test_corrupt_artifact_reports_not_configured(self):
        (self.tmp / "run_metadata.json").write_text(
            json.dumps({"status": "trained", "training_rows": 60}),
            encoding="utf-8",
        )
        (self.tmp / "model.joblib").write_bytes(b"not a pickle")
        (self.tmp / "encoder.json").write_text("{}", encoding="utf-8")
        adapter = RandomForestAdapter(artifact_dir=self.tmp)
        status = adapter.status()
        self.assertEqual(status["status"], "not_configured")
        self.assertIn("failed to load", status["detail"])


class ModelPathTests(unittest.TestCase):
    """ready -> real predict_proba plumbing (synthetic fixture only)."""

    def setUp(self) -> None:
        from ai import tabular_schema as schema

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

        # Small synthetic training set with a learnable rule.
        rows = []
        for index in range(60):
            contamination = ("low", "high")[index % 2]
            rows.append(
                {
                    "polymer_type_confirmed": "PET" if index % 3 else "HDPE",
                    "weight_g": str(10 + index),
                    "weight_source": "scale_measured",
                    "colour": "clear",
                    "contamination_level": contamination,
                    "condition": "intact",
                    "resin_code": "PET",
                    "resin_code_evidence": "ocr",
                    "mixed_material": "no",
                    "local_collection_acceptance": "yes",
                    "plant_id": "plant-1",
                    "suitability_label": (
                        "not_accepted" if contamination == "high" else "accepted"
                    ),
                }
            )
        from sklearn.ensemble import RandomForestClassifier

        encoder = schema.fit_encoder(rows)
        model = RandomForestClassifier(
            n_estimators=20, random_state=42, n_jobs=1
        )
        model.fit(
            schema.encode_rows(rows, encoder), schema.target_vector(rows)
        )
        joblib.dump(model, self.tmp / "model.joblib")
        (self.tmp / "encoder.json").write_text(
            json.dumps(encoder), encoding="utf-8"
        )
        (self.tmp / "run_metadata.json").write_text(
            json.dumps(
                {
                    "status": "trained",
                    "training_rows": 60,
                    "model_version": "rf=fixture-only|rows=60",
                    "trained_at": "2026-11-13T00:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        self.adapter = RandomForestAdapter(artifact_dir=self.tmp)

    def test_status_is_ready_with_sufficient_artifact(self):
        status = self.adapter.status()
        self.assertEqual(status["status"], "ready")
        self.assertEqual(status["training_rows"], 60)
        self.assertTrue(status["model_version"].startswith("rf="))

    def test_assess_returns_model_prediction_with_uncalibrated_probability(
        self,
    ):
        result = self.adapter.assess(
            {
                "polymer_type_confirmed": "PET",
                "weight_g": "120.0",
                "weight_source": "scale_measured",
                "colour": "clear",
                "contamination_level": "low",
                "condition": "intact",
                "resin_code": "PET",
                "resin_code_evidence": "ocr",
                "mixed_material": "no",
                "local_collection_acceptance": "yes",
                "plant_id": "plant-1",
            }
        )
        self.assertEqual(result["model_status"], "ready")
        self.assertEqual(result["provenance"], "model_predicted")
        self.assertIn(
            result["suitability_label"], ["accepted", "requires_sorting",
                                          "not_accepted"]
        )
        self.assertIsNotNone(result["probability"])
        self.assertGreaterEqual(result["probability"], 0.0)
        self.assertLessEqual(result["probability"], 1.0)
        self.assertEqual(
            result["probability_label"], "uncalibrated model probability"
        )
        self.assertIsNone(result["rules_version"])  # model path: no rules
        # Class probabilities sum to ~1 (real predict_proba output).
        self.assertAlmostEqual(
            sum(result["class_probabilities"].values()), 1.0, places=5
        )


class SettingsIntegrationTests(unittest.TestCase):
    """RF_* settings flow into the adapter (standalone-safe readers)."""

    def test_artifact_dir_setting_is_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(
                RF_ARTIFACT_DIR=tmp, RF_MIN_TRAINING_ROWS=7,
                RF_RULES_VERSION="rf-rules-test",
            ):
                adapter = RandomForestAdapter()
                self.assertEqual(adapter.artifact_dir, Path(tmp))
                self.assertEqual(adapter.min_training_rows, 7)
                self.assertEqual(adapter.rules_version, "rf-rules-test")
                self.assertEqual(adapter.status()["status"], "not_trained")
                self.assertEqual(adapter.status()["min_training_rows"], 7)

    def test_default_rules_version_without_override(self):
        adapter = RandomForestAdapter(artifact_dir=Path("/nonexistent"))
        self.assertEqual(adapter.rules_version, "rf-rules-v1")
        self.assertEqual(adapter.min_training_rows, 50)


if __name__ == "__main__":
    unittest.main()
