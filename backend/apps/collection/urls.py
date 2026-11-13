from django.urls import path

from apps.collection.views import (
    ClusteringRunListCreateView,
    CollectorListView,
    CollectionRequestAssignView,
    CollectionRequestDetailView,
    CollectionRequestListCreateView,
    CollectionRequestStatusEventsView,
    CollectionRequestTransitionView,
    RouteDetailView,
    RouteListCreateView,
    RouteOverrideView,
    VehicleListCreateView,
)

app_name = "collection"

urlpatterns = [
    path(
        "collection-requests/",
        CollectionRequestListCreateView.as_view(),
        name="collection-request-list",
    ),
    path(
        "collection-requests/<int:pk>/",
        CollectionRequestDetailView.as_view(),
        name="collection-request-detail",
    ),
    path(
        "collection-requests/<int:pk>/events/",
        CollectionRequestStatusEventsView.as_view(),
        name="collection-request-events",
    ),
    path(
        "collection-requests/<int:pk>/transition/",
        CollectionRequestTransitionView.as_view(),
        name="collection-request-transition",
    ),
    path(
        "collection-requests/<int:pk>/assign/",
        CollectionRequestAssignView.as_view(),
        name="collection-request-assign",
    ),
    path(
        "vehicles/",
        VehicleListCreateView.as_view(),
        name="vehicle-list",
    ),
    path(
        "collectors/",
        CollectorListView.as_view(),
        name="collector-list",
    ),
    path(
        "clustering/runs/",
        ClusteringRunListCreateView.as_view(),
        name="clustering-run-list",
    ),
    path(
        "routes/",
        RouteListCreateView.as_view(),
        name="route-list",
    ),
    path(
        "routes/<int:pk>/",
        RouteDetailView.as_view(),
        name="route-detail",
    ),
    path(
        "routes/<int:pk>/override/",
        RouteOverrideView.as_view(),
        name="route-override",
    ),
]
