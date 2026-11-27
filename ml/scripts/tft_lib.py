"""Shared helpers for the PyroX TFT waste-forecast scripts.

Used by ``train_tft.py``, ``evaluate_tft.py`` and ``forecast_waste.py``
so dataset construction, prediction shaping, reconciliation and metrics
are identical everywhere (single source of truth).

Design facts this module encodes (verified against the installed
pytorch-forecasting 1.8.0 source):

  * ``TimeSeriesDataSet`` forbids NA/inf in any real/categorical/
    target column -- future forecast rows therefore carry finite 0
    for unknown reals/targets, never NaN;
  * targets are encoder-only inputs: the decoder reads
    ``time_varying_known_reals`` only, so future target=0 is never
    consumed by the network;
  * ``model.predict(mode="quantiles")`` returns, per target, a
    ``(n, timesteps, n_quantiles)`` tensor ALREADY in original kg
    scale (the network output is de-normalized with the per-encoder
    ``target_scale``), in the quantile order the loss was built with;
  * ``return_index=True`` yields the FIRST decoder ``time_idx`` plus
    decoded group ids -- full time grids are reconstructed by offset;
  * ``EncoderNormalizer`` refits on each encoder window, so validation
    and test windows never leak future statistics.

Honesty rules: every helper preserves ``data_source`` / ``is_synthetic``
labels, and metric dicts are always accompanied by a scope note --
these are SYNTHETIC demonstration metrics, not real-plant accuracy.
"""
from __future__ import annotations

import json
import math
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = (REPO_ROOT / "ml" / "datasets" / "tft" /
                "sample_waste_timeseries_synthetic.csv")
DEFAULT_SPLITS = REPO_ROOT / "ml" / "datasets" / "tft" / "splits.json"
DEFAULT_OUT = REPO_ROOT / "ml" / "artifacts" / "tft"

SEED = 42

TARGETS = ["pet_kg", "hdpe_kg", "pp_kg", "ldpe_kg", "pvc_kg", "ps_kg",
           "other_kg", "total_kg"]
POLYMERS = TARGETS[:7]
QUANTILES = [0.1, 0.5, 0.9]

KNOWN_REALS = ["time_idx", "day_of_week", "month", "is_weekend"]
UNKNOWN_REALS = TARGETS + ["submission_count", "collection_count",
                           "completed_collection_count", "pending_kg"]
STATIC_CATEGORICALS = ["location_id", "location_type"]
STATIC_REALS = ["latitude", "longitude"]

ENCODER_LENGTH = 60
DECODER_LENGTH = 90

REQUIRED_COLUMNS = [
    "record_id", "date", "location_id", "location_name", "spec_id",
    "district", "latitude", "longitude", "location_type",
] + TARGETS + [
    "submission_count", "collection_count", "completed_collection_count",
    "pending_kg", "day_of_week", "month", "is_weekend",
    "data_source", "is_synthetic",
]

METRICS_SCOPE = (
    "held-out SYNTHETIC chronological split; academic demonstration "
    "metrics, NOT real-plant accuracy"
)

ASSUMPTIONS = [
    "dataset is SYNTHETIC (ml/datasets/tft README), seed=42",
    "chronological split: train -> validation -> test, no shuffling",
    "encoder 60 days / decoder 90 days; targets are encoder-only "
    "inputs (future target values are never read by the network)",
    "quantile loss (0.1/0.5/0.9); point prediction = median (q50)",
    "predictions clipped at 0 and polymer categories rescaled to sum "
    "to the predicted total (reconciliation)",
    "estimate is a model forecast of waste availability, not a "
    "measurement and not a credit decision",
]


# --------------------------------------------------------------------------
# dataset loading + validation
# --------------------------------------------------------------------------
def load_timeseries(path: Path | str) -> pd.DataFrame:
    """Load the waste time series and add the integer ``time_idx``."""
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    start = df["date"].min()
    df["time_idx"] = (df["date"] - start).dt.days.astype("int64")
    df = df.sort_values(["location_id", "time_idx"]).reset_index(drop=True)
    return df


def load_splits(path: Path | str) -> dict:
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def pd_timestamp(value: str) -> pd.Timestamp:
    return pd.Timestamp(value)


