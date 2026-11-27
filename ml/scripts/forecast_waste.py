#!/usr/bin/env python3
"""Generate 7/30/90-day waste forecasts with the trained PyroX TFT.

Reads the 60-day encoder windows in ``sample_waste_forecast_inputs.csv``
(ending the day before the forecast origin), appends 90 future calendar
rows with FINITE ZERO for unknown reals/targets (pytorch-forecasting
forbids NA), and runs quantile prediction. The decoder consumes calendar
covariates only -- future target values are never model inputs.

Honour rules:
  * refuses to run (exit 3, status ``not_trained``) when artifacts are
    missing -- no forecast is ever invented;
  * output rows carry ``data_source=synthetic``, ``is_synthetic=true``
    and a ``provenance=model_predicted`` label: a forecast is NOT a
    measurement and NOT a verified credit input;
  * point forecast = reconciled median (q50); the q10/q90 columns are
    sums of DAILY marginal quantiles and are labelled as such.

Usage:
    python ml/scripts/forecast_waste.py
        [--inputs CSV] [--splits JSON] [--artifacts DIR] [--out CSV]

Exit codes:
    0  forecast written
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

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tft_lib as lib  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FILES = 2
EXIT_NOT_TRAINED = 3

DEFAULT_INPUTS = (REPO_ROOT / "ml" / "datasets" / "tft" /
                  "sample_waste_forecast_inputs.csv")
DEFAULT_OUT = REPO_ROOT / "ml" / "reports" / "sample_waste_forecast_results.csv"
HORIZONS = [7, 30, 90]
PROVENANCE = "model_predicted (TFT quantile median, reconciled)"


def build_future_rows(inputs: pd.DataFrame, splits: dict) -> pd.DataFrame:
    """Append 90 future calendar rows per location (finite zeros only)."""
    origin = pd.Timestamp(splits["validation"]["to"])
    frames = []
    for location, group in inputs.groupby("location_id", sort=True):
        last = group.sort_values("time_idx").iloc[-1]
        last_time = int(last["time_idx"])
        dates = pd.date_range(origin + pd.Timedelta(days=1), periods=90,
                              freq="D")
        future = pd.DataFrame({
            "record_id": [f"FUTURE-{location}-{d.date()}" for d in dates],
            "date": dates,
            "location_id": location,
            "location_name": last["location_name"],
            "spec_id": last["spec_id"],
            "district": last["district"],
            "latitude": float(last["latitude"]),
            "longitude": float(last["longitude"]),
            "location_type": last["location_type"],
            # unknown reals/targets: finite 0, never NaN (library rule)
            **{target: 0.0 for target in lib.TARGETS},
            "submission_count": 0.0,
            "collection_count": 0.0,
            "completed_collection_count": 0.0,
            "pending_kg": 0.0,
            "day_of_week": np.asarray(dates.dayofweek, dtype=float),
            "month": np.asarray(dates.month, dtype=float),
            "is_weekend": np.asarray(dates.dayofweek >= 5, dtype=float),
            "data_source": "synthetic",
            "is_synthetic": True,
        })
        future["time_idx"] = np.arange(last_time + 1,
                                       last_time + 91, dtype=np.int64)
        frames.append(future)
    return pd.concat(frames, ignore_index=True)


def aggregate_horizons(long_df: pd.DataFrame, origin: str,
                       model_version: str) -> pd.DataFrame:
    rows = []
    for location, group in long_df.groupby("location_id", sort=True):
        # long format: 8 target rows per day -> select days per target
        by_target = {
            target: part.sort_values("time_idx")
            for target, part in group.groupby("target")
        }
        location_name = group["location_name"].iloc[0]
        total_series = by_target["total_kg"]
        for horizon in HORIZONS:
            if len(total_series) < horizon:
                continue
            window = total_series.head(horizon)
            record = {
                "forecast_id": f"FCST-{location}-D{horizon}",
                "location_id": location,
                "location_name": location_name,
                "horizon_days": horizon,
                "forecast_origin_date": origin,
                "forecast_start_date": str(
                    window["date"].iloc[0].date()),
                "forecast_end_date": str(window["date"].iloc[-1].date()),
            }
            for polymer in lib.POLYMERS:
                record[polymer] = round(
                    float(by_target[polymer].head(horizon)["q50"].sum()),
                    2)
            record["predicted_total_kg"] = round(
                float(window["q50"].sum()), 2)
            record["q10_total_kg_sum_of_daily"] = round(
                float(window["q10"].sum()), 2)
            record["q90_total_kg_sum_of_daily"] = round(
                float(window["q90"].sum()), 2)
            record["model_version"] = model_version
            record["data_source"] = "synthetic"
            record["is_synthetic"] = "true"
            record["provenance"] = PROVENANCE
            rows.append(record)
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inputs", default=str(DEFAULT_INPUTS))
    parser.add_argument("--splits", default=str(lib.DEFAULT_SPLITS))
    parser.add_argument("--artifacts", default=str(lib.DEFAULT_OUT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args(argv)

    inputs_path = Path(args.inputs)
    splits_path = Path(args.splits)
    artifacts_dir = Path(args.artifacts)
    if not inputs_path.is_file():
        print(f"ERROR: no forecast inputs found at {inputs_path}")
        print("Run: python ml/scripts/generate_tft_dataset.py")
        return EXIT_NO_FILES
    if not splits_path.is_file():
        print(f"ERROR: no splits file found at {splits_path}")
        return EXIT_NO_FILES
    if not lib.artifacts_ready(artifacts_dir):
        print("status: not_trained")
        print(f"detail: no usable TFT artifacts in {artifacts_dir}; "
              "run ml/scripts/train_tft.py first -- no forecast is "
              "produced without a trained model")
        return EXIT_NOT_TRAINED

    splits = lib.load_splits(splits_path)
    model, base, metadata = lib.load_artifacts(artifacts_dir)
    print(f"model:     {metadata['model_version']} "
          f"(trained {metadata['trained_at']})")

    inputs = pd.read_csv(inputs_path)
    inputs["date"] = pd.to_datetime(inputs["date"])
    start = pd.Timestamp(splits["start_date"])
    inputs["time_idx"] = (inputs["date"] - start).dt.days.astype("int64")
    inputs = inputs.sort_values(["location_id", "time_idx"])
    window_days = int(splits["forecast_input_window"]["days"])
    counts = inputs.groupby("location_id").size()
    if not (counts == window_days).all():
        print(f"ERROR: encoder windows must be {window_days} days per "
              f"location; got {counts.to_dict()}")
        return EXIT_ERROR
    if [t for t in lib.TARGETS if t not in inputs.columns]:
        print("ERROR: forecast inputs are missing target columns")
        return EXIT_ERROR

    origin = str(pd.Timestamp(splits["validation"]["to"]).date())
    print(f"inputs:    {inputs_path} ({len(inputs)} rows, "
          f"{inputs['location_id'].nunique()} locations x "
          f"{window_days} days, ending {origin})")

    future = build_future_rows(inputs, splits)
    combined = pd.concat([inputs, future], ignore_index=True)
    combined["time_idx"] = combined["time_idx"].astype("int64")
    dataset = lib.build_predict_dataset(base, combined)
    print(f"samples:   {len(dataset)} (one 60+90 window per location)")

    print("forecasting 90 days ahead...")
    long_df = lib.predict_long(model, dataset, batch_size=args.batch_size)
    long_df = lib.reconcile_long(long_df)
    long_df = long_df.merge(
        inputs[["location_id", "location_name"]].drop_duplicates(),
        on="location_id", how="left",
    )
    long_df["date"] = pd.Timestamp(start) + pd.to_timedelta(
        long_df["time_idx"], unit="D")

    results = aggregate_horizons(long_df, origin, metadata["model_version"])
    polymer_sum = results[lib.POLYMERS].sum(axis=1)
    if not np.allclose(polymer_sum, results["predicted_total_kg"],
                       atol=0.51):
        print("ERROR: polymer breakdown does not sum to predicted total")
        return EXIT_ERROR
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(out_path, index=False)

    print(f"forecast results ({results['data_source'].iloc[0]}, "
          f"{len(results)} rows):")
    for horizon in HORIZONS:
        subset = results[results["horizon_days"] == horizon]
        if subset.empty:
            continue
        print(f"  {horizon:>2}-day: total {subset['predicted_total_kg'].sum():>10.1f} kg "
              f"across {len(subset)} locations "
              f"(q10 sum {subset['q10_total_kg_sum_of_daily'].sum():.1f} / "
              f"q90 sum {subset['q90_total_kg_sum_of_daily'].sum():.1f})")

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "model_version": metadata["model_version"],
        "forecast_origin_date": origin,
        "encoder_window": splits["forecast_input_window"],
        "horizons_days": HORIZONS,
        "locations": int(results["location_id"].nunique()),
        "rows": int(len(results)),
        "totals_kg": {
            str(h): round(float(
                results.loc[results["horizon_days"] == h,
                            "predicted_total_kg"].sum()), 2)
            for h in HORIZONS
        },
        "provenance": PROVENANCE,
        "quantile_band_note": ("q10/q90 columns are sums of daily "
                               "marginal quantiles, not joint bounds"),
        "data_source": "synthetic",
        "is_synthetic": True,
        "disclaimer": ("model forecast of waste availability; NOT a "
                       "measurement, NOT verified actual production and "
                       "never sufficient on its own to award credits"),
    }
    summary_path = out_path.with_suffix(".json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"written:   {out_path}")
    print(f"summary:   {summary_path}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
