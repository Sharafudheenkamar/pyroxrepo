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

import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from ai import forecasting
from apps.waste.models import WasteReport

from .models import (
    CarbonMethodology,
    CarbonSavingsBasis,
    CarbonSavingsEstimate,
    Forecast,
    ForecastStatus,
    FuelProductionPrediction,
    Provenance,
    TFTForecast,
)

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
    from apps.classification.services import (
        get_default_detector,
        get_default_ocr_adapter,
    )

    # Shared cached detector: the same Ultralytics model instance used by
    # the classification pipeline (never a second copy).
    detector = get_default_detector()
    yolo_payload = str(detector.status)
    yolo_detail = detector.status_detail()
    ocr = get_default_ocr_adapter()
    ocr_detail = ocr.status_detail()

    rf_status = rf.get_adapter().status()
    xgb_status = xgb_adapter.get_adapter().status()
    tft = forecasting.tft_status()

    return {
        "models": [
            {
                "id": "yolo_detection",
                "status": yolo_payload,
                "detail": yolo_detail,
                "model_version": detector.model_version,
                "model_name": detector.model_name,
                "adapter": "ai.yolo_adapter.YoloDetector",
            },
            {
                "id": "ocr_text",
                "status": str(ocr.status),
                "detail": ocr_detail,
                "model_version": ocr.model_version,
                "optional": True,
                "adapter": "ai.ocr_adapter.EasyOcrAdapter",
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
                "adapter": "ai.forecasting.TFTServingAdapter",
                "model_version": tft.get("model_version"),
                "horizons_days": forecasting.TFT_HORIZONS,
                "data_source": tft.get("data_source"),
                "is_synthetic": tft.get("is_synthetic"),
            },
        ],
        "generated_at": timezone.now().isoformat(),
    }


# ==========================================================================
# Phase 10: XGB fuel prediction (artifact-gated, persisted)
# ==========================================================================
def predict_fuel_yield(*, features: dict[str, Any], plant=None,
                       user=None) -> dict[str, Any]:
    """Run the XGBoost adapter and persist a prediction when ready.

    When the model is not ``ready`` the payload carries the honest
    status with ``prediction: None`` -- no row, no number (the adapter
    never fabricates a yield).
    """
    from ai import xgb_adapter

    adapter = xgb_adapter.get_adapter()
    status = adapter.status()
    base: dict[str, Any] = {
        "model_status": status["status"],
        "model_version": status.get("model_version"),
        "training_rows": status.get("training_rows"),
        "detail": status["detail"],
        "data_requirements": status.get("data_requirements"),
        "data_source": status.get("data_source"),
        "is_synthetic": status.get("is_synthetic"),
        "disclaimer": status.get("disclaimer"),
        "prediction": None,
    }
    if status["status"] != "ready":
        return base

    result = adapter.predict(features)
    if result.get("value") is None:
        return {
            **base,
            "model_status": result["model_status"],
            "detail": result["detail"],
        }

    record = FuelProductionPrediction.objects.create(
        plant=plant,
        inputs=features,
        predicted_oil_yield_kg=Decimal(str(round(float(result["value"]), 3))),
        model_version=str(result.get("model_version") or ""),
        model_status="ready",
        data_source=str(status.get("data_source") or "unknown"),
        is_synthetic=bool(status.get("is_synthetic")),
        created_by=user,
    )
    return {
        **base,
        "prediction": {
            "id": record.pk,
            "predicted_oil_yield_kg": str(record.predicted_oil_yield_kg),
            "units": "kg",
            "provenance": Provenance.MODEL_PREDICTED,
            "created_at": record.created_at.isoformat(),
        },
        "detail": (
            "model prediction of oil yield -- NOT a measurement; record "
            "actual production separately and compare"
        ),
    }


