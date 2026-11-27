#!/usr/bin/env python3
"""Evaluate the trained XGBoost fuel model on the independent test set.

Loads the saved artifact (the SAME wrapper the serving adapter uses),
re-reads the disjoint test CSV, and recomputes MAE / RMSE / R2 from
scratch. Metrics are printed and saved as a JSON report; nothing is
estimated or carried over from training metadata.

Usage:
    python ml/scripts/evaluate_xgboost.py [--test-csv PATH]
        [--artifacts DIR] [--out-report PATH]

Exit codes: 0 ok, 1 error, 2 missing csv/artifact.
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

from train_xgboost import (  # noqa: E402
    DEFAULT_TEST,
    DEFAULT_OUT,
    TARGET,
    _metrics,
    _read_csv,
    _xy,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_CSV = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--test-csv", default=str(DEFAULT_TEST))
    parser.add_argument("--artifacts", default=str(DEFAULT_OUT))
    parser.add_argument("--out-report", default=None)
    args = parser.parse_args(argv)

    artifact_dir = Path(args.artifacts)
    model_path = artifact_dir / "model.joblib"
    metadata_path = artifact_dir / "run_metadata.json"
    test_path = Path(args.test_csv)
    if not model_path.is_file() or not metadata_path.is_file():
        print(f"ERROR: no trained artifact at {artifact_dir}")
        print("Run: python ml/scripts/train_xgboost.py")
        return EXIT_NO_CSV
    if not test_path.is_file():
        print(f"ERROR: no test CSV at {test_path}")
        return EXIT_NO_CSV

    import joblib

    predictor = joblib.load(model_path)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    _, test_rows = _read_csv(test_path)
    x_test, y_test = _xy(test_rows)
    predicted = [float(p) for p in predictor.predict(x_test)]

    # Defensible-limit clamp mirrors serving behaviour.
    clamped = [
        max(0.0, min(p, 0.95 * float(r["total_feedstock_kg"])))
        for p, r in zip(predicted, test_rows)
    ]
    metrics = _metrics(y_test, clamped)
    report = {
        "evaluated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "model_version": metadata.get("model_version"),
        "test_csv": str(test_path),
        "test_rows": len(test_rows),
        "test_batches": len({r["batch_id"] for r in test_rows}),
        "target": TARGET,
        "metrics": metrics,
        "metrics_scope": (
            "held-out SYNTHETIC test batches; synthetic-data "
            "demonstration metrics, NOT real-plant accuracy"
        ),
        "data_source": "synthetic",
        "is_synthetic": True,
    }

    out_report = Path(args.out_report) if args.out_report else (
        REPO_ROOT / "ml" / "reports" /
        f"eval_xgboost_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_report.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"model_version: {metadata.get('model_version')}")
    print(f"test rows: {len(test_rows)} "
          f"({report['test_batches']} disjoint batches)")
    print(f"MAE  {metrics['mae']:.4f} kg")
    print(f"RMSE {metrics['rmse']:.4f} kg")
    print(f"R2   {metrics['r2']:.4f}")
    print("scope: synthetic held-out test (not real-plant accuracy)")
    print(f"report: {out_report}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
