#!/usr/bin/env python3
"""Evaluate a trained PyroX YOLO artifact on the dataset test split.

Honesty rules (MASTER_PROMPT phase 4 / AI plan section 5):

  * No trained weights on disk -> prints ``not_trained`` and exits 2.
    It never fabricates metrics for an untrained model.
  * Metrics written to ``ml/reports/eval_<run>_<timestamp>.json`` are
    the real values returned by the Ultralytics validation run, plus
    the sha256 of the evaluated weights so a report always points at
    exactly one artifact.

Usage:
    python ml/scripts/eval_yolo.py --run ml/artifacts/yolo11n_baseline \
        --dataset ml/datasets/myset [--split test]

Exit codes:
    0  evaluation completed, report written
    1  config/IO error
    2  not_trained (no weights) or dependencies/dataset missing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_TRAINED = 2


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_weights(run_dir: Path, preferred: str = "best.pt") -> Path | None:
    # Ultralytics writes into ``<run_dir>/weights/``; older hand-placed
    # artifacts sat directly in the run dir, so check both.
    for base in (run_dir / "weights", run_dir):
        for name in (preferred, "last.pt", "best.onnx"):
            candidate = base / name
            if candidate.is_file():
                return candidate
    return None


def _flatten_metrics(results) -> dict:
    """Extract real scalar metrics from an Ultralytics Results object."""
    metrics: dict = {}
    box = getattr(results, "box", None)
    if box is not None:
        map50 = getattr(box, "map50", None)
        map5095 = getattr(box, "map", None)
        if map50 is not None:
            metrics["mAP50"] = float(map50)
        if map5095 is not None:
            metrics["mAP50-95"] = float(map5095)
    speed = getattr(results, "speed", None)
    if isinstance(speed, dict):
        metrics["speed_ms"] = {str(k): float(v) for k, v in speed.items()}
    results_dict = getattr(results, "results_dict", None)
    if isinstance(results_dict, dict):
        for key, value in results_dict.items():
            try:
                metrics[str(key)] = float(value)
            except (TypeError, ValueError):
                pass
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--run",
        default=str(REPO_ROOT / "ml" / "artifacts" / "yolo11n_baseline"),
        help="training run directory containing best.pt/last.pt",
    )
    parser.add_argument(
        "--dataset",
        default=str(REPO_ROOT / "ml" / "datasets" / "default"),
        help="dataset root containing data.yaml",
    )
    parser.add_argument(
        "--split",
        default="test",
        choices=("test", "val", "train"),
        help="split to evaluate on (test by default; never the training loop)",
    )
    parser.add_argument(
        "--imgsz", type=int, default=640, help="inference size"
    )
    args = parser.parse_args(argv)

    run_dir = Path(args.run)
    weights = find_weights(run_dir) if run_dir.is_dir() else None
    if weights is None:
        print("status: not_trained")
        print(
            f"reason: no weights found in {run_dir} "
            "(expected best.pt or last.pt)."
        )
        print(
            "Train first: python ml/scripts/train_yolo.py --dataset "
            "<dataset> (requires a validated dataset, see "
            "docs/DATASET_ANNOTATION_GUIDE.md)."
        )
        return EXIT_NOT_TRAINED

    dataset = Path(args.dataset)
    data_yaml = dataset / "data.yaml"
    if not data_yaml.is_file():
        print("status: insufficient_data")
        print(f"reason: dataset data.yaml not found at {data_yaml}")
        return EXIT_NOT_TRAINED

    try:
        from ultralytics import YOLO
    except ImportError:
        print("status: not_configured")
        print(
            "reason: ultralytics is not installed; evaluation cannot run. "
            "Install instructions: ml/README.md."
        )
        return EXIT_NOT_TRAINED

    try:
        model = YOLO(str(weights))
        results = model.val(
            data=str(data_yaml),
            split=args.split,
            imgsz=args.imgsz,
            verbose=False,
        )
    except Exception as exc:  # noqa: BLE001 - report honestly, never fake
        print(f"ERROR: evaluation failed: {exc}")
        return EXIT_ERROR

    metrics = _flatten_metrics(results)
    if not metrics:
        print("ERROR: evaluation returned no metrics; nothing recorded")
        return EXIT_ERROR

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_name = run_dir.name
    reports_dir = REPO_ROOT / "ml" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"eval_{run_name}_{timestamp}.json"

    report = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "status": "completed",
        "run": str(run_dir),
        "weights": {
            "path": str(weights),
            "sha256": sha256_file(weights),
            "bytes": weights.stat().st_size,
        },
        "dataset": str(dataset),
        "split": args.split,
        "imgsz": args.imgsz,
        "metrics": metrics,
        "provenance": "model_predicted",
        "note": (
            "Metrics are the real output of the Ultralytics validation "
            "run over the on-disk test split; no values are synthetic."
        ),
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"weights: {weights} (sha256 {report['weights']['sha256'][:12]}...)")
    print(f"split: {args.split}")
    for key, value in metrics.items():
        print(f"metric {key}: {value}")
    print(f"report written to {report_path}")
    print("RESULT: evaluation completed")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
