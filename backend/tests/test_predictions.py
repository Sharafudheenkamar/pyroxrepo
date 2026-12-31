"""Phase 10: predictions readiness, forecast records, carbon method.

Honesty rules asserted here (MASTER section 5.13):

* `/predictions/` and `/system/model-status/` report real adapter
  statuses -- XGBoost/TFT stay not_trained (no labelled dataset), and
  no endpoint ever returns a fuel number without a trained model;
* a forecast over an insufficient series stores NO values
  (insufficient_data), while the qualifying baseline is explicitly
  labelled baseline-naive-v1 / rule_derived with its assessment and
  TFT status recorded beside it;
* carbon estimates are refused without an active administrator-approved
  methodology, and when computed they carry baseline, factor,
  source/version and geography with the number;
* role gates: forecast runs and methodology writes are not citizen
  operations.

Machine independence: the dev machine has TRAINED XGB/TFT artifacts
under ``ml/artifacts/``. Tests that assert the honest
``not_trained`` behaviour therefore pin ``TFT_ARTIFACT_DIR`` /
``XGB_ARTIFACT_DIR`` to empty temp dirs (``NO_ARTIFACTS``) -- an
artifact existing on one machine can never change a test outcome.
"""
from __future__ import annotations

import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from ai import forecasting
from apps.predictions.models import (
    CarbonMethodology,
    Forecast,
    ForecastStatus,
    FuelProductionPrediction,
    TFTForecast,
)
from apps.predictions.services import (
    daily_report_series,
    estimate_carbon,
    run_forecast,
)

PREDICTIONS_API = "/api/v1/predictions/"
MODEL_STATUS_API = "/api/v1/system/model-status/"
FORECASTS_API = "/api/v1/predictions/forecasts/"
METHODOLOGIES_API = "/api/v1/carbon/methodologies/"
ESTIMATE_API = "/api/v1/carbon/estimates/"
TFT_STATUS_API = "/api/v1/system/tft-status/"
FUEL_API = "/api/v1/predictions/fuel/"
FUEL_LIST_API = "/api/v1/predictions/fuel/predictions/"
FUEL_COMPARE_API = "/api/v1/predictions/fuel/compare/"
WASTE_FORECAST_API = "/api/v1/predictions/waste-forecast/"
CARBON_SAVINGS_API = "/api/v1/carbon/savings/"

User = get_user_model()

# --- machine-independent artifact pinning -----------------------------
# Fresh-checkout behaviour (honest not_trained) must be what the tests
# assert, regardless of whether this machine has trained artifacts.
_EMPTY_TFT_DIR = tempfile.mkdtemp(prefix="pyrox-tft-empty-")
_EMPTY_XGB_DIR = tempfile.mkdtemp(prefix="pyrox-xgb-empty-")
NO_ARTIFACTS = override_settings(
    TFT_ARTIFACT_DIR=_EMPTY_TFT_DIR,
    XGB_ARTIFACT_DIR=_EMPTY_XGB_DIR,
)


def make_user(email: str, role: str = "citizen") -> User:
    return User.objects.create_user(
        email=email, password="Passw0rd!", role=role
    )


def make_methodology(
    *,
    name: str = "Landfill displacement",
    version: str = "v1",
    factor: str = "1.500000",
    active: bool = False,
    approver: User | None = None,
) -> CarbonMethodology:
    m = CarbonMethodology.objects.create(
        name=name,
        version=version,
        baseline="Open landfill disposal of the same material weight.",
        boundaries="Gate-to-gate; transport excluded.",
        emission_factor_kg_co2e_per_kg=Decimal(factor),
        factor_source="Example factor set (test) v1",
        geography="Test region",
        created_by=approver,
    )
    if active:
        from django.utils import timezone as tz

        CarbonMethodology.objects.filter(is_active=True).exclude(
            pk=m.pk
        ).update(is_active=False)
        m.is_active = True
        m.approved_by = approver
        m.approved_at = tz.now()
        m.save(
            update_fields=[
                "is_active",
                "approved_by",
                "approved_at",
                "updated_at",
            ]
        )
    return m