def predicted_vs_actual(*, plant_id: int | None = None) -> dict[str, Any]:
    """Join verified-quality ACTUAL records with their linked prediction.

    Both sides keep their own provenance: predicted stays
    ``model_predicted``, actual stays ``measured``/``user_entered`` --
    the comparison never rewrites either (immutability rule).
    """
    from apps.plants.models import ActualProductionRecord

    records = ActualProductionRecord.objects.filter(
        prediction__isnull=False
    ).select_related("prediction", "plant", "recorded_by")
    if plant_id is not None:
        records = records.filter(plant_id=plant_id)

    pairs = []
    for record in records:
        predicted = record.prediction.predicted_oil_yield_kg
        actual = record.oil_yield_kg
        delta = actual - predicted
        percent = (
            float((delta / predicted) * 100) if predicted else None
        )
        pairs.append({
            "actual_record_id": record.pk,
            "prediction_id": record.prediction.pk,
            "plant_id": record.plant_id,
            "plant_name": record.plant.name,
            "produced_at": record.produced_at.isoformat(),
            "predicted_oil_yield_kg": str(predicted),
            "actual_oil_yield_kg": str(actual),
            "delta_kg": str(delta),
            "delta_percent": (
                round(percent, 2) if percent is not None else None
            ),
            "actual_provenance": record.provenance,
            "actual_verified": record.verified,
            "is_synthetic": record.prediction.is_synthetic,
        })
    return {
        "pairs": pairs,
        "count": len(pairs),
        "note": (
            "predicted = XGBoost model output (model_predicted); actual "
            "= recorded production (measured/user_entered, verified "
            "flag shown); neither side is ever overwritten"
        ),
    }


# ==========================================================================
# Phase 10: TFT waste forecast (artifact-gated, persisted)
# ==========================================================================
def tft_forecast_status() -> dict[str, Any]:
    """GET /system/tft-status/ -- honest TFT readiness."""
    return forecasting.TFTServingAdapter().status()


def latest_tft_run_id() -> str | None:
    row = TFTForecast.objects.order_by("-created_at").first()
    return row.run_id if row else None


def run_tft_forecast(*, user=None,
                     horizons: list[int] | None = None) -> dict[str, Any]:
    """Run the serving adapter for real and persist location x horizon
    rows. Refuses (status != ``ok``) without a trained model -- no rows
    and no numbers are produced."""
    adapter = forecasting.TFTServingAdapter()
    result = adapter.forecast(horizons=horizons)
    if result.get("status") != "ok":
        return result

    run_id = uuid.uuid4().hex[:24]
    origin = date.fromisoformat(result["forecast_origin"])
    rows = [
        TFTForecast(
            run_id=run_id,
            location_id=location["location_id"],
            location_name=location["location_name"],
            horizon_days=entry["horizon_days"],
            forecast_origin=origin,
            forecast_start=date.fromisoformat(entry["forecast_start_date"]),
            forecast_end=date.fromisoformat(entry["forecast_end_date"]),
            predicted_total_kg=Decimal(str(entry["predicted_total_kg"])),
            q10_total_kg=Decimal(str(entry["q10_total_kg"])),
            q90_total_kg=Decimal(str(entry["q90_total_kg"])),
            polymer_kg=entry["polymer_kg"],
            model_version=str(result.get("model_version") or ""),
            data_source=str(result.get("data_source") or "synthetic"),
            is_synthetic=bool(result.get("is_synthetic", True)),
            generated_by=user,
        )
        for location in result["locations"]
        for entry in location["forecasts"]
    ]
    with transaction.atomic():
        TFTForecast.objects.bulk_create(rows)
    return {
        **result,
        "run_id": run_id,
        "persisted_rows": len(rows),
        "generated_at": timezone.now().isoformat(),
    }


def forecast_run_totals(run_id: str | None = None) -> dict[str, Any]:
    """Aggregate a persisted run by horizon (real DB aggregation)."""
    run_id = run_id or latest_tft_run_id()
    if run_id is None:
        return {"run_id": None, "horizons": {}}
    horizon_sums = (
        TFTForecast.objects.filter(run_id=run_id)
        .values("horizon_days")
        .annotate(
            total_kg=Sum("predicted_total_kg"),
            q10_kg=Sum("q10_total_kg"),
            q90_kg=Sum("q90_total_kg"),
            locations=Count("id"),
        )
        .order_by("horizon_days")
    )
    return {
        "run_id": run_id,
        "horizons": {
            str(entry["horizon_days"]): {
                "predicted_total_kg": str(entry["total_kg"]),
                "q10_total_kg": str(entry["q10_kg"]),
                "q90_total_kg": str(entry["q90_kg"]),
                "locations": entry["locations"],
            }
            for entry in horizon_sums
        },
    }


