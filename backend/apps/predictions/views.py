"""Prediction, forecast and carbon endpoints (Phase 10).

Permission rules (backend-enforced):

* ``GET /predictions/`` (readiness), ``GET /system/model-status/``,
  forecast list, carbon methodology list -- any authenticated user.
* Running a forecast (POST) -- administrator or plant_manager.
* Carbon methodology create/approve and any POST that changes
  configuration -- administrator only.
* Carbon estimates -- any authenticated user, but ONLY against the
  active approved methodology (400 ``methodology_not_configured``
  otherwise: no number without its source).
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.plants.models import Plant

from .models import CarbonMethodology, Forecast, FuelProductionPrediction, TFTForecast
from .serializers import (
    CarbonEstimateSerializer,
    CarbonMethodologyCreateSerializer,
    CarbonMethodologySerializer,
    CarbonSavingsRequestSerializer,
    ForecastRunSerializer,
    ForecastSerializer,
    FuelPredictSerializer,
    FuelPredictionSerializer,
    TFTForecastRunSerializer,
    TFTForecastSerializer,
)
from .services import (
    available_predictions,
    estimate_carbon,
    estimate_carbon_savings,
    carbon_savings_overview,
    model_status,
    predict_fuel_yield,
    predicted_vs_actual,
    run_forecast,
    run_tft_forecast,
    tft_forecast_status,
)


def _admin_or_403(user) -> None:
    if not (user and user.is_authenticated and user.is_administrator):
        raise PermissionDenied("Administrator role required.")


def _dispatcher_or_403(user) -> None:
    if not (
        user
        and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    ):
        raise PermissionDenied(
            "Administrator or plant_manager role required."
        )


def _api_error(exc: DjangoValidationError) -> ValidationError:
    if hasattr(exc, "error_dict"):
        detail = {
            field: {
                "code": errors[0].code or "invalid",
                "message": errors[0].messages[0],
            }
            for field, errors in exc.error_dict.items()
        }
    else:
        detail = {
            "non_field_errors": {
                "code": "invalid",
                "message": exc.messages[0],
            }
        }
    return ValidationError(detail)


class PredictionsView(APIView):
    """GET /api/v1/predictions/ -- honest readiness of each prediction."""

    def get(self, request):
        return Response(available_predictions())


class ModelStatusView(APIView):
    """GET /api/v1/system/model-status/ -- every model's readiness."""

    def get(self, request):
        return Response(model_status())


class ForecastListCreateView(generics.ListCreateAPIView):
    """GET stored forecasts (any authenticated) / POST run one
    (administrator or plant_manager) over REAL persisted data."""

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ForecastRunSerializer
        return ForecastSerializer

    def get_queryset(self):
        return Forecast.objects.all()

    def create(self, request, *args, **kwargs):
        _dispatcher_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            forecast = run_forecast(
                target=data["target"],
                days=data["days"],
                horizon_days=data["horizon_days"],
                user=request.user,
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            ForecastSerializer(forecast).data,
            status=status.HTTP_201_CREATED,
        )


