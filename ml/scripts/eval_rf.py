#!/usr/bin/env python3
"""Evaluate a trained PyroX Random Forest artifact on a labelled CSV.

Never invents metrics: if no artifact directory exists the script
reports ``not_trained`` and exits 2 without producing numbers.

Usage:
    python ml/scripts/eval_rf.py --csv <labels.csv>
        [--model ml/artifacts/rf] [--json out.json]

Exit codes:
    0  evaluation completed with real metrics
    1  validation/dependency error -- evaluation refused
    2  no model artifact found -> status `not_trained`
    3  CSV has too few rows for an honest evaluation (< 10 rows)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai import tabular_schema as schema  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_TRAINED = 2
EXIT_TOO_SMALL = 3

MIN_EVAL_ROWS = 10
DEFAULT_MODEL_DIR = REPO_ROOT / "ml" / "artifacts" / "rf"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", required=True, help="labelled CSV to evaluate on")
    parser.add_argument(
        "--model", default=str(DEFAULT_MODEL_DIR), help="artifact directory"
    )
    parser.add_argument("--json", dest="json_out", help="write report JSON here")
    args = parser.parse_args(argv)

    model_dir = Path(args.model)
    metadata_path = model_dir / "run_metadata.json"
    model_path = model_dir / "model.joblib"
    encoder_path = model_dir / "encoder.json"

    if not (metadata_path.is_file() and model_path.is_file()
            and encoder_path.is_file()):
        print("status: not_trained")
        print(
            f"detail: no trained artifact found in {model_dir} "
            "(model.joblib / encoder.json / run_metadata.json missing)"
        )
        print(
            "Train one with ml/scripts/train_rf.py on a validated, "
            "sufficiently large ground-truth CSV first."
        )
        return EXIT_NOT_TRAINED

    csv_path = Path(args.csv)
    if not csv_path.is_file():
        print(f"ERROR: no CSV found at {csv_path}")
        return EXIT_ERROR

    header, rows = schema.read_csv(csv_path)
    errors = schema.validate_rows(header, rows)
    if errors:
        print("evaluation refused: CSV failed validation")
        for error in errors:
            print(f"  ERROR: {error}")
        return EXIT_ERROR
    if len(rows) < MIN_EVAL_ROWS:
        print(
            f"status: insufficient_data ({len(rows)} rows < {MIN_EVAL_ROWS} "
            "required for an honest evaluation)"
        )
        return EXIT_TOO_SMALL

    try:
        import joblib
    except ImportError:
        print("ERROR: joblib is not installed (pip install -r ml/requirements.txt)")
        return EXIT_ERROR

    model = joblib.load(model_path)
    encoder = json.loads(encoder_path.read_text(encoding="utf-8"))
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

    # Same encoder that training used -- features can never drift.
    x = schema.encode_rows(rows, encoder)
    y_true = schema.target_vector(rows)
    y_pred = [str(value) for value in model.predict(x)]

    baseline_label = schema.majority_class(rows)
    baseline_pred = [baseline_label] * len(rows)
    report = schema.evaluation_report(y_true, y_pred, baseline_pred)

    result = {
        "status": "evaluated",
        "evaluated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_dir": str(model_dir),
        "model_version": metadata.get("model_version"),
        "model_trained_at": metadata.get("trained_at"),
        "csv": str(csv_path),
        "csv_sha256": _sha256(csv_path),
        "rows": len(rows),
        "baseline_class": baseline_label,
        "metrics": report,
        "note": (
            "Metrics describe only the supplied CSV; they are not a claim "
            "of real-world accuracy. Compare against the majority baseline "
            "before trusting the model."
        ),
    }

    print(f"model_version: {metadata.get('model_version')}")
    print(f"evaluated on: {csv_path} ({len(rows)} rows)")
    print(f"accuracy: {report['accuracy']:.3f} "
          f"(baseline {baseline_label}: {report['baseline_accuracy']:.3f}, "
          f"delta {report['delta_vs_baseline']:+.3f})")
    for name, values in report["per_class"].items():
        print(
            f"  {name}: precision={values['precision']:.3f} "
            f"recall={values['recall']:.3f} f1={values['f1']:.3f} "
            f"support={int(values['support'])}"
        )
    print("confusion_matrix (rows=true, cols=pred):")
    for truth, line in report["confusion_matrix"].items():
        print(f"  {truth}: {line}")

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"report written to {out}")
    return EXIT_OK


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    sys.exit(main())
