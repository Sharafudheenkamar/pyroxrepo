"""Canonical tabular schema for the Random Forest suitability model.

This module is the single source of truth for the ground-truth CSV
layout (docs/DATASET_ANNOTATION_GUIDE.md section 4 + the ``source_event``
split key required by docs/AI_ML_IMPLEMENTATION_PLAN.md section 8). It is
imported by BOTH sides without Django:

* ``ml/scripts/{validate_labels,train_rf,eval_rf}.py`` insert
  ``backend/`` on ``sys.path`` and import it directly;
* ``backend/ai/rf_adapter.py`` uses the same encoder at inference time,
  so training and serving can never drift apart.

Everything here is pure Python (stdlib only): validation, the one-hot
encoder, the group split and the evaluation metrics are all plain
functions so they are unit-testable without sklearn installed.
"""
from __future__ import annotations

import csv
import random
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median

# --- Target -----------------------------------------------------------

TARGET_COLUMN = "suitability_label"
TARGET_CLASSES = ("accepted", "requires_sorting", "not_accepted")
LABEL_DEFINITION_VERSION_REQUIRED = True

# --- Columns (guide section 4, exact order, + source_event split key) --

REQUIRED_COLUMNS: tuple[str, ...] = (
    "sample_id",
    "source_event",
    "polymer_type_confirmed",
    "weight_g",
    "weight_source",
    "colour",
    "contamination_level",
    "condition",
    "resin_code",
    "resin_code_evidence",
    "mixed_material",
    "local_collection_acceptance",
    "plant_id",
    "suitability_label",
    "label_definition_version",
    "reviewer",
    "review_date",
)

# weight_source mirrors backend/apps/waste/models.py WeightSource.
WEIGHT_SOURCES: tuple[str, ...] = ("user_entered", "scale_measured", "unknown")

# Columns never fed to the model: identity + annotation provenance.
ID_COLUMNS: tuple[str, ...] = ("sample_id", "source_event")
PROVENANCE_COLUMNS: tuple[str, ...] = (
    "reviewer",
    "review_date",
    "label_definition_version",
)

NUMERIC_FEATURES: tuple[str, ...] = ("weight_g",)
CATEGORICAL_FEATURES: tuple[str, ...] = (
    "polymer_type_confirmed",
    "weight_source",
    "colour",
    "contamination_level",
    "condition",
    "resin_code",
    "resin_code_evidence",
    "mixed_material",
    "local_collection_acceptance",
    "plant_id",
)

# Minimum labelled rows required before training is attempted. Below
# this the pipeline reports ``insufficient_data`` and trains nothing
# (MASTER_PROMPT 5.7 rule 4).
MIN_TRAINING_ROWS = 50

MISSING_CATEGORY = ""  # empty cell -> all-zero one-hot (unknown bucket)

__all__ = [
    "CATEGORICAL_FEATURES",
    "ID_COLUMNS",
    "MIN_TRAINING_ROWS",
    "NUMERIC_FEATURES",
    "PROVENANCE_COLUMNS",
    "REQUIRED_COLUMNS",
    "TARGET_CLASSES",
    "TARGET_COLUMN",
    "WEIGHT_SOURCES",
    "accuracy",
    "confusion_matrix",
    "encode_rows",
    "fit_encoder",
    "load_rows",
    "majority_class",
    "per_class_prf",
    "read_csv",
    "split_by_source_event",
    "summarize",
    "validate_rows",
]


# --- Reading ----------------------------------------------------------


