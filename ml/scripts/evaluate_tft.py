#!/usr/bin/env python3
"""Evaluate the trained PyroX TFT forecaster on the held-out TEST span.

The test span (2026-08-23 .. 2026-11-20, 90 days) is used exactly ONCE,
by this script -- never for model selection. The predict-mode dataset is
built from the full history so the 60-day encoder ends the day before
the test span and the 90-day decoder lands exactly on the test span.
Decoder inputs are calendar covariates only; test targets are scored
against predictions but never fed to the network.

Honour rules:
  * refuses to run (exit 3, status ``not_trained``) when artifacts are
    missing -- no metrics are ever invented;
  * metrics come from real predictions on real rows of the SYNTHETIC
    dataset and carry an explicit synthetic scope note;
  * the report records model_version, split dates and library versions
    so every number is traceable.

Usage:
    python ml/scripts/evaluate_tft.py
        [--data CSV] [--splits JSON] [--artifacts DIR] [--report-dir DIR]

Exit codes:
    0  evaluation completed
    1  validation/runtime error
    2  required input files missing
    3  not_trained (no usable artifacts)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tft_lib as lib  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FILES = 2
EXIT_NOT_TRAINED = 3

DEFAULT_REPORT_DIR = REPO_ROOT / "ml" / "reports"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default=str(lib.DEFAULT_DATA))
    parser.add_argument("--splits", default=str(lib.DEFAULT_SPLITS))
    parser.add_argument("--artifacts", default=str(lib.DEFAULT_OUT))
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args(argv)

    data_path = Path(args.data)
    splits_path = Path(args.splits)
    artifacts_dir = Path(args.artifacts)
    if not data_path.is_file():
        print(f"ERROR: no dataset CSV found at {data_path}")
        return EXIT_NO_FILES
    if not splits_path.is_file():
        print(f"ERROR: no splits file found at {splits_path}")
        return EXIT_NO_FILES
    if not lib.artifacts_ready(artifacts_dir):
        print("status: not_trained")
        print(f"detail: no usable TFT artifacts in {artifacts_dir} "
              "(need model.ckpt, dataset.pkl, run_metadata.json, "
              "feature_config.json); run ml/scripts/train_tft.py first")
        return EXIT_NOT_TRAINED

    df = lib.load_timeseries(data_path)
    splits = lib.load_splits(splits_path)
    errors, _ = lib.validate_dataset(df, splits, min_windows=1)
    if errors:
        print("evaluation refused: dataset failed validation")
        for error in errors[:20]:
            print(f"  ERROR: {error}")
        return EXIT_ERROR

    print(f"artifacts: {artifacts_dir}")
    model, _base, metadata = lib.load_artifacts(artifacts_dir)
    print(f"model:     {metadata['model_version']} "
          f"(trained {metadata['trained_at']})")

    test_from = splits["test"]["from"]
    test_to = splits["test"]["to"]
    print(f"test span: {test_from} .. {test_to} "
          f"({splits['test']['days']} days, used once)")

    # Full history: encoder = 60 days before the test span, decoder =
    # the 90 test days (predict mode keeps the last window per series).
    test_dataset = lib.build_predict_dataset(_base, df)
    print(f"test samples: {len(test_dataset)} (one per location)")
    if len(test_dataset) == 0:
        print("ERROR: test dataset is empty -- check split/decoder sizes")
        return EXIT_ERROR

    print("predicting...")
    prediction = lib.predict_long(model, test_dataset,
                                  batch_size=args.batch_size)
    prediction = lib.reconcile_long(prediction)
    actual = lib.actuals_long(df, lib.pd_timestamp(test_from),
                              lib.pd_timestamp(test_to))
    metrics = lib.evaluate_long(prediction, actual)

    pooled = metrics["pooled"]
    print(f"test metrics ({metrics['scope']}):")
    print(f"  pooled  MAE {pooled['mae']:.4f} RMSE {pooled['rmse']:.4f} "
          f"MAPE {pooled['mape_percent']}% pinball "
          f"{pooled['pinball_loss']:.4f} coverage90 "
          f"{pooled['coverage_90_percent']}% (n={pooled['n']})")
    print("  per target:")
    for target in lib.TARGETS:
        entry = metrics["per_target"][target]
        print(f"    {target:<10} MAE {entry['mae']:>9.4f} "
              f"RMSE {entry['rmse']:>9.4f} "
              f"MAPE {entry['mape_percent']}% "
              f"n={entry['n']}")

    report = {
        "evaluated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "model_version": metadata["model_version"],
        "library": metadata.get("library"),
        "artifacts_dir": str(artifacts_dir),
        "test_span": {"from": test_from, "to": test_to,
                      "days": splits["test"]["days"]},
        "split": splits,
        "metrics": metrics,
        "test_samples": int(len(test_dataset)),
        "data_source": "synthetic",
        "is_synthetic": True,
        "note": ("test span evaluated once, after training completed; "
                 "no hyper-parameter was selected on this span"),
    }
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = report_dir / f"eval_tft_{stamp}.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"report written to {report_path}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
