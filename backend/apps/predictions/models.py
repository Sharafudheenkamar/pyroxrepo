"""Forecast and carbon-methodology models (Phase 10).

Design invariants (MASTER_PROMPT section 5.13):

* Every ``Forecast`` row records the EXACT methodology and version
  that produced it, the series assessment behind it, and the provenance
  of its values (``rule_derived`` for the documented baseline). A
  forecast over an insufficient series stores NO values -- it records
  ``insufficient_data`` honestly instead.
* TFT status is stored with every forecast: until a reviewed dataset
  exists it reads ``not_trained``; no TFT row ever pretends otherwise.
* Carbon savings numbers are only produced against an explicit,
  administrator-approved ``CarbonMethodology`` that records baseline,
  boundaries, emission factor, source/version and geography. With no
  active methodology, estimates are refused (``methodology_not_
  configured``) -- a number is never displayed without its source.
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class ForecastStatus(models.TextChoices):
    BASELINE = "baseline", "Baseline forecast"
    INSUFFICIENT_DATA = "insufficient_data", "Insufficient data"


class Forecast(models.Model):
    """One persisted forecast run over a real, persisted series."""

    target = models.CharField(
        max_length=64,
        help_text="Machine id of the forecasted series (e.g. "
        "waste_reports_per_day).",
    )
    frequency = models.CharField(max_length=16, default="1D")
    horizon_days = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20,
        choices=ForecastStatus.choices,
        help_text="baseline = values served; insufficient_data = NO "
        "values produced.",
    )
    methodology = models.CharField(
        max_length=64,
        help_text="Methodology id that produced the row "
        "(e.g. baseline-naive-v1).",
    )
    methodology_version = models.CharField(max_length=40)
    provenance = models.CharField(
        max_length=20,
        help_text="Provenance of any values in this row "
        "(rule_derived for the baseline).",
    )
    assessment = models.JSONField(
        blank=True,
        default=dict,
        help_text="Series sufficiency assessment (counts, gaps, "
        "min_required) recorded with the forecast.",
    )
    assumptions = models.JSONField(
        blank=True,
        default=dict,
        help_text="Recorded method assumptions (never implicit).",
    )
    tft_status = models.JSONField(
        blank=True,
        default=dict,
        help_text="Honest TFT readiness stored with every forecast.",
    )
    values = models.JSONField(
        blank=True,
        default=list,
        help_text="Forecast points; empty when status is "
        "insufficient_data.",
    )
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_forecasts",
    )
    generated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-generated_at", "-id"]
        indexes = [
            # Forecast list pages order by -generated_at (Phase 11
            # performance review).
            models.Index(fields=["-generated_at"]),
        ]

    def clean(self) -> None:
        if self.status == ForecastStatus.INSUFFICIENT_DATA and self.values:
            raise ValidationError(
                {
                    "values": ValidationError(
                        "an insufficient series must store no values.",
                        code="values_not_allowed",
                    )
                }
            )
        if self.status == ForecastStatus.BASELINE and not self.values:
            raise ValidationError(
                {
                    "values": ValidationError(
                        "a baseline forecast must store its values.",
                        code="values_required",
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.target} {self.status} ({self.methodology})"


class CarbonMethodology(models.Model):
    """Explicit, versioned, admin-approved carbon accounting recipe."""

    name = models.CharField(max_length=120)
    version = models.CharField(
        max_length=40,
        help_text="Source/version of this methodology revision.",
    )
    baseline = models.TextField(
        help_text="The scenario avoided emissions are measured against "
        "(required -- 'savings' is meaningless without one)."
    )
    boundaries = models.TextField(
        help_text="System boundaries included in the factor."
    )
    emission_factor_kg_co2e_per_kg = models.DecimalField(
        max_digits=12,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="kg CO2e avoided per kg of material under the "
        "stated baseline.",
    )
    factor_source = models.CharField(
        max_length=255,
        help_text="Published source of the emission factor "
        "(e.g. 'EPA WARM v16').",
    )
    geography = models.CharField(
        max_length=120,
        help_text="Region the factor applies to.",
    )
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(
        default=False,
        help_text="Only one approved active methodology may compute "
        "estimates.",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_carbon_methodologies",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_carbon_methodologies",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "version"],
                name="unique_carbon_methodology_name_version",
            )
        ]

    def clean(self) -> None:
        if (
            self.emission_factor_kg_co2e_per_kg is not None
            and self.emission_factor_kg_co2e_per_kg < 0
        ):
            raise ValidationError(
                {
                    "emission_factor_kg_co2e_per_kg": ValidationError(
                        "emission factor must be >= 0.", code="invalid"
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.name} {self.version}"


class Provenance(models.TextChoices):
    MODEL_PREDICTED = "model_predicted", "Model predicted"
    RULE_DERIVED = "rule_derived", "Rule derived"
    MEASURED = "measured", "Measured"
    USER_ENTERED = "user_entered", "User entered"


class FuelProductionPrediction(models.Model):
    """One persisted XGBoost fuel-yield prediction.

    A prediction is ``model_predicted`` and NEVER a measurement: the
    actual production record (plants app) is a separate, verifiable
    row, so predicted-vs-actual comparison always compares two honest
    sources instead of overwriting either.
    """

    plant = models.ForeignKey(
        "plants.Plant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fuel_predictions",
    )
    inputs = models.JSONField(
        blank=True,
        default=dict,
        help_text="Raw input features submitted to the model "
        "(recorded for audit, never echoed as output).",
    )
    predicted_oil_yield_kg = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0"))],
    )
    model_version = models.CharField(max_length=120)
    model_status = models.CharField(max_length=24, default="ready")
    provenance = models.CharField(
        max_length=20,
        choices=Provenance.choices,
        default=Provenance.MODEL_PREDICTED,
    )
    data_source = models.CharField(
        max_length=24,
        default="synthetic",
        help_text="Dataset the served model was trained on.",
    )
    is_synthetic = models.BooleanField(
        default=True,
        help_text="True while the model is trained on the synthetic "
        "demonstration dataset.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fuel_predictions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"fuel prediction {self.pk} ({self.predicted_oil_yield_kg} kg)"


class TFTForecast(models.Model):
    """One persisted row of a TFT waste-availability forecast run.

    Every row is ``model_predicted`` on the SYNTHETIC dataset: a
    forecast is not a measurement, not verified actual production and
    never sufficient alone for credits. ``run_id`` groups the rows of
    one forecast call (locations x horizons).
    """

    run_id = models.CharField(max_length=64, db_index=True)
    location_id = models.CharField(max_length=32, db_index=True)
    location_name = models.CharField(max_length=120, blank=True)
    horizon_days = models.PositiveIntegerField(db_index=True)
    forecast_origin = models.DateField()
    forecast_start = models.DateField()
    forecast_end = models.DateField()
    predicted_total_kg = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    q10_total_kg = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Sum of daily q10 -- not a joint confidence bound.",
    )
    q90_total_kg = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Sum of daily q90 -- not a joint confidence bound.",
    )
    polymer_kg = models.JSONField(
        blank=True, default=dict,
        help_text="Reconciled polymer breakdown summing to the total.",
    )
    model_version = models.CharField(max_length=120)
    provenance = models.CharField(
        max_length=40,
        default="model_predicted (TFT quantile median, reconciled)",
    )
    data_source = models.CharField(max_length=24, default="synthetic")
    is_synthetic = models.BooleanField(default=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tft_forecasts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "location_id", "horizon_days"]
        constraints = [
            models.UniqueConstraint(
                fields=["run_id", "location_id", "horizon_days"],
                name="unique_tft_forecast_run_location_horizon",
            ),
        ]
        indexes = [
            models.Index(fields=["-created_at", "horizon_days"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"TFT {self.location_id} D{self.horizon_days} "
            f"({self.predicted_total_kg} kg)"
        )


class CarbonSavingsBasis(models.TextChoices):
    FORECAST_POTENTIAL = (
        "forecast_potential", "Forecast potential (unverified)"
    )
    ACTUAL_VERIFIED = "actual_verified", "Verified actual"


class CarbonSavingsEstimate(models.Model):
    """Carbon-savings estimate with an explicit potential/verified split.

    * ``forecast_potential`` -- forecast_total_kg x recovery assumption x
      the ACTIVE approved ``CarbonMethodology`` factor: rule-derived
      from a MODEL FORECAST, therefore ``verified_kg_co2e`` stays 0 and
      ``verification_status`` reads ``potential_not_verified``;
    * ``actual_verified`` -- verified actual production x the same
      factor: only this basis may ever carry a non-zero verified value.

    The factor, its source/version and the methodology approval are
    snapshotted onto the row so every number can be traced.
    """

    basis = models.CharField(
        max_length=24, choices=CarbonSavingsBasis.choices
    )
    horizon_days = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Forecast horizon (forecast_potential basis only).",
    )
    location_id = models.CharField(
        max_length=32, blank=True,
        help_text="Sample location id; blank = all locations.",
    )
    plant = models.ForeignKey(
        "plants.Plant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="carbon_estimates",
    )
    source_weight_kg = models.DecimalField(
        max_digits=14, decimal_places=2,
        help_text="Weight the factor is applied to: recoverable "
        "plastic (potential) or verified produced oil (verified).",
    )
    forecast_total_kg = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Source forecast quantity (audit trail).",
    )
    recovery_rate = models.DecimalField(
        max_digits=5, decimal_places=4, null=True, blank=True,
    )
    recovery_rate_label = models.CharField(max_length=200, blank=True)
    methodology = models.ForeignKey(
        CarbonMethodology,
        on_delete=models.PROTECT,
        related_name="savings_estimates",
    )
    emission_factor_kg_co2e_per_kg = models.DecimalField(
        max_digits=12, decimal_places=6,
        help_text="Snapshot of the methodology factor at estimation time.",
    )
    factor_source = models.CharField(max_length=200, blank=True)
    potential_kg_co2e = models.DecimalField(
        max_digits=14, decimal_places=3, default=Decimal("0"),
    )
    verified_kg_co2e = models.DecimalField(
        max_digits=14, decimal_places=3, default=Decimal("0"),
        help_text="0 until actual production is recorded AND verified.",
    )
    verification_status = models.CharField(
        max_length=32,
        default="potential_not_verified",
        help_text="potential_not_verified | verified.",
    )
    formula = models.CharField(
        max_length=160,
        default="kg_co2e = source_weight_kg * emission_factor_kg_co2e_per_kg",
    )
    provenance = models.CharField(
        max_length=20, choices=Provenance.choices,
        default=Provenance.RULE_DERIVED,
    )
    breakdown = models.JSONField(
        blank=True, default=dict,
        help_text="breakdown_v2: every input and intermediate value.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="carbon_savings_estimates",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.basis} {self.potential_kg_co2e} kg CO2e"
