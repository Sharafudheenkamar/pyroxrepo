#!/usr/bin/env python3
"""Generate the synthetic XGBoost pyrolysis fuel-production datasets.

Honesty rules (MASTER_PROMPT sections 8.4-8.7, 12):

  * EVERY record is labelled ``data_source=synthetic`` /
    ``is_synthetic=true`` -- this is an academic demonstration dataset,
    NOT scientifically validated industrial data;
  * the yield generator is a documented, plausible, NONLINEAR
    simulation (polymer-specific base yields, moisture/contamination
    penalties, a temperature optimum, residence-time and heating-rate
    effects, reactor/plant offsets, per-batch random effects and
    heteroscedastic noise) -- it is deliberately more than one fixed
    formula, but it must never be presented as measured reality;
  * batches are shared by replicate runs so train/test can be split
    GROUP-AWARE (no batch leaks between train, test or prediction
    inputs);
  * composition columns always sum EXACTLY to total_feedstock_kg and no
    quantity is ever negative;
  * the prediction-input file contains every required feature and NO
    target column;
  * the actual-production template contains no fabricated rows.

Outputs (default ``ml/datasets/xgboost/``):
    sample_pyrolysis_training_synthetic.csv   (~1000 rows, 500 batches)
    sample_pyrolysis_test_synthetic.csv       (~200 rows, 100 batches)
    sample_pyrolysis_prediction_inputs.csv    (20 rows, no target)
    sample_actual_production_template.csv     (header only, 0 rows)
    README.md                                 (dataset documentation)

Usage:
    python ml/scripts/generate_xgboost_dataset.py [--out DIR] [--seed N]

Exit codes: 0 ok, 1 validation/dependency error.
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "ml" / "datasets" / "xgboost"

SEED = 42
TRAIN_BATCHES = 500
RUNS_PER_BATCH = 2          # -> 1000 training records
TEST_BATCHES = 100          # -> 200 test records
PREDICTION_BATCHES = 20     # -> 20 unseen prediction inputs

TARGET_COLUMN = "actual_oil_yield_kg"

COMPOSITION_COLUMNS = [
    "hdpe_kg", "pp_kg", "ldpe_kg", "lldpe_kg",
    "pet_kg", "ps_kg", "pvc_kg", "other_kg",
]

CATEGORICAL_COLUMNS = ["sorting_quality", "reactor_type", "plant_id"]

NUMERIC_COLUMNS = [
    "total_feedstock_kg", "moisture_percent", "contamination_percent",
    "mixed_plastic_indicator", "temperature_c", "processing_duration_min",
    "heating_rate_c_per_min",
]

REACTORS = ["fixed_bed", "fluidized_bed", "rotary_kiln"]
SORTING_QUALITY = ["poor", "fair", "good"]

#: Illustrative plant register: each plant runs a technology and a
#: documented (synthetic) temperature setpoint band. NOT real plants.
PLANTS = [
    {"plant_id": "PLANT-01", "reactor_type": "fixed_bed",
     "temp_low": 430, "temp_high": 500, "consistency": 1.000},
    {"plant_id": "PLANT-02", "reactor_type": "fluidized_bed",
     "temp_low": 450, "temp_high": 540, "consistency": 1.010},
    {"plant_id": "PLANT-03", "reactor_type": "rotary_kiln",
     "temp_low": 400, "temp_high": 480, "consistency": 0.985},
    {"plant_id": "PLANT-04", "reactor_type": "fixed_bed",
     "temp_low": 440, "temp_high": 520, "consistency": 1.005},
    {"plant_id": "PLANT-05", "reactor_type": "fluidized_bed",
     "temp_low": 460, "temp_high": 560, "consistency": 0.995},
]

#: Illustrative polymer -> oil-yield fractions at baseline process
#: conditions (documented academic assumptions, literature-plausible
#: order of magnitude only; NOT validated measurements).
BASE_YIELD_FRACTION = {
    "hdpe": 0.82, "pp": 0.78, "ldpe": 0.80, "lldpe": 0.81,
    "pet": 0.42, "ps": 0.76, "pvc": 0.45, "other": 0.60,
}

#: Preferred polymer draw per batch (some batches are PE-dominated,
#: some mixed) -- gives the composition realistic variety.
_POLYMER_PREFERENCE = {
    "pe_heavy": {"hdpe": 3.0, "ldpe": 2.0, "lldpe": 1.5, "pp": 2.5,
                 "pet": 0.6, "ps": 0.5, "pvc": 0.3, "other": 0.5},
    "packaging_mixed": {"hdpe": 1.5, "pp": 2.0, "ldpe": 2.0, "lldpe": 1.0,
                        "pet": 1.5, "ps": 1.0, "pvc": 0.6, "other": 1.0},
    "pet_rich": {"hdpe": 0.8, "pp": 1.0, "ldpe": 0.8, "lldpe": 0.5,
                 "pet": 4.0, "ps": 0.8, "pvc": 0.4, "other": 0.6},
    "pvc_mixed": {"hdpe": 1.2, "pp": 1.2, "ldpe": 1.0, "lldpe": 0.8,
                  "pet": 1.0, "ps": 0.8, "pvc": 2.5, "other": 1.2},
}
_PREFERENCES = list(_POLYMER_PREFERENCE)

EXIT_OK = 0
EXIT_ERROR = 1


def _yield_fraction(row: dict, batch_effect: float, run_effect: float,
                    plant_consistency: float) -> float:
    """Documented nonlinear simulation of oil yield as a FRACTION of
    feedstock. Every term is an illustrative assumption, recorded in
    the generated README -- never a validated industrial model."""
    total = row["total_feedstock_kg"]
    weighted = sum(
        BASE_YIELD_FRACTION[slug] * row[f"{slug}_kg"]
        for slug in BASE_YIELD_FRACTION
    )
    base = weighted / total if total > 0 else 0.0

    # Moisture dilutes the organic fraction available for pyrolysis.
    moisture_factor = max(0.55, 1.0 - 0.006 * row["moisture_percent"])
    # Non-plastic contamination never becomes oil.
    contamination_factor = max(0.50, 1.0 - 0.012 *
                               row["contamination_percent"])
    # Sorting quality proxies for pre-treatment cleanliness.
    sorting_factor = {"poor": 0.93, "fair": 1.00, "good": 1.03}[
        row["sorting_quality"]
    ]
    # Quadratic temperature response with an optimum near 470 degC:
    # too cool = incomplete conversion, too hot = secondary cracking
    # shifts product from oil to gas.
    delta_t = row["temperature_c"] - 470.0
    temperature_factor = max(0.55, 1.0 - 1.9e-5 * delta_t * delta_t)
    # Longer residence time promotes secondary cracking (less oil).
    duration_factor = min(
        1.15, max(0.70, math.exp(-0.0012 * (row["processing_duration_min"]
                                            - 90.0)))
    )
    # Heating rate with a moderate optimum near 15 degC/min.
    delta_h = row["heating_rate_c_per_min"] - 15.0
    heating_factor = max(0.70, 1.0 - 0.0004 * delta_h * delta_h)
    # Reactor technology offsets (illustrative).
    reactor_factor = {"fixed_bed": 1.00, "fluidized_bed": 1.05,
                      "rotary_kiln": 0.96}[row["reactor_type"]]
    # Mixed plastics lower yield slightly (incompatible decomposition
    # conditions across polymers).
    mixed_factor = 0.97 if row["mixed_plastic_indicator"] else 1.00

    fraction = (
        base * moisture_factor * contamination_factor * sorting_factor
        * temperature_factor * duration_factor * heating_factor
        * reactor_factor * mixed_factor * plant_consistency
        * batch_effect * (1.0 + run_effect)
    )
    return min(0.95, max(0.05, fraction))


def _sample_batch(rng: random.Random, *, prefix: str, index: int) -> dict:
    """One batch: composition + quality, shared by its replicate runs."""
    preference = _POLYMER_PREFERENCE[rng.choice(_PREFERENCES)]
    weights = {
        column: rng.gammavariate(preference[column[:-3]], 1.0)
        for column in COMPOSITION_COLUMNS
    }
    weight_sum = sum(weights.values())
    total = round(rng.uniform(50.0, 500.0), 1)

    composition = {}
    running = 0.0
    slugs = list(COMPOSITION_COLUMNS)
    for slug in slugs[:-1]:
        qty = round(total * weights[slug] / weight_sum, 1)
        composition[slug] = qty
        running += qty
    # Last column absorbs rounding so the sum is EXACT.
    composition[slugs[-1]] = round(total - running, 1)
    if composition[slugs[-1]] < 0:  # numerical safety
        composition[slugs[-1]] = 0.0

    nonzero = sum(1 for q in composition.values() if q > 0)
    return {
        "batch_id": f"BATCH-{prefix}-{index:04d}",
        "composition": composition,
        "total_feedstock_kg": round(sum(composition.values()), 1),
        "moisture_percent": round(min(45.0, max(2.0, rng.gauss(15, 8))), 1),
        "contamination_percent": round(
            min(30.0, max(0.0, rng.gauss(7, 5))), 1
        ),
        "sorting_quality": rng.choices(
            SORTING_QUALITY, weights=[0.2, 0.5, 0.3]
        )[0],
        "mixed_plastic_indicator": 1 if nonzero >= 3 else 0,
        "batch_effect": rng.gauss(1.0, 0.03),
    }


def _run_for_batch(rng: random.Random, batch: dict, *, prefix: str,
                   index: int, run: int, include_target: bool) -> dict:
    plant = rng.choice(PLANTS)
    row = {
        "record_id": f"XGB-{prefix}-{index:04d}-R{run}",
        "batch_id": batch["batch_id"],
        "plant_id": plant["plant_id"],
        **batch["composition"],
        "total_feedstock_kg": batch["total_feedstock_kg"],
        "moisture_percent": batch["moisture_percent"],
        "contamination_percent": batch["contamination_percent"],
        "sorting_quality": batch["sorting_quality"],
        "mixed_plastic_indicator": batch["mixed_plastic_indicator"],
        "temperature_c": round(
            rng.uniform(plant["temp_low"], plant["temp_high"]), 1
        ),
        "processing_duration_min": round(rng.uniform(30.0, 240.0), 1),
        "heating_rate_c_per_min": round(rng.uniform(5.0, 40.0), 1),
        "reactor_type": plant["reactor_type"],
        "data_source": "synthetic",
        "is_synthetic": "true",
    }
    if include_target:
        fraction = _yield_fraction(
            row,
            batch_effect=batch["batch_effect"],
            run_effect=rng.gauss(0.0, 0.02),   # run-to-run variation
            plant_consistency=plant["consistency"],
        )
        row[TARGET_COLUMN] = round(row["total_feedstock_kg"] * fraction, 2)
    return row


def _validate(rows: list[dict], *, require_target: bool,
              batch_ids: set[str]) -> list[str]:
    errors: list[str] = []
    seen_records: set[str] = set()
    for row in rows:
        rid = row["record_id"]
        if rid in seen_records:
            errors.append(f"duplicate record_id {rid}")
        seen_records.add(rid)
        if row["batch_id"] not in batch_ids:
            errors.append(f"{rid}: batch_id outside assigned split")
        comp_sum = round(sum(row[c] for c in COMPOSITION_COLUMNS), 1)
        if abs(comp_sum - row["total_feedstock_kg"]) > 0.11:
            errors.append(
                f"{rid}: composition sum {comp_sum} != "
                f"total {row['total_feedstock_kg']}"
            )
        for col in COMPOSITION_COLUMNS + [
            "total_feedstock_kg", "moisture_percent",
            "contamination_percent", "temperature_c",
            "processing_duration_min", "heating_rate_c_per_min",
        ]:
            if row[col] < 0:
                errors.append(f"{rid}: negative {col}")
        if require_target:
            y = row.get(TARGET_COLUMN)
            if y is None or y <= 0:
                errors.append(f"{rid}: missing/invalid target")
            elif y > 0.95 * row["total_feedstock_kg"] + 0.11:
                errors.append(f"{rid}: target exceeds defensible limit")
        else:
            if TARGET_COLUMN in row:
                errors.append(f"{rid}: target column must be absent")
        if row["data_source"] != "synthetic" or row["is_synthetic"] != "true":
            errors.append(f"{rid}: synthetic labelling missing")
    return errors


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _write_readme(out_dir: Path, *, train_rows: int, test_rows: int,
                  pred_rows: int, seed: int) -> None:
    text = f"""# XGBoost pyrolysis datasets (SYNTHETIC -- academic demonstration)

