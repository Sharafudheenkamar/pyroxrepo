"""URLs: /api/v1/classifications/ (Phase 5)."""
from django.urls import path

from .views import (
    ClassificationCreateView,
    ClassificationDetailView,
    ClassificationImageView,
)

app_name = "classification"

urlpatterns = [
    path(
        "classifications/",
        ClassificationCreateView.as_view(),
        name="classification-create",
    ),
    path(
        "classifications/<int:pk>/",
        ClassificationDetailView.as_view(),
        name="classification-detail",
    ),
    path(
        "classifications/<int:pk>/image/",
        ClassificationImageView.as_view(),
        name="classification-image",
    ),
]
