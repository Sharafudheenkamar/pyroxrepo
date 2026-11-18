"""Plant serializers (Phase 9).

Read serializers embed the accepted-material decisions and the latest
capacity snapshot (with its provenance) so every consumer sees where
the availability number came from. Write serializers cover admin
profile edits, the replace-all materials set and capacity snapshots.
"""
from decimal import Decimal

from rest_framework import serializers

from apps.core.fields import RoundedDecimalField
from apps.waste.models import WasteCategory

from .models import CapacitySnapshot, Plant, PlantAcceptedMaterial


class CapacitySnapshotSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CapacitySnapshot
        fields = [
            "id",
            "snapshot_date",
            "available_kg",
            "total_kg",
            "provenance",
            "note",
            "recorded_by_name",
            "created_at",
        ]
        read_only_fields = ["id", "recorded_by_name", "created_at"]

    def get_recorded_by_name(self, obj) -> str | None:
        if obj.recorded_by_id is None:
            return None
        user = obj.recorded_by
        return user.get_full_name() or user.email


class PlantAcceptedMaterialSerializer(serializers.ModelSerializer):
    """One explicit accept/reject decision; `category` is the
    WasteCategory slug (the same vocabulary reports/classifications
    use)."""

    category = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=WasteCategory.objects.all(),
    )
    category_name = serializers.CharField(
        source="category.name", read_only=True
    )

    class Meta:
        model = PlantAcceptedMaterial
        fields = [
            "id",
            "category",
            "category_name",
            "is_accepted",
            "notes",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]


class PlantSerializer(serializers.ModelSerializer):
    accepted_materials = PlantAcceptedMaterialSerializer(many=True)
    latest_capacity = serializers.SerializerMethodField()
    has_capacity_data = serializers.SerializerMethodField()

    class Meta:
        model = Plant
        fields = [
            "id",
            "name",
            "latitude",
            "longitude",
            "address",
            "contact_email",
            "contact_phone",
            "operating_status",
            "daily_capacity_kg",
            "receiving_constraints",
            "accepted_materials",
            "latest_capacity",
            "has_capacity_data",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_latest_capacity(self, obj) -> dict | None:
        snapshot = obj.latest_capacity_snapshot()
        if snapshot is None:
            return None
        return CapacitySnapshotSerializer(snapshot).data

    def get_has_capacity_data(self, obj) -> bool:
        return obj.latest_capacity_snapshot() is not None


class PlantWriteSerializer(serializers.ModelSerializer):
    """Admin create/update payload (no nested reads).

    Coordinates/capacity are declared as ``RoundedDecimalField`` so
    high-precision input rounds to the column precision instead of
    failing validation (apps/core/fields.py); range/minimum checks from
    the model are preserved via ``min_value``/``max_value``.
    """

    latitude = RoundedDecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-90"),
        max_value=Decimal("90"),
    )
    longitude = RoundedDecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-180"),
        max_value=Decimal("180"),
    )
    daily_capacity_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Plant
        fields = [
            "id",
            "name",
            "latitude",
            "longitude",
            "address",
            "contact_email",
            "contact_phone",
            "operating_status",
            "daily_capacity_kg",
            "receiving_constraints",
        ]
        read_only_fields = ["id"]


class PlantMaterialsReplaceSerializer(serializers.Serializer):
    """PUT body: the COMPLETE accepted-materials set (replace-all)."""

    materials = PlantAcceptedMaterialSerializer(
        many=True, allow_empty=True
    )


class CapacitySnapshotCreateSerializer(serializers.ModelSerializer):
    """POST body for recording current availability.

    Weights round to 2 dp instead of rejecting over-precise input
    (``RoundedDecimalField``); the model's ``>= 0`` minimum is kept.
    """

    available_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )
    total_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = CapacitySnapshot
        fields = [
            "id",
            "snapshot_date",
            "available_kg",
            "total_kg",
            "provenance",
            "note",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]