Generated by `ml/scripts/generate_xgboost_dataset.py` with seed {seed}.

**All records are synthetic.** `data_source=synthetic` and
`is_synthetic=true` on every row. These are NOT measured pyrolysis
results and must never be presented as industrial data.

## Files

| File | Rows | Purpose |
|---|---:|---|
| `sample_pyrolysis_training_synthetic.csv` | {train_rows} | model training (group split by `batch_id`) |
| `sample_pyrolysis_test_synthetic.csv` | {test_rows} | INDEPENDENT evaluation; no batch overlaps training |
| `sample_pyrolysis_prediction_inputs.csv` | {pred_rows} | unseen inputs; **no target column** |
| `sample_actual_production_template.csv` | 0 | blank template for plant operators to record MEASURED production |

## Columns

- Identity: `record_id`, `batch_id`, `plant_id`
- Composition (kg, always sum exactly to `total_feedstock_kg`):
  `hdpe_kg`, `pp_kg`, `ldpe_kg`, `lldpe_kg`, `pet_kg`, `ps_kg`,
  `pvc_kg`, `other_kg`, `total_feedstock_kg`
- Quality: `moisture_percent` (2-45), `contamination_percent` (0-30),
  `sorting_quality` (poor/fair/good), `mixed_plastic_indicator` (0/1)
