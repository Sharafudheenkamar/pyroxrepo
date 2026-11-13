#!/usr/bin/env python3
"""Validate a YOLO-format dataset before any training starts.

Reads only what is on disk (images + label files + data.yaml); it
never generates, repairs or imputes annotations.

Usage:
    python ml/scripts/validate_dataset.py <dataset_root_or_data_yaml>
    python ml/scripts/validate_dataset.py ml/datasets/myset --json out.json

Exit codes:
    0  dataset valid (warnings may still be printed)
    1  validation errors found -- training must not start
    2  no dataset found at the given path

Checks (see docs/DATASET_ANNOTATION_GUIDE.md section 10):
  * data.yaml present, parseable, with `names` and train/val paths
  * image directories exist and contain decodable images
  * label files match image stems, 5 numeric fields, class IDs in
    range, normalized in-bounds box coordinates
  * per-split image/box counts and per-class box counts
  * cross-split leakage: duplicate file stems (error), byte-identical
    images across splits (warning)
  * classes with zero boxes (warning)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml ships with the backend
    yaml = None

from PIL import Image, UnidentifiedImageError

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
# YOLO labels are normalized 0..1; allow tiny float/rounding slack.
COORD_EPS = 1e-3

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_NO_DATASET = 2


class DatasetReport:
    """Collects errors/warnings/stats for one validation run."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.stats: dict = {}

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warning(self, message: str) -> None:
        self.warnings.append(message)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "stats": self.stats,
        }


def _load_data_yaml(data_yaml: Path, report: DatasetReport) -> dict | None:
    if yaml is None:
        report.error("pyyaml is not installed; cannot read data.yaml")
        return None
    try:
        raw = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        report.error(f"data.yaml is not parseable: {exc}")
        return None
    if not isinstance(raw, dict):
        report.error("data.yaml must contain a mapping")
        return None
    return raw


def _parse_names(raw: dict, report: DatasetReport) -> dict[int, str] | None:
    names = raw.get("names")
    if names is None:
        report.error("data.yaml is missing `names` (class map)")
        return None
    parsed: dict[int, str] = {}
    if isinstance(names, dict):
        for key, value in names.items():
            try:
                parsed[int(key)] = str(value)
            except (TypeError, ValueError):
                report.error(f"data.yaml names key {key!r} is not an integer")
                return None
    elif isinstance(names, list):
        for index, value in enumerate(names):
            parsed[index] = str(value)
    else:
        report.error("data.yaml `names` must be a mapping or a list")
        return None
    if not parsed:
        report.error("data.yaml `names` is empty")
        return None
    expected = set(range(len(parsed)))
    if set(parsed) != expected:
        report.error(
            "data.yaml class IDs must be contiguous from 0; "
            f"got {sorted(parsed)} expected {sorted(expected)}"
        )
        return None
    return parsed


def _split_dirs(raw: dict, data_yaml: Path) -> dict[str, Path]:
    """Resolve split -> images directory (labels mirror images/)."""
    base = data_yaml.parent.resolve()
    splits: dict[str, Path] = {}
    for split in ("train", "val", "test"):
        value = raw.get(split)
        if not value:
            continue
        images_dir = (base / str(value)).resolve()
        splits[split] = images_dir
    return splits


def _labels_dir_for(images_dir: Path, base: Path) -> Path:
    """Labels mirror the images path with `images` -> `labels`.

    ``images/train`` -> ``labels/train`` (docs/DATASET_ANNOTATION_GUIDE
    section 8). If the path contains no ``images`` component, fall back
    to ``<base>/labels/<last-part>``.
    """
    try:
        parts = list(images_dir.relative_to(base).parts)
    except ValueError:
        parts = list(images_dir.parts)
    if "images" in parts:
        parts[parts.index("images")] = "labels"
    else:
        parts = ["labels", parts[-1]]
    return base.joinpath(*parts)


