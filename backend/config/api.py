"""Shared API infrastructure: error response shape."""
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import exception_handler as drf_exception_handler


def _code_for(status_code: int) -> str:
    mapping = {
        status.HTTP_400_BAD_REQUEST: "validation_error",
        status.HTTP_401_UNAUTHORIZED: "authentication_failed",
        status.HTTP_403_FORBIDDEN: "permission_denied",
        status.HTTP_404_NOT_FOUND: "not_found",
        status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
        status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
        status.HTTP_500_INTERNAL_SERVER_ERROR: "server_error",
    }
    return mapping.get(status_code, "error")


def api_exception_handler(exc, context):
    """
    Consistent PyroX error shape:

        {"code": "...", "message": "...", "details": {...}?}

    Never expose internal paths, tokens or stack traces.
    """
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(response.data, dict) and "code" in response.data:
        return response  # already normalized (e.g. throttled)

    if isinstance(response.data, dict) and "detail" in response.data:
        message = str(response.data["detail"])
        details = None
    else:
        message = "Request failed validation."
        details = response.data

    payload = {
        "code": _code_for(response.status_code),
        "message": message,
    }
    if details is not None:
        payload["details"] = details
    response.data = payload
    return response


def json_404(request, exception=None):
    """JSON 404 for unknown routes (Django-level handler)."""
    return JsonResponse(
        {"code": "not_found", "message": "Resource not found."}, status=404
    )


def json_405(request, exception=None):
    """JSON 405 for disallowed methods on Django-level views."""
    return JsonResponse(
        {"code": "method_not_allowed", "message": "Method not allowed."},
        status=405,
    )


def json_500(request):
    """JSON 500 without leaking internals (Django-level handler)."""
    return JsonResponse(
        {"code": "server_error", "message": "Internal server error."}, status=500
    )
