# PyroX ML workspace

Status: **Phase 4 + Phase 6 tooling shipped** (YOLO dataset validation
/ training / evaluation; tabular label validation / Random Forest
training / evaluation); phase 10 adds export.

``` text
ml/
  datasets/    raw/annotated datasets (git-ignored; record source,
               licence, class mapping per docs/DATASET_ANNOTATION_GUIDE.md)
  configs/     training configurations (seeds, hyperparameters)
  scripts/     dataset validation, training, evaluation, export
  tests/       unit tests for the scripts (stdlib unittest)
  templates/   header-only CSV templates (never example rows)
  artifacts/   trained model files + run metadata (git-ignored)
  reports/     evaluation reports, confusion matrices (git-ignored)
```

## Phase 4 workflow

``` powershell
# 1. Validate the dataset (exit 0 = safe to train)
..\.venv\Scripts\python.exe ml\scripts\validate_dataset.py ml\datasets\<name>

# 2. Dry-run the training pre-flight (no training happens)
..\.venv\Scripts\python.exe ml\scripts\train_yolo.py `
    --config ml\configs\yolo_baseline.yaml --dataset ml\datasets\<name> --dry-run

# 3. Train (requires ml\requirements.txt installed; writes
#    ml\artifacts\<name>\{best.pt,last.pt,run_metadata.json})
..\.venv\Scripts\python.exe ml\scripts\train_yolo.py --dataset ml\datasets\<name>

# 4. Evaluate on the test split (writes ml\reports\eval_<run>_<ts>.json)
..\.venv\Scripts\python.exe ml\scripts\eval_yolo.py --run ml\artifacts\<name> --dataset ml\datasets\<name>

# Tests for the scripts themselves (no ML deps needed)
..\.venv\Scripts\python.exe -m unittest discover -s ml\tests -v
```

The Django inference adapter is `backend/ai/yolo_adapter.py`. The
deployed serving weights live in `backend/ml/artefacts/models/best.pt`
(relative paths in `YOLO_WEIGHTS_PATH` resolve against `backend/`, not
the repo root); `last.pt` is a fallback used only when `best.pt` is
missing. To serve a different training run, copy its weights to that
directory or set an absolute `YOLO_WEIGHTS_PATH`. Verify with
`python manage.py check_yolo --image <photo>` from `backend/`.

## Phase 6 workflow (Random Forest suitability)

``` powershell
# 1. Copy the header-only template and annotate real, reviewed rows
#    (columns per docs/DATASET_ANNOTATION_GUIDE.md section 4)
Copy-Item ml\templates\rf_ground_truth_template.csv ml\datasets\rf_labels.csv

# 2. Validate the labels (exit 0 = structurally valid; also reports
#    rows/source events/class distribution and the 50-row data gate)
..\.venv\Scripts\python.exe ml\scripts\validate_labels.py ml\datasets\rf_labels.csv

# 3. Dry-run the pre-flight, then train (exit 3 = insufficient_data,
#    nothing is written; exit 0 writes model.joblib + encoder.json +
#    run_metadata.json to ml\artifacts\rf)
..\.venv\Scripts\python.exe ml\scripts\train_rf.py --csv ml\datasets\rf_labels.csv --dry-run
..\.venv\Scripts\python.exe ml\scripts\train_rf.py --csv ml\datasets\rf_labels.csv

# 4. Evaluate a labelled holdout against the artifact directory
#    (exit 2 = not_trained when no artifact exists -- no invented numbers)
..\.venv\Scripts\python.exe ml\scripts\eval_rf.py --csv ml\datasets\rf_holdout.csv --model ml\artifacts\rf
```

The Django serving adapter is `backend/ai/rf_adapter.py` (status
`not_trained` until a real artifact exists, then the provisional
`rf-rules-v1` **rule-derived** assessment; the schema and encoder are
shared through `backend/ai/tabular_schema.py` so training and serving
cannot drift). Endpoints: `GET /api/v1/recyclability/status/`,
`POST /api/v1/recyclability/assess/`.

## Rules

-   Never start training without a valid, documented dataset
    (`validate_dataset.py` exit 0; training refuses otherwise).
-   Never present a model as trained/evaluated without recorded
    metrics and artifact hashes (`run_metadata.json`, `ml/reports/`).
-   If labels are absent, keep model status `not_trained` /
    `insufficient_data` and ship only the pipeline + CSV template.
-   ML dependencies live in `ml/requirements.txt` with documented
    source/licence/size; install them only when about to train.
-   Seeds are deterministic (`seed: 42`, `deterministic: true` in
    `configs/yolo_baseline.yaml`, enforced by `train_yolo.py`).
