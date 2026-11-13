"""Collection service helpers shared by views and tests.

Business logic lives here (not in views) per project conventions:
assignment reassignment keeps history, and route completion is derived
from the actual request states -- never asserted by hand.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import (
    Assignment,
    CollectionRequest,
    CollectionRequestStatus,
    Route,
)

#: Collector-only forward moves a collector may make on a request they
#: are actively assigned to (everything else is dispatcher-only).
COLLECTOR_TRANSITIONS: set[tuple[str, str]] = {
    (CollectionRequestStatus.ASSIGNED, CollectionRequestStatus.IN_PROGRESS),
    (CollectionRequestStatus.IN_PROGRESS, CollectionRequestStatus.COMPLETED),
}


@transaction.atomic
def assign_request(
    request: CollectionRequest,
    collector,
    *,
    actor,
) -> Assignment:
    """Assign (or reassign) a collector to one request.

    The previous ACTIVE assignment is deactivated (history is kept,
    never overwritten), a new active row is appended, and the request
    moves into ``assigned`` when it was still ``requested``/
    ``scheduled``.
    """
    if not collector.is_collector:
        raise ValidationError(
            {
                "collector_id": ValidationError(
                    "Assignments may only target collector-role users.",
                    code="not_a_collector",
                )
            }
        )
    Assignment.objects.filter(request=request, active=True).update(
        active=False
    )
    assignment = Assignment.objects.create(
        request=request, collector=collector, assigned_by=actor, active=True
    )
    if request.status in {
        CollectionRequestStatus.REQUESTED,
        CollectionRequestStatus.SCHEDULED,
    }:
        request.transition_to(
            CollectionRequestStatus.ASSIGNED, actor=actor, note="assigned"
        )
    return assignment


def maybe_complete_route(route: Route) -> bool:
    """Mark a planned route completed when EVERY stop's request is
    completed. Returns True when the route changed state."""
    if route.status != Route.Status.PLANNED:
        return False
    stop_count = route.stops.count()
    if stop_count == 0:
        return False
    completed = route.stops.filter(
        request__status=CollectionRequestStatus.COMPLETED
    ).count()
    if completed == stop_count:
        route.status = Route.Status.COMPLETED
        route.save(update_fields=["status", "updated_at"])
        return True
    return False