def validate_dataset(df: pd.DataFrame, splits: dict,
                     min_windows: int = 100) -> tuple[list[str], int]:
    """Return (errors, training_window_count). Refuses bad data."""
    errors: list[str] = []
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        return [f"missing columns: {', '.join(missing)}"], 0
    if df.empty:
        return ["time series has no rows"], 0

    numeric = sorted(set(
        TARGETS + KNOWN_REALS[1:] + UNKNOWN_REALS[len(TARGETS):]
        + ["latitude", "longitude"]
    ))
    for column in numeric:
        if not np.isfinite(df[column].to_numpy(dtype=float)).all():
            errors.append(f"column {column} contains NA/inf")
        elif (df[column] < 0).any():
            errors.append(f"column {column} has negative values")

    synthetic_ok = (df["data_source"] == "synthetic") & (
        df["is_synthetic"].astype(str).str.lower() == "true"
    )
    if not synthetic_ok.all():
        errors.append("synthetic labelling (data_source/is_synthetic) "
                      "missing on some rows")
    if df["record_id"].duplicated().any():
        errors.append("duplicate record_id values")

    per_location = df.groupby("location_id")["time_idx"]
    expected_days = int(splits.get("days_per_location", 0))
    for location, group in per_location:
        if expected_days and len(group) != expected_days:
            errors.append(f"location {location}: {len(group)} days, "
                          f"expected {expected_days}")
        indices = np.sort(group.to_numpy())
        if not np.array_equal(indices, np.arange(len(indices))):
            errors.append(f"location {location}: non-contiguous time_idx")

    # split sanity: chronological, no overlap, decoder fits in each phase
    train_to = pd.Timestamp(splits["train"]["to"])
    val_from = pd.Timestamp(splits["validation"]["from"])
    val_to = pd.Timestamp(splits["validation"]["to"])
    test_from = pd.Timestamp(splits["test"]["from"])
    if not train_to < val_from <= val_to < test_from:
        errors.append("splits are not strictly chronological")
    val_days = int(splits["validation"]["days"])
    test_days = int(splits["test"]["days"])
    if val_days < DECODER_LENGTH:
        errors.append(f"validation span {val_days} < decoder "
                      f"{DECODER_LENGTH} days")
    if test_days < DECODER_LENGTH:
        errors.append(f"test span {test_days} < decoder "
                      f"{DECODER_LENGTH} days")

    train_days = int(splits["train"]["days"])
    n_locations = df["location_id"].nunique()
    windows = max(0, train_days - ENCODER_LENGTH - DECODER_LENGTH + 1) \
        * n_locations
    if windows < min_windows:
        errors.append(f"only {windows} training windows "
                      f"< min_windows={min_windows}")
    if errors:
        return errors, windows
    return [], windows


def training_frame(df: pd.DataFrame, splits: dict) -> pd.DataFrame:
    return df[df["date"] <= pd.Timestamp(splits["train"]["to"])].copy()


def history_until(df: pd.DataFrame, splits: dict, phase: str) -> pd.DataFrame:
    """All rows up to the end of ``phase`` (train or validation).

    Predict-mode datasets take the LAST window per location, so the
    decoder lands exactly on the requested phase while the encoder
    stays inside earlier (already observed) history.
    """
    key = "train" if phase == "train" else "validation"
    return df[df["date"] <= pd.Timestamp(splits[key]["to"])].copy()


# --------------------------------------------------------------------------
# dataset + model construction
# --------------------------------------------------------------------------
def build_training_dataset(df: pd.DataFrame):
    from pytorch_forecasting.data import TimeSeriesDataSet

    return TimeSeriesDataSet(
        df,
        time_idx="time_idx",
        target=TARGETS,
        group_ids=["location_id"],
        min_encoder_length=ENCODER_LENGTH,
        max_encoder_length=ENCODER_LENGTH,
        min_prediction_length=DECODER_LENGTH,
        max_prediction_length=DECODER_LENGTH,
        static_categoricals=STATIC_CATEGORICALS,
        static_reals=STATIC_REALS,
        time_varying_known_reals=KNOWN_REALS,
        time_varying_unknown_reals=UNKNOWN_REALS,
        allow_missing_timesteps=False,
    )


def build_predict_dataset(base, df: pd.DataFrame):
    """Predict-mode dataset: exactly one 60+90 window per location."""
    from pytorch_forecasting.data import TimeSeriesDataSet

    return TimeSeriesDataSet.from_dataset(
        base, df, predict=True, stop_randomization=True,
    )


