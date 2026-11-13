"""Admin registration for classification jobs (evidence is read-only)."""
from django.contrib import admin

from .models import ClassificationJob


@admin.register(ClassificationJob)
class ClassificationJobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "predicted_category",
        "evidence_status",
        "is_unknown",
        "needs_human_review",
        "yolo_status",
        "ocr_status",
        "created_at",
    )
    list_filter = ("evidence_status", "is_unknown", "needs_human_review")
    search_fields = ("user__email", "predicted_category", "checksum_sha256")
    ordering = ("-created_at",)

    # Evidence and decisions are produced by the pipeline; Phase 7 adds
    # explicit correction events instead of admin edits.
    readonly_fields = (
        "user",
        "storage_key",
        "mime_type",
        "size_bytes",
        "checksum_sha256",
        "width",
        "height",
        "yolo_status",
        "ocr_status",
        "yolo_detections",
        "ocr_observations",
        "ocr_preprocessing",
        "decision",
        "predicted_category",
        "evidence_status",
        "is_unknown",
        "unknown_reason",
        "needs_human_review",
        "threshold_value",
        "threshold_version",
        "rules_version",
        "model_version",
        "provenance",
        "created_at",
    )

    def has_add_permission(self, request):  # jobs come from the pipeline
        return False
