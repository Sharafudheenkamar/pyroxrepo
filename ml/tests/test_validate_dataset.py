"""Phase 4: YOLO dataset validator tests (ml/scripts/validate_dataset.py).

Every fixture dataset is built on disk with Pillow inside a temp dir;
nothing here fabricates annotations for training -- these are controlled
unit fixtures for the validator only.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR / "scripts"))

from PIL import Image  # noqa: E402

import validate_dataset as vd  # noqa: E402

NAMES = {
    0: "plastic_bottle",
    1: "plastic_container",
    2: "plastic_bag_film",
    3: "plastic_cup_tray",
    4: "other_plastic_object",
    5: "non_plastic_unknown",
}


def write_image(path: Path, color=(200, 30, 30), size=(64, 64)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def write_data_yaml(
    root: Path, names=NAMES, as_list=False, include_names=True, test=None
) -> None:
    lines = []
    if include_names:
        lines.append("names:")
        if as_list:
            lines = ["names:"]
            for _, name in sorted(names.items()):
                lines.append(f"  - {name}")
        else:
            for cid, name in sorted(names.items()):
                lines.append(f"  {cid}: {name}")
    lines += ["train: images/train", "val: images/val"]
    if test:
        lines.append(f"test: {test}")
    root.mkdir(parents=True, exist_ok=True)
    (root / "data.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_label(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_validator_main(argv: list[str]) -> int:
    """Run validate_dataset.main with captured stdout."""
    with contextlib.redirect_stdout(io.StringIO()):
        return vd.main(argv)


def build_valid(root: Path) -> Path:
    """Minimal valid 2-split dataset: 2 train + 1 val images, 4 boxes."""
    write_data_yaml(root)
    write_image(root / "images/train/a.jpg", color=(255, 0, 0))
    write_label(
        root / "labels/train/a.txt",
        ["0 0.5 0.5 0.4 0.4", "2 0.2 0.2 0.1 0.1"],
    )
    write_image(root / "images/train/b.png", color=(0, 255, 0))
    write_label(root / "labels/train/b.txt", ["1 0.5 0.5 0.3 0.3"])
    write_image(root / "images/val/c.jpg", color=(0, 0, 255))
    write_label(root / "labels/val/c.txt", ["0 0.5 0.5 0.5 0.5"])
    return root


class ValidatorTestCase(unittest.TestCase):
    """Base: temp dir per test."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "ds"


class ValidDatasetTests(ValidatorTestCase):
    def test_valid_dataset_passes_with_expected_stats(self):
        build_valid(self.root)
        report = vd.validate_dataset(self.root)
        self.assertTrue(report.ok, report.errors)
        stats = report.stats
        self.assertEqual(len(stats["classes"]), 6)
        self.assertEqual(stats["splits"]["train"]["images"], 2)
        self.assertEqual(stats["splits"]["train"]["boxes"], 3)
        self.assertEqual(stats["splits"]["val"]["images"], 1)
        self.assertEqual(stats["splits"]["val"]["boxes"], 1)
        self.assertEqual(stats["total_boxes"], 4)
        self.assertEqual(stats["boxes_per_class"]["plastic_bottle"], 2)
        # unused classes are warned about, not errored
        self.assertTrue(
            any("plastic_cup_tray" in warning for warning in report.warnings),
            report.warnings,
        )

    def test_main_returns_zero_and_writes_json_report(self):
        build_valid(self.root)
        json_out = Path(self._tmp.name) / "report.json"
        code = run_validator_main(["--json", str(json_out), str(self.root)])
        self.assertEqual(code, vd.EXIT_OK)
        payload = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["stats"]["total_boxes"], 4)

    def test_names_as_list_is_supported(self):
        build_valid(self.root)
        write_data_yaml(self.root, as_list=True)
        report = vd.validate_dataset(self.root)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.stats["classes"][0], "plastic_bottle")

    def test_empty_label_file_counts_as_background(self):
        build_valid(self.root)
        write_label(self.root / "labels/val/c.txt", [])
        report = vd.validate_dataset(self.root)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.stats["splits"]["val"]["background_images"], 1)


