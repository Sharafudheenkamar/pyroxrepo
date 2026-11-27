"""Prediction/forecast/carbon serializers (Phase 10)."""
from decimal import Decimal

from rest_framework import serializers

from .models import (
    CarbonMethodology,
    CarbonSavingsEstimate,
    Forecast,
    FuelProductionPrediction,
    TFTForecast,
)


class ForecastSerializer(serializers.ModelSerializer):
    class Meta:
        model = Forecast
        fields = [
            "id",
            "target",
            "frequency",
            "horizon_days",
            "status",
            "methodology",
            "methodology_version",
            "provenance",
            "assessment",
            "assumptions",
            "tft_status",
            "values",
            "generated_by",
            "generated_at",
        ]
        read_only_fields = fields


class ForecastRunSerializer(serializers.Serializer):
    """POST body for generating a forecast over the real series."""

    target = serializers.CharField(max_length=64, default="waste_reports_per_day")
    days = serializers.IntegerField(min_value=1, max_value=365, default=90)
    horizon_days = serializers.IntegerField(min_value=1, max_value=90, default=7)


class CarbonMethodologySerializer(serializers.ModelSerializer):
    approved_by_email = serializers.SerializerMethodField()

    class Meta:
        model = CarbonMethodology
        fields = [
            "id",
            "name",
            "version",
            "baseline",
            "boundaries",
            "emission_factor_kg_co2e_per_kg",
            "factor_source",
            "geography",
            "notes",
            "is_active",
            "approved_by_email",
            "approved_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "is_active",
            "approved_by_email",
            "approved_at",
            "created_at",
        ]

    def get_approved_by_email(self, obj) -> str | None:
        if obj.approved_by_id is None:
            return None
        return obj.approved_by.email


class CarbonMethodologyCreateSerializer(serializers.ModelSerializer):
    emission_factor_kg_co2e_per_kg = serializers.DecimalField(
        max_digits=12,
        decimal_places=6,
        min_value=Decimal("0"),
    )

    class Meta:
        model = CarbonMethodology
        fields = [
            "name",
            "version",
            "baseline",
            "boundaries",
            "emission_factor_kg_co2e_per_kg",
            "factor_source",
            "geography",
            "notes",
        ]


class CarbonEstimateSerializer(serializers.Serializer):
    weight_kg = serializers.DecimalField(max_digits=12, decimal_places=4)


class FuelPredictSerializer(serializers.Serializer):
    """POST body for an XGB fuel-yield prediction."""

    plant_id = serializers.IntegerField(required=False, allow_null=True)
    features = serializers.DictField(
        help_text="Raw model features (polymer kg, moisture, "
        "temperature, reactor type, ...). Missing keys are recorded "
        "as submitted; the adapter never invents them.",
    )


class FuelPredictionSerializer(serializers.ModelSerializer):
    class Meta:
        model = FuelProductionPrediction
        fields = [
            "id",
            "plant",
            "predicted_oil_yield_kg",
            "model_version",
            "model_status",
            "provenance",
            "data_source",
            "is_synthetic",
            "created_by",
            "created_at",
        ]
        read_only_fields = fields


class TFTForecastRunSerializer(serializers.Serializer):
    """POST body for running a TFT forecast (optional horizons)."""

    horizons = serializers.ListField(
        child=serializers.ChoiceField(choices=[7, 30, 90]),
        required=False,
        allow_empty=True,
    )

    def validate_horizons(self, value):
        return sorted({int(h) for h in value}) or [7, 30, 90]


class TFTForecastSerializer(serializers.ModelSerializer):
    class Meta:
        model = TFTForecast
        fields = [
            "id",
            "run_id",
            "location_id",
            "location_name",
            "horizon_days",
            "forecast_origin",
            "forecast_start",
            "forecast_end",
            "predicted_total_kg",
            "q10_total_kg",
            "q90_total_kg",
            "polymer_kg",
            "model_version",
            "provenance",
            "data_source",
            "is_synthetic",
            "generated_by",
            "created_at",
        ]
        read_only_fields = fields


class CarbonSavingsRequestSerializer(serializers.Serializer):
    horizon_days = serializers.ChoiceField(choices=[7, 30, 90])


class CarbonSavingsEstimateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CarbonSavingsEstimate
        fields = [
            "id",
            "basis",
            "horizon_days",
            "location_id",
            "source_weight_kg",
            "forecast_total_kg",
            "recovery_rate",
            "recovery_rate_label",
            "emission_factor_kg_co2e_per_kg",
            "factor_source",
            "potential_kg_co2e",
            "verified_kg_co2e",
            "verification_status",
            "formula",
            "provenance",
            "breakdown",
            "created_by",
            "created_at",
        ]
        read_only_fields = fields