def _validate_label_file(
    label_path: Path,
    num_classes: int,
    image_size: tuple[int, int],
    report: DatasetReport,
    split: str,
    stem: str,
) -> int:
    """Validate one label file; returns the number of boxes found."""
    try:
        text = label_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        report.error(f"{split}/{stem}: label file unreadable ({exc})")
        return 0

    width, height = image_size
    boxes = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        fields = line.split()
        if len(fields) != 5:
            report.error(
                f"{split}/{stem}.txt line {line_number}: expected 5 fields "
                f"(class cx cy w h), got {len(fields)}"
            )
            continue
        try:
            class_id = int(fields[0])
            cx, cy, bw, bh = (float(value) for value in fields[1:])
        except ValueError:
            report.error(
                f"{split}/{stem}.txt line {line_number}: non-numeric values"
            )
            continue
        if not 0 <= class_id < num_classes:
            report.error(
                f"{split}/{stem}.txt line {line_number}: class id {class_id} "
                f"outside 0..{num_classes - 1}"
            )
        for name, value in (("x_center", cx), ("y_center", cy)):
            if not -COORD_EPS <= value <= 1 + COORD_EPS:
                report.error(
                    f"{split}/{stem}.txt line {line_number}: {name}={value} "
                    "not normalized to 0..1"
                )
        for name, value in (("width", bw), ("height", bh)):
            if not 0 < value <= 1 + COORD_EPS:
                report.error(
                    f"{split}/{stem}.txt line {line_number}: {name}={value} "
                    "must be in (0, 1]"
                )
        # Box must fit inside the image (small slack for float rounding).
        if (
            cx - bw / 2 < -COORD_EPS
            or cx + bw / 2 > 1 + COORD_EPS
            or cy - bh / 2 < -COORD_EPS
            or cy + bh / 2 > 1 + COORD_EPS
        ):
            report.error(
                f"{split}/{stem}.txt line {line_number}: box extends "
                "outside the image"
            )
        boxes += 1
    return boxes


def _image_size(image_path: Path, report: DatasetReport) -> tuple[int, int] | None:
    try:
        with Image.open(image_path) as image:
            image.verify()
        with Image.open(image_path) as image:
            width, height = image.size
    except (OSError, UnidentifiedImageError) as exc:
        report.error(f"image not decodable: {image_path.name} ({exc})")
        return None
    if width <= 0 or height <= 0:
        report.error(f"image has invalid size {width}x{height}: {image_path.name}")
        return None
    return width, height


