#!/usr/bin/env python3
"""Train the PyroX Random Forest suitability classifier (Phase 6).

Honour rules enforced here (MASTER_PROMPT 5.7):
  * the CSV must pass ml/scripts/validate_labels.py first;
  * fewer than `min_training_rows` reviewed rows -> `insufficient_data`,
    nothing is trained and no artifact is written;
  * the split keeps whole `source_event` groups together (plan section 8)
    with a final untouched test side and a majority-class baseline;
  * everything is seeded and every version/row count is recorded in
    ml/artifacts/<out>/run_metadata.json.

Usage:
    python ml/scripts/train_rf.py --csv <labels.csv>
        [--config ml/configs/rf_baseline.yaml] [--dry-run]

Exit codes:
    0  training completed (or --dry-run passed)
    1  validation/config/dependency error -- training refused
    2  no CSV found at the given path
    3  insufficient_data (fewer than min_training_rows valid rows)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai import tabular_schema as schema  # noqa: E402
from validate_labels import EXIT_NO_CSV  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml ships with the backend
    yaml = None

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INSUFFICIENT = 3

DEFAULT_CONFIG = REPO_ROOT / "ml" / "configs" / "rf_baseline.yaml"


def _load_config(path: Path) -> dict | None:
    if not path.is_file():
        print(f"ERROR: config not found: {path}")
        return None
    if yaml is None:
        print("ERROR: pyyaml is not installed; cannot read config")
        return None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        print(f"ERROR: config not parseable: {exc}")
        return None
    if not isinstance(raw, dict):
        print("ERROR: config must contain a mapping")
        return None
    return raw


def _import_sklearn() -> tuple[object | None, str | None]:
    try:
        from sklearn.ensemble import RandomForestClassifier
    except ImportError:
        return None, (
            "scikit-learn is not installed; run "
            "`pip install -r ml/requirements.txt` before training"
        )
    return RandomForestClassifier, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", required=True, help="ground-truth CSV")
    parser.add_argument(
        "--config", default=str(DEFAULT_CONFIG), help="training config YAML"
    )
    parser.add_argument(
        "--out", default=None,
        help="artifact output directory (overrides config out_dir)",
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="validate and report; never trains")
    args = parser.parse_args(argv)

    config_path = Path(args.config)
    config = _load_config(config_path)
    if config is None:
        return EXIT_ERROR

    csv_path = Path(args.csv)
    if not csv_path.is_file():
        print(f"ERROR: no CSV found at {csv_path}")
        print(
            "Copy ml/templates/rf_ground_truth_template.csv and annotate it -- "
            "see docs/DATASET_ANNOTATION_GUIDE.md section 4."
        )
        return EXIT_NO_CSV

    header, rows = schema.read_csv(csv_path)
    errors = schema.validate_rows(header, rows)
    if errors:
        print("training refused: CSV failed validation")
        for error in errors:
            print(f"  ERROR: {error}")
        print("Run ml/scripts/validate_labels.py for the full report.")
        return EXIT_ERROR

    min_rows = int(config.get("min_training_rows", schema.MIN_TRAINING_ROWS))
    summary = schema.summarize(rows)
    seed = int(config.get("seed", 42))
    test_fraction = float(config.get("test_fraction", 0.2))
    model_name = str(config.get("model", "RandomForestClassifier"))
    out_dir = (
        Path(args.out) if args.out
        else REPO_ROOT / str(config.get("out_dir", "ml/artifacts/rf"))
    )

    print(f"csv: {csv_path}")
    print(f"rows: {summary['rows']}  source_events: {summary['source_events']}")
    print("classes: " + ", ".join(
        f"{name}={count}" for name, count in summary["class_distribution"].items()
    ))
    print(f"config: {config_path} (model={model_name}, seed={seed})")

    rf_class, sklearn_error = _import_sklearn()
    stack = (
        f"scikit-learn available ({_sklearn_version()})"
        if rf_class is not None
        else f"scikit-learn MISSING: {sklearn_error}"
    )

    # Split first: it also enforces >= 2 source events (plan section 8).
    try:
        train_rows, test_rows = schema.split_by_source_event(
            rows, test_fraction=test_fraction, seed=seed
        )
    except ValueError as exc:
        print(f"training refused: {exc}")
        return EXIT_ERROR

    print(
        f"split: train={len(train_rows)} rows "
        f"({len({r['source_event'] for r in train_rows})} events), "
        f"test={len(test_rows)} rows "
        f"({len({r['source_event'] for r in test_rows})} events)"
    )

    # Honest data gate on the TRAINING side -- the same number the
    # serving adapter reads from run_metadata.json (rf_adapter refuses
    # artifacts below this threshold, so the two can never disagree).
    if len(train_rows) < min_rows:
        print("status: insufficient_data")
        print(
            f"detail: {len(train_rows)} training rows after the "
            f"source_event split < min_training_rows={min_rows} "
            f"(total valid rows: {len(rows)}); no model trained, no "
            "artifact written"
        )
        print(f"stack: {stack}")
        if args.dry_run:
            print("dry-run: validation and data gate reported; nothing trained")
            return EXIT_OK
        return EXIT_INSUFFICIENT

    if args.dry_run:
        print(f"stack: {stack}")
        if rf_class is None:
            print(f"dry-run: training would FAIL -- {sklearn_error}")
            return EXIT_ERROR
        print("dry-run: validation passed; nothing trained")
        return EXIT_OK

    if rf_class is None:
        print(f"ERROR: {sklearn_error}")
        return EXIT_ERROR

    # --- real training ------------------------------------------------
    import joblib

    encoder = schema.fit_encoder(train_rows)
    x_train = schema.encode_rows(train_rows, encoder)
    y_train = schema.target_vector(train_rows)
    x_test = schema.encode_rows(test_rows, encoder)
    y_test = schema.target_vector(test_rows)

    model = rf_class(
        n_estimators=int(config.get("n_estimators", 300)),
        max_depth=config.get("max_depth"),
        min_samples_leaf=int(config.get("min_samples_leaf", 2)),
        class_weight=config.get("class_weight", "balanced_subsample"),
        random_state=seed,
        n_jobs=1,  # deterministic on every machine
    )
    model.fit(x_train, y_train)

    y_pred = [str(p) for p in model.predict(x_test)]
    baseline_label = schema.majority_class(train_rows)
    baseline_pred = [baseline_label] * len(y_test)
    report = schema.evaluation_report(y_test, y_pred, baseline_pred)

    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, out_dir / "model.joblib")
    (out_dir / "encoder.json").write_text(
        json.dumps(encoder, indent=2), encoding="utf-8"
    )

    trained_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    model_version = (
        f"rf={_sklearn_version()}|seed={seed}|rows={len(train_rows)}"
    )
    metadata = {
        "status": "trained",
        "trained_at": trained_at,
        "model_version": model_version,
        "config": {key: config[key] for key in sorted(config)},
        "config_path": str(config_path),
        "csv": str(csv_path),
        "csv_sha256": _sha256(csv_path),
        "schema_version": encoder["version"],
        "target": schema.TARGET_COLUMN,
        "target_classes": list(schema.TARGET_CLASSES),
        "label_definition_versions": sorted(
            {row["label_definition_version"] for row in rows}
        ),
        "rows_total": len(rows),
        "training_rows": len(train_rows),
        "test_rows": len(test_rows),
        "training_events": sorted({row["source_event"] for row in train_rows}),
        "test_events": sorted({row["source_event"] for row in test_rows}),
        "class_distribution": summary["class_distribution"],
        "feature_count": len(encoder["feature_order"]),
        "python": sys.version.split()[0],
        "sklearn": _sklearn_version(),
        "test_metrics": report,
        "baseline_class": baseline_label,
        "metrics_scope": (
            "held-out source_event split of the supplied CSV; NOT a claim "
            "of real-world accuracy"
        ),
    }
    (out_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    print(f"model_version: {model_version}")
    print(f"test accuracy: {report['accuracy']:.3f} "
          f"(baseline {baseline_label}: {report['baseline_accuracy']:.3f})")
    for name, values in report["per_class"].items():
        print(
            f"  {name}: precision={values['precision']:.3f} "
            f"recall={values['recall']:.3f} f1={values['f1']:.3f} "
            f"support={int(values['support'])}"
        )
    print(f"artifacts written to {out_dir}")
    print(f"  model.joblib, encoder.json, run_metadata.json")
    return EXIT_OK


def _sklearn_version() -> str:
    try:
        import sklearn

        return sklearn.__version__
    except ImportError:  # pragma: no cover
        return "unknown"


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    sys.exit(main())
