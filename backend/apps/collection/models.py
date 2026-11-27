"""Collection and route management models (Phase 8).

Design invariants (MASTER_PROMPT sections 5.11 and 4/5 privacy):

* Location on a collection request follows the SAME consent rule as
  waste reports: coordinates may only be stored when the requester
  explicitly consented (`location_consent=True`); requests without
  coordinates are allowed but are honestly reported as unroutable.
* The request lifecycle is a strict state machine; every transition is
  validated in code and appended as an immutable ``StatusEvent`` (the
  status column is the current value, the events are the audit trail).
* Manual route overrides never silently rewrite history: derived stop
  data is recomputed and a ``RouteAuditEvent`` records before/after.
* Weights on requests are ``user_entered`` ESTIMATES only -- the model
  field name and API docs say so; capacity checks based on them are
  labelled as estimates in the route's ``assumptions``/``violations``.
* The route baseline is explicitly labelled a conventional
  nearest-neighbour heuristic -- never GNN/DRL (section 5.11).
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.waste.models import WasteReport

# Earth mean radius (IUGG). Used for every geographic calculation so
# clustering, routing and tests share ONE constant (degrees are never
# treated as planar distances -- section 5.11).
EARTH_RADIUS_M = 6371008.8


class CollectionRequestStatus(models.TextChoices):
    """Request lifecycle states."""

    REQUESTED = "requested", "Requested"
    ACCEPTED = "accepted", "Accepted"
    SCHEDULED = "scheduled", "Scheduled"
    ASSIGNED = "assigned", "Assigned"
    IN_PROGRESS = "in_progress", "In progress"
    COMPLETED = "completed", "Completed"
    REJECTED = "rejected", "Rejected"
    CANCELLED = "cancelled", "Cancelled"


#: Allowed transitions -- enforced by ``CollectionRequest.transition_to``.
#: ``accepted``/``rejected`` (added 2026-11-20 for the plant request
#: workflow, spec section 7): a plant ACCEPTs a pending request, then
#: schedules it; REJECTED is terminal and lets the requester pick
#: another recommended plant.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    CollectionRequestStatus.REQUESTED: {
        CollectionRequestStatus.ACCEPTED,
        CollectionRequestStatus.SCHEDULED,
        CollectionRequestStatus.ASSIGNED,
        CollectionRequestStatus.REJECTED,
        CollectionRequestStatus.CANCELLED,
    },
    CollectionRequestStatus.ACCEPTED: {
        CollectionRequestStatus.SCHEDULED,
        CollectionRequestStatus.REJECTED,
        CollectionRequestStatus.CANCELLED,
    },
    CollectionRequestStatus.SCHEDULED: {
        CollectionRequestStatus.ASSIGNED,
        CollectionRequestStatus.REJECTED,
        CollectionRequestStatus.CANCELLED,
    },
    CollectionRequestStatus.ASSIGNED: {
        CollectionRequestStatus.IN_PROGRESS,
        CollectionRequestStatus.CANCELLED,
    },
    CollectionRequestStatus.IN_PROGRESS: {
        CollectionRequestStatus.COMPLETED,
    },
    CollectionRequestStatus.COMPLETED: set(),
    CollectionRequestStatus.REJECTED: set(),
    CollectionRequestStatus.CANCELLED: set(),
}

#: Statuses that may be clustered / routed (terminal work is excluded).
ROUTABLE_STATUSES = {
    CollectionRequestStatus.SCHEDULED,
    CollectionRequestStatus.ASSIGNED,
}


class Priority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    URGENT = "urgent", "Urgent"


class Vehicle(models.Model):
    """Collector vehicle with a capacity constraint (dispatcher-managed)."""

    plate_number = models.CharField(max_length=32, unique=True)
    nickname = models.CharField(max_length=100, blank=True)
    capacity_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Maximum payload in kilograms.",
    )
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["plate_number"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.plate_number} ({self.capacity_kg} kg)"


class CollectionRequest(models.Model):
    """A citizen/dispatcher request to physically collect waste.

    The estimated weight is a USER-ENTERED estimate (provenance:
    ``user_entered_estimate``) and is never presented as a measurement.
    """

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="collection_requests",
    )
    waste_report = models.ForeignKey(
        WasteReport,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="collection_requests",
    )
    # Spec section 7 (added 2026-11-20): a request created from the
    # FAISS recommender is linked to the SELECTED plant and to the
    # waste submission it came from. String references avoid an import
    # cycle (plants.services already imports this module).
    plant = models.ForeignKey(
        "plants.Plant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_requests",
        help_text="Plant selected from the FAISS recommendation.",
    )
    submission = models.ForeignKey(
        "waste.WasteSubmission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="collection_requests",
        help_text="Waste submission this request collects.",
    )
    is_demo_request = models.BooleanField(
        default=False,
        help_text=(
            "True when the target plant is a demo plant -- an academic "
            "demonstration only, never a real collection commitment."
        ),
    )
    code = models.CharField(
        max_length=16,
        blank=True,
        default="",
        help_text=(
            "Optional human-facing record code (sample locations use "
            "S001-S020). Not unique -- real requests usually have none."
        ),
    )
    note = models.TextField(blank=True)
    priority = models.CharField(
        max_length=16, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        max_length=16,
        choices=CollectionRequestStatus.choices,
        default=CollectionRequestStatus.REQUESTED,
    )

    # --- location (consent-gated, same rule as waste reports) ---------
    location_consent = models.BooleanField(default=False)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    location_accuracy_m = models.DecimalField(
        max_digits=8, decimal_places=1, null=True, blank=True
    )

    # --- pickup window + estimate -------------------------------------
    earliest_at = models.DateTimeField(null=True, blank=True)
    latest_at = models.DateTimeField(null=True, blank=True)
    estimated_weight_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="USER-ENTERED ESTIMATE (not a measurement).",
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    batch = models.ForeignKey(
        "collection.Batch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
        ]

    @property
    def has_location(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def routable(self) -> bool:
        """Routable only with consented coordinates AND open work."""
        return self.has_location and self.status in ROUTABLE_STATUSES

    def clean(self) -> None:
        super().clean()
        if self.has_location and not self.location_consent:
            raise ValidationError(
                {
                    "location_consent": ValidationError(
                        "Coordinates may only be stored with explicit "
                        "location consent.",
                        code="consent_required",
                    )
                }
            )
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError(
                {
                    "coordinates": ValidationError(
                        "latitude and longitude must be given together.",
                        code="incomplete_coordinates",
                    )
                }
            )
        if self.earliest_at and self.latest_at and self.earliest_at > self.latest_at:
            raise ValidationError(
                {
                    "latest_at": ValidationError(
                        "latest_at must not precede earliest_at.",
                        code="invalid_range",
                    )
                }
            )

    def transition_to(
        self,
        to_status: str,
        *,
        actor,
        note: str = "",
        save: bool = True,
    ) -> "StatusEvent":
        """Apply one state-machine transition and append its audit event.

        Raises ``ValidationError`` for illegal moves (no silent
        transitions); the event row is written in the same call so the
        status column and the audit trail can never disagree.
        """
        allowed = ALLOWED_TRANSITIONS.get(self.status, set())
        if to_status not in allowed:
            raise ValidationError(
                {
                    "to_status": ValidationError(
                        f"Cannot go from '{self.status}' to '{to_status}'.",
                        code="illegal_transition",
                    )
                }
            )
        from_status = self.status
        self.status = to_status
        if save:
            self.save(update_fields=["status", "updated_at"])
        return StatusEvent.objects.create(
            request=self,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            note=note,
        )

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"CollectionRequest #{self.pk} ({self.status})"


class StatusEvent(models.Model):
    """Immutable append-only status history for one request."""

    request = models.ForeignKey(
        CollectionRequest,
        on_delete=models.CASCADE,
        related_name="status_events",
    )
    from_status = models.CharField(
        max_length=16,
        choices=CollectionRequestStatus.choices,
        null=True,
        blank=True,
        help_text="Null for the creation event.",
    )
    to_status = models.CharField(
        max_length=16, choices=CollectionRequestStatus.choices
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="collection_status_events",
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise ValidationError(
                "StatusEvent records are immutable; append a new event "
                "instead of modifying an existing one."
            )
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"StatusEvent #{self.pk}: {self.from_status or '∅'} -> "
            f"{self.to_status}"
        )


class Assignment(models.Model):
    """Collector responsibility for one request.

    Reassignment deactivates the previous row and appends a new one --
    history is kept, never overwritten; at most ONE active assignment
    per request (partial unique constraint).
    """

    request = models.ForeignKey(
        CollectionRequest,
        on_delete=models.CASCADE,
        related_name="assignments",
    )
    collector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="collection_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="collection_assignments_made",
    )
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["request"],
                condition=Q(active=True),
                name="unique_active_assignment_per_request",
            )
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"Assignment #{self.pk} req={self.request_id} "
            f"collector={self.collector_id} active={self.active}"
        )


class ClusteringRun(models.Model):
    """One DBSCAN run over geographic coordinates (haversine metric).

    Parameters are recorded so any batch can be reproduced; requests
    without consented coordinates are excluded and counted honestly.
    """

    algorithm = models.CharField(
        max_length=64,
        default="dbscan-haversine-v1",
        help_text="sklearn DBSCAN with metric='haversine' (radians).",
    )
    source = models.CharField(
        max_length=16,
        default="all",
        help_text=(
            "Data scope of this run: all | sample (demo requests) | "
            "real (non-demo requests)."
        ),
    )
    eps_m = models.DecimalField(max_digits=8, decimal_places=1)
    min_samples = models.PositiveSmallIntegerField()
    earth_radius_m = models.DecimalField(max_digits=10, decimal_places=1)
    eligible_count = models.PositiveIntegerField(
        help_text="Requests with consented coordinates in an open state."
    )
    excluded_no_location = models.PositiveIntegerField()
    batch_count = models.PositiveIntegerField()
    noise_count = models.PositiveIntegerField(
        help_text="Points DBSCAN marked as noise (not batched)."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="clustering_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"ClusteringRun #{self.pk} eps={self.eps_m}m "
            f"min_samples={self.min_samples} batches={self.batch_count}"
        )


class Batch(models.Model):
    """One DBSCAN cluster (set of nearby requests) from a run."""

    run = models.ForeignKey(
        ClusteringRun, on_delete=models.CASCADE, related_name="batches"
    )
    cluster_index = models.PositiveIntegerField(
        help_text="0-based cluster label from the run (noise excluded)."
    )
    centroid_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    centroid_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    request_count = models.PositiveIntegerField()
    total_estimated_weight_kg = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Sum of USER-ENTERED estimates where present (requests "
        "without an estimate are not counted).",
    )
    requests_without_estimate = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["run", "cluster_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "cluster_index"],
                name="unique_cluster_index_per_run",
            )
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"Batch #{self.pk} cluster={self.cluster_index}"


class ClusterAssignment(models.Model):
    """Raw DBSCAN label of one request in one run (added 2026-11-20).

    Persisted per eligible request -- including noise (`label = -1`) --
    so the optimization dashboard can colour map markers and list noise
    locations without re-running the algorithm. ``Batch`` keeps the
    rolled-up cluster (noise has no batch, by design); this table keeps
    the per-request truth of the LAST scope of the run.
    """

    run = models.ForeignKey(
        ClusteringRun, on_delete=models.CASCADE, related_name="assignments"
    )
    request = models.ForeignKey(
        CollectionRequest,
        on_delete=models.CASCADE,
        related_name="cluster_assignments",
    )
    label = models.IntegerField(
        help_text="Raw DBSCAN label; -1 marks a noise/outlier point."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["run", "label", "request"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "request"],
                name="unique_assignment_per_run",
            )
        ]
        indexes = [models.Index(fields=["run", "label"])]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"Run {self.run_id} req {self.request_id} -> {self.label}"


class Route(models.Model):
    """A planned route produced by the conventional baseline solver.

    ``solver``/``assumptions`` make every derived number traceable:
    distances are haversine, travel time uses the configured average
    speed, service time per stop is a configured constant -- all of
    which are ASSUMPTIONS, recorded per route. This is a documented
    heuristic baseline, explicitly NOT GNN/DRL (section 5.11).
    """

    class Solver(models.TextChoices):
        NEAREST_NEIGHBOUR = (
            "nearest-neighbour-haversine-v1",
            "Nearest-neighbour over haversine distances",
        )

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    collector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="routes",
    )
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="routes",
    )
    service_date = models.DateField()
    solver = models.CharField(
        max_length=64, choices=Solver.choices, default=Solver.NEAREST_NEIGHBOUR
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PLANNED
    )
    total_distance_m = models.DecimalField(max_digits=10, decimal_places=1)
    travel_time_s = models.PositiveIntegerField()
    service_time_s = models.PositiveIntegerField()
    feasible = models.BooleanField(
        default=True,
        help_text="False when capacity or time-window constraints were "
        "violated (violations are listed).",
    )
    violations = models.JSONField(
        default=list,
        blank=True,
        help_text="Constraint violations found while planning (empty = "
        "feasible).",
    )
    assumptions = models.JSONField(
        default=dict,
        blank=True,
        help_text="Solver parameters and speed/service assumptions used "
        "for every derived number on this route.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="routes_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["service_date", "pk"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"Route #{self.pk} {self.service_date} "
            f"collector={self.collector_id} ({self.status})"
        )


class RouteStop(models.Model):
    """One ordered stop on a route (geometry is recomputed on override)."""

    route = models.ForeignKey(
        Route, on_delete=models.CASCADE, related_name="stops"
    )
    request = models.ForeignKey(
        CollectionRequest,
        on_delete=models.PROTECT,
        related_name="route_stops",
    )
    sequence = models.PositiveIntegerField()
    distance_from_previous_m = models.DecimalField(
        max_digits=10,
        decimal_places=1,
        null=True,
        help_text="Null for the first stop (no previous stop).",
    )
    arrival_offset_s = models.PositiveIntegerField(
        help_text="Seconds from route start to arrival at this stop "
        "(travel + service + waiting; rule-derived from assumptions)."
    )
    window_ok = models.BooleanField(
        default=True,
        help_text="False when arrival fell outside the request's pickup "
        "window.",
    )

    class Meta:
        ordering = ["sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["route", "request"],
                name="unique_request_per_route",
            ),
            models.UniqueConstraint(
                fields=["route", "sequence"],
                name="unique_sequence_per_route",
            ),
        ]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"Stop {self.sequence} on route {self.route_id}"


class RouteAuditEvent(models.Model):
    """Immutable record of a manual route override."""

    class Action(models.TextChoices):
        MANUAL_REORDER = "manual_reorder", "Manual reorder"

    route = models.ForeignKey(
        Route, on_delete=models.CASCADE, related_name="audit_events"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="route_audit_events",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise ValidationError(
                "RouteAuditEvent records are immutable."
            )
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"RouteAudit #{self.pk} route={self.route_id} {self.action}"
