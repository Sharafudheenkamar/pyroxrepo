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
* The legacy recommender itself lives in ``services.py`` and is a
  transparent rules-based filter/ranker (D-018). A SECOND,
  FAISS-backed recommender (``faiss_service.py`` + ``ai/faiss_adapter``
  , added 2026-11-20 for the academic FAISS spec) coexists with it:
  both filter for eligibility first; the FAISS path uses a real
  ``faiss.IndexFlatL2`` over a documented shared feature schema.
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


class PlantApprovalStatus(models.TextChoices):
    """Admin approval state of a plant registration.

    Only ``approved`` plants are eligible for FAISS recommendation
    (spec section 3G/6D). New registrations start ``pending``.
    """

    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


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
    min_waste_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text=(
            "Minimum waste quantity this plant accepts per batch, "
            "in kilograms (e.g. 50)."
        ),
    )
    max_contamination_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text=(
            "Maximum contamination allowed, percent by weight "
            "(e.g. 5 for 5%)."
        ),
    )
    collection_radius_km = models.DecimalField(
        max_digits=6,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.0"))],
        help_text=(
            "Collection radius around the plant coordinates, in "
            "kilometres (e.g. 30)."
        ),
    )
    receiving_constraints = models.TextField(
        blank=True,
        help_text=(
            "Free-text receiving constraints (gate hours, "
            "pre-approval requirements, hazard limits, ...)."
        ),
    )

    # --- registration details (spec section 3, added 2026-11-20) -----
    contact_person = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    batch_capacity_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text=(
            "Maximum waste quantity accepted in ONE batch, in kg "
            "(e.g. 1000). Falls back to daily_capacity_kg for "
            "eligibility checks when unset."
        ),
    )
    accepts_mixed_plastic = models.BooleanField(
        default=False,
        help_text="Whether mixed (unsorted) plastic batches are accepted.",
    )
    provides_collection_service = models.BooleanField(
        default=False,
        help_text="Whether the plant offers pickup/collection service.",
    )
    vehicle_capacity_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Collection vehicle payload in kg (when provided).",
    )
    pickup_charge = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Pickup charge per collection in INR (0 = free).",
    )
    approval_status = models.CharField(
        max_length=16,
        choices=PlantApprovalStatus.choices,
        default=PlantApprovalStatus.PENDING,
        help_text=(
            "Admin approval; only approved plants enter the FAISS "
            "recommendation index."
        ),
    )
    accepting_requests = models.BooleanField(
        default=True,
        help_text="Whether the plant currently accepts new requests.",
    )
    is_demo = models.BooleanField(
        default=False,
        help_text=(
            "Fictional demo record for academic demonstration only -- "
            "never a real business or real contact identity."
        ),
    )
    # Optional process context (Phase 10): fuel yield is process- and
    # feedstock-specific, so these are user-entered operational facts
    # with explicit provenance -- never inferred or guessed.
    reactor_type = models.CharField(
        max_length=80,
        blank=True,
        help_text="User-entered reactor type (e.g. fixed bed, "
        "fluidized bed); blank = not recorded.",
    )
    technology = models.CharField(
        max_length=120,
        blank=True,
        help_text="User-entered process technology description.",
    )
    temperature_c = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="User-entered operating temperature in degC; "
        "null = not recorded.",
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


class ProductionProvenance(models.TextChoices):
    MEASURED = "measured", "Measured"
    USER_ENTERED = "user_entered", "User entered"


class ActualProductionRecord(models.Model):
    """ACTUAL production recorded at a plant (Phase 10).

    This is the honest counterpart of a model prediction: it records
    what was PRODUCED (measured or user-entered, with provenance), and
    only a verified record may feed verified carbon savings or credit
    estimates. Predicted-vs-actual comparison joins this table against
    ``predictions.FuelProductionPrediction`` -- neither side is ever
    overwritten (MASTER_PROMPT immutability rule).

    Verification is a separate administrative action (``verified`` +
    ``verified_by`` + ``verified_at``); recording alone does not
    verify.
    """

    plant = models.ForeignKey(
        Plant,
        on_delete=models.CASCADE,
        related_name="production_records",
    )
    produced_at = models.DateField(
        help_text="Calendar day the production belongs to."
    )
    feedstock_kg = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Plastic feedstock fed into the reactor (if known).",
    )
    oil_yield_kg = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Actual oil/fuel produced on that day.",
    )
    polymer_breakdown = models.JSONField(
        blank=True,
        default=dict,
        help_text="Optional per-polymer feedstock breakdown (kg).",
    )
    provenance = models.CharField(
        max_length=20,
        choices=ProductionProvenance.choices,
        default=ProductionProvenance.USER_ENTERED,
    )
    reactor_type = models.CharField(
        max_length=80, blank=True,
        help_text="Snapshot of the process used for this batch.",
    )
    technology = models.CharField(max_length=120, blank=True)
    temperature_c = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
    )
    notes = models.TextField(blank=True)
    prediction = models.ForeignKey(
        "predictions.FuelProductionPrediction",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actual_records",
        help_text="Optional prediction this record is compared against.",
    )
    verified = models.BooleanField(
        default=False,
        help_text="Administrator-verified; required before any verified "
        "carbon savings or credit estimate may use this row.",
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_production_records",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-produced_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["plant", "produced_at"],
                name="unique_production_record_per_plant_day",
            ),
        ]
        indexes = [
            models.Index(fields=["-produced_at", "verified"]),
        ]

    def clean(self) -> None:
        if self.oil_yield_kg is not None and self.oil_yield_kg < 0:
            raise ValidationError(
                {
                    "oil_yield_kg": ValidationError(
                        "oil yield must be >= 0.", code="invalid"
                    )
                }
            )
        if self.verified and self.verified_at is None:
            raise ValidationError(
                {
                    "verified": ValidationError(
                        "a verified record must carry verified_at.",
                        code="verification_incomplete",
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        flag = "verified" if self.verified else "unverified"
        return f"{self.plant_id} {self.produced_at} {self.oil_yield_kg} kg ({flag})"