# ==========================================================================
# Phase 10: carbon savings potential vs verified
# ==========================================================================
def _recovery_assumption() -> tuple[Decimal, str]:
    rate = Decimal(str(getattr(settings, "CARBON_RECOVERY_RATE", 0.65)))
    label = str(
        getattr(
            settings,
            "CARBON_RECOVERY_RATE_LABEL",
            "illustrative academic assumption (not a measured rate)",
        )
    )
    return rate, label


def _verified_oil_and_factor() -> tuple[Decimal, CarbonMethodology]:
    """Verified actual production x the ACTIVE approved methodology."""
    from apps.plants.models import ActualProductionRecord

    methodology = active_carbon_methodology()
    if methodology is None:
        raise ValidationError(
            {
                "methodology": ValidationError(
                    "no active administrator-approved carbon "
                    "methodology is configured; verified savings are "
                    "refused rather than guessed.",
                    code="methodology_not_configured",
                )
            }
        )
    total = ActualProductionRecord.objects.filter(verified=True).aggregate(
        total=Sum("oil_yield_kg")
    )["total"] or Decimal("0")
    return Decimal(total), methodology


def verified_carbon_savings() -> dict[str, Any]:
    """Live verified panel: verified records x active factor."""
    try:
        total_oil, methodology = _verified_oil_and_factor()
    except ValidationError as exc:
        return {
            "status": "methodology_not_configured",
            "detail": exc.messages[0]
            if exc.messages else "no active methodology",
            "verified_oil_kg": None,
            "verified_kg_co2e": None,
        }
    verified = (
        total_oil * methodology.emission_factor_kg_co2e_per_kg
    ).quantize(Decimal("0.001"))
    return {
        "status": "verified" if total_oil > 0 else "no_verified_records",
        "verified_oil_kg": str(total_oil.quantize(Decimal("0.001"))),
        "verified_kg_co2e": str(verified),
        "methodology": methodology.name,
        "methodology_version": methodology.version,
        "emission_factor_kg_co2e_per_kg": str(
            methodology.emission_factor_kg_co2e_per_kg
        ),
        "note": (
            "computed ONLY from administrator-verified actual production "
            "records; stays 0 while none exist"
        ),
    }


