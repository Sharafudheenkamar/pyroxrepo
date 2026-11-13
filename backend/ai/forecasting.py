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
3. **TFT status** -- Temporal Fusion Transformer stays
   ``not_trained`` until a sufficiently long, clean, reviewed time
   series with defined target/covariates exists and a training run
   has produced an artifact. ``tft_status()`` reports that honestly;
   no TFT code path fabricates output.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

DEFAULT_MIN_DAYS = 14
DEFAULT_HORIZON_DAYS = 7
BASELINE_VERSION = "baseline-naive-v1"

TFT_DETAIL = (
    "TFT not trained: no reviewed time-series dataset with a defined "
    "frequency, target and covariates has been recorded. A baseline "
    "forecast is served instead when the series qualifies."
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
    """Honest TFT readiness -- always not_trained until data exists."""
    return {
        "status": "not_trained",
        "detail": TFT_DETAIL,
        "min_days": _min_days(),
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
