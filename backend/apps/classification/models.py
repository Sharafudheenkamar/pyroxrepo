"""Hybrid classification: job -> evidence -> decision (Phase 5).

Persists every classification run with the raw evidence (YOLO
detections, OCR observations, preprocessing steps) and the rule-based
decision exactly as computed, so results are reproducible and Phase 7
can build immutable corrections on top of them.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class EvidenceStatus(models.TextChoices):
    """MASTER_PROMPT section 5.5 evidence states."""

    CONSISTENT = "consistent"
    CONFLICTING = "conflicting"
    INCOMPLETE = "incomplete"
    NO_DETECTION = "no_detection"
    MANUAL_REVIEW = "manual_review"


class CorrectionCategory(models.TextChoices):
    """Correctable object classes (Phase 4 object-only class map).

    A human reviewer corrects the OBJECT class; polymer-level
    ground truth for the Random Forest is annotated separately through
    the Phase 6 CSV workflow.
    """

    PLASTIC_BOTTLE = "plastic_bottle", "Plastic bottle"
    PLASTIC_CONTAINER = "plastic_container", "Plastic container"
    PLASTIC_BAG_FILM = "plastic_bag_film", "Plastic bag/film"
    PLASTIC_CUP_TRAY = "plastic_cup_tray", "Plastic cup/tray"
    OTHER_PLASTIC_OBJECT = "other_plastic_object", "Other plastic object"
    NON_PLASTIC_UNKNOWN = "non_plastic_unknown", "Non-plastic / unknown"


class ClassificationJob(models.Model):
    """One classification run: image + raw evidence + structured decision.

    The ``decision`` JSON is the authoritative section-5.5 payload
    (threshold/rules/model versions included); the small set of columns
    beside it exists only for querying and history lists.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="classification_jobs",
    )

    # Private-storage image (same policy as waste reports, D-016:
    # relative key only, never exposed by the API).
    storage_key = models.CharField(
        max_length=255,
        help_text="Relative private-storage key; never exposed by the API.",
    )
    mime_type = models.CharField(max_length=64)
    size_bytes = models.PositiveIntegerField()
    checksum_sha256 = models.CharField(max_length=64)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()

    # Pipeline statuses (honest unavailable states).
    yolo_status = models.CharField(max_length=32)
    ocr_status = models.CharField(max_length=32)

    # Raw evidence -- stored exactly as produced (immutability rule
    # applies from Phase 7 corrections onward).
    yolo_detections = models.JSONField(default=list)
    ocr_observations = models.JSONField(default=list)
    ocr_preprocessing = models.JSONField(default=list)

    # Structured decision (MASTER section 5.5, authoritative payload).
    decision = models.JSONField(default=dict)

    # Query columns duplicated from ``decision`` (same source, written
    # together -- see services.persist_job).
    predicted_category = models.CharField(max_length=64)
    evidence_status = models.CharField(
        max_length=32, choices=EvidenceStatus.choices
    )
    is_unknown = models.BooleanField(default=True)
    unknown_reason = models.CharField(max_length=128, blank=True, default="")
    needs_human_review = models.BooleanField(default=True)

    # Reproducibility metadata (section 5.6).
    threshold_value = models.FloatField()
    threshold_version = models.CharField(max_length=64)
    rules_version = models.CharField(max_length=64)
    model_version = models.CharField(max_length=255)
    provenance = models.JSONField(default=dict)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["evidence_status"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"ClassificationJob #{self.pk} user={self.user_id} "
            f"{self.predicted_category} ({self.evidence_status})"
        )


class ClassificationCorrection(models.Model):
    """Immutable review event correcting a classification (section 5.9).

    The original AI result (``ClassificationJob.decision`` and the
    query columns) is NEVER overwritten: a correction is a separate
    event snapshotting what was originally predicted, what a human
    reviewer corrected it to, who, why and when. Updates are rejected in
    ``save()``; there is no API write path other than create, and no
    PATCH/PUT route exists. Deletion is deliberately left to documented
    retention/erasure workflows (section 5.9), not to this API.
    """

    job = models.ForeignKey(
        ClassificationJob,
        on_delete=models.CASCADE,
        related_name="corrections",
    )
    original_category = models.CharField(
        max_length=64,
        help_text="Snapshot of the job's predicted_category at review "
        "time; never rewritten.",
    )
    corrected_category = models.CharField(
        max_length=64, choices=CorrectionCategory.choices
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="classification_corrections",
    )
    reason = models.TextField(help_text="Why the correction was made.")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["job", "-created_at"]),
        ]

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise ValidationError(
                "ClassificationCorrection events are immutable; create a "
                "new correction instead of modifying an existing one."
            )
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"Correction #{self.pk} for job #{self.job_id}: "
            f"{self.original_category} -> {self.corrected_category}"
        )
