"""Conventional route baseline (MASTER_PROMPT section 5.11).

This module implements a DOCUMENTED heuristic baseline -- nearest
neighbour over great-circle (haversine) distances with a deterministic
tie-break. It is explicitly NOT GNN/DRL optimisation, and every derived
number (distance, travel time, arrival offsets) is recomputed from the
assumptions recorded on the route itself, so a manual override can
never leave stale geometry behind.

Constraint handling is honest:

* capacity is checked against the vehicle using USER-ENTERED weight
  ESTIMATES (requests without an estimate are counted, not guessed);
* time windows are checked against a rule-derived timeline built from
  the configured average speed, per-stop service time and start hour;
* every violation found is persisted in ``Route.violations`` and the
  route is flagged ``feasible=False`` -- violations are reported, not
  hidden or "repaired" silently.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .clustering import haversine_m
from .models import (
    CollectionRequest,
    Priority,
    Route,
    RouteAuditEvent,
    RouteStop,
)

#: Lower rank = higher urgency (seed of the route and NN tie-break).
PRIORITY_RANK: dict[str, int] = {
    Priority.URGENT: 0,
    Priority.HIGH: 1,
    Priority.NORMAL: 2,
    Priority.LOW: 3,
}

_M_PER_S_PER_KMH = 1000.0 / 3600.0


def _quantize(value: float, places: str = "0.1") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _rank(request: CollectionRequest) -> tuple[int, int, int]:
    """Deterministic seed/tie-break: priority, then age, then id."""
    return (
        PRIORITY_RANK.get(request.priority, 99),
        int(request.created_at.timestamp()) if request.created_at else 0,
        request.pk or 0,
    )


@dataclass(frozen=True)
class _Leg:
    distance_m: float
    arrival_offset_s: int
    window_ok: bool


def _timeline(
    points: list[CollectionRequest],
    origin: tuple[float, float],
    *,
    service_date,
    speed_kmh: float,
    service_seconds: int,
    start_hour: int,
) -> list[_Leg]:
    """Rule-derived timeline for one ordered stop list.

    ``origin`` is the recorded start point (see route assumptions);
    an arrival is ``start + travel + waiting-for-window + service``.
    A stop is a time-window violation when service can only BEGIN
    after ``latest_at`` (waiting for ``earliest_at`` is normal
    operations, not a violation).
    """
    start = timezone.make_aware(
        datetime.combine(service_date, time(hour=start_hour)),
        timezone.get_current_timezone(),
    )
    t = 0.0
    prev_lat, prev_lon = origin
    legs: list[_Leg] = []
    for point in points:
        lat, lon = float(point.latitude), float(point.longitude)
        distance = haversine_m(prev_lat, prev_lon, lat, lon)
        t += distance / (speed_kmh * _M_PER_S_PER_KMH)
        arrival = start + timedelta(seconds=t)
        if point.earliest_at and arrival < point.earliest_at:
            t += (point.earliest_at - arrival).total_seconds()
            arrival = start + timedelta(seconds=t)
        window_ok = not (point.latest_at and arrival > point.latest_at)
        legs.append(_Leg(distance, int(round(t)), window_ok))
        t += service_seconds
        prev_lat, prev_lon = lat, lon
    return legs


def _travel_time_s(legs: list[_Leg], speed_kmh: float) -> int:
    """Pure travel seconds (waiting time excluded -- waiting is an
    artefact of the timeline, not driving)."""
    metres = sum(leg.distance_m for leg in legs)
    return int(round(metres / (speed_kmh * _M_PER_S_PER_KMH)))


def _violations(
    points: list[CollectionRequest],
    legs: list[_Leg],
    *,
    vehicle,
) -> list[dict]:
    violations: list[dict] = []
    for point, leg in zip(points, legs, strict=True):
        if not leg.window_ok:
            violations.append(
                {
                    "type": "time_window",
                    "request_id": point.pk,
                    "detail": (
                        f"Arrival at request #{point.pk} falls after its "
                        f"latest pickup time."
                    ),
                }
            )
    if vehicle is not None:
        estimates = [
            point.estimated_weight_kg
            for point in points
            if point.estimated_weight_kg is not None
        ]
        total = sum(estimates, Decimal("0"))
        if total > vehicle.capacity_kg:
            violations.append(
                {
                    "type": "capacity",
                    "request_id": None,
                    "detail": (
                        f"Estimated payload {total} kg exceeds vehicle "
                        f"{vehicle.plate_number} capacity "
                        f"{vehicle.capacity_kg} kg "
                        f"(user-entered estimates, {len(estimates)}/"
                        f"{len(points)} stops estimated)."
                    ),
                }
            )
    return violations


def _assumptions(
    *,
    origin_lat: float,
    origin_lon: float,
    origin_source: str,
    speed_kmh: float,
    service_seconds: int,
    start_hour: int,
    service_date,
    vehicle,
    stop_count: int,
    stops_without_estimate: int,
) -> dict:
    """Every input behind the derived numbers, recorded per route."""
    return {
        "solver": Route.Solver.NEAREST_NEIGHBOUR,
        "label": (
            "Conventional nearest-neighbour heuristic over haversine "
            "distances (baseline -- NOT GNN/DRL optimisation)."
        ),
        "distance_metric": "haversine (great-circle, spherical earth)",
        "origin": {
            "latitude": origin_lat,
            "longitude": origin_lon,
            "source": origin_source,
        },
        "speed_kmh": speed_kmh,
        "service_seconds_per_stop": service_seconds,
        "start_hour": start_hour,
        "service_date": str(service_date),
        "vehicle_capacity_kg": str(vehicle.capacity_kg) if vehicle else None,
        "capacity_basis": "user_entered_estimates",
        "stops": stop_count,
        "stops_without_estimate": stops_without_estimate,
        "assumption_note": (
            "Distances/times are rule-derived from the recorded "
            "assumptions above; capacity uses user-entered estimates "
            "and is not a measurement."
        ),
    }


def _plan(
    ordered: list[CollectionRequest],
    *,
    service_date,
    origin: tuple[float, float],
    origin_source: str,
    vehicle,
    speed_kmh: float,
    service_seconds: int,
    start_hour: int,
) -> tuple[list[_Leg], dict, list[dict]]:
    legs = _timeline(
        ordered,
        origin,
        service_date=service_date,
        speed_kmh=speed_kmh,
        service_seconds=service_seconds,
        start_hour=start_hour,
    )
    without_estimate = sum(
        1 for p in ordered if p.estimated_weight_kg is None
    )
    assumptions = _assumptions(
        origin_lat=origin[0],
        origin_lon=origin[1],
        origin_source=origin_source,
        speed_kmh=speed_kmh,
        service_seconds=service_seconds,
        start_hour=start_hour,
        service_date=service_date,
        vehicle=vehicle,
        stop_count=len(ordered),
        stops_without_estimate=without_estimate,
    )
    return legs, assumptions, _violations(ordered, legs, vehicle=vehicle)


def _nearest_neighbour_order(
    candidates: list[CollectionRequest],
) -> list[CollectionRequest]:
    """Seed by priority/age/id, then repeatedly take the closest
    unvisited stop (ties broken deterministically)."""
    remaining = sorted(candidates, key=_rank)
    order = [remaining.pop(0)]
    while remaining:
        current = order[-1]

        def key(point: CollectionRequest) -> tuple[float, tuple[int, int, int]]:
            return (
                haversine_m(
                    float(current.latitude),
                    float(current.longitude),
                    float(point.latitude),
                    float(point.longitude),
                ),
                _rank(point),
            )

        remaining.sort(key=key)
        order.append(remaining.pop(0))
    return order


@transaction.atomic
def plan_route(
    *,
    collector,
    service_date,
    created_by,
    vehicle=None,
    request_ids: list[int] | None = None,
) -> Route:
    """Plan a route over routable requests (haversine NN baseline).

    ``request_ids=None`` selects every routable request that is not
    already on a planned route. Explicit ids must all be routable --
    unroutable inputs are rejected, never silently dropped.
    """
    qs = (
        CollectionRequest.objects.filter(
            status__in={"scheduled", "assigned"},
            latitude__isnull=False,
            longitude__isnull=False,
        )
        .exclude(route_stops__route__status=Route.Status.PLANNED)
        .order_by("created_at", "pk")
    )
    if request_ids is not None:
        rows = list(
            CollectionRequest.objects.filter(id__in=request_ids).order_by(
                "created_at", "pk"
            )
        )
        found = {row.pk for row in rows}
        missing = [rid for rid in request_ids if rid not in found]
        already_planned = set(
            RouteStop.objects.filter(
                route__status=Route.Status.PLANNED
            ).values_list("request_id", flat=True)
        )
        unroutable = [
            row.pk
            for row in rows
            if row.status not in {"scheduled", "assigned"}
            or not row.has_location
            or row.pk in already_planned
        ]
        if missing or unroutable:
            raise ValidationError(
                {
                    "request_ids": ValidationError(
                        "Every id must be an existing request in "
                        "'scheduled' or 'assigned' state with consented "
                        f"coordinates. Missing: {missing}; "
                        f"unroutable: {unroutable}.",
                        code="not_routable",
                    )
                }
            )
        candidates = rows
    else:
        candidates = list(qs)
    if not candidates:
        raise ValidationError(
            {
                "request_ids": ValidationError(
                    "No routable requests (need state scheduled/assigned "
                    "with consented coordinates).",
                    code="no_routable_requests",
                )
            }
        )

    order = _nearest_neighbour_order(candidates)
    seed = order[0]
    origin = (float(seed.latitude), float(seed.longitude))
    speed = float(settings.COLLECTION_ROUTE_SPEED_KMH)
    service_seconds = int(settings.COLLECTION_SERVICE_SECONDS_PER_STOP)
    start_hour = int(settings.COLLECTION_ROUTE_START_HOUR)

    legs, assumptions, violations = _plan(
        order,
        service_date=service_date,
        origin=origin,
        origin_source=f"seed stop request #{seed.pk} (no depot configured)",
        vehicle=vehicle,
        speed_kmh=speed,
        service_seconds=service_seconds,
        start_hour=start_hour,
    )

    route = Route.objects.create(
        collector=collector,
        vehicle=vehicle,
        service_date=service_date,
        total_distance_m=_quantize(sum(leg.distance_m for leg in legs)),
        travel_time_s=_travel_time_s(legs, speed),
        service_time_s=service_seconds * len(order),
        feasible=not violations,
        violations=violations,
        assumptions=assumptions,
        created_by=created_by,
    )
    RouteStop.objects.bulk_create(
        [
            RouteStop(
                route=route,
                request=point,
                sequence=index,
                distance_from_previous_m=(
                    _quantize(leg.distance_m) if index > 1 else None
                ),
                arrival_offset_s=leg.arrival_offset_s,
                window_ok=leg.window_ok,
            )
            for index, (point, leg) in enumerate(
                zip(order, legs, strict=True), start=1
            )
        ]
    )
    return route


@transaction.atomic
def reorder_route(
    route: Route,
    ordered_request_ids: list[int],
    *,
    actor,
    note: str = "",
) -> Route:
    """Manual dispatcher override: reorder stops, recompute ALL derived
    geometry from the route's own assumptions, and append an immutable
    audit event (before/after)."""
    if route.status != Route.Status.PLANNED:
        raise ValidationError(
            {
                "route": ValidationError(
                    "Only planned routes can be reordered.",
                    code="not_editable",
                )
            }
        )
    stops = {
        stop.request_id: stop
        for stop in route.stops.select_related("request")
    }
    if (
        len(ordered_request_ids) != len(set(ordered_request_ids))
        or set(ordered_request_ids) != set(stops)
    ):
        raise ValidationError(
            {
                "stop_request_ids": ValidationError(
                    "The reorder must contain exactly the route's existing "
                    f"request ids, each once (expected {sorted(stops)}).",
                    code="invalid_stop_set",
                )
            }
        )

    before = [
        {"sequence": stop.sequence, "request_id": stop.request_id}
        for stop in sorted(stops.values(), key=lambda s: s.sequence)
    ]
    ordered_stops = [stops[rid] for rid in ordered_request_ids]
    points = [stop.request for stop in ordered_stops]

    assumptions = dict(route.assumptions)
    origin = (
        float(assumptions["origin"]["latitude"]),
        float(assumptions["origin"]["longitude"]),
    )
    speed = float(assumptions["speed_kmh"])
    service_seconds = int(assumptions["service_seconds_per_stop"])
    start_hour = int(assumptions["start_hour"])
    service_date = route.service_date

    legs = _timeline(
        points,
        origin,
        service_date=service_date,
        speed_kmh=speed,
        service_seconds=service_seconds,
        start_hour=start_hour,
    )
    violations = _violations(points, legs, vehicle=route.vehicle)
    assumptions["stops_without_estimate"] = sum(
        1 for p in points if p.estimated_weight_kg is None
    )

    for index, (stop, leg) in enumerate(
        zip(ordered_stops, legs, strict=True), start=1
    ):
        stop.sequence = index
        stop.distance_from_previous_m = (
            _quantize(leg.distance_m) if index > 1 else None
        )
        stop.arrival_offset_s = leg.arrival_offset_s
        stop.window_ok = leg.window_ok

    # Two-phase write: move every sequence to a temporary unique range
    # first, otherwise the unique (route, sequence) constraint trips
    # while swaps are still half-applied.
    for index, stop in enumerate(ordered_stops):
        stop.sequence = 1_000_000 + index
    RouteStop.objects.bulk_update(ordered_stops, ["sequence"])
    for index, stop in enumerate(ordered_stops, start=1):
        stop.sequence = index
    RouteStop.objects.bulk_update(
        ordered_stops,
        [
            "sequence",
            "distance_from_previous_m",
            "arrival_offset_s",
            "window_ok",
        ],
    )

    route.total_distance_m = _quantize(sum(leg.distance_m for leg in legs))
    route.travel_time_s = _travel_time_s(legs, speed)
    route.service_time_s = service_seconds * len(points)
    route.feasible = not violations
    route.violations = violations
    route.assumptions = assumptions
    route.save(
        update_fields=[
            "total_distance_m",
            "travel_time_s",
            "service_time_s",
            "feasible",
            "violations",
            "assumptions",
            "updated_at",
        ]
    )

    after = [
        {"sequence": stop.sequence, "request_id": stop.request_id}
        for stop in sorted(stops.values(), key=lambda s: s.sequence)
    ]
    RouteAuditEvent.objects.create(
        route=route,
        actor=actor,
        action=RouteAuditEvent.Action.MANUAL_REORDER,
        before={"stops": before},
        after={"stops": after},
        note=note,
    )
    return route
