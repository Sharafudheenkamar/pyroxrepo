"""Classification endpoints (Phase 5): POST job -> GET evidence/history.

Visibility (IDOR protection, same policy as waste reports): citizens
see only their own jobs; collector / plant-manager / administrator
accounts see all (operations need them). Detail lookups the caller may
not see return 404, and image bytes are only served through the
access-controlled ``/image/`` endpoint -- no filesystem path is ever
exposed.

Phase 7 adds: paginated history with filters (``GET``), immutable
correction review events (``/corrections/``) and a reviewer-only queue
(``/review-queue/``). Corrections never modify the stored job.
"""
from datetime import date

from django.core.files.storage import FileSystemStorage
from django.db.models import QuerySet
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.waste.services import ImageValidationError

from .models import ClassificationCorrection, ClassificationJob
from .serializers import (
    ClassificationCorrectionSerializer,
    ClassificationJobSerializer,
    ClassificationListSerializer,
)
from .services import run_classification


def permitted_jobs(user) -> QuerySet:
    """Jobs the given user may see (never a raw all-rows queryset)."""
    qs = ClassificationJob.objects.select_related("user").all()
    if user.is_administrator or user.is_collector or user.is_plant_manager:
        return qs
    return qs.filter(user=user)


def _reviewer_or_403(user) -> None:
    """Only reviewer roles may create corrections / open the queue."""
    if not (user.is_administrator or user.is_plant_manager):
        raise PermissionDenied(
            "Reviewer role (administrator or plant manager) required."
        )


def _parse_date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError(
            {field: {"code": "invalid_date",
                     "message": "Expected ISO YYYY-MM-DD."}}
        ) from None


class ClassificationCreateView(generics.ListCreateAPIView):
    """POST /api/v1/classifications/ -- classify one uploaded image.

    Runs YOLO + OCR + rule engine and returns the persisted job with
    raw evidence and the structured decision. Unavailable models are
    reported through their statuses; the job still persists honestly.

    GET -- paginated, user-scoped history with optional filters
    (``date_from``/``date_to`` ISO dates, ``predicted_category``,
    ``evidence_status``, ``needs_human_review=true|false``).
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_serializer_class(self):
        if self.request.method == "GET":
            return ClassificationListSerializer
        return ClassificationJobSerializer

    def get_queryset(self) -> QuerySet:
        qs = permitted_jobs(self.request.user).prefetch_related("corrections")
        params = self.request.query_params
        date_from = _parse_date(params.get("date_from"), "date_from")
        date_to = _parse_date(params.get("date_to"), "date_to")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        category = params.get("predicted_category")
        if category:
            qs = qs.filter(predicted_category=category)
        evidence = params.get("evidence_status")
        if evidence:
            qs = qs.filter(evidence_status=evidence)
        review = params.get("needs_human_review")
        if review is not None:
            if review not in ("true", "false", "1", "0"):
                raise ValidationError(
                    {"needs_human_review": {
                        "code": "invalid_value",
                        "message": "Expected true or false."}}
                )
            qs = qs.filter(needs_human_review=review in ("true", "1"))
        return qs

    def post(self, request, *args, **kwargs):
        upload = request.data.get("image")
        if not upload:
            raise ValidationError({"image": "This field is required."})
        declared_resin = request.data.get("declared_resin") or None
        try:
            job = run_classification(
                user=request.user,
                uploaded=upload,
                declared_resin=declared_resin,
            )
        except ImageValidationError as exc:
            # Same structured contract as waste-report uploads:
            # details.image.{code,message} with a stable machine code.
            raise ValidationError(
                {"image": {"code": exc.code, "message": exc.message}}
            ) from exc
        serializer = ClassificationJobSerializer(job)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ClassificationDetailView(generics.RetrieveAPIView):
    """GET /api/v1/classifications/{id}/ -- persisted evidence + decision."""

    serializer_class = ClassificationJobSerializer

    def get_object(self):
        return get_object_or_404(
            permitted_jobs(self.request.user).prefetch_related("corrections"),
            pk=self.kwargs["pk"],
        )


class ClassificationCorrectionListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/v1/classifications/{id}/corrections/ -- review events.

    GET: correction history for a job (owner or staff -- 404 when the
    caller may not see the job). POST: creates an IMMUTABLE review event
    (reviewer roles only); the original prediction is snapshotted and
    the job row is never modified.
    """

    serializer_class = ClassificationCorrectionSerializer

    def get_job(self) -> ClassificationJob:
        return get_object_or_404(
            permitted_jobs(self.request.user), pk=self.kwargs["pk"]
        )

    def get_queryset(self):
        return self.get_job().corrections.select_related("reviewer")

    def post(self, request, *args, **kwargs):
        _reviewer_or_403(request.user)
        job = self.get_job()
        serializer = self.get_serializer(
            data=request.data, context={"request": request, "job": job}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ClassificationReviewQueueView(generics.ListAPIView):
    """GET /api/v1/classifications/review-queue/ -- reviewers' worklist.

    Jobs flagged ``needs_human_review`` that no correction has resolved
    yet, oldest first. Reviewer roles only (403 otherwise).
    """

    serializer_class = ClassificationListSerializer

    def get_queryset(self):
        _reviewer_or_403(self.request.user)
        qs = (
            ClassificationJob.objects.filter(
                needs_human_review=True, corrections__isnull=True
            )
            .prefetch_related("corrections")
            .order_by("created_at")
        )
        category = self.request.query_params.get("predicted_category")
        if category:
            qs = qs.filter(predicted_category=category)
        return qs


class ClassificationImageView(APIView):
    """GET /api/v1/classifications/{id}/image/ -- access-controlled bytes."""

    def get(self, request, pk: int):
        job = get_object_or_404(permitted_jobs(request.user), pk=pk)
        storage = FileSystemStorage()
        try:
            file_handle = storage.open(job.storage_key, "rb")
        except OSError as exc:
            raise NotFound("Stored image is unavailable.") from exc
        response = FileResponse(file_handle, content_type=job.mime_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, max-age=300"
        return response
