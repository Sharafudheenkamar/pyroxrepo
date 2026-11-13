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
