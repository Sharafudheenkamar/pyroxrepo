"""XGBoost fuel-yield adapter (Phase 10, MASTER_PROMPT 5.13).

Status-aware and strictly gated -- never fabricates a fuel number:

* ``ready``          -- a real trained artifact exists, loads, and its
                        recorded training rows meet the minimum;
* ``not_trained``    -- no artifact (the normal state: no labelled
                        historical input/output dataset exists yet) --
                        predictions are REFUSED, no number is returned;
* ``insufficient_data`` -- an artifact exists but records fewer
                        training rows than XGB_MIN_TRAINING_ROWS, so it
                        is not served (belt-and-braces against
                        under-trained models being presented as real);
* ``not_configured`` -- joblib (or the model library) unavailable to
                        load the artifact.

Unlike the Random Forest adapter there is NO rule-based fallback for
fuel yield: a rule-derived fuel number would need its own explicit,
reviewed formula, and inventing one here would violate the no-fake-
estimates rule. The adapter therefore returns only status, recorded
assumptions/units and data requirements until a trained model exists.

Training lives in ``ml/scripts/`` behind the same dataset gates as the
RF pipeline; the artifact metadata must record units, assumptions and
the feature schema so serving can never drift from training.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Standalone-safe defaults (backend/ai/xgb_adapter.py -> repo root).
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARTIFACT_DIR = _REPO_ROOT / "ml" / "artifacts" / "xgb_fuel"
DEFAULT_MIN_TRAINING_ROWS = 100

#: Documented target: pyrolysis fuel output. Units MUST be recorded in
#: the artifact metadata; nothing is assumed here.
TARGET_NAME = "fuel_output_kg"

#: Honest data requirements served with every status payload so the UI
#: can explain what is missing instead of showing a number.
DATA_REQUIREMENTS: list[str] = [
    "historical runs with labelled INPUT material composition (polymer "
    "shares, moisture, contamination) and OUTPUT fuel yield",
    "plant/process context per run (reactor type, temperature profile, "
    "residence time) -- fuel yield is not predictable from waste weight "
    "alone",
    "recorded units for every column (kg in, kg out, degC, minutes)",
    "a documented train/eval split with honest metrics before serving",
]

DISCLAIMER = (
    "Fuel estimates are process- and feedstock-specific. No prediction "
    "is served without a trained, reviewed model -- an absent model "
    "reports its status, never a number."
)


class XGBFuelAdapter:
    """Typed access to the fuel-yield model with a hard data gate."""

    def __init__(self, artifact_dir: Path | str | None = None) -> None:
        self._artifact_dir_override = (
            Path(artifact_dir) if artifact_dir is not None else None
        )
        self._loaded: dict[str, Any] | None = None
        self._load_error: str | None = None

    # --- configuration (standalone-safe) -------------------------------
    @property
    def artifact_dir(self) -> Path:
        if self._artifact_dir_override is not None:
            return self._artifact_dir_override
        try:
            from django.conf import settings

            configured = getattr(settings, "XGB_ARTIFACT_DIR", None)
        except Exception:  # ImproperlyConfigured: standalone scripts
            configured = None
        if configured:
            return Path(str(configured))
        return DEFAULT_ARTIFACT_DIR

    @property
    def min_training_rows(self) -> int:
        try:
            from django.conf import settings

            configured = getattr(settings, "XGB_MIN_TRAINING_ROWS", None)
        except Exception:  # ImproperlyConfigured: standalone scripts
            configured = None
        return int(configured) if configured else DEFAULT_MIN_TRAINING_ROWS

    # --- artifact loading ---------------------------------------------
    def _load(self) -> dict[str, Any] | None:
        """Load model + metadata once; None -> not trained."""
        if self._loaded is not None or self._load_error is not None:
            return self._loaded
        directory = self.artifact_dir
        metadata_path = directory / "run_metadata.json"
        model_path = directory / "model.joblib"
        if not (metadata_path.is_file() and model_path.is_file()):
            self._loaded = None
            return None
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._load_error = f"artifact metadata unreadable: {exc}"
            return None
        try:
            import joblib
        except ImportError:
            self._load_error = (
                "joblib not installed (pip install -r ml/requirements.txt)"
            )
            return None
        try:
            model = joblib.load(model_path)
        except Exception as exc:  # corrupt/incompatible artifact
            self._load_error = f"model artifact failed to load: {exc}"
            return None
        self._loaded = {"model": model, "metadata": metadata}
        return self._loaded

    # --- public status -------------------------------------------------
    def status(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "target": TARGET_NAME,
            "min_training_rows": self.min_training_rows,
            "data_requirements": list(DATA_REQUIREMENTS),
            "units": None,
            "assumptions": None,
            "model_version": None,
            "trained_at": None,
            "training_rows": None,
            "data_source": None,
            "is_synthetic": None,
            "validation_metrics": None,
            "test_metrics": None,
            "metrics_scope": None,
            "disclaimer": DISCLAIMER,
        }
        loaded = self._load()  # sets _load_error on failure
        if self._load_error is not None:
            return {
                **base,
                "status": "not_configured",
                "detail": self._load_error,
            }
        if loaded is None:
            return {
                **base,
                "status": "not_trained",
                "detail": (
                    "no trained fuel artifact at "
                    f"{self.artifact_dir}; a labelled historical "
                    "input/output dataset is required first -- no "
                    "prediction is served"
                ),
            }
        metadata = loaded["metadata"]
        training_rows = int(metadata.get("training_rows") or 0)
        tuning = metadata.get("tuning") if isinstance(
            metadata.get("tuning"), dict
        ) else {}
        # Recorded by the training run; validation metrics live under
        # "tuning" in run_metadata.json (top-level tolerated too).
        validation_metrics = tuning.get(
            "validation_metrics"
        ) or metadata.get("validation_metrics")
        test_metrics = metadata.get("test_metrics")
        metrics_scope = metadata.get("metrics_scope")
        base["units"] = metadata.get("units")
        base["assumptions"] = metadata.get("assumptions")
        if training_rows < self.min_training_rows:
            return {
                **base,
                "status": "insufficient_data",
                "detail": (
                    f"artifact records {training_rows} training rows < "
                    f"min_training_rows={self.min_training_rows}; model "
                    "not served"
                ),
                "model_version": metadata.get("model_version"),
                "trained_at": metadata.get("trained_at"),
                "training_rows": training_rows,
                "validation_metrics": validation_metrics,
                "test_metrics": test_metrics,
                "metrics_scope": metrics_scope,
            }
        return {
            **base,
            "status": "ready",
            "detail": "trained artifact loaded",
            "model_version": metadata.get("model_version"),
            "trained_at": metadata.get("trained_at"),
            "training_rows": training_rows,
            "data_source": metadata.get("data_source"),
            "is_synthetic": metadata.get("is_synthetic"),
            # Real recorded evaluation metrics from the training run --
            # served verbatim from run_metadata.json, never recomputed
            # or invented here.
            "validation_metrics": validation_metrics,
            "test_metrics": test_metrics,
            "metrics_scope": metrics_scope,
        }

    # --- prediction (gated) -------------------------------------------
    def predict(self, features: dict[str, Any]) -> dict[str, Any]:
        """Predict fuel yield ONLY when a reviewed model is genuinely
        available; otherwise return the status with ``value: None`` --
        never an invented number."""
        model_status = self.status()
        result: dict[str, Any] = {
            "model_status": model_status["status"],
            "model_version": model_status["model_version"],
            "training_rows": model_status["training_rows"],
            "target": TARGET_NAME,
            "value": None,
            "units": model_status["units"],
            "provenance": "model_predicted"
            if model_status["status"] == "ready"
            else None,
            "detail": model_status["detail"],
            "data_requirements": list(DATA_REQUIREMENTS),
            "disclaimer": DISCLAIMER,
        }
        if model_status["status"] != "ready":
            return result

        loaded = self._load()
        if loaded is None:  # pragma: no cover - status() said ready
            result["model_status"] = "not_trained"
            return result
        try:
            row = [[features.get(column, 0) for column in _feature_order(
                loaded["metadata"])]]
            value = float(loaded["model"].predict(row)[0])
        except Exception as exc:
            # Never fabricate: report the failure, serve no number.
            return {
                **result,
                "model_status": "not_configured",
                "value": None,
                "provenance": None,
                "detail": f"prediction failed, no value served: {exc}",
            }
        result["value"] = value
        result["provenance"] = "model_predicted"
        return result


def _feature_order(metadata: dict[str, Any]) -> list[str]:
    order = metadata.get("feature_columns")
    if isinstance(order, list) and order:
        return [str(column) for column in order]
    return []


class FuelPredictor:
    """Joblib-loadable artifact wrapper (training <-> serving contract).

    The serving adapter calls ``predict`` with ONE raw row in
    ``feature_columns`` order (``[[...]]``, numbers and category
    strings mixed). sklearn pipelines need typed columns, so this
    wrapper coerces each value to the configured dtype and builds a
    DataFrame with the exact training column names before delegating
    to the fitted pipeline. Training (``ml/scripts/train_xgboost.py``)
    saves an instance of this class as ``model.joblib`` so both sides
    can never drift apart.

    Lives here (not in the script) so unpickling works from Django and
    from standalone scripts alike: both import ``ai.xgb_adapter``.
    """

    def __init__(self, pipeline: Any, feature_columns: list[str],
                 numeric_columns: list[str]) -> None:
        self.pipeline = pipeline
        self.feature_columns = list(feature_columns)
        self.numeric_columns = set(numeric_columns)

    def _to_frame(self, rows: Any) -> Any:
        import pandas as pd

        if isinstance(rows, pd.DataFrame):
            frame = rows.reindex(columns=self.feature_columns).copy()
            for column in self.numeric_columns:
                frame[column] = pd.to_numeric(
                    frame[column], errors="coerce"
                )
            return frame
        if isinstance(rows, dict):
            rows = [rows]
        records = []
        for row in rows:
            if isinstance(row, dict):
                raw = row
            else:
                raw = dict(zip(self.feature_columns, row))
            record = {}
            for column in self.feature_columns:
                value = raw.get(column, 0)
                if column in self.numeric_columns:
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        value = float("nan")
                else:
                    value = "" if value is None else str(value)
                record[column] = value
            records.append(record)
        return pd.DataFrame(records, columns=self.feature_columns)

    def predict(self, rows: Any):
        return self.pipeline.predict(self._to_frame(rows))


def get_adapter() -> XGBFuelAdapter:
    """Module-level convenience for views (fresh instance is cheap)."""
    return XGBFuelAdapter()
