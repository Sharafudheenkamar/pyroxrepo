#!/usr/bin/env python3
"""Validate a Random Forest ground-truth CSV before any training.

Reads only what is on the file; it never repairs, imputes or invents
labels. The schema and rules come from backend/ai/tabular_schema.py
(the same module the backend serving adapter uses).

Usage:
    python ml/scripts/validate_labels.py <labels.csv> [--json out.json]

Exit codes:
    0  CSV valid (warnings may still be printed)
    1  validation errors found -- training must not start
    2  no CSV found at the given path

Checks (docs/DATASET_ANNOTATION_GUIDE.md section 4):
  * all required columns present (guide columns + source_event)
  * non-empty, unique sample_id; non-empty source_event (split key)
  * suitability_label in {accepted, requires_sorting, not_accepted}
  * weight_source in {user_entered, scale_measured, unknown} with a
    numeric non-zero weight_g when a source is claimed
  * no empty feature cells (write 'unknown' explicitly)
  * reviewer / label_definition_version / ISO review_date present
  * summary: rows, source events, class distribution, whether the
    MIN_TRAINING_ROWS (50) gate would allow training
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from ai import tabular_schema as schema  # noqa: E402

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_NO_CSV = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", help="ground-truth CSV to validate")
    parser.add_argument("--json", dest="json_out", help="write report JSON here")
    args = parser.parse_args(argv)

    path = Path(args.csv)
    if not path.is_file():
        print(f"ERROR: no CSV found at {path}")
        print(
            "Copy ml/templates/rf_ground_truth_template.csv and annotate it -- "
            "see docs/DATASET_ANNOTATION_GUIDE.md section 4."
        )
        return EXIT_NO_CSV

    header, rows = schema.read_csv(path)
    errors = schema.validate_rows(header, rows)
    summary = schema.summarize(rows) if rows else {
        "rows": 0,
        "source_events": 0,
        "sufficient_for_training": False,
        "min_training_rows": schema.MIN_TRAINING_ROWS,
    }

    report = {
        "csv": str(path),
        "ok": not errors,
        "errors": errors,
        "summary": summary,
    }

    print(f"csv: {path}")
    print(f"rows: {summary['rows']}  source_events: {summary['source_events']}")
    if summary.get("class_distribution"):
        distribution = ", ".join(
            f"{name}={count}"
            for name, count in summary["class_distribution"].items()
        )
        print(f"classes: {distribution}")
    if summary.get("unknown_targets"):
        print(f"WARNING: unexpected target values: {summary['unknown_targets']}")
    gate = "yes" if summary["sufficient_for_training"] else "no"
    print(
        f"sufficient_for_training (>= {schema.MIN_TRAINING_ROWS} rows): {gate}"
    )

    for error in errors:
        print(f"ERROR: {error}")
    if not errors:
        print("RESULT: CSV VALID (safe to train)")
    else:
        print(f"RESULT: CSV INVALID ({len(errors)} error(s))")

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"report written to {out}")

    return EXIT_OK if not errors else EXIT_ERRORS


if __name__ == "__main__":
    sys.exit(main())