- Process: `temperature_c` (380-560), `processing_duration_min`
  (30-240), `heating_rate_c_per_min` (5-40), `reactor_type`
  (fixed_bed/fluidized_bed/rotary_kiln)
- Target: `actual_oil_yield_kg`
- Labelling: `data_source`, `is_synthetic`

## How the target was generated (documented assumptions)

`actual_oil_yield_kg = total_feedstock_kg * f(...)` where `f` is a
nonlinear simulation combining:

1. polymer-specific base oil-yield fractions (PE ~0.80-0.82,
   PP ~0.78, PS ~0.76, PVC ~0.45, PET ~0.42, other ~0.60);
2. moisture penalty (water never becomes oil) and contamination
   penalty (non-plastic does not pyrolyse);
3. sorting-quality multiplier (poor 0.93 / fair 1.00 / good 1.03);
4. quadratic temperature response with an optimum near 470 degC;
5. residence-time decay (longer -> more secondary cracking -> less
   oil) and a heating-rate curve with a moderate optimum;
6. reactor technology offsets (fluidized_bed +5%, rotary_kiln -4%);
7. a small penalty for mixed plastics;
8. plant-specific consistency offsets, a per-batch random effect
   (sigma 0.03) shared by the batch's replicate runs, run-to-run
   noise (sigma 0.02) and heteroscedastic jitter;
