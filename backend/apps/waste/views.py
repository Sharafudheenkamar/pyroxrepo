"""Waste reporting endpoints (Phase 3).

Visibility rules (IDOR protection):

* Citizens see and manage only their own reports.
* Collector / plant-manager / administrator accounts see every report
  (needed for operations), but only the owner may edit a report and
  only the owner or an administrator may delete it.
* Detail lookups of a report the caller may not see return 404 so the
  API does not leak report existence.
"""
from django.core.files.storage import FileSystemStorage
from django.db.models import QuerySet
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.waste.models import (
    REPORT_STATUS_TRANSITIONS,
    ReportImage,
    ReportStatus,
    WasteCategory,
    WasteReport,
    WasteSubmission,
)
from apps.waste.serializers import (
    ReportStatusSerializer,
    WasteCategorySerializer,
    WasteReportCreateSerializer,
    WasteReportSerializer,
    WasteReportUpdateSerializer,
    WasteSubmissionCreateSerializer,
    WasteSubmissionSerializer,
)
from apps.waste.services import delete_report_images


def permitted_reports(user) -> QuerySet:
    """Reports the given user is allowed to see (never a raw all-rows
    queryset for ordinary citizens)."""
    qs = (
        WasteReport.objects.select_related("owner", "category")
        .prefetch_related("images")
        .all()
    )
    if user.is_administrator or user.is_collector or user.is_plant_manager:
        return qs
    return qs.filter(owner=user)


class WasteCategoryListView(generics.ListAPIView):
    """GET /api/v1/waste-categories/ -- categories offered in the form."""

    serializer_class = WasteCategorySerializer

    def get_queryset(self):
        return WasteCategory.objects.filter(is_supported=True)


class WasteReportListCreateView(generics.ListCreateAPIView):
    """GET list (permitted reports) / POST create with photo."""

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return WasteReportCreateSerializer
        return WasteReportSerializer

    def get_queryset(self) -> QuerySet:
        qs = permitted_reports(self.request.user)
        report_status = self.request.query_params.get("status")
        if report_status:
            if report_status not in ReportStatus.values:
                raise ValidationError(
                    {"status": "Unknown status filter."}
                )
            qs = qs.filter(status=report_status)
        return qs.order_by("-created_at")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        detail = WasteReportSerializer(
            serializer.instance, context={"request": request}
        )
        return Response(detail.data, status=status.HTTP_201_CREATED)


class WasteReportDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET detail / PATCH owner edit / DELETE (owner while submitted,
    administrator any time)."""

    http_method_names = ["get", "patch", "delete", "head", "options"]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return WasteReportUpdateSerializer
        return WasteReportSerializer

    def get_object(self) -> WasteReport:
        return get_object_or_404(
            permitted_reports(self.request.user), pk=self.kwargs["pk"]
        )

    def update(self, request, *args, **kwargs):
        report = self.get_object()
        if report.owner_id != request.user.id:
            raise PermissionDenied("Only the report owner may edit this report.")
        if report.status != ReportStatus.SUBMITTED:
            raise PermissionDenied(
                "A report can only be edited while it is submitted."
            )
        super().update(request, *args, **kwargs)
        detail = WasteReportSerializer(
            self.get_object(), context={"request": request}
        )
        return Response(detail.data)

    def perform_destroy(self, instance: WasteReport) -> None:
        user = self.request.user
        is_owner = instance.owner_id == user.id
        if not (user.is_administrator or is_owner):
            raise PermissionDenied(
                "Only the report owner or an administrator may delete "
                "this report."
            )
        if is_owner and not user.is_administrator:
            if instance.status != ReportStatus.SUBMITTED:
                raise PermissionDenied(
                    "A report can only be deleted while it is submitted."
                )
        delete_report_images(instance)
        instance.delete()


class WasteReportStatusView(APIView):
    """POST /api/v1/waste-reports/{id}/status/ -- lifecycle transition.

    Collector and administrator roles only; citizens get 403. Illegal
    transitions (e.g. leaving a terminal state) are rejected with 400.
    """

    parser_classes = [JSONParser, FormParser]

    def post(self, request, pk: int):
        report = get_object_or_404(permitted_reports(request.user), pk=pk)
        if not (request.user.is_administrator or request.user.is_collector):
            raise PermissionDenied(
                "Only a collector or administrator may change report status."
            )
        serializer = ReportStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = serializer.validated_data["status"]
        allowed = REPORT_STATUS_TRANSITIONS[report.status]
        if target not in allowed:
            raise ValidationError(
                {
                    "status": f"Cannot transition from "
                    f"'{report.status}' to '{target}'."
                }
            )
        report.status = target
        report.save(update_fields=["status", "updated_at"])
        detail = WasteReportSerializer(report, context={"request": request})
        return Response(detail.data)


class ReportImageContentView(APIView):
    """GET /api/v1/waste-reports/{id}/images/{image_id}/content/

    Access-controlled image delivery: re-checks report visibility and
    streams the stored bytes with the stored MIME type. No filesystem
    path is ever exposed.
    """

    def get(self, request, pk: int, image_pk: int):
        report = get_object_or_404(permitted_reports(request.user), pk=pk)
        image = get_object_or_404(ReportImage, pk=image_pk, report=report)
        storage = FileSystemStorage()
        try:
            file_handle = storage.open(image.storage_key, "rb")
        except OSError as exc:
            raise NotFound("Stored image is unavailable.") from exc
        response = FileResponse(file_handle, content_type=image.mime_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, max-age=300"
        return response


# ---------------------------------------------------------------------------
# Waste submissions for FAISS recommendation (spec sections 5/7)
# ---------------------------------------------------------------------------
def permitted_submissions(user) -> QuerySet:
    """Own submissions for citizens; every submission for staff."""
    qs = WasteSubmission.objects.select_related("created_by").order_by(
        "code", "-created_at"
    )
    if user.is_administrator or user.is_collector or user.is_plant_manager:
        return qs
    return qs.filter(created_by=user)


class WasteSubmissionListCreateView(generics.ListCreateAPIView):
    """GET own submissions (staff see all) / POST create one."""

    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return WasteSubmissionCreateSerializer
        return WasteSubmissionSerializer

    def get_queryset(self) -> QuerySet:
        return permitted_submissions(self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = serializer.save()
        return Response(
            WasteSubmissionSerializer(submission).data,
            status=status.HTTP_201_CREATED,
        )


class WasteSubmissionDetailView(generics.RetrieveAPIView):
    """GET one submission (scoped: other users' rows are 404)."""

    serializer_class = WasteSubmissionSerializer

    def get_object(self) -> WasteSubmission:
        return get_object_or_404(
            permitted_submissions(self.request.user),
            pk=self.kwargs["pk"],
        )