def validate_dataset(dataset_root: Path | str) -> DatasetReport:
    """Validate a YOLO dataset directory (or its data.yaml)."""
    report = DatasetReport()
    root = Path(dataset_root)
    if root.is_file() and root.name == "data.yaml":
        data_yaml = root
    else:
        data_yaml = root / "data.yaml"
    if not data_yaml.is_file():
        report.error(f"no data.yaml found at {data_yaml}")
        return report

    raw = _load_data_yaml(data_yaml, report)
    if raw is None:
        return report
    names = _parse_names(raw, report)
    if names is None:
        return report
    splits = _split_dirs(raw, data_yaml)
    for required in ("train", "val"):
        if required not in splits:
            report.error(f"data.yaml is missing the `{required}` split path")
    if report.errors:
        return report

    num_classes = len(names)
    split_stats: dict[str, dict] = {}
    class_boxes: dict[int, int] = {class_id: 0 for class_id in names}
    stem_owners: dict[str, str] = {}
    content_hashes: dict[str, str] = {}

    for split, images_dir in splits.items():
        labels_dir = _labels_dir_for(images_dir, data_yaml.parent.resolve())
        if not images_dir.is_dir():
            report.error(f"{split}: images directory not found: {images_dir}")
            continue
        if not labels_dir.is_dir():
            report.error(f"{split}: labels directory not found: {labels_dir}")
            continue

        images = sorted(
            path
            for path in images_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        if not images:
            report.error(f"{split}: no images found in {images_dir}")
            continue

        stats = {
            "images": len(images),
            "label_files": 0,
            "background_images": 0,
            "missing_label_files": 0,
            "boxes": 0,
        }
        for image_path in images:
            size = _image_size(image_path, report)
            if size is None:
                continue

            # Cross-split leakage signals.
            previous = stem_owners.get(image_path.stem)
            if previous is not None and previous != split:
                report.error(
                    f"duplicate image stem {image_path.stem!r} in splits "
                    f"{previous!r} and {split!r} (leakage)"
                )
            stem_owners.setdefault(image_path.stem, split)
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            previous_digest = content_hashes.get(digest)
            if previous_digest is not None and previous_digest != split:
                report.warning(
                    f"byte-identical image {image_path.name} appears in "
                    f"splits {previous_digest!r} and {split!r} (leakage risk)"
                )
            content_hashes.setdefault(digest, split)

            label_path = labels_dir / f"{image_path.stem}.txt"
            if not label_path.is_file():
                stats["missing_label_files"] += 1
                report.warning(
                    f"{split}/{image_path.stem}: no label file (treated as "
                    "background; prefer an explicit empty .txt)"
                )
                continue
            stats["label_files"] += 1
            boxes = _validate_label_file(
                label_path, num_classes, size, report, split, image_path.stem
            )
            stats["boxes"] += boxes
            if boxes == 0:
                stats["background_images"] += 1
            for line in label_path.read_text(encoding="utf-8").splitlines():
                fields = line.split()
                if len(fields) == 5:
                    try:
                        class_id = int(fields[0])
                    except ValueError:
                        continue
                    if class_id in class_boxes:  # out-of-range already errored
                        class_boxes[class_id] += 1
        split_stats[split] = stats

    empty_classes = [
        names[class_id] for class_id, count in sorted(class_boxes.items()) if count == 0
    ]
    if empty_classes:
        report.warning(
            "classes with zero annotated boxes: " + ", ".join(empty_classes)
        )

    total_boxes = sum(stats["boxes"] for stats in split_stats.values())
    if total_boxes == 0:
        report.error("dataset contains zero annotated boxes; training is impossible")

    report.stats = {
        "data_yaml": str(data_yaml),
        "classes": names,
        "splits": split_stats,
        "boxes_per_class": {
            names[class_id]: count for class_id, count in sorted(class_boxes.items())
        },
        "total_boxes": total_boxes,
    }
    return report


def _print_report(report: DatasetReport) -> None:
    stats = report.stats
    if stats:
        print(f"dataset: {stats.get('data_yaml')}")
        print(f"classes: {len(stats.get('classes', {}))}")
        for split, split_stats in stats.get("splits", {}).items():
            print(
                f"  {split}: {split_stats['images']} images, "
                f"{split_stats['boxes']} boxes, "
                f"{split_stats['background_images']} background, "
                f"{split_stats['missing_label_files']} missing labels"
            )
        per_class = stats.get("boxes_per_class", {})
        if per_class:
            print(
                "  boxes/class: "
                + ", ".join(f"{name}={count}" for name, count in per_class.items())
            )
    for warning in report.warnings:
        print(f"WARNING: {warning}")
    for error in report.errors:
        print(f"ERROR: {error}")
    if report.ok:
        print("RESULT: dataset VALID (safe to train)")
    else:
        print(f"RESULT: dataset INVALID ({len(report.errors)} error(s))")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "dataset",
        help="dataset root directory (containing data.yaml) or data.yaml path",
    )
    parser.add_argument("--json", dest="json_out", help="write full report JSON here")
    args = parser.parse_args(argv)

    target = Path(args.dataset)
    data_yaml = target if target.name == "data.yaml" else target / "data.yaml"
    if not target.exists() or not data_yaml.is_file():
        print(f"ERROR: no dataset found at {target}")
        print(
            "Obtain or annotate a dataset first -- see "
            "docs/DATASET_ANNOTATION_GUIDE.md sections 6-9 for the class "
            "map, YOLO format and directory layout."
        )
        return EXIT_NO_DATASET

    report = validate_dataset(target)
    _print_report(report)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"report written to {out}")

    return EXIT_OK if report.ok else EXIT_ERRORS


if __name__ == "__main__":
    sys.exit(main())
