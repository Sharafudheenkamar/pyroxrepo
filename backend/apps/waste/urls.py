from django.urls import path

from apps.waste.views import (
    ReportImageContentView,
    WasteCategoryListView,
    WasteReportDetailView,
    WasteReportListCreateView,
    WasteReportStatusView,
)

app_name = "waste"

urlpatterns = [
    path(
        "waste-categories/",
        WasteCategoryListView.as_view(),
        name="category-list",
    ),
    path(
        "waste-reports/",
        WasteReportListCreateView.as_view(),
        name="report-list",
    ),
    path(
        "waste-reports/<int:pk>/",
        WasteReportDetailView.as_view(),
        name="report-detail",
    ),
    path(
        "waste-reports/<int:pk>/status/",
        WasteReportStatusView.as_view(),
        name="report-status",
    ),
    path(
        "waste-reports/<int:pk>/images/<int:image_pk>/content/",
        ReportImageContentView.as_view(),
        name="report-image-content",
    ),
]
