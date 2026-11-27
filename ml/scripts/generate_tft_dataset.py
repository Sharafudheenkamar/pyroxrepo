#!/usr/bin/env python3
"""Generate the synthetic TFT waste time-series datasets.

Honesty rules (MASTER_PROMPT sections 10.4-10.6, 12):

  * EVERY record is labelled ``data_source=synthetic`` /
    ``is_synthetic=true`` -- an academic demonstration series, not
    measured municipal data;
  * the 20 locations reuse the SAME codes/coordinates as the
    DBSCAN/GNN/DRL sample locations (S001-S020 around Kozhikode) but
    the records live in a SEPARATE dataset file -- the geographic
    dataset is never overwritten or mixed in;
  * category quantities always sum EXACTLY to ``total_kg`` and nothing
    is ever negative;
  * train / validation / test periods are chronological (documented in
    ``splits.json``); the test period holds the FUTURE actuals used
    only for evaluation, never as forecast input;
  * the forecast-input file contains history only (no future targets).

Outputs (default ``ml/datasets/tft/``):
    sample_waste_timeseries_synthetic.csv   20 x 365 = 7300 rows
    sample_waste_forecast_test.csv          test-period rows (actuals)
    sample_waste_forecast_inputs.csv        60-day encoder windows
    sample_carbon_savings_inputs.csv        20 labelled sample rows
    splits.json                             chronological split dates
    README.md                               dataset documentation

Usage:
    python ml/scripts/generate_tft_dataset.py [--out DIR] [--seed N]

Exit codes: 0 ok, 1 validation error.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "ml" / "datasets" / "tft"

SEED = 42
START_DAY = date(2025, 11, 21)
DAYS = 365
TRAIN_DAYS = 185
VAL_DAYS = 90
TEST_DAYS = 90            # 185 + 90 + 90 = 365
ENCODER_DAYS = 60         # history window shipped in forecast inputs

POLYMERS = ["pet", "hdpe", "pp", "ldpe", "pvc", "ps", "other"]

#: Same 20 sample locations as
#: backend/apps/optimization/management/commands/
#: seed_collection_demo.py (S001-S020). Kept as a standalone table so
#: this script needs no Django; tests/test_tft_dataset.py asserts the
#: two tables never drift apart.
#: (code, spec_id, name, lat, lon, seeded_quantity_kg)
SAMPLE_LOCATIONS = [
    ("S001", "W001", "Kozhikode Beach", "11.2588", "75.7804", 50),
    ("S002", "W002", "Mananchira", "11.2582", "75.7800", 35),
    ("S003", "W003", "Nadakkavu", "11.2740", "75.7800", 45),
    ("S004", "W004", "West Hill", "11.2850", "75.7650", 60),
    ("S005", "W005", "Eranhipalam", "11.2750", "75.7900", 30),
    ("S006", "W006", "Kallai", "11.2400", "75.7900", 40),
    ("S007", "W007", "Feroke", "11.1790", "75.8400", 70),
    ("S008", "W008", "Ramanattukara", "11.1800", "75.8700", 55),
    ("S009", "W009", "Beypore", "11.1750", "75.8200", 45),
    ("S010", "W010", "Pantheerankavu", "11.2300", "75.8500", 35),
    ("S011", "W011", "Mavoor", "11.2650", "75.9300", 80),
    ("S012", "W012", "Kunnamangalam", "11.3050", "75.8800", 65),
    ("S013", "W013", "Medical College", "11.2850", "75.8500", 40),
    ("S014", "W014", "Chevayur", "11.2700", "75.8200", 50),
    ("S015", "W015", "Thondayad", "11.2600", "75.8100", 30),
    ("S016", "W016", "Vellimadukunnu", "11.3000", "75.8000", 55),
    ("S017", "W017", "Koduvally", "11.3350", "75.9000", 75),
    ("S018", "W018", "Elathur", "11.3500", "75.7500", 40),
    ("S019", "W019", "Koyilandy", "11.4400", "75.7000", 90),
    ("S020", "W020", "Balussery", "11.4450", "75.8350", 60),
]

#: Location character (illustrative): (type, weekend factor, base
#: daily collection capacity kg per event, collection weekdays 0=Mon).
LOCATION_PROFILE = {
    "market":      dict(kind="market", weekend=1.30, capacity=95,
                        weekdays=(0, 2, 4, 5)),
    "urban":       dict(kind="urban", weekend=1.10, capacity=80,
                        weekdays=(0, 1, 2, 3, 4)),
    "residential": dict(kind="residential", weekend=1.00, capacity=70,
                        weekdays=(1, 3, 5)),
    "rural":       dict(kind="rural", weekend=0.95, capacity=60,
                        weekdays=(2, 5)),
}

#: Rough mix of location characters, assigned deterministically per
#: index so regeneration is stable.
_KINDS = [
    "market", "market", "urban", "urban", "residential",
    "rural", "market", "urban", "market", "residential",
    "urban", "urban", "urban", "residential", "residential",
    "residential", "rural", "rural", "market", "rural",
]

#: Fixed per-location polymer preference (shares are normalised daily
#: with noise). Market locations skew to packaging polymers.
_SHARE_BIAS = {
    "market":      {"pet": 1.6, "hdpe": 1.0, "pp": 1.4, "ldpe": 1.3,
                    "pvc": 0.5, "ps": 1.2, "other": 0.8},
    "urban":       {"pet": 1.2, "hdpe": 1.2, "pp": 1.1, "ldpe": 1.0,
                    "pvc": 0.7, "ps": 0.9, "other": 1.0},
    "residential": {"pet": 1.0, "hdpe": 1.3, "pp": 1.0, "ldpe": 1.1,
                    "pvc": 0.8, "ps": 0.7, "other": 1.2},
    "rural":       {"pet": 0.8, "hdpe": 1.4, "pp": 0.9, "ldpe": 1.2,
                    "pvc": 1.0, "ps": 0.6, "other": 1.3},
}

EXIT_OK = 0
EXIT_ERROR = 1


def _month_factor(month: int) -> float:
    """Illustrative seasonality for coastal Kerala (synthetic):
    monsoon dip Jun-Aug, festival boost Oct-Nov, mild winter bump."""
    table = {1: 1.05, 2: 1.02, 3: 1.00, 4: 0.98, 5: 0.95,
             6: 0.85, 7: 0.82, 8: 0.86, 9: 0.95, 10: 1.10,
             11: 1.12, 12: 1.06}
    return table[month]


def _profile(index: int, rng: random.Random) -> dict:
    code, spec_id, name, lat, lon, qty = SAMPLE_LOCATIONS[index]
    kind = _KINDS[index]
    spec = LOCATION_PROFILE[kind]
    base = qty * 1.6 + 25.0 + rng.uniform(-6, 6)
    shares = {
        polymer: _SHARE_BIAS[kind][polymer] * rng.uniform(0.8, 1.2)
        for polymer in POLYMERS
    }
    total_bias = sum(shares.values())
    shares = {k: v / total_bias for k, v in shares.items()}
    return {
        "code": code, "spec_id": spec_id, "name": name,
        "latitude": lat, "longitude": lon,
        "location_type": spec["kind"],
        "base_kg": base, "weekend_factor": spec["weekend"],
        "capacity_kg": spec["capacity"], "weekdays": spec["weekdays"],
        "shares": shares,
        "trend": rng.uniform(0.05, 0.18),   # +%/year
    }


def _build_location_series(profile: dict, rng: random.Random
                           ) -> list[dict]:
    rows: list[dict] = []
    pending = 0.0
    start = START_DAY
    for day_index in range(DAYS):
        day = start + timedelta(days=day_index)
        year_fraction = day_index / DAYS

        weekly = profile["weekend_factor"] if day.weekday() >= 5 else 1.0
        monthly = _month_factor(day.month)
        trend = 1.0 + profile["trend"] * year_fraction
        # Random event spikes (market festivals, school events, ...).
        event = 1.0
        if rng.random() < 0.02:
            event = rng.uniform(1.25, 1.6)
        noise = rng.lognormvariate(0.0, 0.16)

        raw_total = profile["base_kg"] * weekly * monthly * trend \
            * event * noise
        raw_total = max(5.0, raw_total)

        # Daily polymer shares: profile bias + noise, renormalised.
        weights = {
            p: profile["shares"][p] * rng.gammavariate(2.0, 1.0)
            for p in POLYMERS
        }
        wsum = sum(weights.values())

        # Categories round to 0.1 kg and sum EXACTLY to total_kg.
        target_total = round(raw_total, 1)
        quantities: dict[str, float] = {}
        running = 0.0
        for polymer in POLYMERS[:-1]:
            qty = round(target_total * weights[polymer] / wsum, 1)
            quantities[polymer] = qty
            running += qty
        quantities[POLYMERS[-1]] = round(target_total - running, 1)
        if quantities[POLYMERS[-1]] < 0:
            quantities[POLYMERS[-1]] = 0.0
        total_kg = round(sum(quantities.values()), 1)

        # Collection bookkeeping (all derived, never invented):
        scheduled = 1 if day.weekday() in profile["weekdays"] else 0
        # Occasional extra pickup on busy days.
        collection_count = scheduled + (
            1 if (scheduled and raw_total > profile["base_kg"] * 1.35
                  and rng.random() < 0.4) else 0
        )
        available = pending + total_kg
        collected = min(available, collection_count * profile["capacity_kg"])
        collected = round(collected, 1)
        completed = collection_count if rng.random() > 0.12 else max(
            0, collection_count - 1
        )
        pending = round(max(0.0, available - collected), 1)

        # Knuth Poisson draw (lambda is small here); random.Random
        # has no poisson method.
        lam = total_kg / 35.0
        threshold = math.exp(-lam)
        product = 1.0
        poisson = 0
        while product > threshold:
            poisson += 1
            product *= rng.random()
        poisson -= 1
        submission_count = max(1, poisson)

        rows.append({
            "record_id": f"TFT-{profile['code']}-{day.isoformat()}",
            "date": day.isoformat(),
            "location_id": profile["code"],
            "location_name": profile["name"],
            "spec_id": profile["spec_id"],
            "district": "Kozhikode",
            "latitude": profile["latitude"],
            "longitude": profile["longitude"],
            "location_type": profile["location_type"],
            **{f"{p}_kg": quantities[p] for p in POLYMERS},
            "total_kg": total_kg,
            "submission_count": submission_count,
            "collection_count": collection_count,
            "completed_collection_count": completed,
            "pending_kg": pending,
            "day_of_week": day.weekday(),
            "month": day.month,
            "is_weekend": 1 if day.weekday() >= 5 else 0,
            "data_source": "synthetic",
            "is_synthetic": "true",
        })
    return rows


def _validate(rows: list[dict]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    by_location: dict[str, int] = {}
    for row in rows:
        rid = row["record_id"]
        if rid in seen:
            errors.append(f"duplicate record_id {rid}")
        seen.add(rid)
        comp_sum = round(sum(row[f"{p}_kg"] for p in POLYMERS), 1)
        if abs(comp_sum - row["total_kg"]) > 0.051:
            errors.append(f"{rid}: category sum {comp_sum} != "
                          f"total {row['total_kg']}")
        for p in POLYMERS:
            if row[f"{p}_kg"] < 0:
                errors.append(f"{rid}: negative {p}_kg")
        if row["total_kg"] < 0 or row["pending_kg"] < 0:
            errors.append(f"{rid}: negative total/pending")
        if row["completed_collection_count"] > row["collection_count"]:
            errors.append(f"{rid}: completed > collection count")
        if row["data_source"] != "synthetic" or \
                row["is_synthetic"] != "true":
            errors.append(f"{rid}: synthetic labelling missing")
        by_location[row["location_id"]] = \
            by_location.get(row["location_id"], 0) + 1
    for code, count in by_location.items():
        if count != DAYS:
            errors.append(f"{code}: {count} rows != {DAYS}")
    if len(by_location) != 20:
        errors.append(f"expected 20 locations, found {len(by_location)}")
    return errors


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    all_rows: list[dict] = []
    for index in range(len(SAMPLE_LOCATIONS)):
        profile = _profile(index, rng)
        all_rows.extend(_build_location_series(profile, rng))

    errors = _validate(all_rows)
    if errors:
        print("generation refused: validation failed")
        for error in errors[:20]:
            print(f"  ERROR: {error}")
        return EXIT_ERROR

    train_end = START_DAY + timedelta(days=TRAIN_DAYS - 1)
    val_end = train_end + timedelta(days=VAL_DAYS)
    last_day = START_DAY + timedelta(days=DAYS - 1)
    test_start = val_end + timedelta(days=1)

    columns = (
        ["record_id", "date", "location_id", "location_name", "spec_id",
         "district", "latitude", "longitude", "location_type"]
        + [f"{p}_kg" for p in POLYMERS]
        + ["total_kg", "submission_count", "collection_count",
           "completed_collection_count", "pending_kg",
           "day_of_week", "month", "is_weekend",
           "data_source", "is_synthetic"]
    )

    _write_csv(out_dir / "sample_waste_timeseries_synthetic.csv",
               all_rows, columns)

    test_rows = [r for r in all_rows if date.fromisoformat(r["date"])
                 >= test_start]
    _write_csv(out_dir / "sample_waste_forecast_test.csv",
               test_rows, columns)

    # Forecast inputs: encoder history only, ending the day before the
    # test period -- NO future actual targets are present.
    input_end = val_end
    input_start = input_end - timedelta(days=ENCODER_DAYS - 1)
    input_rows = [
        r for r in all_rows
        if input_start <= date.fromisoformat(r["date"]) <= input_end
    ]
    _write_csv(out_dir / "sample_waste_forecast_inputs.csv",
               input_rows, columns)

    # Carbon savings sample inputs: recoverable plastic derived from
    # each location's last-30-day mean daily total x 7 days x a
    # documented recovery-rate assumption. Clearly synthetic.
    carbon_rows = []
    last30_start = input_end - timedelta(days=29)
    for index, (code, spec_id, name, lat, lon, _qty) in enumerate(
        SAMPLE_LOCATIONS
    ):
        recent = [
            r["total_kg"] for r in all_rows
            if r["location_id"] == code
            and last30_start <= date.fromisoformat(r["date"]) <= input_end
        ]
        mean_daily = sum(recent) / len(recent) if recent else 0.0
        recovery_rate = 0.65   # documented illustrative assumption
        recoverable = round(mean_daily * 7 * recovery_rate, 1)
        carbon_rows.append({
            "sample_id": f"CARBON-{code}-D7",
            "location_id": code,
            "location_name": name,
            "horizon_days": 7,
            "forecast_origin_date": input_end.isoformat(),
            "forecast_recoverable_plastic_kg": recoverable,
            "recovery_pathway": "pyrolysis_oil_recovery",
            "baseline_disposal": "open landfill of the same material",
            "emission_factor_kg_co2e_per_kg": "1.500000",
            "factor_source": ("illustrative academic assumption "
                              "(NOT a validated emission factor)"),
            "factor_version": "sample-v1",
            "methodology_note": (
                "kg_co2e = recoverable_kg * factor; demonstration "
                "calculation only"
            ),
            "data_source": "synthetic",
            "is_synthetic": "true",
        })
    carbon_columns = list(carbon_rows[0].keys())
    _write_csv(out_dir / "sample_carbon_savings_inputs.csv",
               carbon_rows, carbon_columns)

    splits = {
        "seed": args.seed,
        "start_date": START_DAY.isoformat(),
        "last_date": last_day.isoformat(),
        "days_per_location": DAYS,
        "train": {"from": START_DAY.isoformat(),
                  "to": train_end.isoformat(),
                  "days": TRAIN_DAYS},
        "validation": {"from": (train_end + timedelta(days=1)).isoformat(),
                       "to": val_end.isoformat(), "days": VAL_DAYS},
        "test": {"from": test_start.isoformat(),
                 "to": last_day.isoformat(), "days": TEST_DAYS},
        "encoder_days": ENCODER_DAYS,
        "forecast_input_window": {
            "from": input_start.isoformat(),
            "to": input_end.isoformat(),
            "days": ENCODER_DAYS,
        },
        "note": ("chronological split; test-period actuals are for "
                 "evaluation only and never fed as forecast input"),
    }
    (out_dir / "splits.json").write_text(
        json.dumps(splits, indent=2), encoding="utf-8"
    )

    readme = f"""# TFT waste time-series dataset (SYNTHETIC -- academic demonstration)

