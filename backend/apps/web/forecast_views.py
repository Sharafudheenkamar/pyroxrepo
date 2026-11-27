"""Dashboard pages: XGBoost fuel prediction + TFT waste forecast.

Server-side actions (the DRF API is JWT-only, so a session page cannot
call it -- docs/DECISIONS.md D-006): the forecast page's buttons POST
here and the view runs the REAL serving adapters through
``apps.predictions.services``.

Honesty rules for these pages:

* model status is the adapter's own artifact-gated status; metrics are
  read verbatim from the training run's metadata -- never recomputed,
  never invented for display;
* every chart is rendered from persisted database rows or recorded
  training metrics; an empty page shows empty states, never
  plausible-looking numbers;
* a forecast that cannot run (no trained artifact, no inputs) surfaces
  its honest status as a flash message and persists nothing;
* carbon savings are always split into POTENTIAL (forecast-derived,
  unverified) and VERIFIED (verified actual production only) -- the two
  are never merged into a single headline figure;
* no absolute ML paths are printed in page payloads.
"""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.html import escape
from django.views.decorators.http import require_http_methods

from ai import xgb_adapter
from apps.predictions import services as prediction_services
from apps.predictions.models import (
    CarbonSavingsEstimate,
    FuelProductionPrediction,
    TFTForecast,
)

from .views import dashboard_required  # reuse the same role gate

HORIZONS = (7, 30, 90)

# Chart palette (matches the rest of the dashboard).
PREDICTED_COLOUR = "#4a5bd4"
ACTUAL_COLOUR = "#d34f07"
FORECAST_COLOUR = "#1c6b30"
POTENTIAL_COLOUR = "#a15c07"
VERIFIED_COLOUR = "#0f7f8f"


def _fmt(value: float) -> str:
    """Human-readable number for chart labels (never scientific)."""
    magnitude = abs(value)
    if magnitude >= 1000:
        return f"{value:,.0f}"
    if magnitude >= 10:
        return f"{value:,.1f}"
    return f"{value:,.2f}"


