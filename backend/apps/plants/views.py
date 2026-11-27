"""Plant management and recommendation endpoints (Phase 9).

Permission rules (backend-enforced):

* Reads (plants, materials, capacity history, recommendations) are
  available to any authenticated user -- material routing info is
  operational transparency, not personal data.
* Plant create/update/delete requires the **administrator** role.
* Recording a capacity snapshot requires administrator or
  plant_manager (the people who physically operate the plants).
* The recommendation endpoint validates its inputs, runs the
  documented rules filter/ranker and serves the honest method +
  FAISS assessment with every response.
* FAISS endpoints (2026-11-20): POST /plants/faiss-recommend/ is any
  authenticated user (own submission or inline composition), GET
  /plants/faiss-index/ any authenticated user, POST
  /plants/{id}/approval/ administrator only.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.waste.models import WasteCategory, WasteSubmission

from .faiss_service import (
    index_status,
    recommend,
    recommend_for_submission,
)
from .models import (
    ActualProductionRecord,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
)
from .serializers import (
    ActualProductionRecordCreateSerializer,
    ActualProductionRecordSerializer,
    CapacitySnapshotCreateSerializer,
    CapacitySnapshotSerializer,
    FaissRecommendSerializer,
    PlantAcceptedMaterialSerializer,
    PlantApprovalSerializer,
    PlantMaterialsReplaceSerializer,
    PlantSerializer,
    PlantWriteSerializer,
)
from .services import (
    parse_coordinate,
    parse_weight,
    recommend_plants,
    verify_production_record,
)


def _admin_or_403(user) -> None:
    if not (user and user.is_authenticated and user.is_administrator):
        raise PermissionDenied(
            "Administrator role required to manage plants."
        )


def _capacity_writer_or_403(user) -> None:
    if not (
        user
        and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    ):
        raise PermissionDenied(
            "Administrator or plant_manager role required to record "
            "capacity snapshots."
        )


def _api_error(exc: DjangoValidationError) -> ValidationError:
    """Django model ValidationError -> PyroX nested error contract."""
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
    return ValidationError(detail)


class PlantListCreateView(generics.ListCreateAPIView):
    """GET plants (any authenticated user) / POST plant (admin only).

    Optional filters: `operating_status=<status>`,
    `material=<category slug>` (only plants with an explicit row for
    that material).
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return PlantWriteSerializer
        return PlantSerializer

    def get_queryset(self):
        qs = Plant.objects.prefetch_related(
            "accepted_materials__category", "capacity_snapshots"
        ).order_by("name", "id")
        plant_status = self.request.query_params.get("operating_status")
        if plant_status:
            qs = qs.filter(operating_status=plant_status)
        material = self.request.query_params.get("material")
        if material:
            qs = qs.filter(accepted_materials__category__slug=material)
        return qs

    def create(self, request, *args, **kwargs):
        _admin_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plant = serializer.save()
        return Response(
            PlantSerializer(plant).data, status=status.HTTP_201_CREATED
        )


class PlantDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET plant detail (any authenticated user) / PATCH+PUT+DELETE
    (admin only)."""

    serializer_class = PlantSerializer

    def get_object(self) -> Plant:
        return get_object_or_404(
            Plant.objects.prefetch_related(
                "accepted_materials__category", "capacity_snapshots"
            ),
            pk=self.kwargs["pk"],
        )

    def update(self, request, *args, **kwargs):
        _admin_or_403(request.user)
        plant = self.get_object()
        serializer = PlantWriteSerializer(
            plant, data=request.data, partial=kwargs.get("partial", False)
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(PlantSerializer(plant).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        _admin_or_403(request.user)
        plant = self.get_object()
        plant.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlantMaterialsView(APIView):
    """GET the accepted-materials set / PUT replace the whole set
    (admin only)."""

    def get(self, request, pk: int):
        plant = get_object_or_404(Plant, pk=pk)
        rows = plant.accepted_materials.select_related("category")
        return Response(
            PlantAcceptedMaterialSerializer(rows, many=True).data
        )

    def put(self, request, pk: int):
        _admin_or_403(request.user)
        plant = get_object_or_404(Plant, pk=pk)
        serializer = PlantMaterialsReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        rows = []
        seen: set[str] = set()
        for item in serializer.validated_data["materials"]:
            category = item["category"]
            if category.slug in seen:
                raise ValidationError(
                    {
                        "materials": {
                            "code": "duplicate_category",
                            "message": (
                                f"Category '{category.slug}' appears "
                                "more than once."
                            ),
                        }
                    }
                )
            seen.add(category.slug)
            rows.append(
                PlantAcceptedMaterial(
                    plant=plant,
                    category=category,
                    is_accepted=item.get("is_accepted", True),
                    notes=item.get("notes", ""),
                )
            )
        # Replace-all keeps the set exactly as submitted (unique
        # constraint on plant+category would reject an append).
        plant.accepted_materials.all().delete()
        PlantAcceptedMaterial.objects.bulk_create(rows)
        fresh = plant.accepted_materials.select_related("category")
        return Response(
            PlantAcceptedMaterialSerializer(fresh, many=True).data
        )


class CapacitySnapshotListCreateView(generics.ListCreateAPIView):
    """GET capacity history (any authenticated user) / POST record a
    snapshot (administrator or plant_manager)."""

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CapacitySnapshotCreateSerializer
        return CapacitySnapshotSerializer

    def get_queryset(self):
        get_object_or_404(Plant, pk=self.kwargs["pk"])
        return CapacitySnapshot.objects.filter(
            plant_id=self.kwargs["pk"]
        ).select_related("recorded_by")

    def create(self, request, *args, **kwargs):
        _capacity_writer_or_403(request.user)
        get_object_or_404(Plant, pk=self.kwargs["pk"])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            # Model-level invariant (available <= total) raises a
            # Django ValidationError -- map it to the API contract.
            instance = serializer.save(
                plant_id=self.kwargs["pk"], recorded_by=request.user
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            CapacitySnapshotSerializer(instance).data,
            status=status.HTTP_201_CREATED,
        )


class PlantRecommendView(APIView):
    """GET /plants/recommend/?material=<slug>&latitude=&longitude=
    &weight_kg= -- explainable rules-based recommendation.

    Filters (compatibility + availability) run BEFORE distance
    ranking; the response always includes the method, the stage list,
    the honest FAISS assessment, ranked results with reasons and
    excluded plants with reasons.
    """

    def get(self, request):
        material_slug = request.query_params.get("material", "")
        if not material_slug:
            raise ValidationError(
                {
                    "material": {
                        "code": "required",
                        "message": (
                            "A material category slug is required "
                            "(?material=pet)."
                        ),
                    }
                }
            )
        material = WasteCategory.objects.filter(slug=material_slug).first()
        if material is None:
            raise ValidationError(
                {
                    "material": {
                        "code": "unknown",
                        "message": (
                            f"Unknown material category '{material_slug}'."
                        ),
                    }
                }
            )

        try:
            latitude = parse_coordinate(
                request.query_params.get("latitude"), kind="latitude"
            )
            longitude = parse_coordinate(
                request.query_params.get("longitude"), kind="longitude"
            )
            weight_kg = parse_weight(request.query_params.get("weight_kg"))
        except ValueError as exc:
            field = str(exc).split(" ")[0]
            raise ValidationError(
                {
                    field: {
                        "code": "invalid",
                        "message": str(exc),
                    }
                }
            ) from exc

        if (latitude is None) != (longitude is None):
            raise ValidationError(
                {
                    "latitude": {
                        "code": "origin_pair_required",
                        "message": (
                            "latitude and longitude must be supplied "
                            "together (or omitted together)."
                        ),
                    }
                }
            )

        result = recommend_plants(
            material=material,
            latitude=latitude,
            longitude=longitude,
            weight_kg=weight_kg,
        )
        return Response(result)


# ---------------------------------------------------------------------------
# FAISS recommendation endpoints (spec sections 6/9/11, 2026-11-20)
# ---------------------------------------------------------------------------
class PlantFaissRecommendView(APIView):
    """POST /plants/faiss-recommend/ -- the full 6-step FAISS trace.

    Body: either ``{"submission": <id>}`` (stored submission) or an
    inline ``{"composition": {"hdpe": 100, ...}, ...}`` payload.
    Returns the real waste vector, index state, eligibility filtering
    with reasons, raw FAISS L2 distances and the ranked top-3 with
    explanations (or an honest no-match message).
    """

    def post(self, request):
        serializer = FaissRecommendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data.get("submission") is not None:
            submission = get_object_or_404(
                WasteSubmission.objects.select_related("created_by"),
                pk=data["submission"],
            )
            # IDOR guard: own submission or staff only (404, no leak).
            staff = (
                request.user.is_administrator
                or request.user.is_collector
                or request.user.is_plant_manager
            )
            if submission.created_by_id != request.user.id and not staff:
                raise NotFound("Submission not found.")
            trace = recommend_for_submission(
                submission, top_n=data["top_n"]
            )
            return Response(trace)

        composition: dict = data["_composition"]
        total = sum(composition.values(), Decimal("0"))
        trace = recommend(
            composition=composition,
            total_kg=total,
            contamination_percent=data["contamination_percent"],
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            location_text=data.get("location_text", ""),
            collection_required=data["collection_required"],
            top_n=data["top_n"],
        )
        return Response(trace)


class PlantFaissIndexView(APIView):
    """GET /plants/faiss-index/ -- FAISS indexing status (spec 9)."""

    def get(self, request):
        return Response(index_status())


class PlantApprovalView(APIView):
    """POST /plants/{id}/approval/ -- admin approve/reject (spec 9).

    Only approved plants enter the FAISS index; approval changes are
    picked up by the content-hash rebuild on the next search.
    """

    def post(self, request, pk: int):
        _admin_or_403(request.user)
        plant = get_object_or_404(Plant, pk=pk)
        serializer = PlantApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plant.approval_status = serializer.validated_data["approval_status"]
        plant.save(update_fields=["approval_status", "updated_at"])
        payload = PlantSerializer(plant).data
        payload["note"] = serializer.validated_data.get("note", "")
        return Response(payload)


# ==========================================================================
# Phase 10: ACTUAL production records + verification
# ==========================================================================
def _production_writer_or_403(user) -> None:
    if not (
        user
        and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    ):
        raise PermissionDenied(
            "Administrator or plant_manager role required to record "
            "actual production."
        )


class ActualProductionRecordListCreateView(generics.ListCreateAPIView):
    """GET actual production (any authenticated) / POST (admin or
    plant_manager, backend-enforced).

    Optional filters: ``plant=<id>``, ``verified=true|false``,
    ``produced_from=YYYY-MM-DD``, ``produced_to=YYYY-MM-DD``.
    ``prediction`` may link the row to a fuel prediction so
    predicted-vs-actual comparison works; the link never overwrites
    either side.
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ActualProductionRecordCreateSerializer
        return ActualProductionRecordSerializer

    def get_queryset(self):
        qs = ActualProductionRecord.objects.select_related(
            "plant", "recorded_by", "verified_by", "prediction"
        )
        plant = self.request.query_params.get("plant")
        if plant and plant.isdigit():
            qs = qs.filter(plant_id=int(plant))
        verified = self.request.query_params.get("verified")
        if verified is not None:
            qs = qs.filter(verified=verified.lower() in ("true", "1", "yes"))
        produced_from = self.request.query_params.get("produced_from")
        if produced_from:
            qs = qs.filter(produced_at__gte=produced_from)
        produced_to = self.request.query_params.get("produced_to")
        if produced_to:
            qs = qs.filter(produced_at__lte=produced_to)
        return qs

    def create(self, request, *args, **kwargs):
        _production_writer_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            record = serializer.save(
                recorded_by=request.user,
                provenance=serializer.validated_data.get(
                    "provenance", "user_entered"
                ),
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            ActualProductionRecordSerializer(record).data,
            status=status.HTTP_201_CREATED,
        )


class ActualProductionRecordVerifyView(APIView):
    """POST /plants/production/{id}/verify/ -- ADMIN only.

    Verification is what allows a record to feed verified carbon
    savings and issuable credit estimates; it is idempotent (an
    already-verified record is returned unchanged).
    """

    def post(self, request, pk: int):
        _admin_or_403(request.user)
        record = get_object_or_404(ActualProductionRecord, pk=pk)
        try:
            record = verify_production_record(record, verifier=request.user)
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            {
                "record": ActualProductionRecordSerializer(record).data,
                "verified": record.verified,
                "verified_at": (
                    record.verified_at.isoformat()
                    if record.verified_at else None
                ),
            }
        )
