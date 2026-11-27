#!/usr/bin/env python3
"""Run sample fuel-production predictions with the trained XGBoost model.

Loads ``sample_pyrolysis_prediction_inputs.csv`` (features only, no
target), predicts through the SAME ``FuelPredictor`` wrapper the API
serving path uses, clamps each result to the defensible range
[0, 0.95 * feedstock], computes the yield percentage and writes
``sample_pyrolysis_prediction_results.csv``.

Every result row is labelled synthetic/model_predicted with the model
version and timestamp -- an estimate, never a measurement.

Usage:
    python ml/scripts/predict_fuel_production.py
        [--inputs PATH] [--artifacts DIR] [--out PATH]

Exit codes: 0 ok, 1 error, 2 missing inputs/artifact.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from train_xgboost import (  # noqa: E402
    COMPOSITION,
    TARGET,
    _read_csv,
    _row_value,
    FEATURE_COLUMNS,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_CSV = 2

ARTIFACT_DIR = REPO_ROOT / "ml" / "artifacts" / "xgb_fuel"
DEFAULT_INPUTS = (REPO_ROOT / "ml" / "datasets" / "xgboost" /
                  "sample_pyrolysis_prediction_inputs.csv")
DEFAULT_OUT = (REPO_ROOT / "ml" / "datasets" / "xgboost" /
               "sample_pyrolysis_prediction_results.csv")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inputs", default=str(DEFAULT_INPUTS))
    parser.add_argument("--artifacts", default=str(ARTIFACT_DIR))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    inputs_path = Path(args.inputs)
    artifact_dir = Path(args.artifacts)
    if not (artifact_dir / "model.joblib").is_file():
        print(f"ERROR: no trained artifact at {artifact_dir}")
        print("Run: python ml/scripts/train_xgboost.py")
        return EXIT_NO_CSV
    if not inputs_path.is_file():
        print(f"ERROR: no prediction inputs at {inputs_path}")
        print("Run: python ml/scripts/generate_xgboost_dataset.py")
        return EXIT_NO_CSV

    import joblib

    predictor = joblib.load(artifact_dir / "model.joblib")
    metadata = json.loads(
        (artifact_dir / "run_metadata.json").read_text(encoding="utf-8")
    )
    header, rows = _read_csv(inputs_path)
    if TARGET in header:
        print("ERROR: inputs file must not contain the target column")
        return EXIT_ERROR
    missing = [c for c in FEATURE_COLUMNS if c not in header]
    if missing:
        print(f"ERROR: inputs missing columns: {', '.join(missing)}")
        return EXIT_ERROR

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    for index, row in enumerate(rows, start=1):
        features = {c: _row_value(row, c) for c in FEATURE_COLUMNS}
        raw = float(predictor.predict([features])[0])
        total = float(row["total_feedstock_kg"])
        predicted = max(0.0, min(raw, 0.95 * total))
        yield_pct = predicted / total * 100.0 if total > 0 else 0.0
        results.append({
            "sample_id": row.get("record_id") or f"PRED-{index:03d}",
            "batch_id": row.get("batch_id", ""),
            "plant_id": row.get("plant_id", ""),
            "total_feedstock_kg": total,
            **{c: row[c] for c in COMPOSITION},
            "predicted_oil_yield_kg": round(predicted, 2),
            "predicted_yield_percentage": round(yield_pct, 2),
            "model_version": metadata.get("model_version"),
            "prediction_timestamp": timestamp,
            "data_source": "synthetic",
            "prediction_status": "model_predicted_estimate",
            "is_synthetic": "true",
            "note": ("estimate from a model trained on SYNTHETIC data; "
                     "not a measured plant result"),
        })

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    print(f"model_version: {metadata.get('model_version')}")
    print(f"predicted {len(results)} samples -> {out_path}")
    for row in results[:5]:
        print(f"  {row['sample_id']}: "
              f"{row['predicted_oil_yield_kg']} kg "
              f"({row['predicted_yield_percentage']}% of "
              f"{row['total_feedstock_kg']} kg)")
    if len(results) > 5:
        print(f"  ... {len(results) - 5} more")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
