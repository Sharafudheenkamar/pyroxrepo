from django.urls import path

from apps.plants.views import (
    ActualProductionRecordListCreateView,
    ActualProductionRecordVerifyView,
    CapacitySnapshotListCreateView,
    PlantApprovalView,
    PlantDetailView,
    PlantFaissIndexView,
    PlantFaissRecommendView,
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
        "plants/faiss-recommend/",
        PlantFaissRecommendView.as_view(),
        name="plant-faiss-recommend",
    ),
    path(
        "plants/faiss-index/",
        PlantFaissIndexView.as_view(),
        name="plant-faiss-index",
    ),
    path(
        "plants/production/",
        ActualProductionRecordListCreateView.as_view(),
        name="production-records",
    ),
    path(
        "plants/production/<int:pk>/verify/",
        ActualProductionRecordVerifyView.as_view(),
        name="production-verify",
    ),
    path(
        "plants/<int:pk>/",
        PlantDetailView.as_view(),
        name="plant-detail",
    ),
    path(
        "plants/<int:pk>/approval/",
        PlantApprovalView.as_view(),
        name="plant-approval",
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
