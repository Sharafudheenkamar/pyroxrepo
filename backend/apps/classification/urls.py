from django.urls import path

from apps.classification.views import (
    ClassificationCorrectionListCreateView,
    ClassificationCreateView,
    ClassificationDetailView,
    ClassificationImageView,
    ClassificationReviewQueueView,
)

app_name = "classification"

urlpatterns = [
    path(
        "classifications/",
        ClassificationCreateView.as_view(),
        name="classification-create",
    ),
    path(
        "classifications/review-queue/",
        ClassificationReviewQueueView.as_view(),
        name="classification-review-queue",
    ),
    path(
        "classifications/<int:pk>/",
        ClassificationDetailView.as_view(),
        name="classification-detail",
    ),
    path(
        "classifications/<int:pk>/corrections/",
        ClassificationCorrectionListCreateView.as_view(),
        name="classification-corrections",
    ),
    path(
        "classifications/<int:pk>/image/",
        ClassificationImageView.as_view(),
        name="classification-image",
    ),
]
