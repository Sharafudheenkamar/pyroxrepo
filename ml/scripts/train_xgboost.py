#!/usr/bin/env python3
"""Train the PyroX XGBoost pyrolysis fuel-production regressor.

Honour rules enforced here (MASTER_PROMPT sections 8.1-8.10):

  * the CSV must carry every required feature column, consistent
    feedstock quantities (categories sum to total), non-negative
    values and a non-negative target within defensible limits --
    otherwise training is REFUSED;
  * fewer than `min_training_rows` rows -> `insufficient_data`,
    nothing is trained and no artifact is written (exit 3), the same
    gate the serving adapter reads from run_metadata.json;
  * batches (``batch_id``) are split GROUP-AWARE so replicate runs of
    one batch can never leak between train and validation; the
    independent test CSV is a disjoint set of batches and is touched
    ONCE, at final evaluation;
  * hyper-parameters are tuned on the validation split ONLY;
  * metrics (MAE / RMSE / R2) are computed on the held-out test set --
    never invented, never rounded up;
  * the saved ``model.joblib`` is a full sklearn Pipeline (imputer ->
    one-hot -> XGBRegressor) so the serving adapter can pass RAW
    feature dicts straight to ``predict``;
  * everything is seeded and recorded in run_metadata.json.

The dataset is SYNTHETIC (academic demonstration); metadata records
``data_source=synthetic`` and metrics carry a synthetic scope note.

Usage:
    python ml/scripts/train_xgboost.py
        [--train-csv PATH] [--test-csv PATH] [--out DIR]
        [--seed N] [--dry-run]

Exit codes:
    0  training completed (or --dry-run passed)
    1  validation/config/dependency error -- training refused
    2  no CSV found at the given path
    3  insufficient_data (fewer than min_training_rows rows)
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

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_CSV = 2
EXIT_INSUFFICIENT = 3

DEFAULT_TRAIN = (REPO_ROOT / "ml" / "datasets" / "xgboost" /
                 "sample_pyrolysis_training_synthetic.csv")
DEFAULT_TEST = (REPO_ROOT / "ml" / "datasets" / "xgboost" /
                "sample_pyrolysis_test_synthetic.csv")
DEFAULT_OUT = REPO_ROOT / "ml" / "artifacts" / "xgb_fuel"
DEFAULT_MIN_ROWS = 100
DEFAULT_SEED = 42

TARGET = "actual_oil_yield_kg"
COMPOSITION = ["hdpe_kg", "pp_kg", "ldpe_kg", "lldpe_kg",
               "pet_kg", "ps_kg", "pvc_kg", "other_kg"]
CATEGORICALS = ["sorting_quality", "reactor_type", "plant_id"]
NUMERICS = COMPOSITION + [
    "total_feedstock_kg", "moisture_percent", "contamination_percent",
    "mixed_plastic_indicator", "temperature_c", "processing_duration_min",
    "heating_rate_c_per_min",
]
FEATURE_COLUMNS = NUMERICS + CATEGORICALS   # raw order for serving
REQUIRED_COLUMNS = (["record_id", "batch_id"] + FEATURE_COLUMNS
                    + [TARGET, "data_source", "is_synthetic"])

#: Validation grid -- tuned on the validation split ONLY.
GRID = [
    {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.05},
    {"n_estimators": 200, "max_depth": 5, "learning_rate": 0.05},
    {"n_estimators": 400, "max_depth": 5, "learning_rate": 0.05},
    {"n_estimators": 400, "max_depth": 7, "learning_rate": 0.05},
    {"n_estimators": 200, "max_depth": 5, "learning_rate": 0.10},
    {"n_estimators": 400, "max_depth": 5, "learning_rate": 0.10},
    {"n_estimators": 400, "max_depth": 7, "learning_rate": 0.10},
    {"n_estimators": 600, "max_depth": 5, "learning_rate": 0.05},
]
FIXED = {"subsample": 0.9, "colsample_bytree": 0.9,
         "min_child_weight": 1, "objective": "reg:squarederror",
         "n_jobs": 1, "tree_method": "hist"}

UNITS = {
    "actual_oil_yield_kg": "kg",
    "total_feedstock_kg": "kg",
    "moisture_percent": "percent (0-100)",
    "contamination_percent": "percent (0-100)",
    "temperature_c": "degC",
    "processing_duration_min": "minutes",
    "heating_rate_c_per_min": "degC/min",
}

ASSUMPTIONS = [
    "training data is SYNTHETIC (ml/datasets/xgboost README)",
    "polymer sums validated against total_feedstock_kg (+-0.11 kg)",
    "group-aware split by batch_id; test batches are disjoint",
    "hyper-parameters tuned on validation MAE only",
    "predicted yield clamped at serving time to [0, 0.95 * feedstock]",
    "estimate is process- and feedstock-specific; not a measurement",
]


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = [dict(row) for row in reader]
        return list(reader.fieldnames or []), rows


def _f(row: dict, column: str) -> float:
    return float(row[column])


def validate_rows(header: list[str], rows: list[dict],
                  *, require_target: bool,
                  allow_identity: bool) -> list[str]:
    errors: list[str] = []
    missing = [c for c in REQUIRED_COLUMNS
               if c not in header and not (c == TARGET and not require_target)]
    if missing:
        errors.append(f"missing columns: {', '.join(missing)}")
        return errors
    if not rows:
        errors.append("CSV has no data rows")
        return errors

    seen_records: set[str] = set()
    batches: set[str] = set()
    for index, row in enumerate(rows, start=2):
        try:
            comp_sum = sum(_f(row, c) for c in COMPOSITION)
            total = _f(row, "total_feedstock_kg")
        except (TypeError, ValueError) as exc:
            errors.append(f"line {index}: non-numeric quantity ({exc})")
            continue
        if abs(comp_sum - total) > 0.11:
            errors.append(
                f"line {index}: composition sum {comp_sum:.2f} != "
                f"total {total:.2f}"
            )
        for column in NUMERICS:
            try:
                value = _f(row, column)
            except (TypeError, ValueError):
                errors.append(f"line {index}: non-numeric {column}")
                continue
            if value < 0:
                errors.append(f"line {index}: negative {column}")
        if row.get("data_source") != "synthetic" or \
                row.get("is_synthetic") != "true":
            errors.append(f"line {index}: synthetic labelling missing")
        rid = row.get("record_id", "")
        if rid in seen_records:
            errors.append(f"line {index}: duplicate record_id {rid}")
        seen_records.add(rid)
        batches.add(row.get("batch_id", ""))
        if require_target:
            try:
                target = _f(row, TARGET)
            except (TypeError, ValueError):
                errors.append(f"line {index}: missing/invalid target")
                continue
            if target < 0:
                errors.append(f"line {index}: negative target")
            elif target > 0.95 * _f(row, "total_feedstock_kg") + 0.11:
                errors.append(
                    f"line {index}: target exceeds 0.95 * feedstock"
                )
        elif TARGET in header:
            errors.append(
                "prediction inputs must NOT contain the target column"
            )
        for column in CATEGORICALS:
            if not str(row.get(column, "")).strip():
                errors.append(f"line {index}: empty {column}")
    if len(batches) < 2:
        errors.append("need at least 2 distinct batch_id values")
    return errors


def _group_split(rows: list[dict], val_fraction: float, seed: int
                 ) -> tuple[list[dict], list[dict]]:
    """Group-aware split: whole batches go to one side only."""
    import random

    batches = sorted({row["batch_id"] for row in rows})
    rng = random.Random(seed)
    rng.shuffle(batches)
    val_count = max(1, int(round(len(batches) * val_fraction)))
    val_batches = set(batches[:val_count])
    train = [r for r in rows if r["batch_id"] not in val_batches]
    val = [r for r in rows if r["batch_id"] in val_batches]
    return train, val


def _metrics(actual: list[float], predicted: list[float]) -> dict:
    import math

    n = len(actual)
    errors = [p - a for a, p in zip(actual, predicted)]
    mae = sum(abs(e) for e in errors) / n
    rmse = math.sqrt(sum(e * e for e in errors) / n)
    mean = sum(actual) / n
    sst = sum((a - mean) ** 2 for a in actual)
    sse = sum(e * e for e in errors)
    r2 = 1.0 - (sse / sst) if sst > 0 else 0.0
    return {"mae": round(mae, 6), "rmse": round(rmse, 6),
            "r2": round(r2, 6), "n": n}


def _build_pipeline(params: dict, seed: int):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder

    from xgboost import XGBRegressor

    numeric_pipe = Pipeline([
        ("impute", SimpleImputer(strategy="median")),
    ])
    categorical_pipe = Pipeline([
        ("impute", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    preprocessor = ColumnTransformer([
        ("num", numeric_pipe, NUMERICS),
        ("cat", categorical_pipe, CATEGORICALS),
    ])
    model = XGBRegressor(
        random_state=seed, **{**FIXED, **params},
    )
    return Pipeline([("preprocess", preprocessor), ("model", model)])


def _xy(rows: list[dict]):
    """Typed DataFrame in FEATURE_COLUMNS order + target vector."""
    import pandas as pd

    records = [{c: _row_value(r, c) for c in FEATURE_COLUMNS}
               for r in rows]
    features = pd.DataFrame(records, columns=FEATURE_COLUMNS)
    targets = [_f(r, TARGET) for r in rows]
    return features, targets


def _row_value(row: dict, column: str):
    raw = row.get(column, "")
    if column in NUMERICS:
        try:
            return float(raw)
        except (TypeError, ValueError):
            return float("nan")   # imputer handles it
    return str(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train-csv", default=str(DEFAULT_TRAIN))
    parser.add_argument("--test-csv", default=str(DEFAULT_TEST))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--min-rows", type=int, default=DEFAULT_MIN_ROWS)
    parser.add_argument("--dry-run", action="store_true",
                        help="validate and report; never trains")
    args = parser.parse_args(argv)

    train_path = Path(args.train_csv)
    test_path = Path(args.test_csv)
    if not train_path.is_file():
        print(f"ERROR: no training CSV found at {train_path}")
        print("Run: python ml/scripts/generate_xgboost_dataset.py")
        return EXIT_NO_CSV
    if not test_path.is_file():
        print(f"ERROR: no test CSV found at {test_path}")
        return EXIT_NO_CSV

    header, train_rows = _read_csv(train_path)
    test_header, test_rows = _read_csv(test_path)
    errors = validate_rows(header, train_rows, require_target=True,
                           allow_identity=True)
    errors += [f"test: {e}" for e in
               validate_rows(test_header, test_rows, require_target=True,
                             allow_identity=True)]
    if errors:
        print("training refused: CSV failed validation")
        for error in errors[:20]:
            print(f"  ERROR: {error}")
        return EXIT_ERROR

    train_batches = {r["batch_id"] for r in train_rows}
    test_batches = {r["batch_id"] for r in test_rows}
    if train_batches & test_batches:
        print("training refused: batch leakage between train and test")
        return EXIT_ERROR

    print(f"train csv: {train_path} ({len(train_rows)} rows, "
          f"{len(train_batches)} batches)")
    print(f"test csv:  {test_path} ({len(test_rows)} rows, "
          f"{len(test_batches)} batches, disjoint)")

    if len(train_rows) < args.min_rows:
        print("status: insufficient_data")
        print(f"detail: {len(train_rows)} training rows < "
              f"min_training_rows={args.min_rows}; no model trained, "
              "no artifact written")
        return EXIT_INSUFFICIENT

    if args.dry_run:
        print("dry-run: validation passed; nothing trained")
        return EXIT_OK

    try:
        import joblib
        import xgboost
    except ImportError as exc:
        print(f"ERROR: dependency missing: {exc}")
        return EXIT_ERROR

    split_train, split_val = _group_split(
        train_rows, val_fraction=0.2, seed=args.seed
    )
    print(f"split: train={len(split_train)} rows "
          f"({len({r['batch_id'] for r in split_train})} batches), "
          f"val={len(split_val)} rows "
          f"({len({r['batch_id'] for r in split_val})} batches)")

    x_train, y_train = _xy(split_train)
    x_val, y_val = _xy(split_val)

    print("tuning on validation MAE (validation split only):")
    best = None
    for params in GRID:
        pipeline = _build_pipeline(params, args.seed)
        pipeline.fit(x_train, y_train)
        prediction = pipeline.predict(x_val)
        score = _metrics(y_val, [float(p) for p in prediction])
        print(f"  {params} -> val MAE {score['mae']:.4f} "
              f"RMSE {score['rmse']:.4f} R2 {score['r2']:.4f}")
        if best is None or score["mae"] < best[1]["mae"]:
            best = (params, score, pipeline)
    params, val_metrics, _ = best
    print(f"best: {params} (val MAE {val_metrics['mae']:.4f})")

    # Final fit on ALL training rows with the winning parameters.
    x_all, y_all = _xy(train_rows)
    pipeline = _build_pipeline(params, args.seed)
    pipeline.fit(x_all, y_all)

    # Independent test evaluation -- touched exactly once.
    x_test, y_test = _xy(test_rows)
    test_pred = [float(p) for p in pipeline.predict(x_test)]
    test_metrics = _metrics(y_test, test_pred)
    print(f"test metrics: MAE {test_metrics['mae']:.4f} "
          f"RMSE {test_metrics['rmse']:.4f} R2 {test_metrics['r2']:.4f} "
          f"(n={test_metrics['n']})")

    # --- artifacts -----------------------------------------------------
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    from ai.xgb_adapter import FuelPredictor

    joblib.dump(
        FuelPredictor(pipeline, FEATURE_COLUMNS, NUMERICS),
        out_dir / "model.joblib",
    )
    joblib.dump(pipeline.named_steps["preprocess"],
                out_dir / "preprocessor.joblib")

    # Native booster JSON (informational copy of the same model).
    try:
        pipeline.named_steps["model"].save_model(
            str(out_dir / "trained_model.json")
        )
    except Exception as exc:  # pragma: no cover - xgboost format detail
        print(f"note: booster json not written ({exc})")

    # Feature importance over transformed feature names.
    pre = pipeline.named_steps["preprocess"]
    model = pipeline.named_steps["model"]
    try:
        names = list(pre.get_feature_names_out())
    except Exception:  # pragma: no cover
        names = [f"f{i}" for i in range(model.n_features_in_)]
    importances = {
        name: round(float(value), 6)
        for name, value in zip(names, model.feature_importances_)
    }
    (out_dir / "feature_importance.json").write_text(
        json.dumps(importances, indent=2, sort_keys=True), encoding="utf-8"
    )
    _write_plots(out_dir, importances, y_test, test_pred)

    feature_config = {
        "feature_columns": FEATURE_COLUMNS,
        "numerics": NUMERICS,
        "categoricals": CATEGORICALS,
        "composition_columns": COMPOSITION,
        "target": TARGET,
        "units": UNITS,
        "encoding": "median impute + one-hot (handle_unknown=ignore)",
    }
    (out_dir / "feature_config.json").write_text(
        json.dumps(feature_config, indent=2), encoding="utf-8"
    )

    trained_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    model_version = (f"xgb={xgboost.__version__}|seed={args.seed}"
                     f"|rows={len(train_rows)}")
    metadata = {
        "status": "trained",
        "trained_at": trained_at,
        "model_version": model_version,
        "library": f"xgboost {xgboost.__version__}",
        "target": TARGET,
        "target_units": "kg",
        "feature_columns": FEATURE_COLUMNS,
        "feature_count": len(FEATURE_COLUMNS),
        "units": UNITS,
        "assumptions": ASSUMPTIONS,
        "rows_total": len(train_rows),
        "training_rows": len(train_rows),
        "validation_rows": len(split_val),
        "test_rows": len(test_rows),
        "training_batches": len(train_batches),
        "test_batches": len(test_batches),
        "group_split": "group-aware by batch_id (no batch leakage)",
        "hyperparameters": {**FIXED, **params},
        "tuning": {
            "grid_size": len(GRID),
            "selection_metric": "validation MAE",
            "validation_metrics": val_metrics,
        },
        "test_metrics": test_metrics,
        "metrics_scope": (
            "held-out SYNTHETIC test batches; synthetic-data "
            "demonstration metrics, NOT real-plant accuracy"
        ),
        "data_source": "synthetic",
        "is_synthetic": True,
        "dataset_files": {
            "train": str(train_path),
            "test": str(test_path),
        },
        "python": sys.version.split()[0],
    }
    (out_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    # Spec-style alias name (same content, documented in README).
    (out_dir / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    print(f"model_version: {model_version}")
    print(f"artifacts written to {out_dir}")
    print("  model.joblib, preprocessor.joblib, trained_model.json, "
          "feature_config.json, run_metadata.json, "
          "model_metadata.json, feature_importance.json, "
          "feature_importance.png, actual_vs_predicted.png")
    return EXIT_OK


def _write_plots(out_dir: Path, importances: dict, actual: list[float],
                 predicted: list[float]) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("note: matplotlib missing; plots skipped")
        return

    top = sorted(importances.items(), key=lambda kv: kv[1])[-15:]
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.barh([k for k, _ in top], [v for _, v in top])
    ax.set_xlabel("importance (gain)")
    ax.set_title("XGBoost feature importance (synthetic fuel model)")
    fig.tight_layout()
    fig.savefig(out_dir / "feature_importance.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 6))
    ax.scatter(actual, predicted, s=12, alpha=0.6)
    low = min(min(actual), min(predicted))
    high = max(max(actual), max(predicted))
    ax.plot([low, high], [low, high], "r--", linewidth=1)
    ax.set_xlabel("actual oil yield (kg) -- synthetic test set")
    ax.set_ylabel("predicted oil yield (kg)")
    ax.set_title("Actual vs predicted (held-out synthetic test)")
    fig.tight_layout()
    fig.savefig(out_dir / "actual_vs_predicted.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    sys.exit(main())
