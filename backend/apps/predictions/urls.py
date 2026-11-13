from django.urls import path

from apps.predictions.views import (
    CarbonEstimateView,
    CarbonMethodologyApproveView,
    CarbonMethodologyListCreateView,
    ForecastListCreateView,
    ModelStatusView,
    PredictionsView,
)

app_name = "predictions"

urlpatterns = [
    path(
        "predictions/",
        PredictionsView.as_view(),
        name="predictions",
    ),
    path(
        "system/model-status/",
        ModelStatusView.as_view(),
        name="model-status",
    ),
    path(
        "predictions/forecasts/",
        ForecastListCreateView.as_view(),
        name="forecast-list",
    ),
    path(
        "carbon/methodologies/",
        CarbonMethodologyListCreateView.as_view(),
        name="carbon-methodology-list",
    ),
    path(
        "carbon/methodologies/<int:pk>/approve/",
        CarbonMethodologyApproveView.as_view(),
        name="carbon-methodology-approve",
    ),
    path(
        "carbon/estimates/",
        CarbonEstimateView.as_view(),
        name="carbon-estimate",
    ),
]
