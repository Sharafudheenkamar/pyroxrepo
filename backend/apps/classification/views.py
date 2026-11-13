"""Classification endpoints (Phase 5): POST job -> GET evidence.

Visibility (IDOR protection, same policy as waste reports): citizens
see only their own jobs; collector / plant-manager / administrator
accounts see all (operations need them). Detail lookups the caller may
not see return 404, and image bytes are only served through the
access-controlled ``/image/`` endpoint -- no filesystem path is ever
exposed.
"""
from django.core.files.storage import FileSystemStorage
from django.db.models import QuerySet
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.waste.services import ImageValidationError

from .models import ClassificationJob
from .serializers import ClassificationJobSerializer
from .services import run_classification


def permitted_jobs(user) -> QuerySet:
    """Jobs the given user may see (never a raw all-rows queryset)."""
    qs = ClassificationJob.objects.select_related("user").all()
    if user.is_administrator or user.is_collector or user.is_plant_manager:
        return qs
    return qs.filter(user=user)


class ClassificationCreateView(APIView):
    """POST /api/v1/classifications/ -- classify one uploaded image.

    Runs YOLO + OCR + rule engine and returns the persisted job with
    raw evidence and the structured decision. Unavailable models are
    reported through their statuses; the job still persists honestly.
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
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


class ClassificationDetailView(APIView):
    """GET /api/v1/classifications/{id}/ -- persisted evidence + decision."""

    def get(self, request, pk: int):
        job = get_object_or_404(permitted_jobs(request.user), pk=pk)
        return Response(ClassificationJobSerializer(job).data)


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
