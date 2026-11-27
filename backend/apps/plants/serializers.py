"""Plant serializers (Phase 9).

Read serializers embed the accepted-material decisions and the latest
capacity snapshot (with its provenance) so every consumer sees where
the availability number came from. Write serializers cover admin
profile edits, the replace-all materials set and capacity snapshots.
"""
from decimal import Decimal

from rest_framework import serializers

from apps.core.fields import RoundedDecimalField
from apps.waste.models import PLASTIC_SLUGS, WasteCategory

from .models import (
    ActualProductionRecord,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
    PlantApprovalStatus,
)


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
            "contact_person",
            "state",
            "district",
            "city",
            "contact_email",
            "contact_phone",
            "operating_status",
            "daily_capacity_kg",
            "batch_capacity_kg",
            "min_waste_kg",
            "max_contamination_percent",
            "collection_radius_km",
            "accepts_mixed_plastic",
            "provides_collection_service",
            "vehicle_capacity_kg",
            "pickup_charge",
            "approval_status",
            "accepting_requests",
            "is_demo",
            "receiving_constraints",
            "reactor_type",
            "technology",
            "temperature_c",
            "accepted_materials",
            "latest_capacity",
            "has_capacity_data",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "approval_status",
            "is_demo",
            "created_at",
            "updated_at",
        ]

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
    # Minimum-registration details (2026-11-20): optional in the API so
    # older payloads keep working; the dashboard registration form
    # requires them. Rounded like daily_capacity_kg instead of rejecting
    # over-precise input.
    min_waste_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    max_contamination_percent = RoundedDecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        required=False,
        allow_null=True,
    )
    collection_radius_km = RoundedDecimalField(
        max_digits=6,
        decimal_places=1,
        min_value=Decimal("0.0"),
        required=False,
        allow_null=True,
    )
    # Registration details (spec section 3, 2026-11-20) -- optional so
    # older payloads keep working.
    batch_capacity_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    vehicle_capacity_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    pickup_charge = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.00"),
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
            "contact_person",
            "state",
            "district",
            "city",
            "contact_email",
            "contact_phone",
            "operating_status",
            "daily_capacity_kg",
            "batch_capacity_kg",
            "min_waste_kg",
            "max_contamination_percent",
            "collection_radius_km",
            "accepts_mixed_plastic",
            "provides_collection_service",
            "vehicle_capacity_kg",
            "pickup_charge",
            "accepting_requests",
            "receiving_constraints",
            "reactor_type",
            "technology",
            "temperature_c",
        ]
        # approval_status/is_demo are NOT settable here: approval is
        # admin-only via POST /plants/{id}/approval/ and demo rows are
        # created only by the seeder.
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


class PlantApprovalSerializer(serializers.Serializer):
    """POST body for admin approval of a plant registration."""

    approval_status = serializers.ChoiceField(
        choices=[
            (PlantApprovalStatus.APPROVED, "Approved"),
            (PlantApprovalStatus.REJECTED, "Rejected"),
        ]
    )
    note = serializers.CharField(
        required=False, allow_blank=True, default=""
    )


class FaissRecommendSerializer(serializers.Serializer):
    """POST body for the FAISS recommender (spec section 6/11).

    Either reference a stored ``submission`` (id) or provide an inline
    ``composition`` mapping ``{slug: kg}`` plus the scalar fields.
    """

    submission = serializers.IntegerField(required=False)
    composition = serializers.DictField(required=False)
    contamination_percent = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        required=False,
        default=Decimal("0"),
    )
    latitude = RoundedDecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-90"),
        max_value=Decimal("90"),
        required=False,
        allow_null=True,
    )
    longitude = RoundedDecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-180"),
        max_value=Decimal("180"),
        required=False,
        allow_null=True,
    )
    location_text = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    collection_required = serializers.BooleanField(
        required=False, default=True
    )
    top_n = serializers.IntegerField(
        required=False, min_value=1, max_value=10, default=3
    )

    def validate(self, attrs: dict) -> dict:
        has_submission = attrs.get("submission") is not None
        has_composition = bool(attrs.get("composition"))
        if has_submission == has_composition:
            raise serializers.ValidationError(
                {
                    "submission": (
                        "Provide EITHER a stored submission id or an "
                        "inline composition (not both, not neither)."
                    )
                }
            )
        if has_composition:
            composition: dict[str, Decimal] = {}
            for slug, value in attrs["composition"].items():
                if slug not in PLASTIC_SLUGS:
                    raise serializers.ValidationError(
                        {
                            "composition": (
                                f"Unknown plastic type '{slug}'. Allowed: "
                                f"{', '.join(PLASTIC_SLUGS)}."
                            )
                        }
                    )
                try:
                    quantity = Decimal(str(value))
                except (ValueError, TypeError) as exc:
                    raise serializers.ValidationError(
                        {"composition": f"'{slug}' must be a number."}
                    ) from exc
                if quantity < 0:
                    raise serializers.ValidationError(
                        {"composition": f"'{slug}' cannot be negative."}
                    )
                composition[slug] = quantity
            if not any(v > 0 for v in composition.values()):
                raise serializers.ValidationError(
                    {
                        "composition": (
                            "At least one plastic type must be above "
                            "zero."
                        )
                    }
                )
            attrs["_composition"] = composition
            if (attrs.get("latitude") is None) != (
                attrs.get("longitude") is None
            ):
                raise serializers.ValidationError(
                    {
                        "coordinates": (
                            "latitude and longitude must be given "
                            "together."
                        )
                    }
                )
        return attrs


class ActualProductionRecordSerializer(serializers.ModelSerializer):
    """Read serializer: provenance + verification are always visible."""

    plant_name = serializers.CharField(source="plant.name", read_only=True)
    recorded_by_email = serializers.SerializerMethodField()
    verified_by_email = serializers.SerializerMethodField()
    prediction_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = ActualProductionRecord
        fields = [
            "id",
            "plant",
            "plant_name",
            "produced_at",
            "feedstock_kg",
            "oil_yield_kg",
            "polymer_breakdown",
            "provenance",
            "reactor_type",
            "technology",
            "temperature_c",
            "notes",
            "prediction_id",
            "verified",
            "verified_by_email",
            "verified_at",
            "recorded_by_email",
            "created_at",
        ]
        read_only_fields = fields

    def get_recorded_by_email(self, obj) -> str | None:
        return obj.recorded_by.email if obj.recorded_by_id else None

    def get_verified_by_email(self, obj) -> str | None:
        return obj.verified_by.email if obj.verified_by_id else None


class ActualProductionRecordCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActualProductionRecord
        fields = [
            "plant",
            "produced_at",
            "feedstock_kg",
            "oil_yield_kg",
            "polymer_breakdown",
            "provenance",
            "reactor_type",
            "technology",
            "temperature_c",
            "notes",
            "prediction",
        ]

    def validate(self, attrs):
        if attrs.get("prediction") is not None:
            if attrs["prediction"].plant_id != attrs["plant"].pk:
                raise serializers.ValidationError(
                    {
                        "prediction": (
                            "the linked prediction belongs to a "
                            "different plant."
                        )
                    }
                )
        return attrs