class LabelErrorTests(ValidatorTestCase):
    def test_missing_label_file_is_warning_only(self):
        build_valid(self.root)
        (self.root / "labels/train/b.txt").unlink()
        report = vd.validate_dataset(self.root)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.stats["splits"]["train"]["missing_label_files"], 1)
        self.assertTrue(
            any("no label file" in warning for warning in report.warnings)
        )

    def test_malformed_label_line_is_error(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/b.txt", ["0 0.5 0.5 0.3"])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(any("expected 5 fields" in err for err in report.errors))

    def test_non_numeric_label_line_is_error(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/b.txt", ["x 0.5 0.5 0.3 0.3"])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(any("non-numeric" in err for err in report.errors))

    def test_out_of_range_class_id_is_error_not_crash(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/b.txt", ["7 0.5 0.5 0.3 0.3"])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("outside 0..5" in err for err in report.errors), report.errors
        )

    def test_unnormalized_and_oversized_boxes_are_errors(self):
        build_valid(self.root)
        write_label(
            self.root / "labels/train/b.txt",
            ["0 1.2 0.5 0.1 0.1", "0 0.5 0.5 1.5 0.1"],
        )
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        joined = "\n".join(report.errors)
        self.assertIn("not normalized to 0..1", joined)
        self.assertIn("must be in (0, 1]", joined)

    def test_box_extending_outside_image_is_error(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/b.txt", ["0 0.95 0.5 0.2 0.2"])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("outside the image" in err for err in report.errors)
        )

    def test_zero_boxes_dataset_is_error(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/a.txt", [])
        write_label(self.root / "labels/train/b.txt", [])
        write_label(self.root / "labels/val/c.txt", [])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("zero annotated boxes" in err for err in report.errors)
        )


class StructureErrorTests(ValidatorTestCase):
    def test_missing_data_yaml_reports_error(self):
        self.root.mkdir(parents=True)
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(any("no data.yaml" in err for err in report.errors))

    def test_main_missing_dataset_exits_2(self):
        code = run_validator_main([str(self.root / "does-not-exist")])
        self.assertEqual(code, vd.EXIT_NO_DATASET)

    def test_main_directory_without_data_yaml_exits_2(self):
        self.root.mkdir(parents=True)
        code = run_validator_main([str(self.root)])
        self.assertEqual(code, vd.EXIT_NO_DATASET)

    def test_main_invalid_dataset_exits_1(self):
        build_valid(self.root)
        write_label(self.root / "labels/train/b.txt", ["bad-line"])
        code = run_validator_main([str(self.root)])
        self.assertEqual(code, vd.EXIT_ERRORS)

    def test_missing_names_key_is_error(self):
        build_valid(self.root)
        write_data_yaml(self.root, include_names=False)
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(any("names" in err for err in report.errors))

    def test_missing_split_paths_are_errors(self):
        build_valid(self.root)
        (self.root / "data.yaml").write_text(
            "names:\n  0: plastic_bottle\n", encoding="utf-8"
        )
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("`train` split" in err for err in report.errors), report.errors
        )

    def test_missing_labels_directory_is_error(self):
        build_valid(self.root)
        import shutil

        shutil.rmtree(self.root / "labels/val")
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("labels directory not found" in err for err in report.errors)
        )

    def test_undecodable_image_is_error(self):
        build_valid(self.root)
        bad = self.root / "images/train/broken.jpg"
        bad.write_bytes(b"this is definitely not a jpeg")
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("not decodable" in err for err in report.errors), report.errors
        )


class LeakageTests(ValidatorTestCase):
    def test_duplicate_stems_across_splits_are_error(self):
        build_valid(self.root)
        # same stem, different bytes -> duplicate stem error (not byte-identical)
        write_image(self.root / "images/val/a.jpg", color=(1, 2, 3))
        write_label(self.root / "labels/val/a.txt", ["0 0.5 0.5 0.2 0.2"])
        report = vd.validate_dataset(self.root)
        self.assertFalse(report.ok)
        self.assertTrue(
            any("duplicate image stem" in err for err in report.errors)
        )

    def test_byte_identical_image_across_splits_is_warning(self):
        build_valid(self.root)
        # copy train/a.jpg bytes under a new stem in val
        data = (self.root / "images/train/a.jpg").read_bytes()
        (self.root / "images/val/a_copy.jpg").write_bytes(data)
        write_label(self.root / "labels/val/a_copy.txt", ["0 0.5 0.5 0.2 0.2"])
        report = vd.validate_dataset(self.root)
        self.assertTrue(
            any("byte-identical" in warning for warning in report.warnings),
            report.warnings,
        )


if __name__ == "__main__":
    unittest.main()