Generated by `ml/scripts/generate_tft_dataset.py` with seed {args.seed}.

**All {len(all_rows)} records are synthetic** (`data_source=synthetic`,
`is_synthetic=true`). This is NOT measured municipal waste data.

## Files

| File | Rows | Purpose |
|---|---:|---|
| `sample_waste_timeseries_synthetic.csv` | {len(all_rows)} (20 x 365) | full historical series |
| `sample_waste_forecast_test.csv` | {len(test_rows)} | test-period ACTUALS for evaluation only |
| `sample_waste_forecast_inputs.csv` | {len(input_rows)} (20 x 60) | encoder history; **no future targets** |
| `sample_carbon_savings_inputs.csv` | {len(carbon_rows)} | labelled sample inputs for carbon estimation |
| `splits.json` | - | chronological split dates |

## Locations

The SAME 20 sample codes/coordinates used by DBSCAN/GNN/DRL
(S001-S020 near Kozhikode, table mirrored from
`seed_collection_demo.py`). This file is separate: the geographic
dataset is never modified.

## Chronological split (no future leakage)

- train: {splits['train']['from']} -> {splits['train']['to']} ({TRAIN_DAYS} days)
- validation: {splits['validation']['from']} -> {splits['validation']['to']} ({VAL_DAYS} days)
- test: {splits['test']['from']} -> {splits['test']['to']} ({TEST_DAYS} days)

