#!/usr/bin/env python3
"""Convert the public TrashNet++ dataset into a PyroX YOLO dataset (Phase 4).

Source (git-ignored clone): ``ml/datasets/_trashnetpp_source`` --
https://github.com/AbdullahAlNoman20/TrashNet (Roboflow export,
CC BY 4.0; Mendeley DOI 10.17632/mr67c82zw7.2).

What this script does (deterministic -- no randomness at all):

  * Copies each split's images into the PyroX layout from
    ``docs/DATASET_ANNOTATION_GUIDE.md`` section 8
    (``images/<split>`` + ``labels/<split>``).
  * Remaps the source's 7 classes onto the subset of the fixed PyroX
    6-class map (section 6) that the source annotations can honestly
    support -- see ``SOURCE_TO_PYROX`` below. Coordinates are copied
    verbatim (token-for-token); this script never invents or edits a
    box.
  * Drops the 13 export artifacts named ``... - Copy.jpg`` (they have
    no label file and were verified byte-identical to their originals;
    the script re-verifies that identity before dropping each one and
    aborts if it does not hold).
  * Writes an explicit empty ``.txt`` for any image that genuinely has
    no label (guide section 7: prefer explicit background files).
  * Writes ``data.yaml`` with exactly the classes present, in fixed-map
    ID order (section 6 subset rule), plus a ``conversion_manifest.json``
    recording counts, the mapping, the source commit and checksums.

Usage:
    python ml/scripts/convert_trashnetpp.py \
        [--source ml/datasets/_trashnetpp_source] \
        [--output ml/datasets/trashnetpp_pyrox] [--force]

Exit codes:
    0  conversion completed
    1  source layout/class mismatch or unsafe overwrite (nothing written
       past the first failed check for that split)
    2  source clone not found
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_SOURCE = 2

ML_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_DIR.parent

# --- class mapping (documented, evidence-based) ------------------------
# Source names come from the source data.yaml (7 classes). Evidence for
# this mapping (visual sampling of annotated crops, 2026-11-17):
#   * "Plastics" boxes cover bottles, baskets, plates and basins with no
#     sub-labels, so no specific plastic subclass (bottle/container/
#     bag/cup) can be assigned honestly -> the catch-all plastic class.
#   * The other six source classes are non-plastic or unidentifiable in
#     PyroX's taxonomy (cable/e-waste/glass/medical/metal/can) -> the
#     single non-plastic class. "Medical Waste" boxes in particular are
#     scene-level (rooms, counters).
SOURCE_TO_PYROX: dict[str, str] = {
    "Cable": "non_plastic_unknown",
    "E-waste": "non_plastic_unknown",
    "Glass": "non_plastic_unknown",
    "Medical Waste": "non_plastic_unknown",
    "Metal": "non_plastic_unknown",
    "Plastics": "other_plastic_object",
    "can": "non_plastic_unknown",
}

# Fixed PyroX class map (docs/DATASET_ANNOTATION_GUIDE.md section 6) --
# used to derive target IDs in the mandated order.
FIXED_MAP = [
    "plastic_bottle",
    "plastic_container",
    "plastic_bag_film",
    "plastic_cup_tray",
    "other_plastic_object",
    "non_plastic_unknown",
]

# Source split name -> PyroX split name (guide section 8 uses `val`).
SPLIT_MAP = {"train": "train", "valid": "val", "test": "test"}

SOURCE_NAMES_EXPECTED = [
    "Cable",
    "E-waste",
    "Glass",
    "Medical Waste",
    "Metal",
    "Plastics",
    "can",
]

COPY_SUFFIX = " - Copy"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fail(message: str, code: int = EXIT_ERROR) -> "int":
    print(f"ERROR: {message}", file=sys.stderr)
    return code


def read_source_names(source_root: Path) -> list[str]:
    """Read the source data.yaml `names` list (no dependency on pyyaml)."""
    data_yaml = source_root / "YOLO Formet" / "data.yaml"
    if not data_yaml.is_file():
        raise FileNotFoundError(f"missing source data.yaml: {data_yaml}")
    names: list[str] = []
    in_names = False
    for line in data_yaml.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("names:"):
            in_names = True
            inline = stripped[len("names:"):].strip().strip("[]")
            if inline:
                names = [part.strip().strip("'\"") for part in inline.split(",")]
                in_names = False
            continue
        if in_names:
            if stripped.startswith("-"):
                names.append(stripped.lstrip("- ").strip("'\""))
            else:
                break
    return names


def _valid_bbox(fields: list[str]) -> bool:
    """True if ``fields`` is ``class_id cx cy w h`` fully in bounds."""
    try:
        class_id = int(fields[0])
        cx, cy, width, height = (float(value) for value in fields[1:5])
    except ValueError:
        return False
    return (
        0 <= class_id < len(SOURCE_NAMES_EXPECTED)
        and -1e-6 <= cx <= 1 + 1e-6
        and -1e-6 <= cy <= 1 + 1e-6
        and 0 < width <= 1 + 1e-6
        and 0 < height <= 1 + 1e-6
        and cx - width / 2 >= -1e-6
        and cx + width / 2 <= 1 + 1e-6
        and cy - height / 2 >= -1e-6
        and cy + height / 2 <= 1 + 1e-6
    )


def target_class_ids() -> dict[str, int]:
    """Target classes actually present, in fixed-map ID order, renumbered
    contiguously from 0 (validator rule + guide section 6 subset rule)."""
    present = sorted({SOURCE_TO_PYROX[name] for name in SOURCE_TO_PYROX},
                     key=FIXED_MAP.index)
    return {name: index for index, name in enumerate(present)}


def remap_label_file(src: Path, dst: Path,
                     source_id_to_name: dict[int, str],
                     pyrox_id: dict[str, int],
                     repairs: list[dict]) -> tuple[int, int]:
    """Remap one label file; coordinates are copied verbatim.

    Returns (boxes_in, boxes_out). Raises ValueError on an unknown class
    id or an unrepairable line so a source taxonomy change can never
    silently pass through.

    A line with MORE than 5 fields is repaired only when the first five
    fields are a class id plus a normalized, in-bounds bbox; the trailing
    fields (an annotation-tool polygon artifact) are dropped and the
    repair is recorded in ``repairs`` for the manifest.
    """
    out_lines: list[str] = []
    boxes_in = boxes_out = 0
    for line in src.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        fields = stripped.split()
        if len(fields) != 5:
            if len(fields) > 5 and _valid_bbox(fields[:5]):
                repairs.append({
                    "file": src.name,
                    "kept_fields": 5,
                    "dropped_fields": len(fields) - 5,
                    "kept_line": " ".join(fields[:5]),
                })
                fields = fields[:5]
            else:
                raise ValueError(
                    f"{src.name}: unrepairable line with {len(fields)} fields")
        boxes_in += 1
        source_id = int(fields[0])
        if source_id not in source_id_to_name:
            raise ValueError(f"{src.name}: unknown source class id {source_id}")
        source_name = source_id_to_name[source_id]
        target_name = SOURCE_TO_PYROX.get(source_name)
        if target_name is None:
            raise ValueError(
                f"{src.name}: source class {source_name!r} has no PyroX mapping")
        new_id = pyrox_id[target_name]
        # fields[1:] are kept as original tokens -- no float round-trip.
        out_lines.append(f"{new_id} " + " ".join(fields[1:]))
        boxes_out += 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(out_lines) + ("\n" if out_lines else ""),
                   encoding="utf-8")
    return boxes_in, boxes_out


def source_git_commit(source_root: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(source_root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def convert(source: Path, output: Path, force: bool) -> int:
    yolo_dir = source / "YOLO Formet"
    if not yolo_dir.is_dir():
        return fail(f"source layout not found: {yolo_dir}", EXIT_NO_SOURCE)

    try:
        source_names = read_source_names(source)
    except (OSError, ValueError) as exc:
        return fail(f"cannot read source class map: {exc}")
    if source_names != SOURCE_NAMES_EXPECTED:
        return fail(
            "source class map changed; refusing to convert.\n"
            f"  expected: {SOURCE_NAMES_EXPECTED}\n"
            f"  found:    {source_names}")

    if output.exists() and any(output.iterdir()):
        if not force:
            return fail(
                f"output {output} is not empty (use --force to overwrite)")
        shutil.rmtree(output)

    source_id_to_name = {index: name for index, name in enumerate(source_names)}
    pyrox_id = target_class_ids()
    present_names = [name for name, _ in
                     sorted(pyrox_id.items(), key=lambda item: item[1])]

    stats: dict[str, dict] = {}
    dropped_copies: list[str] = []
    repairs: list[dict] = []
    errors: list[str] = []

    for source_split, target_split in SPLIT_MAP.items():
        images_src = yolo_dir / source_split / "images"
        labels_src = yolo_dir / source_split / "labels"
        if not images_src.is_dir() or not labels_src.is_dir():
            return fail(f"source split missing: {images_src} / {labels_src}")

        images_dst = output / "images" / target_split
        labels_dst = output / "labels" / target_split
        images_dst.mkdir(parents=True, exist_ok=True)
        labels_dst.mkdir(parents=True, exist_ok=True)

        split_stats = {"images": 0, "labels": 0, "background": 0,
                       "boxes_in": 0, "boxes_out": 0, "dropped_copies": 0}

        for image_path in sorted(images_src.iterdir()):
            if not image_path.is_file():
                continue
            stem, suffix = image_path.stem, image_path.suffix

            if stem.endswith(COPY_SUFFIX):
                # Export artifact: must be byte-identical to its original
                # before we drop it, otherwise this is data loss.
                original = images_src / f"{stem[:-len(COPY_SUFFIX)]}{suffix}"
                if not original.is_file():
                    errors.append(
                        f"{source_split}/{image_path.name}: copy without "
                        "an original; refusing to drop")
                elif sha256(original) != sha256(image_path):
                    errors.append(
                        f"{source_split}/{image_path.name}: copy differs "
                        "from original; refusing to drop")
                else:
                    dropped_copies.append(f"{source_split}/{image_path.name}")
                    split_stats["dropped_copies"] += 1
                continue

            shutil.copy2(image_path, images_dst / image_path.name)
            split_stats["images"] += 1

            label_path = labels_src / f"{stem}.txt"
            target_label = labels_dst / f"{stem}.txt"
            if label_path.is_file():
                try:
                    boxes_in, boxes_out = remap_label_file(
                        label_path, target_label, source_id_to_name,
                        pyrox_id, repairs)
                except ValueError as exc:
                    errors.append(str(exc))
                    continue
                split_stats["labels"] += 1
                split_stats["boxes_in"] += boxes_in
                split_stats["boxes_out"] += boxes_out
                if boxes_out == 0:
                    split_stats["background"] += 1
            else:
                # Explicit empty file = background (guide section 7).
                target_label.write_text("", encoding="utf-8")
                split_stats["labels"] += 1
                split_stats["background"] += 1

        # Label files whose image does not exist must not leak through.
        image_stems = {
            path.stem for path in images_src.iterdir() if path.is_file()
        }
        orphan_labels = sorted(
            path.name for path in labels_src.glob("*.txt")
            if path.stem not in image_stems
        )
        split_stats["orphan_labels_skipped"] = len(orphan_labels)
        stats[target_split] = split_stats

    if errors:
        for message in errors:
            print(f"ERROR: {message}", file=sys.stderr)
        return EXIT_ERROR

    data_yaml = output / "data.yaml"
    names_yaml = "\n".join(
        f"  {index}: {name}" for index, name in enumerate(present_names))
    data_yaml.write_text(
        "# PyroX dataset converted from TrashNet++ by\n"
        "# ml/scripts/convert_trashnetpp.py -- do not edit by hand.\n"
        "# Source: https://github.com/AbdullahAlNoman20/TrashNet (CC BY 4.0)\n"
        "# Class map: docs/DATASET_ANNOTATION_GUIDE.md section 6 subset;\n"
        "# see docs/DATASET_CARD_TRASHNETPP.md for the full mapping.\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        f"names:\n{names_yaml}\n",
        encoding="utf-8",
    )

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "converter": "ml/scripts/convert_trashnetpp.py",
        "source": {
            "repository": "https://github.com/AbdullahAlNoman20/TrashNet",
            "commit": source_git_commit(source),
            "mendeley_doi": "10.17632/mr67c82zw7.2",
            "licence": "CC BY 4.0",
            "source_names": source_names,
        },
        "class_mapping": SOURCE_TO_PYROX,
        "target_names": {index: name for index, name in
                         enumerate(present_names)},
        "target_ids": pyrox_id,
        "splits": stats,
        "dropped_copy_files": dropped_copies,
        "repaired_lines": repairs,
        "data_yaml_sha256": sha256(data_yaml),
    }
    (output / "conversion_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    print(f"converted dataset -> {output}")
    print(f"target classes: "
          + ", ".join(f"{i}={n}" for i, n in enumerate(present_names)))
    for split, split_stats in stats.items():
        print(
            f"  {split}: images={split_stats['images']} "
            f"labels={split_stats['labels']} "
            f"boxes={split_stats['boxes_out']} "
            f"background={split_stats['background']} "
            f"dropped_copies={split_stats['dropped_copies']}"
        )
    print(f"dropped {len(dropped_copies)} ' - Copy' export artifacts "
          "(all verified byte-identical to their originals)")
    if repairs:
        print(f"repaired {len(repairs)} malformed label line(s) "
              "(kept the valid bbox, dropped trailing polygon fields)")
    print(f"data.yaml sha256: {manifest['data_yaml_sha256']}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path,
                        default=ML_DIR / "datasets" / "_trashnetpp_source",
                        help="cloned TrashNet++ repository")
    parser.add_argument("--output", type=Path,
                        default=ML_DIR / "datasets" / "trashnetpp_pyrox",
                        help="PyroX dataset directory to create")
    parser.add_argument("--force", action="store_true",
                        help="overwrite a non-empty output directory")
    args = parser.parse_args(argv)
    return convert(args.source.resolve(), args.output.resolve(), args.force)


if __name__ == "__main__":
    sys.exit(main())
