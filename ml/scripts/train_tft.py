#!/usr/bin/env python3
"""Train the PyroX TFT waste-availability forecaster.

Honour rules enforced here (MASTER_PROMPT sections 8.1-8.10):

  * the CSV must carry every required column, finite non-negative
    values, intact synthetic labelling and a strictly chronological
    split with a validation AND test span wide enough for the 90-day
    decoder -- otherwise training is REFUSED;
  * fewer than ``min_windows`` training windows -> ``insufficient_data``:
    nothing is trained, no artifact is written (exit 3), the same
    gate the serving adapter reads from run_metadata.json;
  * the split is CHRONOLOGICAL (train -> validation -> test). The
    trainer only ever sees the train span; the validation span is used
    once per epoch for early stopping; the test span is NEVER touched
    here (``evaluate_tft.py`` touches it exactly once);
  * ``EncoderNormalizer`` refits per encoder window, so validation
    windows cannot leak future statistics;
  * the future decoder reads calendar covariates only -- future target
    values are never model inputs;
  * metrics are computed from real predictions on real rows of the
    SYNTHETIC dataset and carry an explicit synthetic scope note;
  * everything is seeded and recorded in run_metadata.json.

Artifacts written to ``ml/artifacts/tft/`` (git-ignored):
    model.ckpt, dataset.pkl, feature_config.json, run_metadata.json,
    model_metadata.json, val_metrics.json,
    validation_actual_vs_predicted.png, validation_per_target_mae.png,
    logs/ (CSV training log)

Usage:
    python ml/scripts/train_tft.py
        [--data CSV] [--splits JSON] [--out DIR]
        [--seed N] [--max-epochs N] [--batch-size N] [--smoke] [--dry-run]

Exit codes:
    0  training completed (or --dry-run passed)
    1  validation/config/dependency error -- training refused
    2  no dataset CSV found at the given path
    3  insufficient_data (fewer than min_windows training windows)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tft_lib as lib  # noqa: E402  (path must be set first)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_CSV = 2
EXIT_INSUFFICIENT = 3

DEFAULT_MIN_WINDOWS = 100
DEFAULT_MAX_EPOCHS = 60
DEFAULT_BATCH_SIZE = 64
DEFAULT_LR = 1e-3
DEFAULT_HIDDEN = 16
DEFAULT_HEADS = 4
DEFAULT_DROPOUT = 0.1
DEFAULT_HIDDEN_CONT = 8
EARLY_STOP_PATIENCE = 8


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default=str(lib.DEFAULT_DATA))
    parser.add_argument("--splits", default=str(lib.DEFAULT_SPLITS))
    parser.add_argument("--out", default=str(lib.DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=lib.SEED)
    parser.add_argument("--max-epochs", type=int, default=DEFAULT_MAX_EPOCHS)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--min-windows", type=int, default=DEFAULT_MIN_WINDOWS)
    parser.add_argument("--smoke", action="store_true",
                        help="1 epoch, 5 batches: verifies the full "
                             "pipeline only, writes to a scratch dir")
    parser.add_argument("--dry-run", action="store_true",
                        help="validate and report; never trains")
    args = parser.parse_args(argv)

    data_path = Path(args.data)
    splits_path = Path(args.splits)
    if not data_path.is_file():
        print(f"ERROR: no dataset CSV found at {data_path}")
        print("Run: python ml/scripts/generate_tft_dataset.py")
        return EXIT_NO_CSV
    if not splits_path.is_file():
        print(f"ERROR: no splits file found at {splits_path}")
        print("Run: python ml/scripts/generate_tft_dataset.py")
        return EXIT_NO_CSV

    df = lib.load_timeseries(data_path)
    splits = lib.load_splits(splits_path)
    errors, windows = lib.validate_dataset(df, splits,
                                           min_windows=args.min_windows)
    if errors:
        print("training refused: dataset failed validation")
        for error in errors[:20]:
            print(f"  ERROR: {error}")
        return EXIT_ERROR

    n_locations = int(df["location_id"].nunique())
    train_days = int(splits["train"]["days"])
    print(f"data:    {data_path} ({len(df)} rows, {n_locations} locations "
          f"x {splits['days_per_location']} days)")
    print(f"split:   train {splits['train']['from']}..{splits['train']['to']} "
          f"({train_days}d) | val {splits['validation']['from']}"
          f"..{splits['validation']['to']} ({splits['validation']['days']}d) "
          f"| test {splits['test']['from']}..{splits['test']['to']} "
          f"({splits['test']['days']}d, untouched here)")
    print(f"windows: {windows} training windows "
          f"({train_days} - {lib.ENCODER_LENGTH} - {lib.DECODER_LENGTH} + 1)"
          f" x {n_locations} locations")

    if windows < args.min_windows:
        print("status: insufficient_data")
        print(f"detail: {windows} training windows < "
              f"min_windows={args.min_windows}; no model trained, "
              "no artifact written")
        return EXIT_INSUFFICIENT

    if args.dry_run:
        print("dry-run: validation passed; nothing trained")
        return EXIT_OK

    try:
        import lightning.pytorch as pl
        import torch
        from lightning.pytorch.callbacks import (EarlyStopping,
                                                 ModelCheckpoint)
        from pytorch_forecasting import __version__ as pf_version
    except ImportError as exc:
        print(f"ERROR: dependency missing: {exc}")
        return EXIT_ERROR

    out_dir = Path(args.out)
    if args.smoke:
        out_dir = out_dir.parent / "tft_smoke"
        args.max_epochs = 1
        args.batch_size = min(args.batch_size, 32)
    out_dir.mkdir(parents=True, exist_ok=True)

    pl.seed_everything(args.seed, workers=True)

    train_df = lib.training_frame(df, splits)
    # Validation history spans train+validation; predict mode then places
    # the 90-day decoder exactly on the validation span (days 185..274).
    val_history = lib.history_until(df, splits, "validation")

    print("building datasets...")
    training = lib.build_training_dataset(train_df)
    val_dataset = lib.build_predict_dataset(training, val_history)
    print(f"  train windows: {len(training)} | val samples: "
          f"{len(val_dataset)} (one per location)")

    print("building model...")
    model = lib.build_model(
        training, learning_rate=DEFAULT_LR, hidden_size=DEFAULT_HIDDEN,
        attention_head_size=DEFAULT_HEADS, dropout=DEFAULT_DROPOUT,
        hidden_continuous_size=DEFAULT_HIDDEN_CONT,
    )
    print(f"  parameters: {model.size():,}")

    checkpoint = ModelCheckpoint(
        dirpath=str(out_dir),
        filename="model",
        monitor="val_loss",
        mode="min",
        save_top_k=1,
        enable_version_counter=False,
    )
    early_stop = EarlyStopping(
        monitor="val_loss", mode="min",
        patience=EARLY_STOP_PATIENCE, check_finite=True,
    )
    trainer = pl.Trainer(
        max_epochs=args.max_epochs,
        accelerator="cpu",
        devices=1,
        gradient_clip_val=0.1,
        callbacks=[checkpoint, early_stop],
        logger=pl.loggers.CSVLogger(save_dir=str(out_dir), name="logs"),
        enable_checkpointing=True,
        enable_progress_bar=not args.smoke,
        enable_model_summary=True,
        deterministic=True,
        num_sanity_val_steps=2,
        limit_train_batches=5 if args.smoke else 1.0,
        limit_val_batches=5 if args.smoke else 1.0,
    )

    print(f"training: max_epochs={args.max_epochs} "
          f"batch_size={args.batch_size} lr={DEFAULT_LR} seed={args.seed} "
          f"device=cpu")
    started = datetime.now(timezone.utc)
    trainer.fit(
        model,
        train_dataloaders=training.to_dataloader(
            batch_size=args.batch_size, train=True, num_workers=0),
        val_dataloaders=val_dataset.to_dataloader(
            batch_size=args.batch_size, train=False, num_workers=0),
    )
    finished = datetime.now(timezone.utc)
    elapsed = (finished - started).total_seconds()

    best_path = checkpoint.best_model_path
    if not best_path:
        print("ERROR: no checkpoint was produced (val_loss never finite)")
        return EXIT_ERROR
    print(f"best checkpoint: {best_path} "
          f"(val_loss={checkpoint.best_model_score:.6f})")

    # Reload the best weights, then evaluate ONCE on the validation span.
    model = lib.load_model_from_checkpoint(best_path)
    model.eval()
    print("evaluating best model on the validation span...")
    val_pred = lib.predict_long(model, val_dataset,
                                batch_size=args.batch_size)
    val_pred = lib.reconcile_long(val_pred)
    val_from = lib.pd_timestamp(splits["validation"]["from"])
    val_to = lib.pd_timestamp(splits["validation"]["to"])
    val_actual = lib.actuals_long(val_history, val_from, val_to)
    val_metrics = lib.evaluate_long(val_pred, val_actual)
    _print_metrics("validation", val_metrics)

    if args.smoke:
        print("smoke run complete -- scratch artifacts in", out_dir)
        return EXIT_OK

    # --- artifacts -----------------------------------------------------
    lib.save_pickle(training, out_dir / "dataset.pkl")

    feature_config = {
        "targets": lib.TARGETS,
        "polymer_targets": lib.POLYMERS,
        "quantiles": lib.QUANTILES,
        "point_prediction": "median (q50)",
        "encoder_length": lib.ENCODER_LENGTH,
        "decoder_length": lib.DECODER_LENGTH,
        "time_varying_known_reals": lib.KNOWN_REALS,
        "time_varying_unknown_reals": lib.UNKNOWN_REALS,
        "static_categoricals": lib.STATIC_CATEGORICALS,
        "static_reals": lib.STATIC_REALS,
        "group_ids": ["location_id"],
        "units": {target: "kg" for target in lib.TARGETS},
        "reconciliation": ("clip at 0; polymer categories rescaled to "
                           "sum to predicted total"),
    }
    (out_dir / "feature_config.json").write_text(
        json.dumps(feature_config, indent=2), encoding="utf-8")

    (out_dir / "val_metrics.json").write_text(
        json.dumps(val_metrics, indent=2), encoding="utf-8")

    trained_at = finished.strftime("%Y-%m-%dT%H:%M:%SZ")
    model_version = (f"tft={pf_version}|seed={args.seed}"
                     f"|train_days={train_days}|targets={len(lib.TARGETS)}")
    metadata = {
        "status": "trained",
        "trained_at": trained_at,
        "training_seconds": round(elapsed, 1),
        "model_version": model_version,
        "library": (f"pytorch-forecasting {pf_version} | "
                    f"torch {torch.__version__} | "
                    f"lightning {pl.__version__}"),
        "targets": lib.TARGETS,
        "target_units": "kg",
        "encoder_length": lib.ENCODER_LENGTH,
        "decoder_length": lib.DECODER_LENGTH,
        "quantiles": lib.QUANTILES,
        "hyperparameters": {
            "learning_rate": DEFAULT_LR,
            "hidden_size": DEFAULT_HIDDEN,
            "attention_head_size": DEFAULT_HEADS,
            "dropout": DEFAULT_DROPOUT,
            "hidden_continuous_size": DEFAULT_HIDDEN_CONT,
            "batch_size": args.batch_size,
            "max_epochs": args.max_epochs,
            "gradient_clip_val": 0.1,
            "early_stopping_patience": EARLY_STOP_PATIENCE,
            "monitor": "val_loss (quantile loss, best checkpoint)",
        },
        "epochs_run": trainer.current_epoch,
        "best_val_loss": round(float(checkpoint.best_model_score), 6),
        "train_windows": len(training),
        "validation_samples": len(val_dataset),
        "locations": n_locations,
        "split": splits,
        "validation_metrics": val_metrics,
        "test_metrics": None,
        "test_metrics_note": (
            "test span is evaluated once by ml/scripts/evaluate_tft.py; "
            "never used for model selection"
        ),
        "metrics_scope": lib.METRICS_SCOPE,
        "data_source": "synthetic",
        "is_synthetic": True,
        "assumptions": lib.ASSUMPTIONS,
        "dataset_files": {"timeseries": str(data_path),
                          "splits": str(splits_path)},
        "python": sys.version.split()[0],
    }
    (out_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8")
    (out_dir / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8")

    _write_plots(out_dir, val_pred, val_actual)

    print(f"model_version: {model_version}")
    print(f"artifacts written to {out_dir}")
    print("  model.ckpt, dataset.pkl, feature_config.json, "
          "run_metadata.json, model_metadata.json, val_metrics.json, "
          "validation_actual_vs_predicted.png, "
          "validation_per_target_mae.png, logs/")
    return EXIT_OK


def _print_metrics(label: str, metrics: dict) -> None:
    pooled = metrics["pooled"]
    total = metrics.get("total_kg") or {}
    print(f"{label} metrics ({metrics['scope']}):")
    print(f"  pooled  MAE {pooled['mae']:.4f} RMSE {pooled['rmse']:.4f} "
          f"MAPE {pooled['mape_percent']}% pinball "
          f"{pooled['pinball_loss']:.4f} coverage90 "
          f"{pooled['coverage_90_percent']}% (n={pooled['n']})")
    if total:
        print(f"  total_kg MAE {total['mae']:.4f} RMSE {total['rmse']:.4f} "
              f"MAPE {total['mape_percent']}% (n={total['n']})")


def _write_plots(out_dir: Path, val_pred, val_actual) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("note: matplotlib missing; plots skipped")
        return

    merged = val_pred.merge(val_actual, on=["location_id", "time_idx",
                                            "target"], how="inner")
    total = merged[merged["target"] == "total_kg"]

    fig, ax = plt.subplots(figsize=(7, 6))
    ax.scatter(total["actual"], total["q50"], s=14, alpha=0.6)
    if len(total):
        low = min(total["actual"].min(), total["q50"].min())
        high = max(total["actual"].max(), total["q50"].max())
        ax.plot([low, high], [low, high], "r--", linewidth=1)
    ax.set_xlabel("actual total waste (kg) -- synthetic validation span")
    ax.set_ylabel("TFT forecast (kg)")
    ax.set_title("TFT actual vs forecast (validation span)")
    fig.tight_layout()
    fig.savefig(out_dir / "validation_actual_vs_predicted.png", dpi=120)
    plt.close(fig)

    per_target = merged.groupby("target").apply(
        lambda g: (g["q50"] - g["actual"]).abs().mean(),
        include_groups=False,
    ).reindex(lib.TARGETS)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(per_target.index, per_target.values)
    ax.set_xlabel("MAE (kg) -- synthetic validation span")
    ax.set_title("TFT per-target MAE")
    fig.tight_layout()
    fig.savefig(out_dir / "validation_per_target_mae.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    sys.exit(main())
