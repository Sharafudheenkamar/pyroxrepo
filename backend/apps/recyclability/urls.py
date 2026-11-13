from django.urls import path

from apps.recyclability.views import RecyclabilityAssessView, RecyclabilityStatusView

app_name = "recyclability"

urlpatterns = [
    path(
        "recyclability/status/",
        RecyclabilityStatusView.as_view(),
        name="recyclability-status",
    ),
    path(
        "recyclability/assess/",
        RecyclabilityAssessView.as_view(),
        name="recyclability-assess",
    ),
]
