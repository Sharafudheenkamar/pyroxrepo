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

from .models import CarbonMethodology, Forecast
from .serializers import (
    CarbonEstimateSerializer,
    CarbonMethodologyCreateSerializer,
    CarbonMethodologySerializer,
    ForecastRunSerializer,
    ForecastSerializer,
)
from .services import (
    available_predictions,
    estimate_carbon,
    model_status,
    run_forecast,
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
