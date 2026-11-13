"""Phase 6: tabular schema, RF pipeline mechanics and honest refusals.

Proves the ground-truth schema, the shared encoder, the source-event
group split and the pure-python metrics without any claim of real-world
accuracy; the fixture rows below are synthetic TEST DATA used only to
exercise pipeline mechanics (they are never presented as model results).
Refusal paths (missing CSV, invalid labels, insufficient rows, single
source event, not_trained evaluation) are asserted end-to-end.
"""
from __future__ import annotations

import contextlib
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_DIR.parent
sys.path.insert(0, str(ML_DIR / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "backend"))

from ai import tabular_schema as schema  # noqa: E402
import eval_rf  # noqa: E402
import train_rf  # noqa: E402
import validate_labels  # noqa: E402

CONFIG = str(ML_DIR / "configs" / "rf_baseline.yaml")
TEMPLATE = ML_DIR / "templates" / "rf_ground_truth_template.csv"

POLYMERS = ("PET", "HDPE", "PP", "PS")
CONTAMINATION = ("none", "low", "medium", "high")
COLOURS = ("clear", "black", "blue")


def _label_for(contamination: str, mixed: str) -> str:
    """Learnable target used ONLY by the synthetic test fixture."""
    if contamination == "high":
        return "not_accepted"
    if mixed == "yes" or contamination == "medium":
        return "requires_sorting"
    return "accepted"


