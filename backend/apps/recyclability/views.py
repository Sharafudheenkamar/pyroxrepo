"""Recyclability endpoints (Phase 6): status + stateless assessment.

Authentication is required (global DRF default). There is no object to
leak: assessments are computed on the fly from the caller's own payload
and nothing is persisted.
"""
from rest_framework import status
from rest_framework.exceptions import ValidationError as DrfValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ai.rf_adapter import RandomForestAdapter

from .serializers import RecyclabilityAssessSerializer


def _field_errors(detail: dict) -> dict:
    """Normalize DRF field errors to the PyroX contract:
    details.{field}.{code, message} (same shape as waste uploads)."""
    normalized: dict = {}
    for field, errors in detail.items():
        if isinstance(errors, dict):
            normalized[field] = errors
        elif isinstance(errors, list) and errors:
            first = errors[0]
            normalized[field] = {
                "code": getattr(first, "code", None) or "invalid_value",
                "message": str(first),
            }
        else:
            normalized[field] = {
                "code": "invalid_value",
                "message": str(errors),
            }
    return normalized


class RecyclabilityStatusView(APIView):
    """GET /api/v1/recyclability/status/ -- honest model status.

    Reports ``not_trained`` / ``insufficient_data`` / ``ready`` exactly
    as the adapter sees the artifact directory; never invents metrics.
    """

    def get(self, request):
        adapter = RandomForestAdapter()
        return Response(adapter.status())


class RecyclabilityAssessView(APIView):
    """POST /api/v1/recyclability/assess/ -- assess one item.

    Returns the model prediction when a genuinely trained artifact is
    available (``provenance: model_predicted`` with an explicitly
    uncalibrated probability), otherwise the provisional rule-derived
    assessment (``provenance: rule_derived``, rules version recorded).
    Both carry a disclaimer: nothing here is a regulatory decision.
    """

    def post(self, request):
        serializer = RecyclabilityAssessSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except DrfValidationError as exc:
            raise DrfValidationError(_field_errors(exc.detail)) from exc
        adapter = RandomForestAdapter()
        payload = adapter.assess(serializer.to_feature_dict())
        return Response(payload, status=status.HTTP_200_OK)