@NO_ARTIFACTS
class ForecastingHelperTests(TestCase):
    """Pure-function behaviour of ai.forecasting."""

    def test_assess_flags_short_series(self):
        points = [
            (date(2026, 11, 1) + timedelta(days=i), 1.0)
            for i in range(7)
        ]
        result = forecasting.assess_series(points, target="t")
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["observations"], 7)
        self.assertFalse(result["sufficient"])

    def test_assess_counts_missing_days(self):
        points = [
            (date(2026, 11, 1), 1.0),
            (date(2026, 11, 2), 1.0),
            (date(2026, 11, 4), 1.0),  # 11-03 missing
        ]
        result = forecasting.assess_series(
            points, target="t", min_days=3
        )
        self.assertEqual(result["missing_day_count"], 1)
        self.assertEqual(result["missing_days"], ["2026-11-03"])
        self.assertTrue(result["sufficient"])

    def test_baseline_refuses_insufficient_series(self):
        points = [(date(2026, 11, 1), 5.0)]
        result = forecasting.baseline_forecast(points, horizon_days=3)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["values"], [])

    def test_baseline_labels_everything_honestly(self):
        points = [
            (date(2026, 11, 1) + timedelta(days=i), float(i))
            for i in range(20)
        ]
        result = forecasting.baseline_forecast(points, horizon_days=5)
        self.assertEqual(result["status"], "baseline")
        self.assertEqual(result["methodology"], "baseline-naive-v1")
        self.assertEqual(result["provenance"], "rule_derived")
        self.assertEqual(len(result["values"]), 5)
        # Last observed value repeated -- explicitly a naive baseline.
        self.assertEqual(result["origin_value"], 19.0)
        for point in result["values"]:
            self.assertEqual(point["value"], 19.0)
            self.assertEqual(
                point["value_label"], "baseline naive forecast"
            )
        self.assertEqual(result["tft"]["status"], "not_trained")
        self.assertIn("NOT an ML model", result["assumptions"]["method"])

    def test_tft_status_is_never_ready(self):
        self.assertEqual(
            forecasting.tft_status()["status"], "not_trained"
        )

    def test_horizon_bounds(self):
        points = [
            (date(2026, 11, 1) + timedelta(days=i), 1.0)
            for i in range(20)
        ]
        with self.assertRaises(ValueError):
            forecasting.baseline_forecast(points, horizon_days=0)


class ForecastModelTests(TestCase):
    def test_insufficient_row_forbids_values(self):
        with self.assertRaises(ValidationError) as ctx:
            Forecast(
                target="t",
                horizon_days=7,
                status=ForecastStatus.INSUFFICIENT_DATA,
                methodology="baseline-naive-v1",
                methodology_version="baseline-naive-v1",
                provenance="rule_derived",
                assessment={"sufficient": False},
                values=[{"day": "2026-11-01", "value": 1}],
            ).save()
        self.assertIn("values", ctx.exception.error_dict)

    def test_baseline_row_requires_values(self):
        with self.assertRaises(ValidationError) as ctx:
            Forecast(
                target="t",
                horizon_days=7,
                status=ForecastStatus.BASELINE,
                methodology="baseline-naive-v1",
                methodology_version="baseline-naive-v1",
                provenance="rule_derived",
                assessment={"sufficient": True},
                values=[],
            ).save()
        self.assertIn("values", ctx.exception.error_dict)


@NO_ARTIFACTS
class ForecastRunTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin.fc@example.com", "administrator")
        self.citizen = make_user("citizen.fc@example.com")

    def test_daily_series_zero_fills_real_days(self):
        series = daily_report_series(3)
        self.assertEqual(len(series), 3)
        # Today has no reports yet -> a REAL zero, not a guess.
        self.assertEqual(series[-1][0], timezone.localdate())
        self.assertEqual(series[-1][1], 0.0)

    def test_run_over_empty_series_stores_honest_baseline(self):
        forecast = run_forecast(
            target="waste_reports_per_day",
            days=90,
            horizon_days=7,
            user=self.admin,
        )
        self.assertEqual(forecast.status, ForecastStatus.BASELINE)
        self.assertEqual(forecast.methodology, "baseline-naive-v1")
        self.assertEqual(forecast.provenance, "rule_derived")
        self.assertEqual(len(forecast.values), 7)
        self.assertEqual(forecast.assessment["observations"], 90)
        self.assertEqual(forecast.tft_status["status"], "not_trained")
        self.assertEqual(forecast.generated_by_id, self.admin.pk)

    def test_short_window_stores_no_values(self):
        forecast = run_forecast(
            target="waste_reports_per_day",
            days=7,
            horizon_days=7,
            user=self.admin,
        )
        self.assertEqual(
            forecast.status, ForecastStatus.INSUFFICIENT_DATA
        )
        self.assertEqual(forecast.values, [])
        self.assertEqual(forecast.assessment["status"], "insufficient_data")

    def test_unsupported_target_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            run_forecast(
                target="imaginary_series",
                days=30,
                horizon_days=7,
            )
        self.assertEqual(
            ctx.exception.error_dict["target"][0].code,
            "unsupported_target",
        )