def build_fixture(path: Path, rows: int = 100, events: int = 6) -> None:
    """Write a valid synthetic ground-truth CSV (mechanics testing)."""
    rng = random.Random(7)
    header = ",".join(schema.REQUIRED_COLUMNS)
    lines = [header]
    per_event = -(-rows // events)  # ceil: exact `rows` written
    for written in range(rows):
        event = written // per_event
        index = written % per_event
        contamination = rng.choice(CONTAMINATION)
        mixed = rng.choice(("no", "yes"))
        weight_source = rng.choice(schema.WEIGHT_SOURCES)
        weight = (
            "" if weight_source == "unknown" and index % 3 == 0
            else f"{rng.uniform(5, 900):.1f}"
        )
        if weight_source in ("user_entered", "scale_measured") and not weight:
            weight = "50.0"
        plant = "plant-1" if index % 4 else ""
        lines.append(
            ",".join(
                [
                    f"S{written:04d}",
                    f"event-{event:02d}",
                    rng.choice(POLYMERS),
                    weight,
                    weight_source,
                    rng.choice(COLOURS),
                    contamination,
                    rng.choice(("intact", "damaged")),
                    rng.choice(POLYMERS + ("OTHER",)),
                    rng.choice(("ocr", "label", "manual")),
                    mixed,
                    rng.choice(("yes", "no", "unknown")),
                    plant,
                    _label_for(contamination, mixed),
                    "ldv-fixture-1",
                    "fixture-reviewer",
                    "2026-11-13",
                ]
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_main(module, argv: list[str]) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = module.main(argv)
    return code, buffer.getvalue()


class SchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.csv = self.tmp / "labels.csv"
        build_fixture(self.csv)

    def _header_rows(self):
        return schema.read_csv(self.csv)

    def _mutated(self, mutate) -> list[str]:
        header, rows = self._header_rows()
        mutate(rows[0])
        return schema.validate_rows(header, rows)

    # --- schema identity ----------------------------------------------
    def test_required_columns_match_guide_section_4_plus_split_key(self):
        self.assertEqual(
            schema.REQUIRED_COLUMNS,
            (
                "sample_id",
                "source_event",
                "polymer_type_confirmed",
                "weight_g",
                "weight_source",
                "colour",
                "contamination_level",
                "condition",
                "resin_code",
                "resin_code_evidence",
                "mixed_material",
                "local_collection_acceptance",
                "plant_id",
                "suitability_label",
                "label_definition_version",
                "reviewer",
                "review_date",
            ),
        )

    def test_template_header_is_header_only_and_matches_schema(self):
        header, rows = schema.read_csv(TEMPLATE)
        self.assertEqual(header, list(schema.REQUIRED_COLUMNS))
        self.assertEqual(rows, [], "template must contain no example rows")

    # --- validation ----------------------------------------------------
    def test_valid_fixture_passes(self):
        header, rows = self._header_rows()
        self.assertEqual(schema.validate_rows(header, rows), [])
        summary = schema.summarize(rows)
        self.assertTrue(summary["sufficient_for_training"])
        self.assertEqual(
            set(summary["class_distribution"]), set(schema.TARGET_CLASSES)
        )

    def test_missing_column_is_reported_with_template_pointer(self):
        header, _ = self._header_rows()
        errors = schema.validate_rows(
            [c for c in header if c != "suitability_label"], [{}]
        )
        self.assertTrue(any("suitability_label" in e for e in errors))
        self.assertTrue(any("rf_ground_truth_template" in e for e in errors))

    def test_header_only_csv_is_an_error(self):
        header, _ = self._header_rows()
        errors = schema.validate_rows(header, [])
        self.assertTrue(any("zero data rows" in e for e in errors))

    def test_bad_target_is_rejected(self):
        errors = self._mutated(lambda row: row.update(suitability_label="maybe"))
        self.assertTrue(any("not one of" in e for e in errors))

    def test_duplicate_sample_id_is_rejected(self):
        header, rows = self._header_rows()
        rows[1]["sample_id"] = rows[0]["sample_id"]
        errors = schema.validate_rows(header, rows)
        self.assertTrue(any("duplicate sample_id" in e for e in errors))

    def test_empty_source_event_is_rejected(self):
        errors = self._mutated(lambda row: row.update(source_event="  "))
        self.assertTrue(any("source_event is empty" in e for e in errors))

    def test_bad_weight_source_is_rejected(self):
        errors = self._mutated(lambda row: row.update(weight_source="guessed"))
        self.assertTrue(any("weight_source" in e for e in errors))

    def test_negative_weight_is_rejected(self):
        errors = self._mutated(
            lambda row: row.update(weight_g="-3", weight_source="scale_measured")
        )
        self.assertTrue(any("negative" in e for e in errors))

    def test_measured_weight_requires_a_value(self):
        errors = self._mutated(
            lambda row: row.update(weight_g="", weight_source="scale_measured")
        )
        self.assertTrue(any("requires a weight_g value" in e for e in errors))

    def test_empty_feature_cell_is_rejected(self):
        errors = self._mutated(lambda row: row.update(colour=""))
        self.assertTrue(any("colour is empty" in e for e in errors))

    def test_empty_plant_id_is_allowed(self):
        header, rows = self._header_rows()
        rows[0]["plant_id"] = ""
        self.assertEqual(schema.validate_rows(header, rows), [])

    def test_bad_review_date_is_rejected(self):
        errors = self._mutated(lambda row: row.update(review_date="13/11/2026"))
        self.assertTrue(any("not ISO YYYY-MM-DD" in e for e in errors))

    def test_missing_reviewer_is_rejected(self):
        errors = self._mutated(lambda row: row.update(reviewer=""))
        self.assertTrue(any("reviewer is empty" in e for e in errors))

    def test_summarize_reports_insufficient_below_gate(self):
        small = self.tmp / "small.csv"
        build_fixture(small, rows=10, events=2)
        summary = schema.summarize(schema.load_rows(small))
        self.assertFalse(summary["sufficient_for_training"])
        self.assertEqual(summary["min_training_rows"], 50)


class EncoderSplitMetricsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.csv = self.tmp / "labels.csv"
        build_fixture(self.csv)
        self.rows = schema.load_rows(self.csv)

    # --- encoder -------------------------------------------------------
    def test_fit_encoder_is_deterministic_and_ordered(self):
        first = json.dumps(schema.fit_encoder(self.rows), sort_keys=True)
        second = json.dumps(schema.fit_encoder(self.rows), sort_keys=True)
        self.assertEqual(first, second)
        encoder = schema.fit_encoder(self.rows)
        names = schema.feature_names(encoder)
        self.assertEqual(names, encoder["feature_order"])
        self.assertIn("weight_g", names)
        self.assertIn("colour=clear", names)
        # Feature columns are one-hot expanded; identifiers are not.
        self.assertFalse(any(name.startswith("sample_id") for name in names))
        self.assertFalse(any(name.startswith("reviewer") for name in names))

    def test_unseen_category_encodes_to_all_zero(self):
        encoder = schema.fit_encoder(self.rows[:10])
        row = dict(self.rows[0])
        row["colour"] = "mauve-not-in-vocabulary"
        matrix = schema.encode_rows([row], encoder)
        names = encoder["feature_order"]
        colour_flags = [
            matrix[0][i] for i, n in enumerate(names) if n.startswith("colour=")
        ]
        self.assertEqual(colour_flags, [0.0] * len(colour_flags))

    def test_missing_numeric_is_imputed_with_training_median(self):
        encoder = schema.fit_encoder(self.rows)
        row = dict(self.rows[0])
        row["weight_g"] = ""
        matrix = schema.encode_rows([row], encoder)
        index = encoder["feature_order"].index("weight_g")
        self.assertEqual(matrix[0][index], encoder["numeric"]["weight_g"])

    def test_encode_width_matches_feature_order(self):
        encoder = schema.fit_encoder(self.rows)
        matrix = schema.encode_rows(self.rows[:5], encoder)
        self.assertEqual(
            {len(vector) for vector in matrix}, {len(encoder["feature_order"])}
        )

    # --- group split ---------------------------------------------------
    def test_split_keeps_whole_source_events_together(self):
        train, test = schema.split_by_source_event(self.rows, 0.2, seed=42)
        train_events = {row["source_event"] for row in train}
        test_events = {row["source_event"] for row in test}
        self.assertFalse(train_events & test_events, "event leakage")
        self.assertEqual(len(train) + len(test), len(self.rows))
        self.assertGreaterEqual(len(test), 0.2 * len(self.rows))
        self.assertTrue(train and test)

    def test_split_is_deterministic_for_a_seed(self):
        a = schema.split_by_source_event(self.rows, 0.2, seed=42)
        b = schema.split_by_source_event(self.rows, 0.2, seed=42)
        self.assertEqual(
            [r["sample_id"] for r in a[0]], [r["sample_id"] for r in b[0]]
        )

    def test_single_source_event_cannot_split(self):
        with self.assertRaises(ValueError):
            schema.split_by_source_event(self.rows[:1], 0.2, seed=42)

    def test_bad_fraction_is_rejected(self):
        with self.assertRaises(ValueError):
            schema.split_by_source_event(self.rows, 0.0, seed=42)

    # --- metrics (hand-checked small examples) -------------------------
    def test_accuracy_and_per_class_metrics(self):
        y_true = ["accepted", "accepted", "not_accepted", "not_accepted"]
        y_pred = ["accepted", "not_accepted", "not_accepted", "not_accepted"]
        self.assertAlmostEqual(schema.accuracy(y_true, y_pred), 0.75)
        report = schema.per_class_prf(y_true, y_pred)
        # not_accepted: tp=2 fp=1 fn=0 -> p=2/3, r=1.0
        self.assertAlmostEqual(report["not_accepted"]["precision"], 2 / 3)
        self.assertAlmostEqual(report["not_accepted"]["recall"], 1.0)
        self.assertAlmostEqual(report["not_accepted"]["f1"], 0.8)
        # accepted: tp=1 fp=0 fn=1 -> p=1.0, r=0.5
        self.assertAlmostEqual(report["accepted"]["precision"], 1.0)
        self.assertAlmostEqual(report["accepted"]["recall"], 0.5)
        # requires_sorting never predicted -> all zeros, no division blow-up
        self.assertEqual(report["requires_sorting"]["f1"], 0.0)

    def test_confusion_matrix_counts(self):
        matrix = schema.confusion_matrix(
            ["accepted", "accepted"], ["accepted", "not_accepted"]
        )
        self.assertEqual(matrix["accepted"]["accepted"], 1)
        self.assertEqual(matrix["accepted"]["not_accepted"], 1)

    def test_majority_class_prefers_target_order_on_ties(self):
        rows = [
            {"suitability_label": "accepted"},
            {"suitability_label": "accepted"},
            {"suitability_label": "requires_sorting"},
            {"suitability_label": "requires_sorting"},
            {"suitability_label": "not_accepted"},
        ]
        self.assertEqual(schema.majority_class(rows), "accepted")

    def test_accuracy_rejects_mismatched_lengths(self):
        with self.assertRaises(ValueError):
            schema.accuracy(["accepted"], [])


class ValidateLabelsScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_missing_csv_exits_2_with_guide_pointer(self):
        code, out = run_main(validate_labels, [str(self.tmp / "nope.csv")])
        self.assertEqual(code, validate_labels.EXIT_NO_CSV)
        self.assertIn("no CSV found", out)
        self.assertIn("DATASET_ANNOTATION_GUIDE", out)

    def test_valid_fixture_exits_0(self):
        csv = self.tmp / "ok.csv"
        build_fixture(csv)
        code, out = run_main(validate_labels, [str(csv)])
        self.assertEqual(code, validate_labels.EXIT_OK)
        self.assertIn("CSV VALID", out)
        self.assertIn("sufficient_for_training", out)

    def test_invalid_fixture_exits_1_with_errors(self):
        csv = self.tmp / "bad.csv"
        build_fixture(csv)
        text = csv.read_text(encoding="utf-8").replace(
            "not_accepted", "yes-please", 1
        )
        csv.write_text(text, encoding="utf-8")
        code, out = run_main(validate_labels, [str(csv)])
        self.assertEqual(code, validate_labels.EXIT_ERRORS)
        self.assertIn("ERROR:", out)
        self.assertIn("CSV INVALID", out)

    def test_json_report_is_written(self):
        csv = self.tmp / "ok.csv"
        build_fixture(csv)
        out_json = self.tmp / "report.json"
        code, _ = run_main(validate_labels, [str(csv), "--json", str(out_json)])
        self.assertEqual(code, validate_labels.EXIT_OK)
        report = json.loads(out_json.read_text(encoding="utf-8"))
        self.assertTrue(report["ok"])
        self.assertGreater(report["summary"]["rows"], 0)


class TrainEvalScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.csv = self.tmp / "labels.csv"
        build_fixture(self.csv)
        self.out = self.tmp / "artifacts"

    # --- refusals ------------------------------------------------------
    def test_missing_csv_exits_2_with_guide_pointer(self):
        code, out = run_main(
            train_rf, ["--csv", str(self.tmp / "nope.csv"), "--config", CONFIG]
        )
        self.assertEqual(code, train_rf.EXIT_NO_CSV)
        self.assertIn("no CSV found", out)
        self.assertIn("DATASET_ANNOTATION_GUIDE", out)

    def test_invalid_csv_exits_1_and_refuses_training(self):
        bad = self.tmp / "bad.csv"
        build_fixture(bad)
        bad.write_text(
            bad.read_text(encoding="utf-8").replace(
                "ldv-fixture-1", "", 1
            ),
            encoding="utf-8",
        )
        code, out = run_main(
            train_rf, ["--csv", str(bad), "--config", CONFIG, "--out", str(self.out)]
        )
        self.assertEqual(code, train_rf.EXIT_ERROR)
        self.assertIn("training refused", out)
        self.assertFalse(self.out.exists(), "no artifact on refusal")

    def test_insufficient_rows_exit_3_without_training(self):
        small = self.tmp / "small.csv"
        build_fixture(small, rows=10, events=2)
        code, out = run_main(
            train_rf, ["--csv", str(small), "--config", CONFIG, "--out", str(self.out)]
        )
        self.assertEqual(code, train_rf.EXIT_INSUFFICIENT)
        self.assertIn("insufficient_data", out)
        self.assertIn("no model trained", out)
        self.assertFalse(self.out.exists())

    def test_single_source_event_exits_1(self):
        solo = self.tmp / "solo.csv"
        build_fixture(solo, rows=60, events=1)
        code, out = run_main(
            train_rf, ["--csv", str(solo), "--config", CONFIG, "--out", str(self.out)]
        )
        self.assertEqual(code, train_rf.EXIT_ERROR)
        self.assertIn("source_event", out)

    def test_dry_run_passes_without_writing_artifacts(self):
        code, out = run_main(
            train_rf,
            ["--csv", str(self.csv), "--config", CONFIG,
             "--out", str(self.out), "--dry-run"],
        )
        self.assertEqual(code, train_rf.EXIT_OK)
        self.assertIn("nothing trained", out)
        self.assertIn("scikit-learn available", out)
        self.assertFalse(self.out.exists())

    # --- real mechanics (synthetic fixture data only) -------------------
    def test_train_writes_artifacts_and_metadata(self):
        code, out = run_main(
            train_rf, ["--csv", str(self.csv), "--config", CONFIG,
                       "--out", str(self.out)]
        )
        self.assertEqual(code, train_rf.EXIT_OK, out)
        for name in ("model.joblib", "encoder.json", "run_metadata.json"):
            self.assertTrue((self.out / name).is_file(), name)
        metadata = json.loads(
            (self.out / "run_metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["status"], "trained")
        self.assertEqual(metadata["training_rows"] + metadata["test_rows"], 100)
        self.assertGreaterEqual(metadata["training_rows"], 50)
        self.assertIn("rf=", metadata["model_version"])
        self.assertIn("accuracy", metadata["test_metrics"])
        self.assertIn("NOT a claim", metadata["metrics_scope"])
        self.assertTrue(metadata["csv_sha256"])

    def test_training_is_deterministic_for_a_seed(self):
        run_main(train_rf, ["--csv", str(self.csv), "--config", CONFIG,
                            "--out", str(self.out)])
        first = json.loads(
            (self.out / "run_metadata.json").read_text(encoding="utf-8")
        )["test_metrics"]
        run_main(train_rf, ["--csv", str(self.csv), "--config", CONFIG,
                            "--out", str(self.out)])
        second = json.loads(
            (self.out / "run_metadata.json").read_text(encoding="utf-8")
        )["test_metrics"]
        self.assertEqual(first, second)

    def test_eval_without_artifacts_reports_not_trained(self):
        code, out = run_main(
            eval_rf,
            ["--csv", str(self.csv), "--model", str(self.tmp / "empty")],
        )
        self.assertEqual(code, eval_rf.EXIT_NOT_TRAINED)
        self.assertIn("status: not_trained", out)
        self.assertNotIn("accuracy:", out)  # no invented numbers

    def test_eval_after_training_reports_real_metrics(self):
        run_main(train_rf, ["--csv", str(self.csv), "--config", CONFIG,
                            "--out", str(self.out)])
        report_path = self.tmp / "eval.json"
        code, out = run_main(
            eval_rf,
            ["--csv", str(self.csv), "--model", str(self.out),
             "--json", str(report_path)],
        )
        self.assertEqual(code, eval_rf.EXIT_OK, out)
        self.assertIn("accuracy:", out)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "evaluated")
        self.assertIn("not a claim of real-world accuracy", report["note"])
        self.assertIn("per_class", report["metrics"])

    def test_eval_on_too_few_rows_exits_3(self):
        run_main(train_rf, ["--csv", str(self.csv), "--config", CONFIG,
                            "--out", str(self.out)])
        tiny = self.tmp / "tiny.csv"
        build_fixture(tiny, rows=8, events=2)
        code, out = run_main(
            eval_rf, ["--csv", str(tiny), "--model", str(self.out)]
        )
        self.assertEqual(code, eval_rf.EXIT_TOO_SMALL)
        self.assertIn("insufficient_data", out)


if __name__ == "__main__":
    unittest.main()
