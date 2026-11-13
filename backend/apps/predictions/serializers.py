"""Prediction/forecast/carbon serializers (Phase 10)."""
from decimal import Decimal

from rest_framework import serializers

from .models import CarbonMethodology, Forecast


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