def estimate_carbon_savings(*, horizon_days: int,
                            user=None) -> dict[str, Any]:
    """Potential carbon savings from the LATEST persisted TFT run.

    potential = forecast_total_kg x recovery assumption x ACTIVE
    methodology factor -- rule-derived from a MODEL FORECAST, therefore
    ``verified_kg_co2e`` stays 0 and the row reads
    ``potential_not_verified``. Refuses without a forecast run or an
    approved methodology (no number without its source).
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
    run_id = latest_tft_run_id()
    if run_id is None:
        raise ValidationError(
            {
                "forecast": ValidationError(
                    "no persisted TFT forecast run exists; train the "
                    "TFT and POST /api/v1/predictions/waste-forecast/ "
                    "first -- a potential figure is never invented.",
                    code="forecast_not_available",
                )
            }
        )
    rows = list(
        TFTForecast.objects.filter(run_id=run_id, horizon_days=horizon_days)
    )
    if not rows:
        raise ValidationError(
            {
                "horizon_days": ValidationError(
                    f"no persisted forecast for horizon "
                    f"{horizon_days} in run {run_id}.",
                    code="horizon_not_available",
                )
            }
        )

    factor = methodology.emission_factor_kg_co2e_per_kg
    recovery, recovery_label = _recovery_assumption()
    forecast_total = sum(
        (row.predicted_total_kg for row in rows), Decimal("0")
    )
    recoverable_total = (forecast_total * recovery).quantize(
        Decimal("0.01")
    )
    potential_total = (recoverable_total * factor).quantize(
        Decimal("0.001")
    )
    verified = verified_carbon_savings()

    breakdown = {
        "breakdown_version": "breakdown_v2",
        "formula": (
            "kg_co2e = forecast_total_kg * recovery_rate * "
            "emission_factor_kg_co2e_per_kg"
        ),
        "forecast_run_id": run_id,
        "forecast_horizon_days": horizon_days,
        "forecast_total_kg": str(forecast_total),
        "forecast_provenance": "model_predicted",
        "recovery_rate": str(recovery),
        "recovery_rate_label": recovery_label,
        "emission_factor_kg_co2e_per_kg": str(factor),
        "factor_source": methodology.factor_source,
        "methodology": {
            "id": methodology.pk,
            "name": methodology.name,
            "version": methodology.version,
            "baseline": methodology.baseline,
            "approved_by": methodology.approved_by.email
            if methodology.approved_by_id else None,
            "approved_at": (
                methodology.approved_at.isoformat()
                if methodology.approved_at else None
            ),
        },
        "potential_kg_co2e": str(potential_total),
        "verified_kg_co2e": verified.get("verified_kg_co2e"),
        "states": {
            "potential": "potential_not_verified",
            "verified": verified.get("status"),
        },
        "disclaimer": (
            "potential combines a MODEL FORECAST with an illustrative "
            "recovery assumption and an approved emission factor; it "
            "is an UNVERIFIED estimate and never an awarded credit"
        ),
    }

    estimate = CarbonSavingsEstimate.objects.create(
        basis=CarbonSavingsBasis.FORECAST_POTENTIAL,
        horizon_days=horizon_days,
        location_id="",
        source_weight_kg=recoverable_total,
        forecast_total_kg=forecast_total,
        recovery_rate=recovery,
        recovery_rate_label=recovery_label,
        methodology=methodology,
        emission_factor_kg_co2e_per_kg=factor,
        factor_source=methodology.factor_source,
        potential_kg_co2e=potential_total,
        verified_kg_co2e=Decimal("0"),
        verification_status="potential_not_verified",
        provenance=Provenance.RULE_DERIVED,
        breakdown=breakdown,
        created_by=user,
    )
    return {
        "estimate_id": estimate.pk,
        "basis": estimate.basis,
        "horizon_days": horizon_days,
        "locations": len(rows),
        "forecast_total_kg": str(forecast_total),
        "recoverable_plastic_kg": str(recoverable_total),
        "potential_kg_co2e": str(potential_total),
        "verified_kg_co2e": "0.000",
        "verification_status": "potential_not_verified",
        "verified_panel": verified,
        "breakdown": breakdown,
        "created_at": estimate.created_at.isoformat(),
    }


def carbon_savings_overview() -> dict[str, Any]:
    """GET panel: persisted potential by horizon + live verified."""
    run_id = latest_tft_run_id()
    potential: dict[str, Any] = {}
    if run_id is not None:
        rows = TFTForecast.objects.filter(run_id=run_id)
        by_horizon = (
            rows.values("horizon_days")
            .annotate(
                total_kg=Sum("predicted_total_kg"),
                locations=Count("id"),
            )
            .order_by("horizon_days")
        )
        recovery, recovery_label = _recovery_assumption()
        factor_row = active_carbon_methodology()
        factor = (
            factor_row.emission_factor_kg_co2e_per_kg
            if factor_row is not None else None
        )
        for entry in by_horizon:
            key = str(entry["horizon_days"])
            if factor is None:
                potential[key] = {
                    "forecast_total_kg": str(entry["total_kg"]),
                    "potential_kg_co2e": None,
                    "status": "methodology_not_configured",
                }
                continue
            recoverable = (
                Decimal(entry["total_kg"]) * recovery
            ).quantize(Decimal("0.01"))
            potential[key] = {
                "forecast_total_kg": str(entry["total_kg"]),
                "recoverable_plastic_kg": str(recoverable),
                "potential_kg_co2e": str(
                    (recoverable * factor).quantize(Decimal("0.001"))
                ),
                "verification_status": "potential_not_verified",
                "locations": entry["locations"],
            }
    return {
        "run_id": run_id,
        "potential_by_horizon": potential,
        "verified": verified_carbon_savings(),
        "recovery_assumption": {
            "rate": str(_recovery_assumption()[0]),
            "label": _recovery_assumption()[1],
        },
        "note": (
            "potential = forecast x recovery assumption x approved "
            "factor (UNVERIFIED); verified = administrator-verified "
            "actual production x the same factor"
        ),
    }