9. hard clamp to [5%, 95%] of feedstock.

**These are illustrative academic assumptions, not validated science.**
The generator is intentionally more complex than one fixed formula so
the model has realistic signal to learn, but real plant data is still
required before any prediction could be trusted operationally.

## Split design

- 500 training batches x 2 replicate runs = {train_rows} rows;
- 100 disjoint test batches x 2 runs = {test_rows} rows;
- 20 fresh prediction batches (never trained on) = {pred_rows} rows.
Batch IDs never cross splits -> group-aware splitting is possible and
leakage-free.

## Reproduce

```powershell
python ml/scripts/generate_xgboost_dataset.py --seed {seed}
```
"""
    (out_dir / "README.md").write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    feature_columns = (
        ["record_id", "batch_id", "plant_id"]
        + COMPOSITION_COLUMNS
        + ["total_feedstock_kg", "moisture_percent",
           "contamination_percent", "sorting_quality",
           "mixed_plastic_indicator", "temperature_c",
           "processing_duration_min", "heating_rate_c_per_min",
           "reactor_type"]
        + [TARGET_COLUMN]
        + ["data_source", "is_synthetic"]
    )

    def build(prefix: str, batches: int, runs: int,
              include_target: bool) -> tuple[list[dict], set[str]]:
        rows: list[dict] = []
        ids: set[str] = set()
        for index in range(1, batches + 1):
            batch = _sample_batch(rng, prefix=prefix, index=index)
            ids.add(batch["batch_id"])
            for run in range(1, runs + 1):
                rows.append(
                    _run_for_batch(
                        rng, batch, prefix=prefix, index=index,
                        run=run, include_target=include_target,
                    )
                )
        return rows, ids

    train_rows, train_ids = build("TR", TRAIN_BATCHES, RUNS_PER_BATCH, True)
    test_rows, test_ids = build("TE", TEST_BATCHES, RUNS_PER_BATCH, True)
    pred_rows, pred_ids = build(
        "PR", PREDICTION_BATCHES, 1, False
    )

    if train_ids & test_ids or train_ids & pred_ids or test_ids & pred_ids:
        print("ERROR: batch leakage between splits")
        return EXIT_ERROR

    all_errors: list[str] = []
    all_errors += _validate(train_rows, require_target=True,
                            batch_ids=train_ids)
    all_errors += _validate(test_rows, require_target=True,
                            batch_ids=test_ids)
    all_errors += _validate(pred_rows, require_target=False,
                            batch_ids=pred_ids)
    if all_errors:
        print("generation refused: validation failed")
        for error in all_errors[:20]:
            print(f"  ERROR: {error}")
        return EXIT_ERROR

    pred_columns = [c for c in feature_columns if c != TARGET_COLUMN]
    _write_csv(out_dir / "sample_pyrolysis_training_synthetic.csv",
               train_rows, feature_columns)
    _write_csv(out_dir / "sample_pyrolysis_test_synthetic.csv",
               test_rows, feature_columns)
    _write_csv(out_dir / "sample_pyrolysis_prediction_inputs.csv",
               pred_rows, pred_columns)

    template_columns = [
        "batch_id", "plant_id", "processing_date",
        "feedstock_kg", "hdpe_kg", "pp_kg", "ldpe_kg", "lldpe_kg",
        "pet_kg", "ps_kg", "pvc_kg", "other_kg",
        "moisture_percent", "contamination_percent", "sorting_quality",
        "temperature_c", "processing_duration_min",
        "heating_rate_c_per_min", "reactor_type",
        "actual_oil_production_kg", "operator_id", "verification_status",
        "notes",
    ]
    _write_csv(out_dir / "sample_actual_production_template.csv",
               [], template_columns)

    _write_readme(out_dir, train_rows=len(train_rows),
                  test_rows=len(test_rows), pred_rows=len(pred_rows),
                  seed=args.seed)

    print(f"xgboost datasets written to {out_dir}")
    print(f"  training: {len(train_rows)} rows "
          f"({len(train_ids)} batches)")
    print(f"  test:     {len(test_rows)} rows ({len(test_ids)} batches)")
    print(f"  prediction inputs: {len(pred_rows)} rows (no target)")
    print("  actual production template: header only, 0 rows")
    print("  all rows labelled data_source=synthetic is_synthetic=true")
    print(f"  seed: {args.seed} (reproducible)")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
