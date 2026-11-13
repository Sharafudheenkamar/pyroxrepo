"""Dashboard endpoints (Phase 7): real aggregations only.

Both endpoints are read-only, authenticated, and return numbers
computed from the database at request time (``analytics.services``).
Nothing is cached or hardcoded; empty databases return honest zeros
with the same shape (the Flutter client shows its empty state).
"""
from datetime import date

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services


def _iso_date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError(
            {field: {"code": "invalid_date",
                     "message": "Expected ISO YYYY-MM-DD."}}
        ) from None


class DashboardSummaryView(APIView):
    """GET /api/v1/analytics/summary/ -- counts + weights (live)."""

    def get(self, request):
        date_from = _iso_date(request.query_params.get("date_from"),
                              "date_from")
        date_to = _iso_date(request.query_params.get("date_to"), "date_to")
        if date_from and date_to and date_from > date_to:
            raise ValidationError(
                {"date_to": {"code": "invalid_range",
                             "message": "date_to must not precede date_from."}}
            )
        return Response(
            services.dashboard_summary(date_from=date_from, date_to=date_to)
        )


class DashboardTrendsView(APIView):
    """GET /api/v1/analytics/trends/?days=30 -- zero-filled daily series."""

    def get(self, request):
        raw_days = request.query_params.get("days")
        if raw_days is None:
            days = services.DEFAULT_TREND_DAYS
        else:
            try:
                days = int(raw_days)
            except ValueError:
                raise ValidationError(
                    {"days": {"code": "invalid_value",
                              "message": "Expected an integer."}}
                ) from None
            if not 1 <= days <= services.MAX_TREND_DAYS:
                raise ValidationError(
                    {"days": {"code": "invalid_value",
                              "message": (
                                  f"Expected 1..{services.MAX_TREND_DAYS}."
                              )}}
                )
        return Response(services.trends(days=days))