def build_model(training, learning_rate: float = 1e-3, hidden_size: int = 16,
                attention_head_size: int = 4, dropout: float = 0.1,
                hidden_continuous_size: int = 8):
    from pytorch_forecasting import TemporalFusionTransformer
    from pytorch_forecasting.metrics import QuantileLoss

    return TemporalFusionTransformer.from_dataset(
        training,
        learning_rate=learning_rate,
        hidden_size=hidden_size,
        attention_head_size=attention_head_size,
        dropout=dropout,
        hidden_continuous_size=hidden_continuous_size,
        loss=QuantileLoss(quantiles=QUANTILES),
        log_interval=-1,
        reduce_on_plateau_patience=4,
    )


# --------------------------------------------------------------------------
# artifacts
# --------------------------------------------------------------------------
def save_pickle(obj, path: Path) -> None:
    with Path(path).open("wb") as handle:
        pickle.dump(obj, handle)


def load_pickle(path: Path):
    with Path(path).open("rb") as handle:
        return pickle.load(handle)


def load_model_from_checkpoint(path: Path | str):
    """Load a trained TFT from a Lightning checkpoint (CPU)."""
    from pytorch_forecasting import TemporalFusionTransformer

    model = TemporalFusionTransformer.load_from_checkpoint(
        str(path), map_location="cpu",
    )
    model.eval()
    return model


def load_artifacts(out_dir: Path | str):
    """Load (model, base_dataset, metadata) from an artifact directory."""
    out_dir = Path(out_dir)
    metadata = json.loads((out_dir / "run_metadata.json").read_text(
        encoding="utf-8"))
    dataset = load_pickle(out_dir / "dataset.pkl")
    model = load_model_from_checkpoint(out_dir / "model.ckpt")
    return model, dataset, metadata


def artifacts_ready(out_dir: Path | str) -> bool:
    out_dir = Path(out_dir)
    required = ["model.ckpt", "dataset.pkl", "run_metadata.json",
                "feature_config.json"]
    return all((out_dir / name).is_file() for name in required)


# --------------------------------------------------------------------------
# prediction shaping
# --------------------------------------------------------------------------
def _quantile_order(model) -> list[float]:
    loss = model.loss
    metrics = getattr(loss, "metrics", [loss])
    quantiles = list(metrics[0].quantiles)
    return [float(q) for q in quantiles]


def predict_long(model, dataset, batch_size: int = 64) -> pd.DataFrame:
    """Run quantile prediction and return a long DataFrame.

    Columns: location_id, time_idx, target, q10, q50, q90 (kg).
    """
    quantiles = _quantile_order(model)
    result = model.predict(
        dataset, mode="quantiles", return_index=True,
        batch_size=batch_size, num_workers=0,
        trainer_kwargs=dict(enable_progress_bar=False, logger=False),
    )
    index = result.index
    outputs = result.output
    if len(outputs) != len(TARGETS):
        raise RuntimeError(f"expected {len(TARGETS)} target outputs, "
                           f"got {len(outputs)}")
    positions = {q: i for i, q in enumerate(quantiles)}
    try:
        q10_i, q50_i, q90_i = (positions[0.1], positions[0.5],
                               positions[0.9])
    except KeyError as exc:
        raise RuntimeError(f"model quantiles {quantiles} do not include "
                           "0.1/0.5/0.9") from exc

    locations = index["location_id"].to_numpy()
    starts = index["time_idx"].to_numpy(dtype=np.int64)
    frames = []
    for target, tensor in zip(TARGETS, outputs):
        array = tensor.detach().cpu().numpy()
        if array.ndim != 3 or array.shape[2] <= max(q10_i, q50_i, q90_i):
            raise RuntimeError(f"unexpected quantile shape for {target}: "
                               f"{array.shape}")
        n, steps, _ = array.shape
        time_grid = starts[:, None] + np.arange(steps)[None, :]
        frames.append(pd.DataFrame({
            "location_id": np.repeat(locations, steps),
            "time_idx": time_grid.reshape(-1),
            "target": target,
            "q10": array[:, :, q10_i].reshape(-1),
            "q50": array[:, :, q50_i].reshape(-1),
            "q90": array[:, :, q90_i].reshape(-1),
        }))
    long_df = pd.concat(frames, ignore_index=True)
    for column in ("q10", "q50", "q90"):
        long_df[column] = long_df[column].clip(lower=0.0)
    return long_df


