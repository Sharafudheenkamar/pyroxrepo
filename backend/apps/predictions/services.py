"""Prediction/forecast/carbon services (Phase 10).

Everything here operates on REAL persisted data or explicit,
administrator-approved parameters -- no value is invented:

* ``daily_report_series`` zero-fills calendar days from actual
  ``WasteReport`` rows (missing days are real zeros, not guesses);
* ``run_forecast`` assesses that series and either stores a labelled
  baseline forecast or stores an honest ``insufficient_data`` row with
  NO values;
* ``estimate_carbon`` multiplies the input weight by the ACTIVE
  methodology's factor and returns the full provenance chain -- and
  refuses when no methodology is configured.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from ai import forecasting
from apps.waste.models import WasteReport

from .models import CarbonMethodology, Forecast, ForecastStatus

#: Supported forecast targets -- only series PyroX actually persists.
SUPPORTED_TARGETS = {
    "waste_reports_per_day": "waste report submissions per calendar day",
}

DISCLAIMER = (
    "Estimate for information only; not a verified environmental "
    "claim. Provenance and methodology are stated with every number."
)


def daily_report_series(days: int) -> list[tuple[date, float]]:
    """Zero-filled daily counts of REAL WasteReport rows."""
    if days < 1 or days > 365:
        raise ValidationError(
            {
                "days": ValidationError(
                    "days must be between 1 and 365.", code="invalid"
                )
            }
        )
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = (
        WasteReport.objects.filter(created_at__date__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(count=Count("id"))
    )
    counts = {row["day"]: float(row["count"]) for row in rows}
    series: list[tuple[date, float]] = []
    current = start
    while current <= today:
        series.append((current, counts.get(current, 0.0)))
        current += timedelta(days=1)
    return series


def run_forecast(
    *,
    target: str,
    days: int,
    horizon_days: int,
    user=None,
) -> Forecast:
    """Assess the real series and persist an honest Forecast row."""
    if target not in SUPPORTED_TARGETS:
        raise ValidationError(
            {
                "target": ValidationError(
                    f"unsupported target '{target}'; supported: "
                    f"{sorted(SUPPORTED_TARGETS)}.",
                    code="unsupported_target",
                )
            }
        )
    if horizon_days < 1 or horizon_days > 90:
        raise ValidationError(
            {
                "horizon_days": ValidationError(
                    "horizon_days must be between 1 and 90.",
                    code="invalid",
                )
            }
        )

    series = daily_report_series(days)
    assessment = forecasting.assess_series(series, target=target)
    result = forecasting.baseline_forecast(
        series,
        horizon_days=horizon_days,
        assessment=assessment,
    )

    status = (
        ForecastStatus.BASELINE
        if result["status"] == "baseline"
        else ForecastStatus.INSUFFICIENT_DATA
    )
    forecast = Forecast(
        target=target,
        frequency=assessment.get("frequency", "1D"),
        horizon_days=horizon_days,
        status=status,
        methodology=result["methodology"],
        methodology_version=result["methodology"],
        provenance=result["provenance"],
        assessment=assessment,
        assumptions=result["assumptions"],
        tft_status=result["tft"],
        values=result["values"],
        generated_by=user,
        generated_at=timezone.now(),
    )
    forecast.save()
    return forecast


def active_carbon_methodology() -> CarbonMethodology | None:
    return (
        CarbonMethodology.objects.filter(is_active=True)
        .order_by("-updated_at")
        .first()
    )


def estimate_carbon(*, weight_kg: Any) -> dict[str, Any]:
    """kg CO2e = weight_kg * active methodology factor, fully sourced.

    Refuses (``methodology_not_configured``) when no active
    administrator-approved methodology exists -- no number is produced
    without its baseline, factor and source/version.
    """
    methodology = active_carbon_methodology()
    if methodology is None:
        raise ValidationError(
            {
                "methodology": ValidationError(
                    "no active administrator-approved carbon "
                    "methodology is configured; estimates are refused "
                    "rather than guessed.",
                    code="methodology_not_configured",
                )
            }
        )
    try:
        weight = Decimal(str(weight_kg))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            {
                "weight_kg": ValidationError(
                    "weight_kg must be a number.", code="invalid"
                )
            }
        ) from exc
    if weight <= 0:
        raise ValidationError(
            {
                "weight_kg": ValidationError(
                    "weight_kg must be greater than 0.", code="invalid"
                )
            }
        )

    factor = methodology.emission_factor_kg_co2e_per_kg
    co2e = (weight * factor).quantize(Decimal("0.0001"))
    return {
        "weight_kg": str(weight),
        "kg_co2e": str(co2e),
        "provenance": "rule_derived",
        "methodology": {
            "id": methodology.pk,
            "name": methodology.name,
            "version": methodology.version,
            "baseline": methodology.baseline,
            "boundaries": methodology.boundaries,
            "emission_factor_kg_co2e_per_kg": str(factor),
            "factor_source": methodology.factor_source,
            "geography": methodology.geography,
            "approved_by": methodology.approved_by.email
            if methodology.approved_by_id
            else None,
            "approved_at": (
                methodology.approved_at.isoformat()
                if methodology.approved_at
                else None
            ),
        },
        "formula": "kg_co2e = weight_kg * emission_factor_kg_co2e_per_kg",
        "disclaimer": DISCLAIMER,
    }


def available_predictions() -> dict[str, Any]:
    """GET /predictions/ -- honest readiness of every prediction type."""
    from ai import xgb_adapter

    fuel_status = xgb_adapter.get_adapter().status()
    methodology = active_carbon_methodology()
    return {
        "predictions": [
            {
                "id": "fuel_yield",
                "label": "Pyrolysis fuel yield (XGBoost)",
                "status": fuel_status["status"],
                "detail": fuel_status["detail"],
                "provenance": "model_predicted"
                if fuel_status["status"] == "ready"
                else None,
                "data_requirements": fuel_status["data_requirements"],
                "units": fuel_status["units"],
            },
            {
                "id": "waste_reports_per_day",
                "label": "Daily waste report volume (baseline forecast)",
                "status": "baseline_available",
                "detail": (
                    "documented last-value baseline over real persisted "
                    "report counts; TFT not trained"
                ),
                "provenance": "rule_derived",
                "data_requirements": [
                    f">= {forecasting._min_days()} days of persisted "
                    "waste report timestamps"
                ],
                "units": "reports/day",
            },
            {
                "id": "carbon_savings",
                "label": "Carbon savings estimate",
                "status": "configured"
                if methodology is not None
                else "methodology_not_configured",
                "detail": (
                    f"active methodology: {methodology.name} "
                    f"{methodology.version} (source: "
                    f"{methodology.factor_source})"
                    if methodology is not None
                    else "no administrator-approved methodology -- "
                    "estimates are refused, not guessed"
                ),
                "provenance": "rule_derived"
                if methodology is not None
                else None,
                "data_requirements": [
                    "an active approved CarbonMethodology with baseline, "
                    "emission factor, source/version and geography"
                ],
                "units": "kg CO2e",
            },
        ],
        "disclaimer": DISCLAIMER,
    }


def model_status() -> dict[str, Any]:
    """GET /system/model-status/ -- readiness of every model."""
    from ai import rf_adapter as rf
    from ai import xgb_adapter
    from ai.yolo_adapter import YoloDetector

    detector = YoloDetector()
    yolo_payload = str(detector.status)
    yolo_detail = detector.status_detail()

    rf_status = rf.get_adapter().status()
    xgb_status = xgb_adapter.get_adapter().status()
    tft = forecasting.tft_status()

    return {
        "models": [
            {
                "id": "yolo_detection",
                "status": yolo_payload,
                "detail": yolo_detail,
                "adapter": "ai.yolo_adapter.YoloDetector",
            },
            {
                "id": "rf_recyclability",
                "status": rf_status["status"],
                "detail": rf_status.get("detail"),
                "rules_version": rf_status.get("rules_version"),
                "adapter": "ai.rf_adapter.RandomForestAdapter",
            },
            {
                "id": "xgb_fuel",
                "status": xgb_status["status"],
                "detail": xgb_status.get("detail"),
                "adapter": "ai.xgb_adapter.XGBFuelAdapter",
            },
            {
                "id": "tft_forecast",
                "status": tft["status"],
                "detail": tft["detail"],
                "adapter": "ai.forecasting (status only)",
            },
        ],
        "generated_at": timezone.now().isoformat(),
    }
