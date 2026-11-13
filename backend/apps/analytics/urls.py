from django.urls import path

from apps.analytics.views import DashboardSummaryView, DashboardTrendsView

app_name = "analytics"

urlpatterns = [
    path(
        "analytics/summary/",
        DashboardSummaryView.as_view(),
        name="analytics-summary",
    ),
    path(
        "analytics/trends/",
        DashboardTrendsView.as_view(),
        name="analytics-trends",
    ),
]