def read_csv(path: Path | str) -> tuple[list[str], list[dict[str, str]]]:
    """Read a ground-truth CSV -> (header, rows). Raises FileNotFoundError."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    return header, rows


def load_rows(path: Path | str) -> list[dict[str, str]]:
    return read_csv(path)[1]


# --- Validation -------------------------------------------------------


def validate_rows(
    header: list[str], rows: list[dict[str, str]]
) -> list[str]:
    """Structural validation of an annotated ground-truth CSV.

    Returns a list of human-readable errors (empty == valid). Never
    repairs, imputes or invents anything -- annotation problems are
    reported back to the reviewer.
    """
    errors: list[str] = []

    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        errors.append(
            "missing required column(s): " + ", ".join(missing)
            + " (template: ml/templates/rf_ground_truth_template.csv)"
        )
        return errors  # row-level checks would be meaningless

    if not rows:
        errors.append(
            "CSV has a header but zero data rows; annotate samples first "
            "(see docs/DATASET_ANNOTATION_GUIDE.md section 4)"
        )
        return errors

    seen_ids: set[str] = set()
    for number, row in enumerate(rows, start=2):  # line 1 is the header
        sample_id = (row.get("sample_id") or "").strip()
        where = f"row {number}" + (f" (sample_id={sample_id})" if sample_id else "")

        if not sample_id:
            errors.append(f"{where}: sample_id is empty")
        elif sample_id in seen_ids:
            errors.append(f"{where}: duplicate sample_id {sample_id!r}")
        else:
            seen_ids.add(sample_id)

        if not (row.get("source_event") or "").strip():
            errors.append(
                f"{where}: source_event is empty (required for the "
                "group split)"
            )

        target = (row.get(TARGET_COLUMN) or "").strip()
        if target not in TARGET_CLASSES:
            errors.append(
                f"{where}: {TARGET_COLUMN}={target!r} is not one of "
                + ", ".join(TARGET_CLASSES)
            )

        weight_source = (row.get("weight_source") or "").strip()
        if weight_source not in WEIGHT_SOURCES:
            errors.append(
                f"{where}: weight_source={weight_source!r} is not one of "
                + ", ".join(WEIGHT_SOURCES)
            )

        weight_g = (row.get("weight_g") or "").strip()
        if weight_g:
            try:
                value = float(weight_g)
            except ValueError:
                errors.append(f"{where}: weight_g={weight_g!r} is not numeric")
            else:
                if value < 0:
                    errors.append(f"{where}: weight_g={weight_g!r} is negative")
                elif value == 0:
                    errors.append(
                        f"{where}: weight_g is 0; use an empty cell with "
                        "weight_source=unknown instead"
                    )
        elif weight_source in ("user_entered", "scale_measured"):
            errors.append(
                f"{where}: weight_source={weight_source!r} requires a "
                "weight_g value"
            )

        for column in CATEGORICAL_FEATURES:
            if column == "plant_id":
                continue  # optional (plant-specific labelling only)
            if not (row.get(column) or "").strip():
                errors.append(
                    f"{where}: {column} is empty (write 'unknown' explicitly "
                    "if it is not known)"
                )

        if not (row.get("reviewer") or "").strip():
            errors.append(f"{where}: reviewer is empty")
        if not (row.get("label_definition_version") or "").strip():
            errors.append(f"{where}: label_definition_version is empty")

        review_date = (row.get("review_date") or "").strip()
        if not review_date:
            errors.append(f"{where}: review_date is empty")
        else:
            try:
                date.fromisoformat(review_date)
            except ValueError:
                errors.append(
                    f"{where}: review_date={review_date!r} is not ISO YYYY-MM-DD"
                )

    return errors


def summarize(rows: list[dict[str, str]]) -> dict:
    """Descriptive statistics used by validate/train/eval reports."""
    classes = Counter((row.get(TARGET_COLUMN) or "").strip() for row in rows)
    events = Counter((row.get("source_event") or "").strip() for row in rows)
    return {
        "rows": len(rows),
        "source_events": len(events),
        "rows_per_source_event": dict(sorted(events.items())),
        "class_distribution": {
            name: classes.get(name, 0) for name in TARGET_CLASSES
        },
        "unknown_targets": {
            name: count
            for name, count in sorted(classes.items())
            if name not in TARGET_CLASSES
        },
        "sufficient_for_training": len(rows) >= MIN_TRAINING_ROWS,
        "min_training_rows": MIN_TRAINING_ROWS,
    }


# --- Group split (plan section 8: split by source event) --------------


def split_by_source_event(
    rows: list[dict[str, str]], test_fraction: float = 0.2, seed: int = 42
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Deterministic train/test split keeping whole source events together.

    Events are shuffled with ``seed`` and whole events are assigned to the
    test side until at least ``test_fraction`` of the ROWS are covered.
    At least one event always remains on each side; a single event raises
    ``ValueError`` (no honest split is possible).
    """
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be in (0, 1)")
    by_event: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_event.setdefault((row.get("source_event") or "").strip(), []).append(row)
    events = sorted(by_event)
    if len(events) < 2:
        raise ValueError(
            "cannot split: all rows share one source_event; annotate rows "
            "from at least two source events"
        )

    rng = random.Random(seed)
    rng.shuffle(events)

    total = len(rows)
    test_events: list[str] = []
    test_rows = 0
    for event in events:
        if test_rows >= test_fraction * total:
            break
        test_events.append(event)
        test_rows += len(by_event[event])

    # Never drain the train side: keep the last event for training if the
    # greedy pass consumed everything.
    if len(test_events) == len(events):
        test_events.pop()

    test_set = set(test_events)
    train = [row for row in rows if (row.get("source_event") or "") not in test_set]
    test = [row for row in rows if (row.get("source_event") or "") in test_set]
    if not train or not test:
        raise ValueError("cannot split: empty train or test side")
    return train, test


# --- Encoder (shared by training and serving) --------------------------


