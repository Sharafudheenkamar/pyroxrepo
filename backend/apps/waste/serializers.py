"""
Waste report serializers: validation, provenance and consent rules.

Cross-field invariants enforced here (the API is the security and
honesty boundary):

* weight_value, weight_unit and weight_source are accepted only
  together; `weight_kg` is computed from the entered value+unit and
  never invented when no weight was provided (source becomes
  `unknown`).
* latitude/longitude are accepted only with `location_consent=true`;
  revoking consent clears stored coordinates and the consent timestamp.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.core.fields import RoundedDecimalField
from apps.waste.models import (
    PLASTIC_SLUGS,
    ReportImage,
    ReportStatus,
    SubmissionPrefillSource,
    WasteCategory,
    WasteReport,
    WasteSubmission,
    WeightSource,
)
from apps.waste.services import (
    ImageValidationError,
    store_report_image,
    validate_image_upload,
)

#: Unit -> kilograms conversion factors.
UNIT_TO_KG = {
    "kg": Decimal("1"),
    "g": Decimal("0.001"),
    "lb": Decimal("0.45359237"),
    "oz": Decimal("0.028349523125"),
}
MAX_WEIGHT_KG = Decimal("100000")


class ReportOwnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "role"]
        read_only_fields = fields


class WasteCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = WasteCategory
        fields = ["id", "name", "slug", "description", "is_supported"]
        read_only_fields = fields


class ReportImageSerializer(serializers.ModelSerializer):
    """Image metadata + access-controlled URL (no storage keys/paths)."""

    url = serializers.SerializerMethodField()

    class Meta:
        model = ReportImage
        fields = [
            "id",
            "url",
            "mime_type",
            "size_bytes",
            "width",
            "height",
            "checksum_sha256",
            "created_at",
        ]
        read_only_fields = fields

    def get_url(self, obj: ReportImage) -> str:
        path = reverse(
            "waste:report-image-content",
            kwargs={"pk": obj.report_id, "image_pk": obj.pk},
        )
        request = self.context.get("request")
        if request is not None:
            return request.build_absolute_uri(path)
        return path


class WasteReportSerializer(serializers.ModelSerializer):
    """Read representation shared by list, detail, create and status."""

    owner = ReportOwnerSerializer(read_only=True)
    category = WasteCategorySerializer(read_only=True)
    images = ReportImageSerializer(many=True, read_only=True)

    class Meta:
        model = WasteReport
        fields = [
            "id",
            "owner",
            "category",
            "description",
            "colour",
            "condition",
            "contamination",
            "status",
            "weight_value",
            "weight_unit",
            "weight_kg",
            "weight_source",
            "location_consent",
            "location_consent_at",
            "latitude",
            "longitude",
            "location_accuracy_m",
            "images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ProvenanceValidationMixin:
    """Cross-field weight provenance and location consent validation."""

    def _effective(self, attrs: dict, field: str):
        """Value after this update: explicit input, else stored value."""
        if field in attrs:
            return attrs[field]
        if self.instance is not None:
            return getattr(self.instance, field)
        return None

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        self._validate_weight(attrs)
        self._validate_location(attrs)
        return attrs

    def _validate_weight(self, attrs: dict) -> None:
        value = self._effective(attrs, "weight_value")
        unit = self._effective(attrs, "weight_unit")
        source = self._effective(attrs, "weight_source")

        if value is None:
            # An explicit non-unknown provenance without a value is a
            # contradiction; otherwise provenance is simply cleared.
            if (
                "weight_source" in attrs
                and attrs["weight_source"] not in (None, WeightSource.UNKNOWN)
            ):
                raise serializers.ValidationError(
                    {
                        "weight_source": "A weight source cannot be set "
                        "without a weight_value."
                    }
                )
            attrs["weight_kg"] = None
            attrs["weight_source"] = WeightSource.UNKNOWN
            attrs["weight_unit"] = ""
            return

        if not unit:
            raise serializers.ValidationError(
                {
                    "weight_unit": "weight_unit is required when "
                    "weight_value is provided."
                }
            )
        if source not in (
            WeightSource.USER_ENTERED,
            WeightSource.SCALE_MEASURED,
        ):
            raise serializers.ValidationError(
                {
                    "weight_source": "weight_source must be 'user_entered' "
                    "or 'scale_measured' when a weight is provided."
                }
            )
        factor = UNIT_TO_KG.get(str(unit))
        if factor is None:
            raise serializers.ValidationError(
                {"weight_unit": "Unsupported weight unit."}
            )
        weight_kg = (Decimal(value) * factor).quantize(Decimal("0.001"))
        if weight_kg <= 0:
            raise serializers.ValidationError(
                {"weight_value": "weight_value must be greater than zero."}
            )
        if weight_kg > MAX_WEIGHT_KG:
            raise serializers.ValidationError(
                {
                    "weight_value": "weight_value exceeds the supported "
                    f"maximum of {MAX_WEIGHT_KG} kg."
                }
            )
        attrs["weight_kg"] = weight_kg

    def _validate_location(self, attrs: dict) -> None:
        consent = bool(self._effective(attrs, "location_consent"))

        if not consent:
            # Explicit non-null coordinates without consent are rejected;
            # otherwise any stored location is cleared (revoking consent
            # removes the stored coordinates).
            explicit_lat = attrs.get("latitude")
            explicit_lng = attrs.get("longitude")
            if explicit_lat is not None or explicit_lng is not None:
                raise serializers.ValidationError(
                    {
                        "location_consent": "Location coordinates require "
                        "location_consent=true."
                    }
                )
            attrs["latitude"] = None
            attrs["longitude"] = None
            attrs["location_accuracy_m"] = None
            attrs["location_consent_at"] = None
            return

        latitude = self._effective(attrs, "latitude")
        longitude = self._effective(attrs, "longitude")
        if self.instance is None or not self.instance.location_consent:
            attrs["location_consent_at"] = timezone.now()

        if latitude is not None and not (-90 <= latitude <= 90):
            raise serializers.ValidationError(
                {"latitude": "Latitude must be between -90 and 90."}
            )
        if longitude is not None and not (-180 <= longitude <= 180):
            raise serializers.ValidationError(
                {"longitude": "Longitude must be between -180 and 180."}
            )


class WasteReportCreateSerializer(
    ProvenanceValidationMixin, serializers.ModelSerializer
):
    """Create a report with its (required) photo via multipart upload."""

    image = serializers.FileField(required=True, write_only=True)
    category = serializers.PrimaryKeyRelatedField(
        queryset=WasteCategory.objects.filter(is_supported=True),
        required=False,
        allow_null=True,
    )
    # GPS/device values arrive with far more precision than the columns
    # store; RoundedDecimalField rounds them instead of rejecting the
    # upload (see apps/core/fields.py).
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
    location_accuracy_m = RoundedDecimalField(
        max_digits=7,
        decimal_places=1,
        required=False,
        allow_null=True,
    )
    weight_value = RoundedDecimalField(
        max_digits=10,
        decimal_places=3,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = WasteReport
        fields = [
            "id",
            "category",
            "description",
            "colour",
            "condition",
            "contamination",
            "weight_value",
            "weight_unit",
            "weight_source",
            "location_consent",
            "latitude",
            "longitude",
            "location_accuracy_m",
            "image",
        ]
        read_only_fields = ["id"]

    def validate_image(self, value):
        try:
            self._validated_upload = validate_image_upload(value)
        except ImageValidationError as exc:
            # Structured detail keeps the machine-readable code.
            raise serializers.ValidationError(
                {"code": exc.code, "message": exc.message}
            )
        return value

    def create(self, validated_data: dict) -> WasteReport:
        validated_data.pop("image")  # bytes handled by the service layer
        validated_upload = self._validated_upload
        owner = self.context["request"].user
        with transaction.atomic():
            report = WasteReport.objects.create(owner=owner, **validated_data)
            store_report_image(report, validated_upload)
        return report


class WasteReportUpdateSerializer(
    ProvenanceValidationMixin, serializers.ModelSerializer
):
    """Owner edit while the report is still `submitted` (no image edit)."""

    category = serializers.PrimaryKeyRelatedField(
        queryset=WasteCategory.objects.filter(is_supported=True),
        required=False,
        allow_null=True,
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
    location_accuracy_m = RoundedDecimalField(
        max_digits=7,
        decimal_places=1,
        required=False,
        allow_null=True,
    )
    weight_value = RoundedDecimalField(
        max_digits=10,
        decimal_places=3,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = WasteReport
        fields = [
            "category",
            "description",
            "colour",
            "condition",
            "contamination",
            "weight_value",
            "weight_unit",
            "weight_source",
            "location_consent",
            "latitude",
            "longitude",
            "location_accuracy_m",
        ]


class ReportStatusSerializer(serializers.Serializer):
    """Target status for a lifecycle transition."""

    status = serializers.ChoiceField(choices=ReportStatus.choices)


# ---------------------------------------------------------------------------
# Waste submissions for FAISS recommendation (spec section 5, 2026-11-20)
# ---------------------------------------------------------------------------


class WasteSubmissionSerializer(serializers.ModelSerializer):
    """Read representation: composition, provenance and location."""

    total_kg = serializers.SerializerMethodField()
    created_by_email = serializers.SerializerMethodField()

    class Meta:
        model = WasteSubmission
        fields = [
            "id",
            "code",
            "created_by",
            "created_by_email",
            *[f"{slug}_kg" for slug in PLASTIC_SLUGS],
            "total_kg",
            "contamination_percent",
            "location_text",
            "latitude",
            "longitude",
            "description",
            "image",
            "collection_required",
            "prefill_source",
            "yolo_prefill",
            "is_demo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_by_email",
            "is_demo",
            "created_at",
            "updated_at",
        ]

    def get_total_kg(self, obj) -> str:
        return str(obj.total_kg)

    def get_created_by_email(self, obj) -> str:
        return obj.created_by.email


class WasteSubmissionCreateSerializer(serializers.ModelSerializer):
    """Create a submission from corrected/entered quantities.

    ``total_kg`` is recomputed by the model on save (never client-
    supplied). ``image`` is optional. ``yolo_prefill``/
    ``prefill_source`` record honestly what a detector reported when
    one was used -- the stored quantities themselves are always the
    user-entered values (image detection does not measure mass).
    """

    image = serializers.ImageField(required=False, allow_null=True)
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
    contamination_percent = RoundedDecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        required=False,
        default=Decimal("0"),
    )

    class Meta:
        model = WasteSubmission
        fields = [
            "id",
            "code",
            *[f"{slug}_kg" for slug in PLASTIC_SLUGS],
            "contamination_percent",
            "location_text",
            "latitude",
            "longitude",
            "description",
            "image",
            "collection_required",
            "prefill_source",
            "yolo_prefill",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs: dict) -> dict:
        present = [
            slug
            for slug in PLASTIC_SLUGS
            if (attrs.get(f"{slug}_kg") or Decimal("0")) > 0
        ]
        if not present:
            raise serializers.ValidationError(
                {
                    "composition": (
                        "At least one plastic type must have a quantity "
                        "above zero."
                    )
                }
            )
        if (attrs.get("latitude") is None) != (
            attrs.get("longitude") is None
        ):
            raise serializers.ValidationError(
                {
                    "coordinates": (
                        "latitude and longitude must be given together."
                    )
                }
            )
        if attrs.get("prefill_source") == SubmissionPrefillSource.YOLO:
            if not attrs.get("yolo_prefill"):
                raise serializers.ValidationError(
                    {
                        "yolo_prefill": (
                            "prefill_source='yolo' requires the actual "
                            "detector output in yolo_prefill (no "
                            "invented predictions)."
                        )
                    }
                )
        return attrs

    def create(self, validated_data: dict) -> WasteSubmission:
        validated_data["created_by"] = self.context["request"].user
        # Demo rows are created only by the seeder, never by the API.
        validated_data.pop("is_demo", None)
        if not validated_data.get("code"):
            validated_data.pop("code", None)
        try:
            return WasteSubmission.objects.create(**validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict
                if hasattr(exc, "message_dict")
                else exc.messages
            ) from exc
