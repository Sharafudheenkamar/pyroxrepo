"""Phase 4: TrashNet++ -> PyroX converter tests (ml/scripts/convert_trashnetpp.py).

Every fixture dataset is built on disk with Pillow inside a temp dir;
nothing here fabricates annotations for training -- these are controlled
unit fixtures for the converter only. Covered:

  * class remapping onto the PyroX subset (coordinates verbatim);
  * the `` - Copy`` drop, including its byte-identity safety check;
  * refusal when the source taxonomy changed;
  * repair of an over-long line with a valid bbox, and refusal of an
    unrepairable line;
  * explicit empty label files for background images;
  * determinism (same input -> identical data.yaml and labels).
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR / "scripts"))

from PIL import Image  # noqa: E402

import convert_trashnetpp as conv  # noqa: E402

SOURCE_NAMES = [
    "Cable", "E-waste", "Glass", "Medical Waste", "Metal", "Plastics", "can",
]


def write_image(path: Path, color=(200, 30, 30), size=(64, 64)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def write_source(root: Path, names=SOURCE_NAMES) -> Path:
    """Create the source repo skeleton the converter expects."""
    yolo = root / "YOLO Formet"
    for split in ("train", "valid", "test"):
        (yolo / split / "images").mkdir(parents=True, exist_ok=True)
        (yolo / split / "labels").mkdir(parents=True, exist_ok=True)
    inline = ", ".join(f"'{name}'" for name in names)
    (yolo / "data.yaml").write_text(
        "train: ../train/images\n"
        "val: ../valid/images\n"
        "test: ../test/images\n"
        "\n"
        f"nc: {len(names)}\n"
        f"names: [{inline}]\n",
        encoding="utf-8",
    )
    return yolo


def add_sample(yolo: Path, split: str, stem: str, label_lines: list[str],
               color=(200, 30, 30)) -> None:
    write_image(yolo / split / "images" / f"{stem}.jpg", color=color)
    (yolo / split / "labels" / f"{stem}.txt").write_text(
        "\n".join(label_lines) + ("\n" if label_lines else ""),
        encoding="utf-8",
    )


def run_convert(source: Path, output: Path, *extra: str) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
        code = conv.main(["--source", str(source), "--output", str(output),
                          *extra])
    return code, buffer.getvalue()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ConvertTrashNetPPTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.source = self.root / "source"
        self.output = self.root / "out"
        self.source.mkdir()
        self.yolo = write_source(self.source)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # --- happy path ---------------------------------------------------
    def test_remaps_classes_and_keeps_coordinates_verbatim(self) -> None:
        add_sample(self.yolo, "train", "a", [
            "5 0.1000000 0.2000000 0.3000000 0.4000000",  # Plastics
            "0 0.5000000 0.5000000 0.2500000 0.2500000",  # Cable
            "6 0.7000000 0.6000000 0.1000000 0.1000000",  # can
        ])
        add_sample(self.yolo, "valid", "b", ["3 0.4000000 0.4000000 "
                                             "0.2000000 0.2000000"])
        add_sample(self.yolo, "test", "c", ["2 0.3000000 0.3000000 "
                                            "0.2000000 0.2000000"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_OK, output)

        data_yaml = (self.output / "data.yaml").read_text(encoding="utf-8")
        self.assertIn("0: other_plastic_object", data_yaml)
        self.assertIn("1: non_plastic_unknown", data_yaml)
        # Subset rule: exactly the two present classes, no others.
        self.assertNotIn("plastic_bottle", data_yaml)
        self.assertIn("train: images/train", data_yaml)
        self.assertIn("val: images/val", data_yaml)

        train_a = (self.output / "labels" / "train" / "a.txt").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(train_a[0], "0 0.1000000 0.2000000 0.3000000 "
                                     "0.4000000")
        self.assertEqual(train_a[1], "1 0.5000000 0.5000000 0.2500000 "
                                     "0.2500000")
        self.assertEqual(train_a[2], "1 0.7000000 0.6000000 0.1000000 "
                                     "0.1000000")
        self.assertEqual(
            (self.output / "labels" / "val" / "b.txt").read_text(
                encoding="utf-8").splitlines(),
            ["1 0.4000000 0.4000000 0.2000000 0.2000000"],
        )
        # Images were copied for every split.
        self.assertTrue((self.output / "images" / "train" / "a.jpg").is_file())
        self.assertTrue((self.output / "images" / "val" / "b.jpg").is_file())
        self.assertTrue((self.output / "images" / "test" / "c.jpg").is_file())

    def test_manifest_records_mapping_counts_and_checksum(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_OK, output)

        import json
        manifest = json.loads(
            (self.output / "conversion_manifest.json").read_text(
                encoding="utf-8"))
        self.assertEqual(manifest["class_mapping"],
                         conv.SOURCE_TO_PYROX)
        self.assertEqual(manifest["target_names"],
                         {"0": "other_plastic_object",
                          "1": "non_plastic_unknown"})
        self.assertEqual(manifest["splits"]["train"]["boxes_out"], 1)
        self.assertEqual(manifest["data_yaml_sha256"],
                         sha256(self.output / "data.yaml"))
        self.assertEqual(manifest["repaired_lines"], [])
        self.assertEqual(manifest["dropped_copy_files"], [])

    # --- background images -------------------------------------------
    def test_image_without_label_becomes_explicit_empty_file(self) -> None:
        write_image(self.yolo / "train" / "images" / "nobox.jpg")
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_OK, output)
        label = self.output / "labels" / "train" / "nobox.txt"
        self.assertTrue(label.is_file())
        self.assertEqual(label.read_text(encoding="utf-8"), "")

    # --- '- Copy' safety ----------------------------------------------
    def test_identical_copy_is_dropped(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        write_image(self.yolo / "train" / "images" / "a - Copy.jpg")
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_OK, output)
        self.assertFalse(
            (self.output / "images" / "train" / "a - Copy.jpg").exists())
        self.assertTrue((self.output / "images" / "train" / "a.jpg").is_file())

    def test_differing_copy_aborts_conversion(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        # Same stem, different bytes -> not a safe drop.
        write_image(self.yolo / "train" / "images" / "a - Copy.jpg",
                    color=(10, 200, 10))
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_ERROR)
        self.assertIn("refusing to drop", output)

    def test_copy_without_original_aborts_conversion(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        write_image(self.yolo / "train" / "images" / "zz - Copy.jpg")
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_ERROR)
        self.assertIn("copy without an original", output)

    # --- taxonomy guard ------------------------------------------------
    def test_changed_source_taxonomy_is_refused(self) -> None:
        write_source(self.source, names=["Cable", "E-waste", "Plastics"])
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_ERROR)
        self.assertIn("source class map changed", output)

    def test_missing_source_exits_2(self) -> None:
        code, output = run_convert(self.root / "nope", self.output)
        self.assertEqual(code, conv.EXIT_NO_SOURCE)

    # --- malformed line handling ---------------------------------------
    def test_overlong_line_with_valid_bbox_is_repaired_and_recorded(
            self) -> None:
        add_sample(self.yolo, "train", "a", [
            "5 0.5 0.5 0.2 0.2 0.4 0.4 0.6 0.6 0.5 0.4",  # bbox + polygon
        ])
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_OK, output)
        lines = (self.output / "labels" / "train" / "a.txt").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(lines, ["0 0.5 0.5 0.2 0.2"])

        import json
        manifest = json.loads(
            (self.output / "conversion_manifest.json").read_text(
                encoding="utf-8"))
        self.assertEqual(len(manifest["repaired_lines"]), 1)
        self.assertEqual(manifest["repaired_lines"][0]["dropped_fields"], 6)

    def test_short_malformed_line_is_refused(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5"])  # 3 fields
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_ERROR)
        self.assertIn("unrepairable line", output)

    def test_out_of_bounds_bbox_in_overlong_line_is_refused(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 5.0 0.5 0.2 0.2 0.4 0.4"])
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code, output = run_convert(self.source, self.output)
        self.assertEqual(code, conv.EXIT_ERROR)
        self.assertIn("unrepairable line", output)

    # --- determinism -----------------------------------------------------
    def test_conversion_is_deterministic(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.1111111 0.2222222 "
                                             "0.3333333 0.4444444",
                                             "0 0.5 0.5 0.25 0.25"])
        add_sample(self.yolo, "valid", "b", ["4 0.4 0.4 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["6 0.3 0.3 0.2 0.2"])

        code1, _ = run_convert(self.source, self.output)
        self.assertEqual(code1, conv.EXIT_OK)
        first = {
            "data.yaml": sha256(self.output / "data.yaml"),
            "train_a": sha256(self.output / "labels" / "train" / "a.txt"),
            "val_b": sha256(self.output / "labels" / "val" / "b.txt"),
            "test_c": sha256(self.output / "labels" / "test" / "c.txt"),
        }

        code2, _ = run_convert(self.source, self.output, "--force")
        self.assertEqual(code2, conv.EXIT_OK)
        second = {
            "data.yaml": sha256(self.output / "data.yaml"),
            "train_a": sha256(self.output / "labels" / "train" / "a.txt"),
            "val_b": sha256(self.output / "labels" / "val" / "b.txt"),
            "test_c": sha256(self.output / "labels" / "test" / "c.txt"),
        }
        self.assertEqual(first, second)

    def test_non_empty_output_requires_force(self) -> None:
        add_sample(self.yolo, "train", "a", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "valid", "b", ["5 0.5 0.5 0.2 0.2"])
        add_sample(self.yolo, "test", "c", ["5 0.5 0.5 0.2 0.2"])

        code1, _ = run_convert(self.source, self.output)
        self.assertEqual(code1, conv.EXIT_OK)
        code2, output2 = run_convert(self.source, self.output)
        self.assertEqual(code2, conv.EXIT_ERROR)
        self.assertIn("--force", output2)


if __name__ == "__main__":
    unittest.main()