def reconcile_long(long_df: pd.DataFrame) -> pd.DataFrame:
    """Clip at 0 and make polymers sum exactly to the predicted total.

    Edge case: if all polymer predictions are (near) zero the scaling
    factor is undefined and the total is set to 0 -- recorded, never
    silently faked.
    """
    wide = long_df.pivot_table(
        index=["location_id", "time_idx"], columns="target",
        values="q50", aggfunc="first",
    ).reset_index()
    for target in TARGETS:
        if target not in wide.columns:
            wide[target] = 0.0
        wide[target] = wide[target].clip(lower=0.0)
    polymer_sum = wide[POLYMERS].sum(axis=1)
    total = wide["total_kg"].copy()
    scaled = pd.DataFrame(index=wide.index, columns=POLYMERS, dtype=float)
    for polymer in POLYMERS:
        scaled[polymer] = np.where(
            polymer_sum > 1e-9,
            wide[polymer] * total / polymer_sum.replace(0.0, np.nan),
            0.0,
        )
    wide = pd.concat([wide[["location_id", "time_idx"]], scaled], axis=1)
    wide["total_kg"] = np.where(polymer_sum > 1e-9, total, 0.0)
    reconciled = wide.melt(
        id_vars=["location_id", "time_idx"], var_name="target",
        value_name="q50",
    )
    merged = long_df.merge(
        reconciled, on=["location_id", "time_idx", "target"],
        how="left", suffixes=("", "_rec"),
    )
    merged["q50"] = merged["q50_rec"].fillna(merged["q50"])
    return merged.drop(columns=["q50_rec"])


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def pinball_loss(actual: np.ndarray, quantile_values: dict[float,
                                                           np.ndarray]
                 ) -> float:
    """Mean pinball loss across the configured quantiles.

    pytorch-forecasting's QuantileLoss multiplies pinball by 2; the
    same convention is used here so numbers match ``val_loss`` scale.
    """
    total = 0.0
    count = 0
    for quantile, predicted in quantile_values.items():
        error = actual - predicted
        loss = np.maximum(quantile * error, (quantile - 1.0) * error)
        total += float(np.sum(2.0 * loss))
        count += actual.size
    return total / max(count, 1)


def regression_metrics(frame: pd.DataFrame) -> dict:
    """Metrics for a long frame with columns actual, q10, q50, q90."""
    actual = frame["actual"].to_numpy(dtype=float)
    predicted = frame["q50"].to_numpy(dtype=float)
    error = predicted - actual
    n = len(actual)
    mae = float(np.mean(np.abs(error))) if n else float("nan")
    rmse = float(math.sqrt(np.mean(error ** 2))) if n else float("nan")
    nonzero = actual != 0
    mape = (float(np.mean(np.abs(error[nonzero] / actual[nonzero])) * 100)
            if nonzero.any() else float("nan"))
    inside = (actual >= frame["q10"].to_numpy(dtype=float)) & \
             (actual <= frame["q90"].to_numpy(dtype=float))
    coverage = float(np.mean(inside)) if n else float("nan")
    return {
        "mae": round(mae, 6),
        "rmse": round(rmse, 6),
        "mape_percent": round(mape, 6) if mape == mape else None,
        "pinball_loss": round(pinball_loss(actual, {
            0.1: frame["q10"].to_numpy(dtype=float),
            0.5: predicted,
            0.9: frame["q90"].to_numpy(dtype=float),
        }), 6),
        "coverage_90_percent": round(coverage * 100, 6),
        "n": int(n),
    }


def evaluate_long(long_df: pd.DataFrame,
                  actual_df: pd.DataFrame) -> dict:
    """Join predictions with actuals and compute per-target + pooled
    metrics. ``actual_df`` needs location_id, time_idx, target, actual.
    """
    merged = long_df.merge(
        actual_df, on=["location_id", "time_idx", "target"], how="inner",
    )
    if merged.empty:
        raise RuntimeError("no overlapping rows between predictions and "
                           "actuals")
    per_target = {}
    for target, group in merged.groupby("target"):
        per_target[target] = regression_metrics(group)
    pooled = regression_metrics(merged)
    return {
        "per_target": per_target,
        "pooled": pooled,
        "total_kg": per_target.get("total_kg"),
        "scope": METRICS_SCOPE,
    }


def actuals_long(df: pd.DataFrame, start: pd.Timestamp,
                 end: pd.Timestamp) -> pd.DataFrame:
    """Melt actual target values in [start, end] to the long format."""
    window = df[(df["date"] >= start) & (df["date"] <= end)]
    long_df = window.melt(
        id_vars=["location_id", "time_idx"], value_vars=TARGETS,
        var_name="target", value_name="actual",
    )
    return long_df
