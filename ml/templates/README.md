# PyroX tabular templates

## `rf_ground_truth_template.csv` (Phase 6 -- Random Forest)

Header-only template for the labelled ground-truth CSV consumed by
`ml/scripts/{validate_labels,train_rf,eval_rf}.py`. It deliberately
contains **no example rows** -- fabricated labels must never enter the
pipeline. Column definitions live in
`docs/DATASET_ANNOTATION_GUIDE.md` section 4; the machine-readable
schema (required columns, allowed values, validation rules) is
`backend/ai/tabular_schema.py`, which both the ML scripts and the
backend adapter import so the two can never drift.

Key points:

-   `suitability_label` is the target: exactly one of `accepted`,
    `requires_sorting`, `not_accepted` (classification target defined
    in `docs/AI_ML_IMPLEMENTATION_PLAN.md` section 7 -- never a vague
    "recyclability" number).
-   `source_event` is the group key: rows from one physical
    item/collection event stay on one side of the split (plan section
    8). Never duplicate an event across train/test.
-   `weight_source` is one of `user_entered`, `scale_measured`,
    `unknown` (mirrors the backend `WeightSource` choices).
-   `label_definition_version`, `reviewer` and `review_date` are
    mandatory provenance -- a row without them is rejected.
-   Empty cells are rejected for feature columns; write `unknown`
    explicitly when something is not known. Only `plant_id` (optional,
    plant-specific labelling) and `weight_g` (with
    `weight_source=unknown`) may be empty.

Workflow:

```powershell
# 1) copy the template and annotate
Copy-Item ml\templates\rf_ground_truth_template.csv ml\datasets\rf_labels.csv

# 2) validate before any training
..\.venv\Scripts\python.exe ml\scripts\validate_labels.py ml\datasets\rf_labels.csv

# 3) train (refuses below MIN_TRAINING_ROWS or on invalid rows)
..\.venv\Scripts\python.exe ml\scripts\train_rf.py --csv ml\datasets\rf_labels.csv

# 4) evaluate a held-out CSV against an existing artifact directory
..\.venv\Scripts\python.exe ml\scripts\eval_rf.py --csv ml\datasets\rf_holdout.csv --model ml/artifacts/rf
```

Until at least `MIN_TRAINING_ROWS` (50) real, reviewed rows exist, the
pipeline reports `insufficient_data` / `not_trained` and the API serves
the clearly labelled provisional **rule-derived** assessment only.