Test-period actuals exist only in `sample_waste_forecast_test.csv` and
are never passed to the model as input.

## Signal design (documented synthetic assumptions)

Per location: a base daily level scaled from the seeded sample
quantities, a mild upward trend, weekly patterns (markets rise at
weekends), Kerala-style seasonality (monsoon dip Jun-Aug, festival
boost Oct-Nov), ~2% random event spikes, log-normal daily noise,
location-specific polymer-mix preferences with gamma noise, Poisson
submission counts, scheduled collection events with capacity-bounded
pickup and a pending-waste state variable. Categories always sum
exactly to `total_kg`.

## Reproduce

```powershell
python ml/scripts/generate_tft_dataset.py --seed {args.seed}
```
"""
    (out_dir / "README.md").write_text(readme, encoding="utf-8")

    print(f"tft datasets written to {out_dir}")
    print(f"  timeseries: {len(all_rows)} rows "
          f"(20 locations x {DAYS} days)")
    print(f"  test actuals: {len(test_rows)} rows "
          f"({splits['test']['from']} .. {splits['test']['to']})")
    print(f"  forecast inputs: {len(input_rows)} rows "
          f"({ENCODER_DAYS}-day encoder windows, no future targets)")
    print(f"  carbon inputs: {len(carbon_rows)} rows")
    print("  all rows labelled data_source=synthetic is_synthetic=true")
    print(f"  seed: {args.seed} (reproducible)")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
