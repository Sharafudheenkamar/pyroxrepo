from django.urls import path

from apps.waste.views import (
    ReportImageContentView,
    WasteCategoryListView,
    WasteReportDetailView,
    WasteReportListCreateView,
    WasteReportStatusView,
    WasteSubmissionDetailView,
    WasteSubmissionListCreateView,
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
    # FAISS recommendation inputs (spec section 5).
    path(
        "waste-submissions/",
        WasteSubmissionListCreateView.as_view(),
        name="submission-list",
    ),
    path(
        "waste-submissions/<int:pk>/",
        WasteSubmissionDetailView.as_view(),
        name="submission-detail",
    ),
]
