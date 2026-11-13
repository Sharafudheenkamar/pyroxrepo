"""Pyrolysis plant management models (Phase 9).

Design invariants (MASTER_PROMPT section 5.12):

* A plant profile is administrative reference data: location,
  accepted materials, nameplate capacity, contact, operating status
  and free-text receiving constraints.
* Current availability is NEVER invented: it is derived by an
  explicit rule from the operating status and the LATEST
  ``CapacitySnapshot``, which records who entered it and with which
  provenance (``measured`` / ``user_entered`` / ``rule_derived``).
* Accepted materials are explicit rows (``is_accepted=True`` accepts,
  ``is_accepted=False`` explicitly rejects, NO row means
  UNSPECIFIED -- the recommender treats unspecified as incompatible
  rather than guessing).
* The recommender itself lives in ``services.py`` and is a
  transparent rules-based filter/ranker; FAISS is deliberately not
  used (see D-018).
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class PlantOperatingStatus(models.TextChoices):
    """Whether a plant is currently taking material in."""

    ACTIVE = "active", "Active"
    MAINTENANCE = "maintenance", "Under maintenance"
    PAUSED = "paused", "Paused"
    CLOSED = "closed", "Closed"


class CapacityProvenance(models.TextChoices):
    """Where a capacity number came from (section 4/5 provenance)."""

    MEASURED = "measured", "Measured"
    USER_ENTERED = "user_entered", "User-entered"
    RULE_DERIVED = "rule_derived", "Rule-derived"


class Plant(models.Model):
    """A pyrolysis plant that can receive collected material."""

    name = models.CharField(max_length=120, unique=True)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-90.000000")),
            MaxValueValidator(Decimal("90.000000")),
        ],
        help_text="Plant latitude in decimal degrees (WGS84).",
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-180.000000")),
            MaxValueValidator(Decimal("180.000000")),
        ],
        help_text="Plant longitude in decimal degrees (WGS84).",
    )
    address = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    operating_status = models.CharField(
        max_length=20,
        choices=PlantOperatingStatus.choices,
        default=PlantOperatingStatus.ACTIVE,
    )
    daily_capacity_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text=(
            "Nameplate daily intake capacity in kilograms -- a "
            "reference figure, NOT current availability (see "
            "CapacitySnapshot for that)."
        ),
    )
    receiving_constraints = models.TextField(
        blank=True,
        help_text=(
            "Free-text receiving constraints (gate hours, "
            "pre-approval requirements, hazard limits, ...)."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.name} ({self.operating_status})"

    @property
    def is_open(self) -> bool:
        return self.operating_status == PlantOperatingStatus.ACTIVE

    def latest_capacity_snapshot(self) -> "CapacitySnapshot | None":
        """Most recent snapshot by (date, recorded_at) -- or None."""
        return self.capacity_snapshots.order_by(
            "-snapshot_date", "-created_at"
        ).first()


class CapacitySnapshot(models.Model):
    """One recorded availability reading for a plant.

    Availability used by the recommender is RULE-DERIVED from the
    latest snapshot of the queried day; the snapshot itself carries
    its own provenance so the UI can say where the number came from.
    """

    plant = models.ForeignKey(
        Plant,
        on_delete=models.CASCADE,
        related_name="capacity_snapshots",
    )
    snapshot_date = models.DateField(
        default=timezone.localdate,
        help_text="Day the reading applies to.",
    )
    available_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Remaining intake capacity for that day, in kg.",
    )
    total_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Optional total capacity the reading was taken against.",
    )
    provenance = models.CharField(
        max_length=20,
        choices=CapacityProvenance.choices,
        default=CapacityProvenance.USER_ENTERED,
    )
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="capacity_snapshots",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-snapshot_date", "-created_at"]

    def clean(self) -> None:
        """A reading cannot claim more availability than its total."""
        if (
            self.total_kg is not None
            and self.available_kg is not None
            and self.available_kg > self.total_kg
        ):
            raise ValidationError(
                {
                    "available_kg": ValidationError(
                        "available_kg cannot exceed total_kg.",
                        code="exceeds_total",
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.plant_id} {self.snapshot_date}: {self.available_kg} kg"


class PlantAcceptedMaterial(models.Model):
    """Explicit accept/reject decision for one material category.

    NO row means UNSPECIFIED -- the recommender excludes unspecified
    plants (compatibility must be affirmatively recorded, never
    assumed).
    """

    plant = models.ForeignKey(
        Plant,
        on_delete=models.CASCADE,
        related_name="accepted_materials",
    )
    category = models.ForeignKey(
        "waste.WasteCategory",
        on_delete=models.PROTECT,
        related_name="+",
    )
    is_accepted = models.BooleanField(
        default=True,
        help_text="False records an explicit refusal of this material.",
    )
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["plant", "category"],
                name="unique_material_per_plant",
            )
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        state = "accepts" if self.is_accepted else "rejects"
        return f"{self.plant_id} {state} {self.category_id}"
