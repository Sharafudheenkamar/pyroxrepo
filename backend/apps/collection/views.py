"""Collection and route endpoints (Phase 8).

Visibility / IDOR rules (backend-enforced):

* Citizens see only THEIR OWN requests (detail of someone else's
  request is 404, not 403 -- existence is not leaked).
* Collectors/plant-managers/administrators see every request (needed
  for operations).
* Dispatcher actions (assign, cluster, plan, reorder) require the
  administrator or plant_manager role -- 403 otherwise.
* Citizens may only cancel their OWN request while still `requested`;
  collectors may only progress requests they are ACTIVELY assigned to.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User

from .clustering import ClusteringUnavailable, run_clustering
from .models import (
    ClusteringRun,
    CollectionRequest,
    CollectionRequestStatus,
    Route,
    StatusEvent,
    Vehicle,
)
from .routing import plan_route, reorder_route
from .serializers import (
    AssignSerializer,
    AssignTargetSerializer,
    ClusteringRunSerializer,
    CollectionRequestCreateSerializer,
    CollectionRequestSerializer,
    PlantActionSerializer,
    RoutePlanSerializer,
    RouteReorderSerializer,
    RouteSerializer,
    StatusEventSerializer,
    TransitionSerializer,
    VehicleSerializer,
)
from .services import (
    COLLECTOR_TRANSITIONS,
    assign_request,
    maybe_complete_route,
)


def _is_dispatcher(user) -> bool:
    return bool(
        user and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    )


def _dispatcher_or_403(user) -> None:
    if not _is_dispatcher(user):
        raise PermissionDenied(
            "Dispatcher role required (administrator or plant_manager)."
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


class ServiceUnavailable(APIException):
    """503 with an already-normalized PyroX error body."""

    status_code = 503
    default_code = "service_unavailable"
    default_detail = {
        "code": "service_unavailable",
        "message": "The requested service is unavailable right now.",
    }


def permitted_requests(user) -> QuerySet:
    qs = CollectionRequest.objects.select_related(
        "requested_by", "batch"
    ).prefetch_related("assignments__collector")
    if user.is_administrator or user.is_collector or user.is_plant_manager:
        return qs
    return qs.filter(requested_by=user)


class CollectionRequestListCreateView(generics.ListCreateAPIView):
    """GET list (own for citizens, all for staff) / POST create."""

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CollectionRequestCreateSerializer
        return CollectionRequestSerializer

    def get_queryset(self) -> QuerySet:
        qs = permitted_requests(self.request.user)
        request_status = self.request.query_params.get("status")
        if request_status:
            if request_status not in CollectionRequestStatus.values:
                raise ValidationError(
                    {"status": {"code": "invalid",
                                "message": "Unknown status filter."}}
                )
            qs = qs.filter(status=request_status)
        priority = self.request.query_params.get("priority")
        if priority:
            qs = qs.filter(priority=priority)
        if self.request.query_params.get("mine") in {"1", "true"}:
            # Requests where the caller holds the ACTIVE assignment
            # (collector task list).
            qs = qs.filter(
                assignments__active=True,
                assignments__collector=self.request.user,
            ).distinct()
        return qs

    def perform_create(self, serializer):
        instance = serializer.save(requested_by=self.request.user)
        StatusEvent.objects.create(
            request=instance,
            from_status=None,
            to_status=instance.status,
            actor=self.request.user,
            note="request created",
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        detail = CollectionRequestSerializer(
            serializer.instance, context={"request": request}
        )
        return Response(detail.data, status=status.HTTP_201_CREATED)


class CollectionRequestDetailView(generics.RetrieveAPIView):
    """GET detail (scoped: other users' requests are 404)."""

    serializer_class = CollectionRequestSerializer

    def get_object(self) -> CollectionRequest:
        obj = get_object_or_404(
            permitted_requests(self.request.user), pk=self.kwargs["pk"]
        )
        return obj


class CollectionRequestStatusEventsView(generics.ListAPIView):
    """GET /collection-requests/{id}/events/ -- immutable timeline."""

    serializer_class = StatusEventSerializer

    def get_queryset(self):
        get_object_or_404(
            permitted_requests(self.request.user), pk=self.kwargs["pk"]
        )
        return StatusEvent.objects.filter(
            request_id=self.kwargs["pk"]
        ).select_related("actor")


class CollectionRequestTransitionView(APIView):
    """POST /collection-requests/{id}/transition/ -- state machine.

    Role rules (all backend-enforced):
    * owner may cancel OWN request only while `requested`;
    * collector may move `assigned -> in_progress -> completed` only on
      a request they are ACTIVELY assigned to;
    * dispatcher (administrator/plant_manager) may apply any legal
      transition.
    Illegal transitions are 400 with `details.to_status.{code,message}`.
    """

    def post(self, request, pk: int):
        collection_request = get_object_or_404(
            permitted_requests(request.user), pk=pk
        )
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = serializer.validated_data["to_status"]
        note = serializer.validated_data.get("note", "")
        user = request.user

        if _is_dispatcher(user):
            pass  # any legal transition
        elif user.id == collection_request.requested_by_id:
            # Owner: cancel own request, only while still `requested`.
            if not (
                target == CollectionRequestStatus.CANCELLED
                and collection_request.status
                == CollectionRequestStatus.REQUESTED
            ):
                raise PermissionDenied(
                    "Owners may only cancel their own request while it "
                    "is still 'requested'."
                )
        elif user.is_collector:
            active = collection_request.assignments.filter(
                active=True, collector=user
            ).exists()
            if not active:
                raise PermissionDenied(
                    "Collectors may only progress requests they are "
                    "actively assigned to."
                )
            if (
                collection_request.status,
                target,
            ) not in COLLECTOR_TRANSITIONS:
                raise PermissionDenied(
                    "Collectors may only move a request from 'assigned' "
                    "to 'in_progress' or 'in_progress' to 'completed'."
                )
        else:
            raise PermissionDenied("Transition not permitted for your role.")

        try:
            collection_request.transition_to(
                target, actor=user, note=note
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc

        # A fully-collected route derives its completion honestly.
        for route in Route.objects.filter(
            stops__request=collection_request,
            status=Route.Status.PLANNED,
        ).distinct():
            maybe_complete_route(route)

        detail = CollectionRequestSerializer(
            collection_request, context={"request": request}
        )
        return Response(detail.data)


class CollectionRequestPlantActionView(APIView):
    """POST /collection-requests/{id}/plant-action/ (spec section 7).

    The selected plant (via plant_manager/admin staff sessions) may
    ACCEPT, REJECT, SCHEDULE or COMPLETE its linked request. Requires
    the request to carry a ``plant``; every move runs through the same
    state machine and appends its own immutable StatusEvent.

    Demo plants (``is_demo_request=True``) perform no external action:
    the response carries an explicit academic-demonstration notice.
    """

    #: action -> target status (complete is handled specially below).
    ACTION_TARGET = {
        "accept": CollectionRequestStatus.ACCEPTED,
        "reject": CollectionRequestStatus.REJECTED,
        "schedule": CollectionRequestStatus.SCHEDULED,
        "complete": CollectionRequestStatus.COMPLETED,
    }

    def post(self, request, pk: int):
        _dispatcher_or_403(request.user)
        collection_request = get_object_or_404(
            permitted_requests(request.user), pk=pk
        )
        serializer = PlantActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        note = serializer.validated_data.get("note", "")

        if collection_request.plant_id is None:
            raise ValidationError(
                {
                    "plant": {
                        "code": "no_plant_linked",
                        "message": (
                            "This request has no selected plant -- use "
                            "the normal transition endpoint."
                        ),
                    }
                }
            )

        target = self.ACTION_TARGET[action]
        try:
            if (
                action == "complete"
                and collection_request.status
                == CollectionRequestStatus.ASSIGNED
            ):
                # Physical collection: assigned -> in_progress ->
                # completed, two audited transitions.
                collection_request.transition_to(
                    CollectionRequestStatus.IN_PROGRESS,
                    actor=request.user,
                    note=f"plant action: start collection. {note}".strip(),
                )
            collection_request.transition_to(
                target,
                actor=request.user,
                note=f"plant action: {action}. {note}".strip(),
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc

        for route in Route.objects.filter(
            stops__request=collection_request,
            status=Route.Status.PLANNED,
        ).distinct():
            maybe_complete_route(route)

        detail = CollectionRequestSerializer(
            collection_request, context={"request": request}
        )
        payload = detail.data
        payload["demo_notice"] = (
            "Academic demonstration: this request targets a DEMO plant "
            "-- no real collection commitment or external notification "
            "is made."
            if collection_request.is_demo_request
            else None
        )
        return Response(payload)


class CollectionRequestAssignView(APIView):
    """POST /collection-requests/{id}/assign/ -- dispatcher only.

    Reassignment deactivates the previous active row (history kept)
    and appends a new one; requested/scheduled moves to `assigned`.
    """

    def post(self, request, pk: int):
        _dispatcher_or_403(request.user)
        collection_request = get_object_or_404(
            permitted_requests(request.user), pk=pk
        )
        if collection_request.status in {
            CollectionRequestStatus.COMPLETED,
            CollectionRequestStatus.CANCELLED,
        }:
            raise ValidationError(
                {
                    "status": {
                        "code": "terminal",
                        "message": "A terminal request cannot be assigned.",
                    }
                }
            )
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        collector = get_object_or_404(
            User, pk=serializer.validated_data["collector_id"]
        )
        if not collector.is_collector:
            raise ValidationError(
                {
                    "collector_id": {
                        "code": "not_a_collector",
                        "message": "Target user is not a collector.",
                    }
                }
            )
        try:
            assign_request(
                collection_request, collector, actor=request.user
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        detail = CollectionRequestSerializer(
            collection_request, context={"request": request}
        )
        return Response(detail.data)


class VehicleListCreateView(generics.ListCreateAPIView):
    """GET vehicles / POST vehicle (dispatcher only)."""

    serializer_class = VehicleSerializer

    def get_queryset(self) -> QuerySet:
        qs = Vehicle.objects.all()
        if self.request.query_params.get("active") == "1":
            qs = qs.filter(active=True)
        return qs

    def create(self, request, *args, **kwargs):
        _dispatcher_or_403(request.user)
        return super().create(request, *args, **kwargs)


class CollectorListView(generics.ListAPIView):
    """GET /collectors/ -- collector directory (assign UI)."""

    serializer_class = AssignTargetSerializer

    def get_queryset(self) -> QuerySet:
        return User.objects.filter(role=User.Role.COLLECTOR).order_by(
            "email"
        )


class ClusteringRunListCreateView(generics.ListCreateAPIView):
    """GET runs / POST run a new DBSCAN clustering (dispatcher only).

    Honest failure: missing scikit-learn -> 503 `service_unavailable`
    (never a fabricated clustering).
    """

    serializer_class = ClusteringRunSerializer

    def get_queryset(self) -> QuerySet:
        user = self.request.user
        if not (
            user.is_administrator or user.is_collector or user.is_plant_manager
        ):
            # Batch centroids reveal other people's pickup areas.
            raise PermissionDenied(
                "Clustering runs are visible to operational roles only."
            )
        return ClusteringRun.objects.prefetch_related(
            "batches__requests"
        ).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        _dispatcher_or_403(request.user)
        eps_m = request.data.get("eps_m")
        min_samples = request.data.get("min_samples")
        try:
            eps_m = float(eps_m) if eps_m is not None else None
        except (TypeError, ValueError):
            raise ValidationError(
                {"eps_m": {"code": "invalid", "message": "Must be a number."}}
            )
        try:
            min_samples = (
                int(min_samples) if min_samples is not None else None
            )
        except (TypeError, ValueError):
            raise ValidationError(
                {
                    "min_samples": {
                        "code": "invalid",
                        "message": "Must be an integer.",
                    }
                }
            )
        try:
            run = run_clustering(
                eps_m=eps_m,
                min_samples=min_samples,
                created_by=request.user,
            )
        except ValueError as exc:
            raise ValidationError(
                {"parameters": {"code": "invalid", "message": str(exc)}}
            ) from exc
        except ClusteringUnavailable as exc:
            raise ServiceUnavailable(str(exc)) from exc
        serializer = ClusteringRunSerializer(run)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class RouteListCreateView(generics.ListCreateAPIView):
    """GET routes (own for collectors, all for dispatcher) / POST plan.

    POST body: `{collector_id, service_date, vehicle_id?, request_ids?}`.
    With no `request_ids` the planner takes every routable request not
    already on a planned route.
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return RoutePlanSerializer
        return RouteSerializer

    def get_queryset(self) -> QuerySet:
        qs = Route.objects.select_related(
            "collector", "vehicle"
        ).prefetch_related(
            "stops__request",
            "audit_events__actor",
        )
        user = self.request.user
        if not _is_dispatcher(user):
            # Collectors see only their own routes; other roles see
            # nothing they are not dispatcher over.
            qs = qs.filter(collector=user)
        route_status = self.request.query_params.get("status")
        if route_status:
            qs = qs.filter(status=route_status)
        service_date = self.request.query_params.get("service_date")
        if service_date:
            qs = qs.filter(service_date=service_date)
        return qs

    def create(self, request, *args, **kwargs):
        _dispatcher_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        collector = get_object_or_404(User, pk=data["collector_id"])
        if not collector.is_collector:
            raise ValidationError(
                {
                    "collector_id": {
                        "code": "not_a_collector",
                        "message": "Routes can only be planned for "
                        "collectors.",
                    }
                }
            )
        vehicle = None
        if data.get("vehicle_id"):
            vehicle = get_object_or_404(Vehicle, pk=data["vehicle_id"])
        try:
            route = plan_route(
                collector=collector,
                service_date=data["service_date"],
                created_by=request.user,
                vehicle=vehicle,
                request_ids=data.get("request_ids"),
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        route = (
            Route.objects.select_related("collector", "vehicle")
            .prefetch_related("stops__request", "audit_events__actor")
            .get(pk=route.pk)
        )
        detail = RouteSerializer(route, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


class RouteDetailView(generics.RetrieveAPIView):
    """GET /routes/{id}/ -- dispatcher or the owning collector."""

    serializer_class = RouteSerializer

    def get_object(self) -> Route:
        qs = Route.objects.select_related(
            "collector", "vehicle"
        ).prefetch_related("stops__request", "audit_events__actor")
        route = get_object_or_404(qs, pk=self.kwargs["pk"])
        user = self.request.user
        if not _is_dispatcher(user) and route.collector_id != user.id:
            raise NotFound()  # do not leak route existence
        return route


class RouteOverrideView(APIView):
    """POST /routes/{id}/override/ -- manual reorder (dispatcher only).

    Recomputes all derived geometry from the route's own assumptions
    and appends an immutable RouteAuditEvent with before/after.
    """

    def post(self, request, pk: int):
        _dispatcher_or_403(request.user)
        route = get_object_or_404(
            Route.objects.select_related("collector", "vehicle"),
            pk=pk,
        )
        serializer = RouteReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            route = reorder_route(
                route,
                serializer.validated_data["stop_request_ids"],
                actor=request.user,
                note=serializer.validated_data.get("note", ""),
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        route = (
            Route.objects.select_related("collector", "vehicle")
            .prefetch_related("stops__request", "audit_events__actor")
            .get(pk=route.pk)
        )
        detail = RouteSerializer(route, context={"request": request})
        return Response(detail.data)