@NO_ARTIFACTS
class PredictionsApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("admin.pred@example.com", "administrator")
        self.manager = make_user("manager.pred@example.com", "plant_manager")
        self.citizen = make_user("citizen.pred@example.com")

    def test_anonymous_is_401(self):
        for path in (
            PREDICTIONS_API,
            MODEL_STATUS_API,
            FORECASTS_API,
            METHODOLOGIES_API,
        ):
            response = self.client.get(path)
            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
                path,
            )

    def test_predictions_endpoint_reports_honest_statuses(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(PREDICTIONS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        entries = {row["id"]: row for row in response.json()["predictions"]}

        fuel = entries["fuel_yield"]
        self.assertEqual(fuel["status"], "not_trained")
        self.assertIsNone(fuel["provenance"])  # no number, no provenance
        self.assertIsNone(fuel["units"])
        self.assertIn("labelled", " ".join(fuel["data_requirements"]))

        forecast = entries["waste_reports_per_day"]
        self.assertEqual(forecast["status"], "baseline_available")
        self.assertEqual(forecast["provenance"], "rule_derived")

        carbon = entries["carbon_savings"]
        self.assertEqual(
            carbon["status"], "methodology_not_configured"
        )
        self.assertIsNone(carbon["provenance"])

    def test_model_status_lists_every_model(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(MODEL_STATUS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        models = {row["id"]: row for row in response.json()["models"]}
        self.assertEqual(
            set(models),
            {
                "yolo_detection",
                "ocr_text",
                "rf_recyclability",
                "xgb_fuel",
                "tft_forecast",
            },
        )
        # YOLO reports its real weights name/version (never invented).
        self.assertIn("model_name", models["yolo_detection"])
        self.assertIn("model_version", models["yolo_detection"])
        self.assertTrue(models["ocr_text"]["optional"])
        self.assertEqual(models["xgb_fuel"]["status"], "not_trained")
        self.assertEqual(models["tft_forecast"]["status"], "not_trained")
        # Statuses must be real adapter states, never invented values.
        self.assertIn(
            models["rf_recyclability"]["status"],
            {"not_trained", "insufficient_data", "ready", "not_configured"},
        )
        self.assertIn(
            models["yolo_detection"]["status"],
            {"not_trained", "ready", "not_configured"},
        )

    def test_forecast_run_gated_to_dispatchers(self):
        self.client.force_authenticate(self.citizen)
        denied = self.client.post(
            FORECASTS_API,
            {"target": "waste_reports_per_day"},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.manager)
        allowed = self.client.post(
            FORECASTS_API,
            {"target": "waste_reports_per_day", "days": 30},
            format="json",
        )
        self.assertEqual(allowed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(allowed.json()["methodology"], "baseline-naive-v1")

    def test_forecast_run_rejects_unknown_target(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            FORECASTS_API,
            {"target": "made_up"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["target"]["code"],
            "unsupported_target",
        )

    def test_forecast_list_serves_stored_rows(self):
        run_forecast(
            target="waste_reports_per_day",
            days=30,
            horizon_days=3,
            user=self.admin,
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.get(FORECASTS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.json()["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["methodology_version"], "baseline-naive-v1")
        self.assertEqual(rows[0]["tft_status"]["status"], "not_trained")


class CarbonApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("admin.carbon@example.com", "administrator")
        self.citizen = make_user("citizen.carbon@example.com")

    def test_estimate_refused_without_methodology(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            ESTIMATE_API, {"weight_kg": "10"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["methodology"]["code"],
            "methodology_not_configured",
        )

    def test_model_level_refusal_without_methodology(self):
        with self.assertRaises(ValidationError) as ctx:
            estimate_carbon(weight_kg="10")
        self.assertEqual(
            ctx.exception.error_dict["methodology"][0].code,
            "methodology_not_configured",
        )

    def test_full_methodology_lifecycle(self):
        # Admin creates an INACTIVE methodology.
        self.client.force_authenticate(self.admin)
        created = self.client.post(
            METHODOLOGIES_API,
            {
                "name": "Landfill displacement",
                "version": "v1",
                "baseline": "Open landfill of the same weight.",
                "boundaries": "Gate-to-gate; transport excluded.",
                "emission_factor_kg_co2e_per_kg": "1.500000",
                "factor_source": "EPA WARM-style factor (test) v1",
                "geography": "Test region",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        mid = created.json()["id"]
        self.assertFalse(created.json()["is_active"])

        # Not active yet -> estimates still refused.
        self.client.force_authenticate(self.citizen)
        still_refused = self.client.post(
            ESTIMATE_API, {"weight_kg": "10"}, format="json"
        )
        self.assertEqual(
            still_refused.status_code, status.HTTP_400_BAD_REQUEST
        )

        # Citizen cannot approve.
        citizen_approve = self.client.post(
            f"{METHODOLOGIES_API}{mid}/approve/"
        )
        self.assertEqual(
            citizen_approve.status_code, status.HTTP_403_FORBIDDEN
        )

        # Admin approves -> estimate computes with full provenance.
        self.client.force_authenticate(self.admin)
        approved = self.client.post(f"{METHODOLOGIES_API}{mid}/approve/")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertTrue(approved.json()["is_active"])
        self.assertEqual(
            approved.json()["approved_by_email"], self.admin.email
        )

        self.client.force_authenticate(self.citizen)
        estimate = self.client.post(
            ESTIMATE_API, {"weight_kg": "10"}, format="json"
        )
        self.assertEqual(estimate.status_code, status.HTTP_200_OK)
        body = estimate.json()
        self.assertEqual(body["kg_co2e"], "15.0000")
        self.assertEqual(body["provenance"], "rule_derived")
        self.assertIn(
            "kg_co2e = weight_kg * emission_factor",
            body["formula"],
        )
        methodology = body["methodology"]
        self.assertEqual(methodology["version"], "v1")
        self.assertEqual(
            methodology["emission_factor_kg_co2e_per_kg"], "1.500000"
        )
        self.assertEqual(
            methodology["factor_source"], "EPA WARM-style factor (test) v1"
        )
        self.assertEqual(methodology["geography"], "Test region")
        self.assertIn("landfill", methodology["baseline"].lower())
        self.assertEqual(methodology["approved_by"], self.admin.email)
        self.assertIsNotNone(methodology["approved_at"])

    def test_negative_weight_is_400(self):
        make_methodology(active=True, approver=self.admin)
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            ESTIMATE_API, {"weight_kg": "-1"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_approving_second_methodology_supersedes_first(self):
        first = make_methodology(
            name="A", version="v1", active=True, approver=self.admin
        )
        second = make_methodology(name="B", version="v1")
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"{METHODOLOGIES_API}{second.pk}/approve/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        first.refresh_from_db()
        self.assertFalse(first.is_active)
        self.assertTrue(
            CarbonMethodology.objects.get(pk=second.pk).is_active
        )

    def test_methodology_model_requires_explicit_fields(self):
        with self.assertRaises(ValidationError):
            CarbonMethodology.objects.create(
                name="No factor",
                version="v1",
                baseline="b",
                boundaries="g",
                emission_factor_kg_co2e_per_kg=Decimal("-1"),
                factor_source="s",
                geography="x",
            )

    def test_cannot_create_methodology_as_citizen(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            METHODOLOGIES_API,
            {
                "name": "sneaky",
                "version": "v1",
                "baseline": "b",
                "boundaries": "g",
                "emission_factor_kg_co2e_per_kg": "1.000000",
                "factor_source": "s",
                "geography": "x",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@NO_ARTIFACTS
class Phase10ServingApiTests(APITestCase):
    """TFT status, gated fuel prediction, waste-forecast, carbon savings.

    All run against EMPTY artifact dirs (fresh-checkout behaviour):
    the endpoints must report honest statuses, persist nothing and
    never serve a number when no trained model exists.
    """

    def setUp(self):
        self.admin = make_user("admin.serve@example.com", "administrator")
        self.manager = make_user("manager.serve@example.com", "plant_manager")
        self.citizen = make_user("citizen.serve@example.com")

    def test_tft_status_reports_honest_not_trained(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(TFT_STATUS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertEqual(body["status"], "not_trained")
        self.assertTrue(body["detail"])
        self.assertIn("disclaimer", body)

    def test_fuel_predict_is_dispatcher_only(self):
        payload = {"features": {"total_feedstock_kg": 100}}
        self.client.force_authenticate(self.citizen)
        denied = self.client.post(FUEL_API, payload, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_fuel_predict_refuses_without_model_and_stores_nothing(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            FUEL_API,
            {"features": {"total_feedstock_kg": 100}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        body = response.json()
        self.assertIsNone(body["prediction"])  # no number, no row
        self.assertEqual(body["model_status"], "not_trained")
        self.assertEqual(FuelProductionPrediction.objects.count(), 0)

    def test_fuel_prediction_list_scopes_to_owner(self):
        # One stored row (created directly -- serving is refused above).
        FuelProductionPrediction.objects.create(
            plant=None,
            inputs={"total_feedstock_kg": 100},
            predicted_oil_yield_kg=Decimal("42.500"),
            model_version="xgb=test",
            model_status="ready",
            data_source="synthetic",
            is_synthetic=True,
            created_by=self.admin,
        )
        self.client.force_authenticate(self.citizen)
        citizen_view = self.client.get(FUEL_LIST_API)
        self.assertEqual(citizen_view.status_code, status.HTTP_200_OK)
        self.assertEqual(citizen_view.json()["count"], 0)  # no IDOR
        self.assertEqual(citizen_view.json()["scope"], "own_only")

        self.client.force_authenticate(self.manager)
        staff_view = self.client.get(FUEL_LIST_API)
        self.assertEqual(staff_view.json()["count"], 1)
        self.assertEqual(staff_view.json()["scope"], "all")

    def test_waste_forecast_post_gated_and_honest(self):
        payload = {"horizons": [7]}
        self.client.force_authenticate(self.citizen)
        denied = self.client.post(
            WASTE_FORECAST_API, payload, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.manager)
        refused = self.client.post(
            WASTE_FORECAST_API, payload, format="json"
        )
        self.assertEqual(refused.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(refused.json()["status"], "not_trained")
        self.assertEqual(TFTForecast.objects.count(), 0)  # nothing stored

        listed = self.client.get(WASTE_FORECAST_API)
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.json()["count"], 0)

    def test_carbon_savings_get_empty_state(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(CARBON_SAVINGS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertIsNone(body["run_id"])  # no run, no numbers
        self.assertEqual(body["potential_by_horizon"], {})
        self.assertEqual(
            body["verified"]["status"], "methodology_not_configured"
        )
        self.assertIsNone(body["verified"]["verified_kg_co2e"])

    def test_carbon_savings_post_refusal_codes(self):
        self.client.force_authenticate(self.admin)
        # 1) no approved methodology -> methodology_not_configured.
        no_method = self.client.post(
            CARBON_SAVINGS_API, {"horizon_days": 7}, format="json"
        )
        self.assertEqual(
            no_method.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertEqual(
            no_method.json()["details"]["methodology"]["code"],
            "methodology_not_configured",
        )

        # 2) methodology approved but no persisted forecast run ->
        #    forecast_not_available (a potential figure is never
        #    invented from nothing).
        make_methodology(active=True, approver=self.admin)
        no_run = self.client.post(
            CARBON_SAVINGS_API, {"horizon_days": 7}, format="json"
        )
        self.assertEqual(no_run.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            no_run.json()["details"]["forecast"]["code"],
            "forecast_not_available",
        )

        # 3) invalid horizon -> 400 (never coerced into a guess).
        bad_horizon = self.client.post(
            CARBON_SAVINGS_API, {"horizon_days": 14}, format="json"
        )
        self.assertEqual(
            bad_horizon.status_code, status.HTTP_400_BAD_REQUEST
        )
