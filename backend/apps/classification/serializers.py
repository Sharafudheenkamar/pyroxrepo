"""Classification read API serializers (Phases 5 and 7).

The ``decision`` JSON is the authoritative section-5.5 payload; the
serializer exposes it verbatim together with the raw evidence arrays so
the API returns exactly what was persisted. Corrections are surfaced as
DERIVED fields (latest review event) -- the stored job is never
modified by a correction (section 5.9).
"""
from rest_framework import serializers

from .models import ClassificationCorrection, ClassificationJob


class ClassificationJobSerializer(serializers.ModelSerializer):
    has_image = serializers.SerializerMethodField()
    corrected_category = serializers.SerializerMethodField()
    correction_count = serializers.SerializerMethodField()
    # Derived from the persisted decision JSON (no schema change). Old
    # rows without the adapter keys fall back to the status columns.
    detection_available = serializers.SerializerMethodField()
    ocr_available = serializers.SerializerMethodField()
    detection_model = serializers.SerializerMethodField()
    detection_confidence = serializers.SerializerMethodField()
    yolo_detail = serializers.SerializerMethodField()
    ocr_detail = serializers.SerializerMethodField()

    class Meta:
        model = ClassificationJob
        fields = [
            "id",
            "created_at",
            "has_image",
            "yolo_status",
            "ocr_status",
            "detection_available",
            "detection_model",
            "detection_confidence",
            "yolo_detail",
            "ocr_available",
            "ocr_detail",
            "yolo_detections",
            "ocr_observations",
            "ocr_preprocessing",
            "predicted_category",
            "corrected_category",
            "correction_count",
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

    def _decision(self, obj: ClassificationJob) -> dict:
        return obj.decision if isinstance(obj.decision, dict) else {}

    def get_detection_available(self, obj: ClassificationJob) -> bool:
        decision = self._decision(obj)
        if "detection_available" in decision:
            return bool(decision["detection_available"])
        return obj.yolo_status == "ready"

    def get_ocr_available(self, obj: ClassificationJob) -> bool:
        decision = self._decision(obj)
        if "ocr_available" in decision:
            return bool(decision["ocr_available"])
        return obj.ocr_status == "ready"

    def get_detection_model(self, obj: ClassificationJob) -> str | None:
        """Weights file name, e.g. ``best.pt`` (never a full path)."""
        decision = self._decision(obj)
        name = decision.get("yolo_model_name")
        if name:
            return str(name)
        version = decision.get("yolo_model") or obj.model_version or ""
        if version.startswith("yolo="):
            version = version[len("yolo="):]
        return version.split("@", 1)[0] or None

    def get_detection_confidence(self, obj: ClassificationJob) -> float | None:
        """Confidence of the top persisted detection (raw model score)."""
        decision = self._decision(obj)
        value = decision.get("yolo_confidence")
        if value is None:
            detections = obj.yolo_detections or []
            if detections and isinstance(detections[0], dict):
                value = detections[0].get("confidence")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):  # pragma: no cover - corrupt row
            return None

    def get_yolo_detail(self, obj: ClassificationJob) -> str | None:
        detail = self._decision(obj).get("yolo_detail")
        return str(detail) if detail else None

    def get_ocr_detail(self, obj: ClassificationJob) -> str | None:
        detail = self._decision(obj).get("ocr_detail")
        return str(detail) if detail else None

    def get_corrected_category(self, obj: ClassificationJob) -> str | None:
        """Latest human correction (derived; job itself unchanged)."""
        latest = obj.corrections.first()  # Meta ordering: -created_at
        return latest.corrected_category if latest else None

    def get_correction_count(self, obj: ClassificationJob) -> int:
        return obj.corrections.count()


class ClassificationListSerializer(serializers.ModelSerializer):
    """Compact history row (no heavy evidence/decision payloads)."""

    corrected_category = serializers.SerializerMethodField()

    class Meta:
        model = ClassificationJob
        fields = [
            "id",
            "created_at",
            "predicted_category",
            "corrected_category",
            "evidence_status",
            "is_unknown",
            "unknown_reason",
            "needs_human_review",
            "model_version",
        ]
        read_only_fields = fields

    def get_corrected_category(self, obj: ClassificationJob) -> str | None:
        latest = obj.corrections.first()  # Meta ordering: -created_at
        return latest.corrected_category if latest else None


class ClassificationCorrectionSerializer(serializers.ModelSerializer):
    """Write+read serializer for immutable review events."""

    original_category = serializers.CharField(read_only=True)
    reviewer_email = serializers.SerializerMethodField()

    class Meta:
        model = ClassificationCorrection
        fields = [
            "id",
            "job",
            "original_category",
            "corrected_category",
            "reviewer",
            "reviewer_email",
            "reason",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "job",
            "original_category",
            "reviewer",
            "created_at",
        ]

    def get_reviewer_email(self, obj: ClassificationCorrection) -> str:
        # Reviewer identity is part of the audit trail (section 5.9).
        return obj.reviewer.email

    def create(self, validated_data):
        """Snapshot the ORIGINAL prediction at review time (never later)."""
        request = self.context["request"]
        job = self.context["job"]
        return ClassificationCorrection.objects.create(
            job=job,
            original_category=job.predicted_category,
            reviewer=request.user,
            **validated_data,
        )
