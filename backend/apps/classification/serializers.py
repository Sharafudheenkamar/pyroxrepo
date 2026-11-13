"""Classification read API serializer (Phase 5).

The ``decision`` JSON is the authoritative section-5.5 payload; the
serializer exposes it verbatim together with the raw evidence arrays so
the API returns exactly what was persisted.
"""
from rest_framework import serializers

from .models import ClassificationJob


class ClassificationJobSerializer(serializers.ModelSerializer):
    has_image = serializers.SerializerMethodField()

    class Meta:
        model = ClassificationJob
        fields = [
            "id",
            "created_at",
            "has_image",
            "yolo_status",
            "ocr_status",
            "yolo_detections",
            "ocr_observations",
            "ocr_preprocessing",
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
            "decision",
        ]
        read_only_fields = fields

    def get_has_image(self, obj: ClassificationJob) -> bool:
        return bool(obj.storage_key)
