"""Random Forest suitability adapter (Phase 6, MASTER_PROMPT 5.7).

Status-aware, never fabricates:

* ``ready``          -- a real trained artifact exists and loads;
* ``not_trained``    -- no artifact (the normal state until real labels
                        exist) -- assessments fall back to the clearly
                        labelled **rule-derived** provisional rules;
* ``insufficient_data`` -- an artifact exists but its recorded training
                        rows are below MIN_TRAINING_ROWS, so it is not
                        served (belt-and-braces against hand-placed
                        under-trained models);
* ``not_configured`` -- joblib/scikit-learn unavailable to load it.

Training lives in ``ml/scripts/train_rf.py``; the schema/encoder is
shared with those scripts via ``ai.tabular_schema`` so training and
serving can never drift. Lazy Django-settings readers fall back to
defaults when settings are unconfigured (standalone script context).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import tabular_schema as schema

# Standalone-safe defaults (backend/ai/rf_adapter.py -> repo root).
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARTIFACT_DIR = _REPO_ROOT / "ml" / "artifacts" / "rf"
DEFAULT_MIN_TRAINING_ROWS = schema.MIN_TRAINING_ROWS
RULES_VERSION = "rf-rules-v1"

DISCLAIMER = (
    "Provisional assessment for information only; not a regulatory, "
    "environmental or safety decision. Final acceptance is decided by "
    "qualified plant operators."
)

# --- provisional rule vocabulary (rf-rules-v1) -------------------------
_NON_PLASTIC_MARKERS = (
    "non_plastic",
    "non-plastic",
    "not_plastic",
    "not-plastic",
    "glass",
    "metal",
    "paper",
    "cardboard",
    "textile",
)
_UNCONFIRMED = ("", "unknown", "unconfirmed", "not_confirmed")
_HIGH_CONTAMINATION = ("high", "severe", "heavy")
_MEDIUM_CONTAMINATION = ("medium", "moderate")
_LOW_CONTAMINATION = ("none", "low", "clean", "negligible")
_TRUTHY = ("yes", "true", "1", "y")


def _norm(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


class RandomForestAdapter:
    """Typed access to the tabular suitability model + rule fallback."""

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

            configured = getattr(settings, "RF_ARTIFACT_DIR", None)
        except Exception:  # ImproperlyConfigured: standalone scripts
            configured = None
        if configured:
            return Path(str(configured))
        return DEFAULT_ARTIFACT_DIR

    @property
    def min_training_rows(self) -> int:
        try:
            from django.conf import settings

            configured = getattr(settings, "RF_MIN_TRAINING_ROWS", None)
        except Exception:  # ImproperlyConfigured: standalone scripts
            configured = None
        return int(configured) if configured else DEFAULT_MIN_TRAINING_ROWS

    @property
    def rules_version(self) -> str:
        try:
            from django.conf import settings

            configured = getattr(settings, "RF_RULES_VERSION", None)
        except Exception:  # ImproperlyConfigured: standalone scripts
            configured = None
        return str(configured) if configured else RULES_VERSION

    # --- artifact loading ---------------------------------------------
    def _load(self) -> dict[str, Any] | None:
        """Load model/encoder/metadata once; None -> not trained."""
        if self._loaded is not None or self._load_error is not None:
            return self._loaded
        directory = self.artifact_dir
        metadata_path = directory / "run_metadata.json"
        model_path = directory / "model.joblib"
        encoder_path = directory / "encoder.json"
        if not (
            metadata_path.is_file()
            and model_path.is_file()
            and encoder_path.is_file()
        ):
            self._loaded = None
            return None
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            encoder = json.loads(encoder_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._load_error = f"artifact metadata unreadable: {exc}"
            return None
        try:
            import joblib
        except ImportError:
            self._load_error = (
                "joblib/scikit-learn not installed "
                "(pip install -r ml/requirements.txt)"
            )
            return None
        try:
            model = joblib.load(model_path)
        except Exception as exc:  # corrupt/incompatible artifact
            self._load_error = f"model artifact failed to load: {exc}"
            return None
        self._loaded = {"model": model, "encoder": encoder, "metadata": metadata}
        return self._loaded

    # --- public status -------------------------------------------------
    def status(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "target": schema.TARGET_COLUMN,
            "target_classes": list(schema.TARGET_CLASSES),
            "rules_version": self.rules_version,
            "min_training_rows": self.min_training_rows,
            "model_version": None,
            "trained_at": None,
            "training_rows": None,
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
                    "no trained artifact at "
                    f"{self.artifact_dir}; assessments use the provisional "
                    f"{self.rules_version} rule set (rule_derived)"
                ),
            }
        metadata = loaded["metadata"]
        training_rows = int(metadata.get("training_rows") or 0)
        if training_rows < self.min_training_rows:
            return {
                **base,
                "status": "insufficient_data",
                "detail": (
                    f"artifact records {training_rows} training rows < "
                    f"min_training_rows={self.min_training_rows}; model not "
                    "served, assessments use the provisional rule set"
                ),
                "model_version": metadata.get("model_version"),
                "trained_at": metadata.get("trained_at"),
                "training_rows": training_rows,
            }
        return {
            **base,
            "status": "ready",
            "detail": "trained artifact loaded",
            "model_version": metadata.get("model_version"),
            "trained_at": metadata.get("trained_at"),
            "training_rows": training_rows,
        }

    # --- assessment ----------------------------------------------------
    def assess(self, features: dict[str, Any]) -> dict[str, Any]:
        """Assess one item. Model prediction when genuinely available,
        otherwise the provisional rule-derived assessment."""
        model_status = self.status()
        status_name = model_status["status"]

        result: dict[str, Any] = {
            "model_status": status_name,
            "model_version": model_status["model_version"],
            "training_rows": model_status["training_rows"],
            "target_classes": list(schema.TARGET_CLASSES),
            "disclaimer": DISCLAIMER,
        }

        if status_name == "ready":
            prediction = self._predict(features)
            if prediction is not None:
                result.update(prediction)
                return result

        # Rule fallback (also used when the model path fails honestly).
        result.update(self._rule_assessment(features))
        result["rules_version"] = self.rules_version
        return result

    def _predict(self, features: dict[str, Any]) -> dict[str, Any] | None:
        loaded = self._load()
        if loaded is None:  # pragma: no cover - status() already said ready
            return None
        row = self._as_row(features)
        try:
            matrix = schema.encode_rows([row], loaded["encoder"])
            model = loaded["model"]
            proba = model.predict_proba(matrix)
            classes = [str(c) for c in model.classes_]
            scores = [float(v) for v in proba[0]]
        except Exception as exc:
            # Never fabricate: fall back to rules and say why.
            fallback = self._rule_assessment(features)
            return {
                **fallback,
                "rules_version": self.rules_version,
                "model_error": f"prediction failed, rule fallback used: {exc}",
            }
        best_index = max(range(len(scores)), key=scores.__getitem__)
        return {
            "suitability_label": classes[best_index],
            "provenance": "model_predicted",
            "probability": scores[best_index],
            "probability_label": "uncalibrated model probability",
            "class_probabilities": {
                name: score for name, score in zip(classes, scores)
            },
            "reason": "random_forest_prediction",
            "needs_human_review": scores[best_index] < 0.5,
            "rules_version": None,  # model path: rules not involved
        }

    @staticmethod
    def _as_row(features: dict[str, Any]) -> dict[str, str]:
        return {key: "" if value is None else str(value)
                for key, value in features.items()}

    # --- provisional rules (rf-rules-v1) -------------------------------
    def _rule_assessment(self, features: dict[str, Any]) -> dict[str, Any]:
        """Deterministic, conservative, clearly labelled rule assessment.

        Uses only documented physical inputs (polymer confirmation,
        contamination, mixed-material status). It is NOT a model
        prediction and NOT ground truth.
        """
        polymer = _norm(features.get("polymer_type_confirmed"))
        contamination = _norm(features.get("contamination_level"))
        mixed = _norm(features.get("mixed_material"))

        def verdict(label: str | None, reason: str, review: bool) -> dict[str, Any]:
            return {
                "suitability_label": label,
                "provenance": "rule_derived",
                "probability": None,
                "probability_label": None,
                "reason": reason,
                "needs_human_review": review,
            }

        if polymer in _UNCONFIRMED:
            return verdict(
                None,
                "insufficient_input: polymer_type_confirmed missing or unknown",
                True,
            )
        if not contamination:
            return verdict(
                None, "insufficient_input: contamination_level missing", True
            )
        if any(marker in polymer for marker in _NON_PLASTIC_MARKERS):
            return verdict(
                "not_accepted",
                "polymer is not a confirmed plastic feedstock",
                False,
            )
        if any(marker in contamination for marker in _HIGH_CONTAMINATION):
            return verdict(
                "not_accepted", "high contamination", False
            )
        if mixed in _TRUTHY:
            return verdict(
                "requires_sorting", "mixed material must be separated", False
            )
        if any(marker in contamination for marker in _MEDIUM_CONTAMINATION):
            return verdict(
                "requires_sorting", "medium contamination", False
            )
        if any(marker in contamination for marker in _LOW_CONTAMINATION):
            return verdict(
                "accepted",
                "confirmed plastic with low contamination and no mixed "
                "material",
                False,
            )
        # Unrecognised vocabulary: never silently treat as clean.
        return verdict(
            None,
            f"unrecognized contamination_level value {contamination!r}",
            True,
        )


# Module-level convenience for views (fresh instance is cheap).
def get_adapter() -> RandomForestAdapter:
    return RandomForestAdapter()
