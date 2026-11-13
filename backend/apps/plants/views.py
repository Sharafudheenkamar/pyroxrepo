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
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.waste.models import WasteCategory

from .models import CapacitySnapshot, Plant, PlantAcceptedMaterial
from .serializers import (
    CapacitySnapshotCreateSerializer,
    CapacitySnapshotSerializer,
    PlantAcceptedMaterialSerializer,
    PlantMaterialsReplaceSerializer,
    PlantSerializer,
    PlantWriteSerializer,
)
from .services import (
    parse_coordinate,
    parse_weight,
    recommend_plants,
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
