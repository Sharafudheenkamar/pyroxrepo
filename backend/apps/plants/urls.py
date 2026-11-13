from django.urls import path

from apps.plants.views import (
    CapacitySnapshotListCreateView,
    PlantDetailView,
    PlantListCreateView,
    PlantMaterialsView,
    PlantRecommendView,
)

app_name = "plants"

urlpatterns = [
    path(
        "plants/",
        PlantListCreateView.as_view(),
        name="plant-list",
    ),
    # Literal registered before `<int:pk>` for clarity (the int
    # converter would not match "recommend" anyway).
    path(
        "plants/recommend/",
        PlantRecommendView.as_view(),
        name="plant-recommend",
    ),
    path(
        "plants/<int:pk>/",
        PlantDetailView.as_view(),
        name="plant-detail",
    ),
    path(
        "plants/<int:pk>/materials/",
        PlantMaterialsView.as_view(),
        name="plant-materials",
    ),
    path(
        "plants/<int:pk>/capacity-snapshots/",
        CapacitySnapshotListCreateView.as_view(),
        name="plant-capacity-snapshots",
    ),
]
