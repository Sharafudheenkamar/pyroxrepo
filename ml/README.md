# PyroX ML workspace

Status: **Phase 4 tooling shipped** (validation, training, evaluation);
phases 6 and 10 add OCR + tabular models and export.

``` text
ml/
  datasets/    raw/annotated datasets (git-ignored; record source,
               licence, class mapping per docs/DATASET_ANNOTATION_GUIDE.md)
  configs/     training configurations (seeds, hyperparameters)
  scripts/     dataset validation, training, evaluation, export
  tests/       unit tests for the scripts (stdlib unittest)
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

The Django inference adapter is `backend/ai/yolo_adapter.py`; point it
at a trained artifact with `YOLO_WEIGHTS_PATH=ml\artifacts\<name>\best.pt`.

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
