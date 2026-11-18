"""Phase 4: train_yolo.py / eval_yolo.py refusal and dry-run paths.

These prove the honesty rules end-to-end without ultralytics installed:
training refuses missing/invalid datasets, ``--dry-run`` never trains,
and evaluation reports ``not_trained`` instead of inventing metrics.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR / "scripts"))

import eval_yolo  # noqa: E402
import train_yolo  # noqa: E402
from test_validate_dataset import build_valid  # noqa: E402


def run_main(module, argv: list[str]) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = module.main(argv)
    return code, buffer.getvalue()


class TrainRefusalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.config = str(ML_DIR / "configs" / "yolo_baseline.yaml")

    def test_missing_dataset_exits_2_with_guide_pointer(self):
        code, out = run_main(
            train_yolo,
            ["--config", self.config, "--dataset", str(self.tmp / "nope")],
        )
        self.assertEqual(code, train_yolo.EXIT_NO_DATASET)
        self.assertIn("no dataset found", out)
        self.assertIn("DATASET_ANNOTATION_GUIDE", out)

    def test_invalid_dataset_exits_1_and_refuses(self):
        root = self.tmp / "ds"
        build_valid(root)
        (root / "labels/train/b.txt").write_text("bad\n", encoding="utf-8")
        code, out = run_main(
            train_yolo, ["--config", self.config, "--dataset", str(root)]
        )
        self.assertEqual(code, train_yolo.EXIT_ERROR)
        self.assertIn("training refused", out)

    def test_missing_config_exits_1(self):
        code, out = run_main(
            train_yolo,
            ["--config", str(self.tmp / "nope.yaml"), "--dataset", str(self.tmp)],
        )
        self.assertEqual(code, train_yolo.EXIT_ERROR)
        self.assertIn("config not found", out)

    def test_dry_run_passes_without_training_and_reports_stack_state(self):
        root = self.tmp / "ds"
        build_valid(root)
        code, out = run_main(
            train_yolo,
            ["--config", self.config, "--dataset", str(root), "--dry-run"],
        )
        self.assertEqual(code, train_yolo.EXIT_OK)
        self.assertIn("dry run: no training will start", out)
        self.assertIn("training not started", out)
        # The dry run must state the real ultralytics state -- either
        # "NOT INSTALLED" (this environment) or "importable" -- never
        # pretend the stack is ready without checking.
        self.assertTrue(
            "ultralytics: NOT INSTALLED" in out or "ultralytics: importable" in out,
            out,
        )

    def test_config_sha256_recorded_from_file(self):
        digest = train_yolo.sha256_file(Path(self.config))
        self.assertEqual(len(digest), 64)

    def test_relative_project_resolves_against_repo_root(self):
        # Regression: ultralytics nests a relative ``project`` under its
        # own runs dir, so the script would look for weights in the wrong
        # folder and report "no weight files" after a real training run.
        resolved = Path(train_yolo.resolve_project({"project": "ml/artifacts"}))
        self.assertTrue(resolved.is_absolute())
        self.assertEqual(
            resolved, (train_yolo.REPO_ROOT / "ml" / "artifacts").resolve()
        )

    def test_absolute_project_is_preserved(self):
        absolute = str(self.tmp / "runs")
        self.assertEqual(
            Path(train_yolo.resolve_project({"project": absolute})),
            Path(absolute).resolve(),
        )

    def test_default_project_is_ml_artifacts(self):
        resolved = Path(train_yolo.resolve_project({}))
        self.assertEqual(
            resolved, (train_yolo.REPO_ROOT / "ml" / "artifacts").resolve()
        )


class EvalRefusalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_no_weights_reports_not_trained(self):
        code, out = run_main(eval_yolo, ["--run", str(self.tmp / "missing-run")])
        self.assertEqual(code, eval_yolo.EXIT_NOT_TRAINED)
        self.assertIn("status: not_trained", out)
        self.assertIn("train_yolo.py", out)

    def test_weights_without_dataset_reports_insufficient_data(self):
        run_dir = self.tmp / "run"
        run_dir.mkdir()
        (run_dir / "best.pt").write_bytes(b"not really weights")
        code, out = run_main(
            eval_yolo,
            ["--run", str(run_dir), "--dataset", str(self.tmp / "no-dataset")],
        )
        self.assertEqual(code, eval_yolo.EXIT_NOT_TRAINED)
        self.assertIn("status: insufficient_data", out)

    def test_missing_ultralytics_reports_not_configured(self):
        run_dir = self.tmp / "run"
        run_dir.mkdir()
        (run_dir / "best.pt").write_bytes(b"not really weights")
        root = self.tmp / "ds"
        build_valid(root)
        code, out = run_main(
            eval_yolo, ["--run", str(run_dir), "--dataset", str(root)]
        )
        try:  # environment-dependent branch (ultralytics is now installed)
            import ultralytics  # noqa: F401

            installed = True
        except ImportError:
            installed = False
        if installed:
            # Garbage weights must fail loudly, never emit metrics.
            self.assertEqual(code, eval_yolo.EXIT_ERROR)
            self.assertIn("ERROR: evaluation failed", out)
        else:
            self.assertEqual(code, eval_yolo.EXIT_NOT_TRAINED)
            self.assertIn("status: not_configured", out)

    def test_find_weights_prefers_best_then_last(self):
        run_dir = self.tmp / "run"
        run_dir.mkdir()
        self.assertIsNone(eval_yolo.find_weights(run_dir))
        (run_dir / "last.pt").write_bytes(b"x")
        self.assertEqual(eval_yolo.find_weights(run_dir).name, "last.pt")
        (run_dir / "best.pt").write_bytes(b"y")
        self.assertEqual(eval_yolo.find_weights(run_dir).name, "best.pt")


if __name__ == "__main__":
    unittest.main()
