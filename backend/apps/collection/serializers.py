"""Collection/route serializers (Phase 8).

Read serializers expose exactly what the Flutter app renders, always
including provenance flags (`estimated_weight_kg` is a USER-ENTERED
estimate, `location_consent` gates coordinates) and the honest route
fields (`feasible`, `violations`, `assumptions`).
"""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.accounts.models import User
from apps.core.fields import RoundedDecimalField
from apps.plants.models import Plant
from apps.waste.models import WasteSubmission

from .models import (
    Assignment,
    Batch,
    ClusteringRun,
    CollectionRequest,
    CollectionRequestStatus,
    Route,
    RouteAuditEvent,
    RouteStop,
    StatusEvent,
    Vehicle,
)


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = [
            "id",
            "plate_number",
            "nickname",
            "capacity_kg",
            "active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class StatusEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = StatusEvent
        fields = [
            "id",
            "from_status",
            "to_status",
            "actor",
            "actor_name",
            "note",
            "created_at",
        ]

    def get_actor_name(self, obj) -> str:
        return obj.actor.get_full_name() or obj.actor.email


class AssignmentSerializer(serializers.ModelSerializer):
    collector_name = serializers.SerializerMethodField()

    class Meta:
        model = Assignment
        fields = [
            "id",
            "request",
            "collector",
            "collector_name",
            "assigned_by",
            "active",
            "created_at",
        ]

    def get_collector_name(self, obj) -> str:
        return obj.collector.get_full_name() or obj.collector.email


class CollectionRequestSerializer(serializers.ModelSerializer):
    """Read model: includes derived `has_location`/`routable` flags and
    the active assignment (never exposes anything the caller could not
    already see via the list scope)."""

    has_location = serializers.BooleanField(read_only=True)
    routable = serializers.BooleanField(read_only=True)
    estimated_weight_provenance = serializers.SerializerMethodField()
    active_collector = serializers.SerializerMethodField()
    plant_name = serializers.SerializerMethodField()
    submission_code = serializers.SerializerMethodField()

    class Meta:
        model = CollectionRequest
        fields = [
            "id",
            "requested_by",
            "waste_report",
            "plant",
            "plant_name",
            "submission",
            "submission_code",
            "is_demo_request",
            "note",
            "priority",
            "status",
            "location_consent",
            "latitude",
            "longitude",
            "location_accuracy_m",
            "earliest_at",
            "latest_at",
            "estimated_weight_kg",
            "estimated_weight_provenance",
            "batch",
            "has_location",
            "routable",
            "active_collector",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "requested_by",
            "status",
            "batch",
            "plant",
            "submission",
            "is_demo_request",
            "created_at",
            "updated_at",
        ]

    def get_estimated_weight_provenance(self, obj) -> str | None:
        return "user_entered_estimate" if obj.estimated_weight_kg else None

    def get_plant_name(self, obj) -> str | None:
        return obj.plant.name if obj.plant_id else None

    def get_submission_code(self, obj) -> str | None:
        if obj.submission_id is None:
            return None
        return obj.submission.code or str(obj.submission_id)

    def get_active_collector(self, obj) -> dict | None:
        assignment = (
            obj.assignments.select_related("collector")
            .filter(active=True)
            .first()
        )
        if assignment is None:
            return None
        return {
            "id": assignment.collector_id,
            "name": assignment.collector.get_full_name()
            or assignment.collector.email,
        }


class CollectionRequestCreateSerializer(serializers.ModelSerializer):
    """Create: coordinates REQUIRE `location_consent` (model `clean()`
    enforces the rule; DRF runs it via `validate`).

    The numeric fields are declared explicitly as ``RoundedDecimalField``
    so high-precision GPS/keyboard input (e.g. 12-decimal coordinates)
    is ROUNDED to the column precision instead of failing the request
    with "no more than 6 decimal places" (apps/core/fields.py). Range and
    minimum-value checks are preserved. Model-validator equivalents are
    attached so validation is not weakened versus the generated fields.
    """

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
        max_digits=8,
        decimal_places=1,
        required=False,
        allow_null=True,
    )
    estimated_weight_kg = RoundedDecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    # Spec section 7 (2026-11-20): link the request to the plant chosen
    # from the FAISS recommendation and to the waste submission.
    plant = serializers.PrimaryKeyRelatedField(
        queryset=Plant.objects.all(),
        required=False,
        allow_null=True,
    )
    submission = serializers.PrimaryKeyRelatedField(
        queryset=WasteSubmission.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = CollectionRequest
        fields = [
            "id",
            "waste_report",
            "plant",
            "submission",
            "note",
            "priority",
            "location_consent",
            "latitude",
            "longitude",
            "location_accuracy_m",
            "earliest_at",
            "latest_at",
            "estimated_weight_kg",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        if attrs.get("note") is None:
            attrs["note"] = ""  # TextField has no model-level default
        instance = CollectionRequest(**attrs)
        instance.requested_by = self.context["request"].user
        # A linked report must belong to the requester (IDOR guard).
        report = attrs.get("waste_report")
        if report is not None and report.owner_id != instance.requested_by.id:
            raise DRFValidationError(
                {
                    "waste_report": {
                        "code": "not_owner",
                        "message": "You may only link your own report.",
                    }
                }
            )
        submission = attrs.get("submission")
        if submission is not None:
            staff = (
                instance.requested_by.is_administrator
                or instance.requested_by.is_collector
                or instance.requested_by.is_plant_manager
            )
            if submission.created_by_id != instance.requested_by.id and not staff:
                raise DRFValidationError(
                    {
                        "submission": {
                            "code": "not_owner",
                            "message": (
                                "You may only link your own submission."
                            ),
                        }
                    }
                )
            # Duplicate prevention (spec section 7): one live request
            # per submission; rejected/cancelled attempts may be retried
            # on another plant.
            live = CollectionRequest.objects.filter(
                submission=submission
            ).exclude(
                status__in=[
                    CollectionRequestStatus.REJECTED,
                    CollectionRequestStatus.CANCELLED,
                ]
            )
            if live.exists():
                raise DRFValidationError(
                    {
                        "submission": {
                            "code": "duplicate_request",
                            "message": (
                                "A collection request already exists for "
                                f"this submission (request #{live.first().pk}, "
                                f"status '{live.first().status}'). Rejected "
                                "or cancelled requests may be retried."
                            ),
                        }
                    }
                )
            # Convenience defaults sourced FROM the submission (its
            # quantities are user-entered; the weight stays an estimate).
            if attrs.get("estimated_weight_kg") is None:
                attrs["estimated_weight_kg"] = submission.total_kg
                instance.estimated_weight_kg = submission.total_kg
            if (
                attrs.get("latitude") is None
                and submission.latitude is not None
                and submission.longitude is not None
            ):
                # The submission coordinates exist precisely for
                # collection; linking them carries consent implicitly
                # (the same user entered them for pickup).
                attrs["latitude"] = submission.latitude
                attrs["longitude"] = submission.longitude
                attrs["location_consent"] = True
                instance.latitude = submission.latitude
                instance.longitude = submission.longitude
                instance.location_consent = True
            plant = attrs.get("plant")
            attrs["is_demo_request"] = bool(plant and plant.is_demo)
            instance.is_demo_request = attrs["is_demo_request"]
        try:
            # Enforces the consent/range rules from the model layer so
            # the API and the admin backstop share ONE rule set.
            instance.full_clean()
        except DjangoValidationError as exc:
            if hasattr(exc, "error_dict"):
                detail = {
                    field: {
                        "code": errors[0].code or "invalid",
                        "message": errors[0].messages[0],
                    }
                    for field, errors in exc.error_dict.items()
                }
            else:
                detail = {
                    "non_field_errors": {
                        "code": "invalid",
                        "message": exc.messages[0],
                    }
                }
            raise DRFValidationError(detail) from exc
        return attrs


class TransitionSerializer(serializers.Serializer):
    to_status = serializers.ChoiceField(
        choices=CollectionRequestStatus.choices
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")


class PlantActionSerializer(serializers.Serializer):
    """Plant-side action on a linked request (spec section 7).

    Maps onto the state machine: accept -> ``accepted``, reject ->
    ``rejected``, schedule -> ``scheduled``, complete -> ``completed``
    (via ``in_progress`` when needed; both transitions append their own
    immutable StatusEvent).
    """

    action = serializers.ChoiceField(
        choices=["accept", "reject", "schedule", "complete"]
    )
    note = serializers.CharField(
        required=False, allow_blank=True, default=""
    )


class AssignSerializer(serializers.Serializer):
    collector_id = serializers.IntegerField()


class ClusteringRunSerializer(serializers.ModelSerializer):
    batches = serializers.SerializerMethodField()

    class Meta:
        model = ClusteringRun
        fields = [
            "id",
            "algorithm",
            "eps_m",
            "min_samples",
            "earth_radius_m",
            "eligible_count",
            "excluded_no_location",
            "batch_count",
            "noise_count",
            "batches",
            "created_at",
        ]

    def get_batches(self, obj) -> list[dict]:
        return [
            {
                "id": batch.id,
                "cluster_index": batch.cluster_index,
                "centroid_latitude": batch.centroid_latitude,
                "centroid_longitude": batch.centroid_longitude,
                "request_count": batch.request_count,
                "total_estimated_weight_kg": (
                    batch.total_estimated_weight_kg
                ),
                "requests_without_estimate": (
                    batch.requests_without_estimate
                ),
                "request_ids": list(
                    batch.requests.values_list("id", flat=True).order_by("id")
                ),
            }
            for batch in obj.batches.all().order_by("cluster_index")
        ]


class RouteStopSerializer(serializers.ModelSerializer):
    request_details = CollectionRequestSerializer(source="request", read_only=True)

    class Meta:
        model = RouteStop
        fields = [
            "id",
            "request",
            "request_details",
            "sequence",
            "distance_from_previous_m",
            "arrival_offset_s",
            "window_ok",
        ]


class RouteAuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = RouteAuditEvent
        fields = [
            "id",
            "actor",
            "actor_name",
            "action",
            "before",
            "after",
            "note",
            "created_at",
        ]

    def get_actor_name(self, obj) -> str:
        return obj.actor.get_full_name() or obj.actor.email


class RouteSerializer(serializers.ModelSerializer):
    stops = RouteStopSerializer(many=True, read_only=True)
    audit_events = RouteAuditEventSerializer(many=True, read_only=True)
    collector_name = serializers.SerializerMethodField()
    vehicle_plate = serializers.CharField(
        source="vehicle.plate_number", read_only=True, default=None
    )

    class Meta:
        model = Route
        fields = [
            "id",
            "collector",
            "collector_name",
            "vehicle",
            "vehicle_plate",
            "service_date",
            "solver",
            "status",
            "total_distance_m",
            "travel_time_s",
            "service_time_s",
            "feasible",
            "violations",
            "assumptions",
            "stops",
            "audit_events",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_collector_name(self, obj) -> str:
        return obj.collector.get_full_name() or obj.collector.email


class RoutePlanSerializer(serializers.Serializer):
    collector_id = serializers.IntegerField()
    service_date = serializers.DateField()
    vehicle_id = serializers.IntegerField(required=False, allow_null=True)
    request_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_null=True,
    )


class RouteReorderSerializer(serializers.Serializer):
    stop_request_ids = serializers.ListField(
        child=serializers.IntegerField(), allow_empty=False
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")


class AssignTargetSerializer(serializers.ModelSerializer):
    """Minimal collector directory for the assign UI."""

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "role"]
