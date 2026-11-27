"""Forecasting helpers (Phase 10, MASTER_PROMPT 5.13).

Three honest layers:

1. **Series sufficiency** -- a series must have at least
   ``FORECAST_MIN_DAYS`` daily observations with a defined frequency
   and target before ANY forecast value is produced. Insufficient
   series return ``status="insufficient_data"`` with counts, never a
   guessed number.
2. **Baseline forecast** -- when the series qualifies, a documented
   conventional baseline (last-value naive, ``baseline-naive-v1``)
   produces the forecast. It is labelled ``provenance="rule_derived"``
   and its assumptions (method, horizon, origin value) are recorded
   with the result -- it is a baseline, not an ML model.
3. **TFT status + serving** -- the Temporal Fusion Transformer is
   artifact-gated exactly like the RF/XGB adapters: missing artifact
   files report ``not_trained`` and the forecast endpoint serves NO
   numbers; a present, readable artifact reports ``trained`` with its
   recorded model_version/metrics, and ``TFTServingAdapter.forecast()``
   runs REAL inference over the stored encoder windows (single source
   of truth: ``ml/scripts/tft_lib.py``). Nothing here fabricates
   output, and every payload carries synthetic-scope labelling.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

DEFAULT_MIN_DAYS = 14
DEFAULT_HORIZON_DAYS = 7
BASELINE_VERSION = "baseline-naive-v1"

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TFT_ARTIFACT_DIR = _REPO_ROOT / "ml" / "artifacts" / "tft"
DEFAULT_TFT_FORECAST_INPUTS = (
    _REPO_ROOT / "ml" / "datasets" / "tft" / "sample_waste_forecast_inputs.csv"
)
TFT_SCRIPTS_DIR = _REPO_ROOT / "ml" / "scripts"

#: Files that must all exist before a TFT forecast is served.
TFT_REQUIRED_FILES = (
    "model.ckpt",
    "dataset.pkl",
    "run_metadata.json",
    "feature_config.json",
)
TFT_HORIZONS = (7, 30, 90)
TFT_BATCH_SIZE = 64

TFT_DETAIL = (
    "TFT not trained: no usable TFT artifact (model.ckpt, dataset.pkl, "
    "run_metadata.json, feature_config.json) in the configured artifact "
    "directory. A baseline forecast is served instead when the series "
    "qualifies."
)

TFT_DISCLAIMER = (
    "A TFT forecast is a model prediction of future waste availability "
    "on a SYNTHETIC dataset -- not a measurement, not verified actual "
    "production, and never sufficient on its own to award credits."
)

_TFT_QUANTILE_BAND_NOTE = (
    "q10/q90 totals are sums of daily marginal quantiles, not joint "
    "confidence bounds"
)


def _min_days() -> int:
    try:
        from django.conf import settings

        configured = getattr(settings, "FORECAST_MIN_DAYS", None)
    except Exception:  # ImproperlyConfigured: standalone scripts
        configured = None
    return int(configured) if configured else DEFAULT_MIN_DAYS


def _baseline_version() -> str:
    try:
        from django.conf import settings

        configured = getattr(settings, "FORECAST_BASELINE_VERSION", None)
    except Exception:  # ImproperlyConfigured: standalone scripts
        configured = None
    return str(configured) if configured else BASELINE_VERSION


def tft_status() -> dict[str, Any]:
    """Honest TFT readiness read from the artifact directory.

    * ``not_trained``  -- required artifact files missing (the default);
    * ``not_configured`` -- files present but metadata unreadable;
    * ``trained``      -- artifacts present; model_version, metrics and
      synthetic labelling are echoed from run_metadata.json (metadata
      only: no model is loaded here, so this stays cheap).
    """
    return _tft_status_for(_tft_artifact_dir())


def _tft_artifact_dir() -> Path:
    try:
        from django.conf import settings

        configured = getattr(settings, "TFT_ARTIFACT_DIR", None)
    except Exception:  # ImproperlyConfigured: standalone scripts
        configured = None
    return Path(str(configured)) if configured else DEFAULT_TFT_ARTIFACT_DIR


def _tft_forecast_inputs() -> Path:
    try:
        from django.conf import settings

        configured = getattr(settings, "TFT_FORECAST_INPUTS", None)
    except Exception:  # ImproperlyConfigured: standalone scripts
        configured = None
    return Path(str(configured)) if configured else DEFAULT_TFT_FORECAST_INPUTS


def _tft_status_for(directory: Path) -> dict[str, Any]:
    base: dict[str, Any] = {
        "min_days": _min_days(),
        "model_version": None,
        "trained_at": None,
        "targets": None,
        "encoder_length": None,
        "decoder_length": None,
        "quantiles": None,
        "validation_metrics": None,
        "data_source": None,
        "is_synthetic": None,
        "disclaimer": TFT_DISCLAIMER,
    }
    missing = [
        name for name in TFT_REQUIRED_FILES
        if not (directory / name).is_file()
    ]
    if missing:
        return {
            **base,
            "status": "not_trained",
            "detail": TFT_DETAIL,
            "artifact_files_missing": missing,
        }
    try:
        metadata = json.loads(
            (directory / "run_metadata.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        return {
            **base,
            "status": "not_configured",
            "detail": f"artifact metadata unreadable: {exc}",
        }
    if metadata.get("status") != "trained":
        return {
            **base,
            "status": "not_trained",
            "detail": (
                "artifact metadata does not record a completed training "
                f"run (status={metadata.get('status')!r}); no forecast "
                "is served"
            ),
        }
    return {
        **base,
        "status": "trained",
        "detail": (
            "trained TFT artifact present "
            f"(model_version={metadata.get('model_version')})"
        ),
        "model_version": metadata.get("model_version"),
        "trained_at": metadata.get("trained_at"),
        "targets": metadata.get("targets"),
        "encoder_length": metadata.get("encoder_length"),
        "decoder_length": metadata.get("decoder_length"),
        "quantiles": metadata.get("quantiles"),
        "validation_metrics": metadata.get("validation_metrics"),
        "data_source": metadata.get("data_source"),
        "is_synthetic": metadata.get("is_synthetic"),
        "metrics_scope": metadata.get("metrics_scope"),
    }


def assess_series(
    points: list[tuple[date, float]],
    *,
    target: str,
    frequency: str = "1D",
    min_days: int | None = None,
) -> dict[str, Any]:
    """Assess whether a dated series is long/clean enough to forecast.

    ``points`` must be (day, value) pairs. The assessment reports the
    observation count, the required minimum, missing calendar days and
    whether the series qualifies -- it never invents values to fill
    gaps; gaps are counted so the caller can label them.
    """
    required = min_days if min_days is not None else _min_days()
    ordered = sorted(points, key=lambda p: p[0])
    values = [value for _, value in ordered]

    missing_days: list[str] = []
    if ordered:
        expected = ordered[0][0]
        seen = {day for day, _ in ordered}
        while expected <= ordered[-1][0]:
            if expected not in seen:
                missing_days.append(expected.isoformat())
            expected += timedelta(days=1)

    non_numeric = sum(
        1 for v in values if not isinstance(v, (int, float))
    )
    clean = non_numeric == 0
    sufficient = clean and len(ordered) >= required

    return {
        "target": target,
        "frequency": frequency,
        "observations": len(ordered),
        "min_required": required,
        "first_day": ordered[0][0].isoformat() if ordered else None,
        "last_day": ordered[-1][0].isoformat() if ordered else None,
        "missing_days": missing_days,
        "missing_day_count": len(missing_days),
        "non_numeric_values": non_numeric,
        "clean": clean,
        "sufficient": sufficient,
        "status": "sufficient" if sufficient else "insufficient_data",
        "detail": (
            f"{len(ordered)} daily observations "
            f"(>= {required} required), clean={clean}"
            if sufficient
            else (
                f"{len(ordered)} daily observations < {required} "
                f"required or unclean values ({non_numeric}); no "
                "forecast value is produced from an insufficient series"
            )
        ),
    }


def baseline_forecast(
    points: list[tuple[date, float]],
    *,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    assessment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Last-value naive baseline over a QUALIFYING series.

    Refuses (status ``insufficient_data``, ``values: []``) when the
    series does not qualify -- callers must pass the assessment or
    accept the default one computed here.
    """
    if horizon_days < 1 or horizon_days > 90:
        raise ValueError("horizon_days must be between 1 and 90.")
    ordered = sorted(points, key=lambda p: p[0])
    if assessment is None:
        assessment = assess_series(
            ordered, target="unspecified"
        )

    base: dict[str, Any] = {
        "methodology": _baseline_version(),
        "provenance": "rule_derived",
        "horizon_days": horizon_days,
        "assessment": assessment,
        "tft": tft_status(),
        "values": [],
        "origin_value": None,
        "origin_day": None,
        "assumptions": {
            "method": (
                "last-value naive: every future day equals the most "
                "recent observed value (documented conventional "
                "baseline, NOT an ML model)"
            ),
            "frequency": assessment.get("frequency", "1D"),
            "note": (
                "baseline only -- compare against a trained model "
                "before operational use"
            ),
        },
    }

    if not assessment.get("sufficient"):
        return {
            **base,
            "status": "insufficient_data",
            "detail": assessment.get("detail"),
        }

    last_day_str = assessment["last_day"]
    last_day = date.fromisoformat(last_day_str)
    origin_value = float(ordered[-1][1])
    values = []
    for offset in range(1, horizon_days + 1):
        day = last_day + timedelta(days=offset)
        values.append(
            {
                "day": day.isoformat(),
                "value": origin_value,
                "value_label": "baseline naive forecast",
            }
        )

    return {
        **base,
        "status": "baseline",
        "detail": (
            f"baseline { _baseline_version() } over "
            f"{assessment['observations']} observations; TFT not trained"
        ),
        "origin_day": last_day_str,
        "origin_value": origin_value,
        "values": values,
    }


