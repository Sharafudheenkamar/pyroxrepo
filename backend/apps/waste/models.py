"""
Waste reporting models (Phase 3).

Provenance and privacy invariants (MASTER_PROMPT sections 4-5,
docs/DATABASE_API_PLAN.md):

* A report's location is stored ONLY when the reporter explicitly
  consented (`location_consent=True`). Coordinates submitted without
  consent are rejected by the API, and revoking consent clears any
  stored coordinates.
* Weight always carries a source (`user_entered`, `scale_measured`, or
  `unknown` when no weight is given) together with the value as entered,
  its unit and the normalized kilograms.
* Image binaries live in private storage. The database keeps only a
  relative storage key (never exposed by the API), the Pillow-detected
  MIME type, byte size, pixel dimensions and SHA-256 checksum.
"""
from django.conf import settings
from django.db import models


class WasteCategory(models.Model):
    """Admin-managed waste/plastic category reference entry.

    Reference data, not model output: Phase 4 may refine the taxonomy.
    """

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_supported = models.BooleanField(
        default=True,
        help_text="Whether this category is offered in the report form.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ReportStatus(models.TextChoices):
    """Report lifecycle. Terminal states: resolved, rejected."""

    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under review"
    RESOLVED = "resolved", "Resolved"
    REJECTED = "rejected", "Rejected"


#: Allowed lifecycle transitions (enforced by the status endpoint).
REPORT_STATUS_TRANSITIONS: dict[str, set[str]] = {
    ReportStatus.SUBMITTED: {ReportStatus.UNDER_REVIEW, ReportStatus.REJECTED},
    ReportStatus.UNDER_REVIEW: {ReportStatus.RESOLVED, ReportStatus.REJECTED},
    ReportStatus.RESOLVED: set(),
    ReportStatus.REJECTED: set(),
}


class WeightSource(models.TextChoices):
    """Provenance of a reported weight (never inferred or invented)."""

    USER_ENTERED = "user_entered", "User entered"
    SCALE_MEASURED = "scale_measured", "Scale measured"
    UNKNOWN = "unknown", "Unknown"


class WeightUnit(models.TextChoices):
    KG = "kg", "Kilograms"
    G = "g", "Grams"
    LB = "lb", "Pounds"
    OZ = "oz", "Ounces"


class ReportCondition(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    GOOD = "good", "Good"
    FAIR = "fair", "Fair"
    POOR = "poor", "Poor"


class ContaminationLevel(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    NONE = "none", "None"
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"


class WasteReport(models.Model):
    """A citizen-submitted waste report with one photo (Phase 3)."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="waste_reports",
    )
    category = models.ForeignKey(
        WasteCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        help_text="Optional reporter-declared category; classification "
        "results are separate (Phase 4+).",
    )
    description = models.CharField(max_length=2000)
    colour = models.CharField(max_length=32, blank=True, default="")
    condition = models.CharField(
        max_length=16,
        choices=ReportCondition.choices,
        default=ReportCondition.UNKNOWN,
    )
    contamination = models.CharField(
        max_length=16,
        choices=ContaminationLevel.choices,
        default=ContaminationLevel.UNKNOWN,
    )

    # Weight: as entered + unit, normalized kg, and provenance.
    weight_value = models.DecimalField(
        max_digits=10, decimal_places=3, null=True, blank=True
    )
    weight_unit = models.CharField(
        max_length=2,
        choices=WeightUnit.choices,
        blank=True,
        default="",
    )
    weight_kg = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True
    )
    weight_source = models.CharField(
        max_length=16,
        choices=WeightSource.choices,
        default=WeightSource.UNKNOWN,
    )

    # Location: stored only with explicit consent (see validate()).
    location_consent = models.BooleanField(default=False)
    location_consent_at = models.DateTimeField(null=True, blank=True)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    location_accuracy_m = models.DecimalField(
        max_digits=7, decimal_places=1, null=True, blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=ReportStatus.choices,
        default=ReportStatus.SUBMITTED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            # List pages and analytics date-range scans order/filter
            # on created_at (Phase 11 performance review).
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self) -> str:
        return f"Report #{self.pk} ({self.status})"


class ReportImage(models.Model):
    """Private-storage image attached to a report.

    `storage_key` is a relative key under MEDIA_ROOT and is never
    returned by the API; images are served through an access-controlled
    endpoint that re-checks report visibility.
    """

    report = models.ForeignKey(
        WasteReport, on_delete=models.CASCADE, related_name="images"
    )
    storage_key = models.CharField(
        max_length=512,
        help_text="Relative private-storage key; never exposed by the API.",
    )
    mime_type = models.CharField(
        max_length=64, help_text="Detected by Pillow from file content."
    )
    size_bytes = models.PositiveIntegerField()
    checksum_sha256 = models.CharField(
        max_length=64, help_text="SHA-256 of the stored bytes."
    )
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["report", "checksum_sha256"],
                name="unique_image_per_report",
            )
        ]

    def __str__(self) -> str:
        return f"Image #{self.pk} for report #{self.report_id}"


class BinRecommendationRule(models.Model):
    """Admin-managed bin/handling guidance per category and region.

    Guidance text is authored by administrators (Phase 3 creates the
    model only; no guidance content is invented here).
    """

    category = models.ForeignKey(
        WasteCategory, on_delete=models.CASCADE, related_name="bin_rules"
    )
    region = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Target region; empty means the global default rule.",
    )
    bin_guidance = models.TextField(
        help_text="Bin type/colour guidance for this category and region."
    )
    handling_guidance = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__name", "region"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "region", "version"],
                name="unique_bin_rule_version",
            )
        ]

    def __str__(self) -> str:
        region = self.region or "global"
        return f"{self.category.slug} ({region}) v{self.version}"
