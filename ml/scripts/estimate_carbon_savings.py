#!/usr/bin/env python3
"""Estimate carbon-savings POTENTIAL from TFT waste forecasts.

Combines three honestly-labelled inputs:

  1. ``sample_waste_forecast_results.csv`` -- model-predicted waste
     availability (produced by ``forecast_waste.py``);
  2. ``sample_carbon_savings_inputs.csv`` -- per-location emission
     factor (1.5 kg CO2e/kg, ``factor_version=sample-v1``) explicitly
     labelled "illustrative academic assumption (NOT a validated
     emission factor)";
  3. a documented recovery-rate assumption (0.65, same value the
     dataset generator used for its sample rows).

Output columns separate clearly:

  * ``potential_kg_co2e``  = forecast x recovery x factor
    -> rule-derived from a MODEL FORECAST, therefore UNVERIFIED;
  * ``verified_kg_co2e``   = 0 while no verified actual-production
    records exist. Final credits must never be awarded from
    predictions alone (MASTER_PROMPT rule).

Nothing here is measured: every row carries ``data_source=synthetic``,
``is_synthetic=true`` and a verification status.

Usage:
    python ml/scripts/estimate_carbon_savings.py
        [--forecast CSV] [--carbon-inputs CSV] [--out CSV]

Exit codes:
    0  estimates written
    1  validation/runtime error
    2  required input files missing (run forecast_waste.py /
       generate_tft_dataset.py first)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tft_lib as lib  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FILES = 2

DEFAULT_FORECAST = (REPO_ROOT / "ml" / "reports" /
                    "sample_waste_forecast_results.csv")
DEFAULT_CARBON_INPUTS = (REPO_ROOT / "ml" / "datasets" / "tft" /
                         "sample_carbon_savings_inputs.csv")
DEFAULT_OUT = REPO_ROOT / "ml" / "reports" / "carbon_savings_sample.csv"

RECOVERY_RATE = 0.65
RECOVERY_RATE_LABEL = ("illustrative academic assumption "
                       "(matches dataset generator)")
VERIFICATION_STATUS = "potential_not_verified"
VERIFIED_NOTE = ("no verified actual-production records yet; verified "
                 "carbon savings stay 0 until plant production is "
                 "recorded AND verified")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--forecast", default=str(DEFAULT_FORECAST))
    parser.add_argument("--carbon-inputs", default=str(DEFAULT_CARBON_INPUTS))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    forecast_path = Path(args.forecast)
    inputs_path = Path(args.carbon_inputs)
    if not forecast_path.is_file():
        print(f"ERROR: no forecast results at {forecast_path}")
        print("Run: python ml/scripts/forecast_waste.py (requires "
              "trained TFT artifacts)")
        return EXIT_NO_FILES
    if not inputs_path.is_file():
        print(f"ERROR: no carbon sample inputs at {inputs_path}")
        print("Run: python ml/scripts/generate_tft_dataset.py")
        return EXIT_NO_FILES

    forecast = pd.read_csv(forecast_path)
    inputs = pd.read_csv(inputs_path)
    required_forecast = ["forecast_id", "location_id", "location_name",
                         "horizon_days", "predicted_total_kg",
                         "model_version", "provenance"]
    required_inputs = ["sample_id", "location_id", "emission_factor_kg_co2e_per_kg",
                       "factor_source", "factor_version", "recovery_pathway",
                       "baseline_disposal", "methodology_note"]
    missing = ([c for c in required_forecast if c not in forecast.columns]
               + [f"inputs:{c}" for c in required_inputs
                  if c not in inputs.columns])
    if missing:
        print(f"ERROR: missing columns: {', '.join(missing)}")
        return EXIT_ERROR
    if forecast.empty or inputs.empty:
        print("ERROR: empty forecast or carbon input file")
        return EXIT_ERROR

    factors = inputs.set_index("location_id")
    unknown = sorted(set(forecast["location_id"]) - set(factors.index))
    if unknown:
        print(f"ERROR: no emission factor for locations: "
              f"{', '.join(unknown)}")
        return EXIT_ERROR

    sample_lookup = inputs.set_index(["location_id", "horizon_days"])

    rows = []
    for _, fc in forecast.sort_values(
            ["location_id", "horizon_days"]).iterrows():
        factor_row = factors.loc[fc["location_id"]]
        recoverable = round(float(fc["predicted_total_kg"]) * RECOVERY_RATE, 2)
        factor = float(factor_row["emission_factor_kg_co2e_per_kg"])
        potential = round(recoverable * factor, 3)
        sample_recoverable = ""
        if (fc["location_id"], int(fc["horizon_days"])) in sample_lookup.index:
            sample_recoverable = float(sample_lookup.loc[
                (fc["location_id"], int(fc["horizon_days"]))][
                    "forecast_recoverable_plastic_kg"])
        rows.append({
            "estimate_id": f"CARBON-{fc['location_id']}-D{fc['horizon_days']}",
            "location_id": fc["location_id"],
            "location_name": fc["location_name"],
            "horizon_days": int(fc["horizon_days"]),
            "forecast_origin_date": fc["forecast_origin_date"],
            "forecast_total_kg": float(fc["predicted_total_kg"]),
            "forecast_provenance": fc["provenance"],
            "recovery_rate": RECOVERY_RATE,
            "recovery_rate_label": RECOVERY_RATE_LABEL,
            "recoverable_plastic_kg": recoverable,
            "sample_input_recoverable_kg": sample_recoverable,
            "emission_factor_kg_co2e_per_kg": factor,
            "factor_source": factor_row["factor_source"],
            "factor_version": factor_row["factor_version"],
            "recovery_pathway": factor_row["recovery_pathway"],
            "baseline_disposal": factor_row["baseline_disposal"],
            "methodology": (f"kg_co2e = forecast_total_kg x recovery_rate "
                            f"{RECOVERY_RATE} x factor {factor}; "
                            f"{factor_row['methodology_note']}"),
            "potential_kg_co2e": potential,
            "verified_kg_co2e": 0.0,
            "verification_status": VERIFICATION_STATUS,
            "verified_note": VERIFIED_NOTE,
            "data_source": "synthetic",
            "is_synthetic": "true",
        })

    results = pd.DataFrame(rows)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(out_path, index=False)

    print(f"carbon savings estimates ({len(results)} rows, "
          f"factor_version={results['factor_version'].iloc[0]}):")
    for horizon in sorted(results["horizon_days"].unique()):
        subset = results[results["horizon_days"] == horizon]
        print(f"  {horizon:>2}-day: forecast {subset['forecast_total_kg'].sum():>11.1f} kg "
              f"-> recoverable {subset['recoverable_plastic_kg'].sum():>10.1f} kg "
              f"-> potential {subset['potential_kg_co2e'].sum():>10.1f} kg CO2e "
              f"| verified {subset['verified_kg_co2e'].sum():.1f} kg CO2e "
              f"({subset['verification_status'].iloc[0]})")

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "rows": int(len(results)),
        "recovery_rate": RECOVERY_RATE,
        "recovery_rate_label": RECOVERY_RATE_LABEL,
        "factor_version": str(results["factor_version"].iloc[0]),
        "factor_source": str(results["factor_source"].iloc[0]),
        "totals": {
            str(h): {
                "forecast_total_kg": round(float(
                    g["forecast_total_kg"].sum()), 2),
                "recoverable_plastic_kg": round(float(
                    g["recoverable_plastic_kg"].sum()), 2),
                "potential_kg_co2e": round(float(
                    g["potential_kg_co2e"].sum()), 3),
                "verified_kg_co2e": 0.0,
            }
            for h, g in results.groupby("horizon_days")
        },
        "verification_status": VERIFICATION_STATUS,
        "verified_note": VERIFIED_NOTE,
        "data_source": "synthetic",
        "is_synthetic": True,
        "disclaimer": ("potential figures combine a MODEL FORECAST with "
                       "an illustrative emission factor; they are "
                       "unverified estimates and must never be used as "
                       "awarded credits"),
    }
    summary_path = out_path.with_suffix(".json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"written:   {out_path}")
    print(f"summary:   {summary_path}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