# --------------------------------------------------------------------------
# TFT serving adapter (artifact-gated REAL inference)
# --------------------------------------------------------------------------
def _import_tft_lib():
    """Import ``ml/scripts/tft_lib.py`` -- the single source of truth for
    dataset construction, prediction shaping and reconciliation shared by
    the training scripts and this serving path (they can never drift)."""
    if str(TFT_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(TFT_SCRIPTS_DIR))
    try:
        import tft_lib
    except ImportError as exc:
        raise RuntimeError(
            "TFT training library unavailable (ml/scripts/tft_lib.py or "
            f"pytorch-forecasting not importable): {exc}"
        ) from exc
    return tft_lib


#: Model + dataset loaded once per artifact directory (keyed by
#: run_metadata.json mtime so a retrain invalidates the cache).
_TFT_LOADED: dict[str, dict[str, Any]] = {}


class TFTServingAdapter:
    """Artifact-gated 7/30/90-day waste-availability forecasting.

    Mirrors ``XGBFuelAdapter``: ``status()`` never loads the model;
    ``forecast()`` refuses unless status is ``trained`` AND the stored
    encoder-window inputs CSV exists -- otherwise the payload carries
    status/detail with NO numbers. Every successful payload carries
    ``provenance="model_predicted"``, synthetic labelling and the
    disclaimer: a forecast is never a measurement or a credit decision.
    """

    def __init__(self, artifact_dir: Path | str | None = None,
                 inputs_path: Path | str | None = None) -> None:
        self._artifact_dir_override = (
            Path(artifact_dir) if artifact_dir is not None else None
        )
        self._inputs_override = (
            Path(inputs_path) if inputs_path is not None else None
        )

    @property
    def artifact_dir(self) -> Path:
        if self._artifact_dir_override is not None:
            return self._artifact_dir_override
        return _tft_artifact_dir()

    @property
    def inputs_path(self) -> Path:
        if self._inputs_override is not None:
            return self._inputs_override
        return _tft_forecast_inputs()

    # --- status --------------------------------------------------------
    def status(self) -> dict[str, Any]:
        status = _tft_status_for(self.artifact_dir)
        return {
            **status,
            "forecast_inputs_available": self.inputs_path.is_file(),
            "horizons_days": list(TFT_HORIZONS),
            "encoder_window_days": status.get("encoder_length"),
        }

    # --- load (cached) -------------------------------------------------
    def _load(self) -> dict[str, Any]:
        directory = self.artifact_dir
        lib = _import_tft_lib()
        try:
            stamp = (directory / "run_metadata.json").stat().st_mtime
        except OSError as exc:
            raise RuntimeError(f"artifact metadata unreadable: {exc}") from exc
        key = f"{directory}:{stamp}"
        cached = _TFT_LOADED.get(key)
        if cached is not None:
            return cached
        model, dataset, metadata = lib.load_artifacts(directory)
        entry = {
            "lib": lib,
            "model": model,
            "dataset": dataset,
            "metadata": metadata,
        }
        _TFT_LOADED.clear()
        _TFT_LOADED[key] = entry
        return entry

    # --- forecast (gated) ----------------------------------------------
    def forecast(self, horizons: tuple[int, ...] | list[int] | None = None
                 ) -> dict[str, Any]:
        requested = tuple(int(h) for h in (horizons or TFT_HORIZONS))
        status = self.status()
        base: dict[str, Any] = {
            "status": status["status"],
            "model_status": status["status"],
            "model_version": status["model_version"],
            "detail": status["detail"],
            "horizons_days": list(requested),
            "forecast_origin": None,
            "totals": None,
            "locations": [],
            "provenance": None,
            "data_source": status.get("data_source"),
            "is_synthetic": status.get("is_synthetic"),
            "validation_metrics": status.get("validation_metrics"),
            "metrics_scope": status.get("metrics_scope"),
            "disclaimer": TFT_DISCLAIMER,
        }
        if status["status"] != "trained":
            return base  # not_trained / not_configured: NO numbers
        if not status["forecast_inputs_available"]:
            return {
                **base,
                "status": "missing_inputs",
                "detail": (
                    "forecast inputs CSV (60-day encoder windows per "
                    "location) is missing; generate it with "
                    "ml/scripts/generate_tft_dataset.py -- no forecast "
                    "is produced without model inputs"
                ),
            }
        try:
            loaded = self._load()
        except Exception as exc:  # corrupt artifact / missing library
            return {
                **base,
                "status": "not_configured",
                "model_status": "not_configured",
                "detail": f"TFT artifacts failed to load: {exc}",
            }
        try:
            return self._run(loaded, requested)
        except Exception as exc:
            # Never fabricate: report the failure, serve no numbers.
            return {
                **base,
                "status": "not_configured",
                "model_status": "not_configured",
                "detail": f"forecast failed, no values served: {exc}",
                "totals": None,
                "locations": [],
                "provenance": None,
            }

    # --- internals ------------------------------------------------------
    @staticmethod
    def _future_rows(inputs, origin, decoder: int, targets: list[str]):
        """90 future calendar rows per location: finite 0 for unknown
        reals/targets (pytorch-forecasting forbids NA), calendar covariates
        computed from the date, everything else copied from the last
        observed row (statics + synthetic labels)."""
        import numpy as np
        import pandas as pd

        count_columns = [
            "submission_count", "collection_count",
            "completed_collection_count", "pending_kg",
        ]
        frames = []
        for location, group in inputs.groupby("location_id", sort=True):
            last = group.iloc[-1]
            last_time = int(last["time_idx"])
            dates = pd.date_range(
                origin + pd.Timedelta(days=1), periods=decoder, freq="D"
            )
            future = pd.DataFrame([last.to_dict() for _ in range(decoder)])
            future["record_id"] = [
                f"FUTURE-{location}-{day.date()}" for day in dates
            ]
            future["date"] = dates
            future["time_idx"] = np.arange(
                last_time + 1, last_time + decoder + 1, dtype=np.int64
            )
            for target in targets:
                future[target] = 0.0
            for column in count_columns:
                if column in future.columns:
                    future[column] = 0.0
            future["day_of_week"] = np.asarray(dates.dayofweek, dtype=float)
            future["month"] = np.asarray(dates.month, dtype=float)
            future["is_weekend"] = np.asarray(
                dates.dayofweek >= 5, dtype=float
            )
            frames.append(future)
        return pd.concat(frames, ignore_index=True)

    def _run(self, loaded: dict[str, Any], horizons: tuple[int, ...]
             ) -> dict[str, Any]:
        import numpy as np
        import pandas as pd

        lib = loaded["lib"]
        metadata = loaded["metadata"]
        split = metadata.get("split") or {}
        start_raw = split.get("start_date")
        origin_raw = (split.get("validation") or {}).get("to")
        if not start_raw or not origin_raw:
            raise RuntimeError(
                "artifact metadata has no split start_date/validation.to"
            )
        start = pd.Timestamp(start_raw)
        origin = pd.Timestamp(origin_raw)
        encoder = int(metadata.get("encoder_length") or lib.ENCODER_LENGTH)
        decoder = int(metadata.get("decoder_length") or lib.DECODER_LENGTH)
        targets = list(metadata.get("targets") or lib.TARGETS)
        polymers = [t for t in targets if t != "total_kg"]

        inputs = pd.read_csv(self.inputs_path)
        required = [
            "record_id", "date", "location_id", "location_name",
            "latitude", "longitude", "location_type",
        ] + targets
        missing = [c for c in required if c not in inputs.columns]
        if missing:
            raise RuntimeError(
                f"forecast inputs missing columns: {', '.join(missing)}"
            )
        inputs["date"] = pd.to_datetime(inputs["date"])
        inputs["time_idx"] = (
            inputs["date"] - start
        ).dt.days.astype("int64")
        inputs = inputs.sort_values(
            ["location_id", "time_idx"]
        ).reset_index(drop=True)
        counts = inputs.groupby("location_id").size()
        if not (counts == encoder).all():
            raise RuntimeError(
                f"each location needs exactly {encoder} encoder days; "
                f"got {counts.to_dict()}"
            )
        target_values = inputs[targets].to_numpy(dtype=float)
        if not np.isfinite(target_values).all() or (target_values < 0).any():
            raise RuntimeError(
                "forecast inputs contain NA/inf/negative target values"
            )

        future = self._future_rows(inputs, origin, decoder, targets)
        combined = pd.concat([inputs, future], ignore_index=True,
                             sort=False)
        combined["time_idx"] = combined["time_idx"].astype("int64")

        dataset = lib.build_predict_dataset(loaded["dataset"], combined)
        long_df = lib.predict_long(
            loaded["model"], dataset, batch_size=TFT_BATCH_SIZE
        )
        long_df = lib.reconcile_long(long_df)
        long_df = long_df.merge(
            inputs[["location_id", "location_name"]].drop_duplicates(
                subset=["location_id"]
            ),
            on="location_id", how="left",
        )
        long_df["date"] = start + pd.to_timedelta(
            long_df["time_idx"], unit="D"
        )

        locations_out: list[dict[str, Any]] = []
        for location, group in long_df.groupby("location_id", sort=True):
            by_target = {
                target: part.sort_values("time_idx")
                for target, part in group.groupby("target")
            }
            if "total_kg" not in by_target:
                continue
            total_series = by_target["total_kg"]
            forecasts = []
            for horizon in horizons:
                if len(total_series) < horizon:
                    continue
                window = total_series.head(horizon)
                polymer_kg = {
                    polymer: float(
                        by_target[polymer].head(horizon)["q50"].sum()
                    )
                    for polymer in polymers if polymer in by_target
                }
                predicted_total = float(window["q50"].sum())
                # Reconciliation guarantee: polymers sum to the total.
                if polymer_kg and abs(
                    sum(polymer_kg.values()) - predicted_total
                ) > 0.05:
                    raise RuntimeError(
                        "polymer breakdown does not sum to predicted "
                        f"total for {location} D{horizon}"
                    )
                forecasts.append({
                    "horizon_days": int(horizon),
                    "forecast_start_date": str(window["date"].iloc[0].date()),
                    "forecast_end_date": str(window["date"].iloc[-1].date()),
                    "predicted_total_kg": round(predicted_total, 2),
                    "q10_total_kg": round(float(window["q10"].sum()), 2),
                    "q90_total_kg": round(float(window["q90"].sum()), 2),
                    "polymer_kg": {
                        key: round(value, 2)
                        for key, value in polymer_kg.items()
                    },
                })
            locations_out.append({
                "location_id": str(location),
                "location_name": str(group["location_name"].iloc[0]),
                "forecasts": forecasts,
            })

        totals: dict[str, Any] = {}
        for horizon in horizons:
            entries = [
                entry for location in locations_out
                for entry in location["forecasts"]
                if entry["horizon_days"] == horizon
            ]
            if not entries:
                continue
            totals[str(horizon)] = {
                "predicted_total_kg": round(
                    sum(e["predicted_total_kg"] for e in entries), 2
                ),
                "q10_total_kg": round(
                    sum(e["q10_total_kg"] for e in entries), 2
                ),
                "q90_total_kg": round(
                    sum(e["q90_total_kg"] for e in entries), 2
                ),
                "polymer_kg": {
                    polymer: round(
                        sum(
                            e["polymer_kg"].get(polymer, 0.0)
                            for e in entries
                        ),
                        2,
                    )
                    for polymer in polymers
                },
                "locations": len(entries),
            }
        if not totals:
            raise RuntimeError(
                f"no forecast rows produced for horizons {horizons}"
            )

        return {
            "status": "ok",
            "model_status": "trained",
            "detail": (
                f"{decoder}-day TFT quantile forecast over "
                f"{len(locations_out)} locations"
            ),
            "model_version": metadata.get("model_version"),
            "trained_at": metadata.get("trained_at"),
            "forecast_origin": str(origin.date()),
            "encoder_window_days": encoder,
            "decoder_window_days": decoder,
            "horizons_days": [int(h) for h in horizons],
            "totals": totals,
            "locations": locations_out,
            "point_prediction": "median (q50), reconciled",
            "quantile_band_note": _TFT_QUANTILE_BAND_NOTE,
            "provenance": "model_predicted (TFT quantile median, reconciled)",
            "data_source": metadata.get("data_source", "synthetic"),
            "is_synthetic": metadata.get("is_synthetic", True),
            "validation_metrics": metadata.get("validation_metrics"),
            "metrics_scope": metadata.get("metrics_scope"),
            "disclaimer": TFT_DISCLAIMER,
        }