def fit_encoder(train_rows: list[dict[str, str]]) -> dict:
    """Fit a deterministic JSON-serializable one-hot encoder on TRAIN rows.

    * numeric features -> training median (0.0 when every value missing)
    * categorical features -> sorted vocabulary of the training values
      (empty cell excluded; unseen values at encode time map to all-zero)
    """
    numeric: dict[str, float] = {}
    for column in NUMERIC_FEATURES:
        values = []
        for row in train_rows:
            raw = (row.get(column) or "").strip()
            if raw:
                try:
                    values.append(float(raw))
                except ValueError:
                    continue
        numeric[column] = float(median(values)) if values else 0.0

    categorical: dict[str, list[str]] = {}
    for column in CATEGORICAL_FEATURES:
        vocabulary = sorted(
            {
                (row.get(column) or "").strip()
                for row in train_rows
                if (row.get(column) or "").strip()
            }
        )
        categorical[column] = vocabulary

    return {
        "version": "rf-encoder-v1",
        "numeric": numeric,
        "categorical": categorical,
        "feature_order": feature_names(
            {"numeric": numeric, "categorical": categorical}
        ),
    }


def feature_names(encoder: dict) -> list[str]:
    names: list[str] = []
    for column in sorted(encoder.get("numeric", {})):
        names.append(column)
    for column in sorted(encoder.get("categorical", {})):
        for value in encoder["categorical"][column]:
            names.append(f"{column}={value}")
    return names


def encode_rows(
    rows: list[dict[str, str]], encoder: dict
) -> list[list[float]]:
    """Encode rows with a fitted encoder (fixed width, fixed order)."""
    matrix: list[list[float]] = []
    for row in rows:
        vector: list[float] = []
        for column in sorted(encoder.get("numeric", {})):
            raw = (row.get(column) or "").strip()
            try:
                value = float(raw) if raw else None
            except ValueError:
                value = None
            vector.append(
                encoder["numeric"][column] if value is None else value
            )
        for column in sorted(encoder.get("categorical", {})):
            value = (row.get(column) or "").strip()
            for entry in encoder["categorical"][column]:
                # One flag per vocabulary entry (unseen/empty -> all zero).
                vector.append(1.0 if value == entry else 0.0)
        matrix.append(vector)
    return matrix


def target_vector(rows: list[dict[str, str]]) -> list[str]:
    return [(row.get(TARGET_COLUMN) or "").strip() for row in rows]


# --- Pure-python metrics ----------------------------------------------


def accuracy(y_true: list[str], y_pred: list[str]) -> float:
    if not y_true:
        raise ValueError("accuracy undefined for empty inputs")
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred length mismatch")
    correct = sum(1 for truth, pred in zip(y_true, y_pred) if truth == pred)
    return correct / len(y_true)


def per_class_prf(
    y_true: list[str], y_pred: list[str], classes: tuple[str, ...] = TARGET_CLASSES
) -> dict[str, dict[str, float]]:
    """Precision/recall/F1/support per class (zero-division -> 0.0)."""
    report: dict[str, dict[str, float]] = {}
    for name in classes:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == name and p == name)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != name and p == name)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == name and p != name)
        support = sum(1 for t in y_true if t == name)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        report[name] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": float(support),
        }
    return report


def macro_averages(per_class: dict[str, dict[str, float]]) -> dict[str, float]:
    count = len(per_class) or 1
    return {
        key: sum(values[key] for values in per_class.values()) / count
        for key in ("precision", "recall", "f1")
    }


def confusion_matrix(
    y_true: list[str], y_pred: list[str], classes: tuple[str, ...] = TARGET_CLASSES
) -> dict[str, dict[str, int]]:
    matrix = {
        truth: {pred: 0 for pred in classes} for truth in classes
    }
    for truth, pred in zip(y_true, y_pred):
        if truth in matrix and pred in matrix[truth]:
            matrix[truth][pred] += 1
    return matrix


def majority_class(train_rows: list[dict[str, str]]) -> str:
    """Simple baseline: always predict the most frequent training class."""
    counts = Counter(target_vector(train_rows))
    if not counts:
        raise ValueError("no training rows")
    # Deterministic tie-break: TARGET_CLASSES order wins on equal counts.
    ordered = [name for name in TARGET_CLASSES if name in counts]
    ordered += sorted(name for name in counts if name not in TARGET_CLASSES)
    return max(ordered, key=lambda name: counts[name])


def evaluation_report(
    y_true: list[str], y_pred: list[str], baseline_pred: list[str]
) -> dict:
    """Full evaluation dict shared by train_rf and eval_rf."""
    per_class = per_class_prf(y_true, y_pred)
    baseline_per_class = per_class_prf(y_true, baseline_pred)
    model_acc = accuracy(y_true, y_pred)
    baseline_acc = accuracy(y_true, baseline_pred)
    return {
        "rows": len(y_true),
        "accuracy": model_acc,
        "baseline_accuracy": baseline_acc,
        "delta_vs_baseline": model_acc - baseline_acc,
        "per_class": per_class,
        "macro": macro_averages(per_class),
        "baseline_per_class": baseline_per_class,
        "baseline_macro": macro_averages(baseline_per_class),
        "confusion_matrix": confusion_matrix(y_true, y_pred),
        # Honest framing: these are metrics on the provided split, not
        # claims of real-world accuracy.
        "metrics_scope": "held-out split of the supplied CSV only",
    }