def _svg_chart(groups: list[dict], *, width: int = 680, height: int = 280,
               unit: str = "") -> str:
    """Server-rendered SVG bar chart (no JS chart dependency).

    ``groups`` is ``[{"label": str, "bars": [{"value": float,
    "colour": str, "value_label": str}]}]``. Returns ``""`` when there
    is nothing to draw -- the template then shows its empty state.
    """
    if not groups:
        return ""
    max_value = max(
        (bar["value"] for group in groups for bar in group["bars"]),
        default=0.0,
    )
    if max_value <= 0:
        max_value = 1.0
    pad_left, pad_top, pad_bottom = 64, 24, 34
    plot_w = width - pad_left - 10
    plot_h = height - pad_top - pad_bottom
    baseline = pad_top + plot_h

    parts = [
        f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" '
        f'xmlns="http://www.w3.org/2000/svg">'
    ]
    for index in range(5):
        fraction = index / 4
        y = baseline - plot_h * fraction
        parts.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - 10}" '
            f'y2="{y:.1f}" stroke="#e3e6ef" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_left - 6}" y="{y + 4:.1f}" '
            f'text-anchor="end" font-size="10" fill="#6b7280">'
            f"{_fmt(max_value * fraction)}</text>"
        )

    slot = plot_w / len(groups)
    for index, group in enumerate(groups):
        bars = group["bars"]
        group_w = slot * 0.7
        bar_w = group_w / len(bars)
        x0 = pad_left + slot * index + (slot - group_w) / 2
        for position, bar in enumerate(bars):
            value = float(bar["value"])
            bar_h = plot_h * (value / max_value)
            x = x0 + bar_w * position
            y = baseline - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" '
                f'width="{max(bar_w - 3, 3):.1f}" height="{bar_h:.1f}" '
                f'fill="{bar["colour"]}" rx="2"/>'
            )
            label = bar.get("value_label") or _fmt(value)
            parts.append(
                f'<text x="{x + (bar_w - 3) / 2:.1f}" y="{y - 4:.1f}" '
                f'text-anchor="middle" font-size="9" fill="#374151">'
                f"{escape(str(label))}</text>"
            )
        parts.append(
            f'<text x="{x0 + group_w / 2:.1f}" y="{baseline + 15:.1f}" '
            f'text-anchor="middle" font-size="10" fill="#4b5563">'
            f"{escape(str(group['label']))}</text>"
        )
    if unit:
        parts.append(
            f'<text x="6" y="14" font-size="10" fill="#6b7280">'
            f"{escape(unit)}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


@dashboard_required
@require_http_methods(["GET"])
def fuel(request: HttpRequest) -> HttpResponse:
    """XGBoost fuel-yield page: honest status + recorded metrics.

    GET only -- predictions themselves go through the gated API
    (POST /api/v1/predictions/fuel/, administrator/plant_manager).
    """
    status = xgb_adapter.get_adapter().status()
    predictions = list(
        FuelProductionPrediction.objects.select_related(
            "plant", "created_by"
        ).order_by("-created_at")[:100]
    )
    comparison = prediction_services.predicted_vs_actual()

    # Predicted vs actual chart (latest pairs that have BOTH sides).
    groups = []
    for pair in comparison["pairs"][:12]:
        predicted = float(pair["predicted_oil_yield_kg"])
        actual = float(pair["actual_oil_yield_kg"])
        groups.append(
            {
                "label": pair["plant_name"] or f"#{pair['prediction_id']}",
                "bars": [
                    {
                        "value": predicted,
                        "colour": PREDICTED_COLOUR,
                        "value_label": _fmt(predicted),
                    },
                    {
                        "value": actual,
                        "colour": ACTUAL_COLOUR,
                        "value_label": _fmt(actual),
                    },
                ],
            }
        )

    context = {
        "xgb_status": status,
        "validation_metrics": status.get("validation_metrics"),
        "test_metrics": status.get("test_metrics"),
        "metrics_scope": status.get("metrics_scope"),
        "predictions": predictions,
        "prediction_count": len(predictions),
        "comparison": comparison,
        "pair_chart_svg": _svg_chart(groups, unit="oil yield (kg)"),
        "predicted_colour": PREDICTED_COLOUR,
        "actual_colour": ACTUAL_COLOUR,
    }
    return render(request, "web/fuel.html", context)


@dashboard_required
@require_http_methods(["GET", "POST"])
def forecast(request: HttpRequest) -> HttpResponse:
    """TFT waste forecast page + carbon savings potential vs verified.

    POST actions run the REAL adapters:
    ``run-forecast`` -> ``run_tft_forecast`` (persists location x
    horizon rows; refuses honestly without a trained artifact),
    ``estimate-carbon`` -> ``estimate_carbon_savings`` (refuses without
    a persisted run or an approved methodology).
    """
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "run-forecast":
                result = prediction_services.run_tft_forecast(
                    user=request.user
                )
                if result.get("status") == "ok":
                    messages.success(
                        request,
                        f"Forecast run {result['run_id']}: "
                        f"{result['persisted_rows']} location x horizon "
                        "row(s) persisted.",
                    )
                else:
                    messages.error(
                        request,
                        f"Forecast not run ({result.get('status')}): "
                        f"{result.get('detail', 'no detail provided')}",
                    )
            elif action == "estimate-carbon":
                horizon_raw = request.POST.get("horizon_days")
                if horizon_raw not in {"7", "30", "90"}:
                    messages.error(
                        request, "Choose a 7, 30 or 90 day horizon."
                    )
                else:
                    result = prediction_services.estimate_carbon_savings(
                        horizon_days=int(horizon_raw), user=request.user
                    )
                    messages.success(
                        request,
                        f"Potential estimate {result['estimate_id']} "
                        f"({result['horizon_days']} days): "
                        f"{result['potential_kg_co2e']} kg CO2e POTENTIAL "
                        f"(unverified); verified stays "
                        f"{result['verified_kg_co2e']} kg CO2e.",
                    )
            else:
                messages.error(request, "Unknown action.")
        except DjangoValidationError as exc:
            messages.error(
                request,
                exc.messages[0] if exc.messages else "invalid input",
            )
        except Exception as exc:  # pragma: no cover - unexpected
            messages.error(
                request,
                f"The forecast could not run: {type(exc).__name__}: {exc}",
            )

    # --- always-rendered page state (real DB reads / adapter status) ----
    tft_status = prediction_services.tft_forecast_status()
    run_totals = prediction_services.forecast_run_totals()
    carbon = prediction_services.carbon_savings_overview()

    horizon_raw = request.GET.get("horizon", "7")
    horizon = int(horizon_raw) if horizon_raw in {"7", "30", "90"} else 7
    run_id = run_totals.get("run_id")
    rows = []
    if run_id:
        rows = list(
            TFTForecast.objects.filter(
                run_id=run_id, horizon_days=horizon
            ).order_by("-predicted_total_kg")
        )

    groups = []
    for key in ("7", "30", "90"):
        entry = run_totals["horizons"].get(key)
        if entry:
            total = float(entry["predicted_total_kg"])
            groups.append(
                {
                    "label": f"{key} d",
                    "bars": [
                        {
                            "value": total,
                            "colour": FORECAST_COLOUR,
                            "value_label": _fmt(total),
                        }
                    ],
                }
            )

    context = {
        "tft_status": tft_status,
        "run_totals": run_totals,
        "carbon": carbon,
        "horizon": horizon,
        "horizons": HORIZONS,
        "rows": rows,
        "row_count": len(rows),
        "run_count": TFTForecast.objects.values("run_id").distinct().count(),
        "estimate_count": CarbonSavingsEstimate.objects.count(),
        "forecast_chart_svg": _svg_chart(
            groups, unit="predicted waste (kg)"
        ),
        "forecast_colour": FORECAST_COLOUR,
        "potential_colour": POTENTIAL_COLOUR,
        "verified_colour": VERIFIED_COLOUR,
    }
    return render(request, "web/forecast.html", context)
