"""System endpoints: liveness/readiness with real database checks."""
from django.db import connection
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@extend_schema(responses={200: OpenApiTypes.OBJECT})
def health(request):
    """
    Liveness probe. Returns process status only; never exposes
    configuration, credentials or internal paths.
    """
    return Response({"status": "ok", "service": "pyrox-api"})


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@extend_schema(
    responses={
        200: OpenApiTypes.OBJECT,
        503: OpenApiTypes.OBJECT,
    }
)
def ready(request):
    """
    Readiness probe: verifies the database is actually reachable.
    The database status reported here is a real connection result.
    """
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
            cursor.fetchone()
    except Exception:  # pragma: no cover - reported, not raised
        db_ok = False

    payload = {
        "status": "ready" if db_ok else "degraded",
        "database": "ok" if db_ok else "unavailable",
    }
    return Response(payload, status=200 if db_ok else 503)