class CarbonMethodologyListCreateView(generics.ListCreateAPIView):
    """GET methodologies (any authenticated) / POST (admin only).

    A created methodology starts INACTIVE; an administrator activates
    it (``POST /carbon/methodologies/{id}/approve/``) before it can
    compute estimates.
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CarbonMethodologyCreateSerializer
        return CarbonMethodologySerializer

    def get_queryset(self):
        return CarbonMethodology.objects.select_related(
            "approved_by"
        ).order_by("name", "version")

    def create(self, request, *args, **kwargs):
        _admin_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            methodology = CarbonMethodology.objects.create(
                created_by=request.user, **data
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            CarbonMethodologySerializer(methodology).data,
            status=status.HTTP_201_CREATED,
        )


class CarbonMethodologyApproveView(APIView):
    """POST /api/v1/carbon/methodologies/{id}/approve/ -- admin."""

    def post(self, request, pk: int):
        _admin_or_403(request.user)
        methodology = get_object_or_404(CarbonMethodology, pk=pk)
        if not methodology.is_active:
            # Exactly one active methodology at a time.
            CarbonMethodology.objects.filter(is_active=True).exclude(
                pk=methodology.pk
            ).update(is_active=False)
            from django.utils import timezone

            methodology.is_active = True
            methodology.approved_by = request.user
            methodology.approved_at = timezone.now()
            methodology.save(
                update_fields=[
                    "is_active",
                    "approved_by",
                    "approved_at",
                    "updated_at",
                ]
            )
        return Response(CarbonMethodologySerializer(methodology).data)


class CarbonEstimateView(APIView):
    """POST /api/v1/carbon/estimates/ -- rule-derived estimate against
    the active methodology; refused when none is configured."""

    def post(self, request):
        serializer = CarbonEstimateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = estimate_carbon(
                weight_kg=serializer.validated_data["weight_kg"]
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(result)


# ==========================================================================
# Phase 10 endpoints: XGB fuel, TFT forecast, carbon savings
# ==========================================================================
class TFTStatusView(APIView):
    """GET /api/v1/system/tft-status/ -- honest TFT readiness
    (artifact-gated; any authenticated user)."""

    def get(self, request):
        return Response(tft_forecast_status())


class WasteForecastListCreateView(generics.ListCreateAPIView):
    """GET stored TFT forecast rows / POST run a real forecast.

    GET -- any authenticated user; filterable by ``run_id``,
    ``horizon_days`` and ``location_id``.
    POST -- administrator or plant_manager only (backend-enforced);
    refuses with the adapter's honest status when no trained TFT
    artifact exists (no rows, no numbers).
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return TFTForecastRunSerializer
        return TFTForecastSerializer

    def get_queryset(self):
        qs = TFTForecast.objects.all()
        run_id = self.request.query_params.get("run_id")
        if run_id:
            qs = qs.filter(run_id=run_id)
        horizon = self.request.query_params.get("horizon_days")
        if horizon and horizon.isdigit():
            qs = qs.filter(horizon_days=int(horizon))
        location = self.request.query_params.get("location_id")
        if location:
            qs = qs.filter(location_id=location)
        return qs

    def create(self, request, *args, **kwargs):
        _dispatcher_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = run_tft_forecast(
            user=request.user,
            horizons=serializer.validated_data.get("horizons"),
        )
        if result.get("status") != "ok":
            # Honest refusal: status payload, no fabricated values.
            return Response(result, status=status.HTTP_409_CONFLICT)
        return Response(result, status=status.HTTP_201_CREATED)


class FuelPredictView(APIView):
    """POST /api/v1/predictions/fuel/ -- XGB fuel-yield prediction.

    Administrator or plant_manager only. When the model is not
    ``ready`` the response is the honest status with
    ``prediction: None`` (409) -- no number is invented and no row is
    stored.
    """

    def post(self, request):
        _dispatcher_or_403(request.user)
        serializer = FuelPredictSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        plant = None
        if data.get("plant_id") is not None:
            plant = get_object_or_404(Plant, pk=data["plant_id"])
        result = predict_fuel_yield(
            features=data["features"], plant=plant, user=request.user
        )
        if result.get("prediction") is None:
            return Response(result, status=status.HTTP_409_CONFLICT)
        return Response(result, status=status.HTTP_201_CREATED)


class FuelPredictionListView(APIView):
    """GET /api/v1/predictions/fuel/predictions/ -- persisted rows.

    Ownership enforced server-side: administrators and plant managers
    see all rows; everyone else only rows they created (no IDOR).
    """

    def get(self, request):
        qs = FuelProductionPrediction.objects.select_related(
            "plant", "created_by"
        )
        privileged = request.user.is_administrator or request.user.is_plant_manager
        if not privileged:
            qs = qs.filter(created_by=request.user)
        rows = list(qs[:200])
        return Response(
            {
                "count": len(rows),
                "predictions": FuelPredictionSerializer(
                    rows, many=True
                ).data,
                "scope": "all" if privileged else "own_only",
            }
        )


class FuelCompareView(APIView):
    """GET /api/v1/predictions/fuel/compare/ -- predicted vs actual."""

    def get(self, request):
        plant_raw = request.query_params.get("plant_id")
        plant_id = int(plant_raw) if plant_raw and plant_raw.isdigit() else None
        return Response(predicted_vs_actual(plant_id=plant_id))


class CarbonSavingsView(APIView):
    """GET persisted potential-by-horizon + live verified panel;
    POST create a potential estimate for one horizon (any
    authenticated; refused without approved methodology or forecast)."""

    def get(self, request):
        return Response(carbon_savings_overview())

    def post(self, request):
        serializer = CarbonSavingsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = estimate_carbon_savings(
                horizon_days=serializer.validated_data["horizon_days"],
                user=request.user,
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(result, status=status.HTTP_201_CREATED)
