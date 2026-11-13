"""Phase 8: collection requests, state machine, clustering, routing.

Honesty rules asserted here (MASTER section 5.11):

* geographic maths is great-circle -- a 0.001 deg longitude step is
  ~111.2 m at the equator but only ~55.6 m at lat 60, and the tests
  fail if raw Euclidean degrees are ever used;
* DBSCAN noise points get NO batch and requests without consented
  coordinates are excluded and counted, never guessed;
* the route solver is labelled a conventional nearest-neighbour
  baseline (never GNN/DRL), its assumptions are recorded per route,
  and capacity/time-window violations are persisted instead of hidden;
* manual overrides recompute geometry and append an immutable audit
  event; status/audit events can never be modified after creation.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from typing import Any

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.collection.clustering import haversine_m, run_clustering
from apps.collection.models import (
    EARTH_RADIUS_M,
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
from apps.collection.routing import plan_route, reorder_route
from apps.collection.services import assign_request, maybe_complete_route
from apps.waste.models import WasteReport

REQUESTS_API = "/api/v1/collection-requests/"
CLUSTERING_API = "/api/v1/clustering/runs/"
ROUTES_API = "/api/v1/routes/"
VEHICLES_API = "/api/v1/vehicles/"
COLLECTORS_API = "/api/v1/collectors/"
SERVICE_DATE = date(2026, 12, 1)

User = get_user_model()


def make_user(email: str, role: str = "citizen", **extra) -> User:
    return User.objects.create_user(
        email=email, password="Passw0rd!", role=role, **extra
    )


def make_request(
    user: User,
    *,
    lat: Any = "0.000000",
    lon: Any = "0.000000",
    consent: bool = True,
    status_value: str = CollectionRequestStatus.REQUESTED,
    **extra,
) -> CollectionRequest:
    defaults: dict[str, Any] = {
        "note": "",
        "priority": "normal",
        "status": status_value,
        "location_consent": consent,
        "latitude": Decimal(lat) if lat is not None else None,
        "longitude": Decimal(lon) if lon is not None else None,
    }
    defaults.update(extra)
    return CollectionRequest.objects.create(requested_by=user, **defaults)


# ---------------------------------------------------------------------
# Model layer: state machine, consent, immutability
# ---------------------------------------------------------------------


class StateMachineTests(TestCase):
    def setUp(self) -> None:
        self.citizen = make_user("owner@example.com")
        self.dispatcher = make_user(
            "dispatch@example.com", role="plant_manager"
        )
        self.request = make_request(self.citizen)

    def test_transition_updates_status_and_appends_event(self):
        event = self.request.transition_to(
            CollectionRequestStatus.SCHEDULED,
            actor=self.dispatcher,
            note="picked up for planning",
        )
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "scheduled")
        self.assertEqual(event.from_status, "requested")
        self.assertEqual(event.to_status, "scheduled")
        self.assertEqual(event.actor_id, self.dispatcher.id)
        self.assertEqual(self.request.status_events.count(), 1)

    def test_illegal_transition_is_rejected_with_code(self):
        self.request.transition_to(
            CollectionRequestStatus.CANCELLED, actor=self.dispatcher
        )
        with self.assertRaises(ValidationError) as ctx:
            self.request.transition_to(
                CollectionRequestStatus.COMPLETED, actor=self.dispatcher
            )
        error = ctx.exception.error_dict["to_status"]
        self.assertEqual(error[0].code, "illegal_transition")

    def test_terminal_states_have_no_exits(self):
        self.request.transition_to(
            CollectionRequestStatus.CANCELLED, actor=self.dispatcher
        )
        with self.assertRaises(ValidationError):
            self.request.transition_to(
                CollectionRequestStatus.REQUESTED, actor=self.dispatcher
            )

    def test_status_events_are_immutable(self):
        event = self.request.transition_to(
            CollectionRequestStatus.SCHEDULED, actor=self.dispatcher
        )
        event.note = "tampered"
        with self.assertRaises(ValidationError):
            event.save()

    def test_route_audit_events_are_immutable(self):
        route = Route.objects.create(
            collector=self.dispatcher,
            service_date=SERVICE_DATE,
            total_distance_m=Decimal("0.0"),
            travel_time_s=0,
            service_time_s=0,
            created_by=self.dispatcher,
        )
        event = RouteAuditEvent.objects.create(
            route=route,
            actor=self.dispatcher,
            action=RouteAuditEvent.Action.MANUAL_REORDER,
        )
        event.note = "tampered"
        with self.assertRaises(ValidationError):
            event.save()


class ConsentAndValidationTests(TestCase):
    def setUp(self) -> None:
        self.citizen = make_user("consent@example.com")

    def test_coordinates_require_explicit_consent(self):
        request = make_request(
            self.citizen, consent=False, lat="1.5", lon="2.5"
        )
        with self.assertRaises(ValidationError) as ctx:
            request.full_clean()
        self.assertEqual(
            ctx.exception.error_dict["location_consent"][0].code,
            "consent_required",
        )

    def test_partial_coordinates_rejected(self):
        request = CollectionRequest(
            requested_by=self.citizen,
            note="",
            location_consent=True,
            latitude=Decimal("0.000000"),
            longitude=None,
        )
        with self.assertRaises(ValidationError) as ctx:
            request.full_clean()
        # The pair rule in clean() rejects the incomplete coordinates
        # (clean_fields lets None through when null is not allowed at
        # the ORM level, so the model rule is the one that fires).
        self.assertIn("coordinates", ctx.exception.error_dict)

    def test_inverted_window_rejected(self):
        request = make_request(
            self.citizen,
            earliest_at=timezone.now() + timedelta(days=2),
            latest_at=timezone.now() + timedelta(days=1),
        )
        with self.assertRaises(ValidationError) as ctx:
            request.full_clean()
        self.assertEqual(
            ctx.exception.error_dict["latest_at"][0].code, "invalid_range"
        )


# ---------------------------------------------------------------------
# Geographic maths
# ---------------------------------------------------------------------


class HaversineTests(SimpleTestCase):
    def test_longitude_step_scales_with_latitude(self):
        equator = haversine_m(0.0, 0.0, 0.0, 0.001)
        at_60 = haversine_m(60.0, 0.0, 60.0, 0.001)
        # Hand-checked: 0.001 deg lng ~ 111.19 m at the equator and
        # ~55.6 m at lat 60 (cos 60 = 0.5) -- a planar degree
        # treatment would return the SAME number for both.
        self.assertAlmostEqual(equator, 111.19, delta=0.5)
        self.assertAlmostEqual(at_60, 55.6, delta=0.5)
        self.assertLess(at_60, equator * 0.55)
        self.assertGreater(at_60, equator * 0.45)

    def test_latitude_step_is_constant(self):
        # 1 deg of latitude ~ 111.19 km everywhere on the sphere.
        self.assertAlmostEqual(
            haversine_m(0.0, 0.0, 1.0, 0.0), 111195.08, delta=1.0
        )
        self.assertAlmostEqual(
            haversine_m(59.0, 10.0, 60.0, 10.0), 111195.08, delta=1.0
        )

    def test_identical_points_are_zero(self):
        self.assertEqual(haversine_m(12.34, 56.78, 12.34, 56.78), 0.0)

    def test_matches_documented_earth_radius(self):
        # 90 deg arc = quarter of the circumference 2*pi*R.
        quarter = haversine_m(0.0, 0.0, 90.0, 0.0)
        self.assertAlmostEqual(
            quarter, 2 * 3.141592653589793 * EARTH_RADIUS_M / 4, delta=1.0
        )


# ---------------------------------------------------------------------
# DBSCAN clustering
# ---------------------------------------------------------------------


class ClusteringTests(TestCase):
    def setUp(self) -> None:
        self.dispatcher = make_user("cluster@example.com", role="administrator")

    def test_close_points_share_a_batch_far_points_split(self):
        # Pair X: ~56 m apart. Pair Y: ~56 m apart, ~111 km from X.
        x1 = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        x2 = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        y1 = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="1.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        y2 = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="1.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        run = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run.batch_count, 2)
        self.assertEqual(run.noise_count, 0)
        self.assertEqual(run.eligible_count, 4)
        batch_x = Batch.objects.get(requests=x1)
        batch_y = Batch.objects.get(requests=y1)
        self.assertNotEqual(batch_x.id, batch_y.id)
        self.assertEqual(
            set(batch_x.requests.values_list("id", flat=True)),
            {x1.id, x2.id},
        )
        self.assertEqual(
            set(batch_y.requests.values_list("id", flat=True)),
            {y1.id, y2.id},
        )

    def test_lone_point_is_noise_and_stays_unbatched(self):
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        lone = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.500000",  # ~55 km from anything
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        run = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run.batch_count, 1)
        self.assertEqual(run.noise_count, 1)
        self.assertIsNone(lone.batch_id)

    def test_requests_without_consent_coordinates_are_excluded(self):
        located = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        located2 = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        unlocated = make_request(
            self.dispatcher,
            lat=None,
            lon=None,
            consent=False,
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        run = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run.eligible_count, 2)
        self.assertEqual(run.excluded_no_location, 1)
        self.assertEqual(run.batch_count, 1)
        located.refresh_from_db()
        located2.refresh_from_db()
        self.assertIsNotNone(located.batch_id)
        self.assertIsNotNone(located2.batch_id)
        self.assertIsNone(unlocated.batch_id)

    def test_terminal_requests_are_not_clustered(self):
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.COMPLETED,
        )
        run = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run.eligible_count, 0)
        self.assertEqual(run.batch_count, 0)

    def test_rerun_clears_stale_batch_links(self):
        first = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        second = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        run1 = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run1.batch_count, 1)

        # Second run must re-batch everything; run-1 batches end up
        # empty rather than keeping phantom members.
        run2 = run_clustering(created_by=self.dispatcher)
        self.assertEqual(run2.batch_count, 1)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.batch_id, second.batch_id)
        self.assertEqual(first.batch.run_id, run2.id)
        self.assertEqual(
            Batch.objects.get(run=run1).requests.count(),
            0,
        )

    def test_parameters_and_counts_are_recorded(self):
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        run = run_clustering(
            eps_m=150.0, min_samples=2, created_by=self.dispatcher
        )
        run.refresh_from_db()
        self.assertEqual(float(run.eps_m), 150.0)
        self.assertEqual(run.min_samples, 2)
        self.assertEqual(float(run.earth_radius_m), EARTH_RADIUS_M)
        self.assertEqual(run.algorithm, "dbscan-haversine-v1")

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError):
            run_clustering(eps_m=-5, created_by=self.dispatcher)
        with self.assertRaises(ValueError):
            run_clustering(min_samples=1, created_by=self.dispatcher)


# ---------------------------------------------------------------------
# Route baseline
# ---------------------------------------------------------------------


class RoutingTests(TestCase):
    def setUp(self) -> None:
        self.dispatcher = make_user("routes@example.com", role="administrator")
        self.collector = make_user("collector@example.com", role="collector")

    def _scheduled(self, lon: str, **extra) -> CollectionRequest:
        return make_request(
            self.dispatcher,
            lat="0.000000",
            lon=lon,
            status_value=CollectionRequestStatus.SCHEDULED,
            **extra,
        )

    def test_nearest_neighbour_order_is_hand_checked(self):
        # A(0.000) created first -> seed; B(0.001) is 111 m away,
        # C(0.002) is 222 m away -> A, B, C.
        a = self._scheduled("0.000000")
        b = self._scheduled("0.001000")
        c = self._scheduled("0.002000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        order = list(
            route.stops.order_by("sequence").values_list(
                "request_id", flat=True
            )
        )
        self.assertEqual(order, [a.id, b.id, c.id])
        # First leg is None; second leg = A->B ~111 m.
        stops = list(route.stops.order_by("sequence"))
        self.assertIsNone(stops[0].distance_from_previous_m)
        self.assertAlmostEqual(
            float(stops[1].distance_from_previous_m), 111.19, delta=1.0
        )

    def test_urgent_priority_seeds_the_route(self):
        self._scheduled("0.000000")  # older, normal
        urgent = self._scheduled("0.002000", priority="urgent")
        self._scheduled("0.001000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        order = list(
            route.stops.order_by("sequence").values_list(
                "request_id", flat=True
            )
        )
        # Seed = urgent C(0.002); nearest from there is B(0.001), then A.
        self.assertEqual(order[0], urgent.id)

    def test_planning_is_deterministic(self):
        self._scheduled("0.000000")
        self._scheduled("0.001000")
        self._scheduled("0.000400")
        first = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        order_one = list(
            first.stops.order_by("sequence").values_list(
                "request_id", flat=True
            )
        )
        Route.objects.filter(pk=first.pk).delete()
        second = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        order_two = list(
            second.stops.order_by("sequence").values_list(
                "request_id", flat=True
            )
        )
        self.assertEqual(order_one, order_two)

    def test_capacity_violation_is_recorded_not_hidden(self):
        self._scheduled("0.000000", estimated_weight_kg=Decimal("8.00"))
        self._scheduled("0.001000", estimated_weight_kg=Decimal("8.00"))
        vehicle = Vehicle.objects.create(
            plate_number="PYR-01", capacity_kg=Decimal("10.00")
        )
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
            vehicle=vehicle,
        )
        self.assertFalse(route.feasible)
        types = [v["type"] for v in route.violations]
        self.assertIn("capacity", types)
        self.assertIn("user-entered estimates", route.violations[0]["detail"])

    def test_time_window_violation_is_recorded(self):
        # Seed stop at the origin (no travel); second stop 1.1 km east
        # -> ~133 s travel at 30 km/h, service starting ~08:02, which
        # is after its 08:01 latest pickup time.
        self._scheduled("0.000000")
        late = self._scheduled(
            "0.010000",
            latest_at=timezone.make_aware(
                datetime(SERVICE_DATE.year, SERVICE_DATE.month,
                         SERVICE_DATE.day, 8, 1),
                dt_timezone.utc,
            ),
        )
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        self.assertFalse(route.feasible)
        self.assertEqual(route.violations[0]["type"], "time_window")
        self.assertEqual(route.violations[0]["request_id"], late.id)
        flagged = route.stops.get(window_ok=False)
        self.assertEqual(flagged.request_id, late.id)
        # The seed stop itself arrives on time.
        self.assertTrue(route.stops.get(sequence=1).window_ok)

    def test_assumptions_are_recorded_and_labelled_honestly(self):
        self._scheduled("0.000000")
        self._scheduled("0.001000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        assumptions = route.assumptions
        self.assertEqual(
            assumptions["solver"], "nearest-neighbour-haversine-v1"
        )
        self.assertIn("NOT GNN/DRL", assumptions["label"])
        self.assertEqual(assumptions["speed_kmh"], 30.0)
        self.assertEqual(assumptions["service_seconds_per_stop"], 300)
        self.assertEqual(assumptions["start_hour"], 8)
        self.assertEqual(assumptions["capacity_basis"],
                         "user_entered_estimates")
        self.assertEqual(assumptions["stops"], 2)
        # service = stops * 300 s; travel covers the 111 m leg at
        # 30 km/h (~13 s) -- both derived from the recorded inputs.
        self.assertEqual(route.service_time_s, 600)
        self.assertGreater(route.travel_time_s, 0)
        self.assertLess(route.travel_time_s, 60)

    def test_plan_rejects_unroutable_explicit_ids(self):
        located = self._scheduled("0.000000")
        terminal = make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.001000",
            status_value=CollectionRequestStatus.COMPLETED,
        )
        with self.assertRaises(ValidationError) as ctx:
            plan_route(
                collector=self.collector,
                service_date=SERVICE_DATE,
                created_by=self.dispatcher,
                request_ids=[located.id, terminal.id],
            )
        self.assertEqual(
            ctx.exception.error_dict["request_ids"][0].code, "not_routable"
        )

    def test_plan_rejects_when_nothing_is_routable(self):
        with self.assertRaises(ValidationError) as ctx:
            plan_route(
                collector=self.collector,
                service_date=SERVICE_DATE,
                created_by=self.dispatcher,
                request_ids=[],
            )
        self.assertIn(
            ctx.exception.error_dict["request_ids"][0].code,
            {"no_routable_requests", "not_routable"},
        )

    def test_override_reorders_and_recomputes_geometry(self):
        a = self._scheduled("0.000000")
        b = self._scheduled("0.001000")
        c = self._scheduled("0.002000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        route = reorder_route(
            route, [c.id, b.id, a.id], actor=self.dispatcher, note="manual"
        )
        stops = list(route.stops.order_by("sequence"))
        self.assertEqual(
            [s.request_id for s in stops], [c.id, b.id, a.id]
        )
        self.assertEqual(stops[0].sequence, 1)
        self.assertIsNone(stops[0].distance_from_previous_m)
        # New first leg is C->B (~111 m), recomputed from scratch.
        self.assertAlmostEqual(
            float(stops[1].distance_from_previous_m), 111.19, delta=1.0
        )
        # Audit event records the exact before/after stop orders.
        event = route.audit_events.get()
        self.assertEqual(
            [s["request_id"] for s in event.before["stops"]],
            [a.id, b.id, c.id],
        )
        self.assertEqual(
            [s["request_id"] for s in event.after["stops"]],
            [c.id, b.id, a.id],
        )
        self.assertEqual(event.action, "manual_reorder")

    def test_override_rejects_changed_stop_set(self):
        a = self._scheduled("0.000000")
        b = self._scheduled("0.001000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        with self.assertRaises(ValidationError) as ctx:
            reorder_route(route, [a.id], actor=self.dispatcher)
        self.assertEqual(
            ctx.exception.error_dict["stop_request_ids"][0].code,
            "invalid_stop_set",
        )
        with self.assertRaises(ValidationError):
            reorder_route(
                route,
                [a.id, a.id, b.id],
                actor=self.dispatcher,
            )

    def test_override_rejects_completed_route(self):
        self._scheduled("0.000000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        route.status = Route.Status.COMPLETED
        route.save(update_fields=["status"])
        with self.assertRaises(ValidationError) as ctx:
            reorder_route(
                route, [route.stops.get().request_id],
                actor=self.dispatcher,
            )
        self.assertEqual(
            ctx.exception.error_dict["route"][0].code, "not_editable"
        )

    def test_route_completion_is_derived_from_request_states(self):
        first = self._scheduled("0.000000")
        second = self._scheduled("0.001000")
        route = plan_route(
            collector=self.collector,
            service_date=SERVICE_DATE,
            created_by=self.dispatcher,
        )
        first.transition_to(
            CollectionRequestStatus.ASSIGNED, actor=self.dispatcher
        )
        first.transition_to(
            CollectionRequestStatus.IN_PROGRESS, actor=self.dispatcher
        )
        first.transition_to(
            CollectionRequestStatus.COMPLETED, actor=self.dispatcher
        )
        self.assertFalse(maybe_complete_route(route))
        route.refresh_from_db()
        self.assertEqual(route.status, Route.Status.PLANNED)

        second.transition_to(
            CollectionRequestStatus.ASSIGNED, actor=self.dispatcher
        )
        second.transition_to(
            CollectionRequestStatus.IN_PROGRESS, actor=self.dispatcher
        )
        second.transition_to(
            CollectionRequestStatus.COMPLETED, actor=self.dispatcher
        )
        self.assertTrue(maybe_complete_route(route))
        route.refresh_from_db()
        self.assertEqual(route.status, Route.Status.COMPLETED)


# ---------------------------------------------------------------------
# Assignments
# ---------------------------------------------------------------------


class AssignmentTests(TestCase):
    def setUp(self) -> None:
        self.dispatcher = make_user("assign@example.com", role="administrator")
        self.collector_a = make_user("a@example.com", role="collector")
        self.collector_b = make_user("b@example.com", role="collector")
        self.request = make_request(
            self.dispatcher,
            status_value=CollectionRequestStatus.SCHEDULED,
        )

    def test_reassign_keeps_history_and_single_active_row(self):
        first = assign_request(
            self.request, self.collector_a, actor=self.dispatcher
        )
        second = assign_request(
            self.request, self.collector_b, actor=self.dispatcher
        )
        first.refresh_from_db()
        self.assertFalse(first.active)
        self.assertTrue(second.active)
        self.assertEqual(self.request.assignments.count(), 2)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "assigned")
        self.assertEqual(
            self.request.status_events.filter(to_status="assigned").count(),
            1,
        )

    def test_direct_duplicate_active_assignment_is_blocked(self):
        Assignment.objects.create(
            request=self.request,
            collector=self.collector_a,
            assigned_by=self.dispatcher,
            active=True,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Assignment.objects.create(
                    request=self.request,
                    collector=self.collector_b,
                    assigned_by=self.dispatcher,
                    active=True,
                )

    def test_assignment_requires_collector_role(self):
        citizen = make_user("plain@example.com")
        with self.assertRaises(ValidationError) as ctx:
            assign_request(self.request, citizen, actor=self.dispatcher)
        self.assertEqual(
            ctx.exception.error_dict["collector_id"][0].code,
            "not_a_collector",
        )


# ---------------------------------------------------------------------
# API: requests, transitions, assignments
# ---------------------------------------------------------------------


class CollectionRequestApiTests(APITestCase):
    def setUp(self) -> None:
        self.citizen = make_user("citizen1@example.com")
        self.other = make_user("citizen2@example.com")
        self.dispatcher = make_user(
            "dispatch@example.com", role="plant_manager"
        )
        self.collector = make_user("coll@example.com", role="collector")

    def test_anonymous_is_rejected(self):
        anon = self.client
        response = anon.get(REQUESTS_API)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_with_consent_returns_201_and_event(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            REQUESTS_API,
            {
                "note": "bags by the gate",
                "priority": "high",
                "location_consent": True,
                "latitude": "6.524400",
                "longitude": "3.379200",
                "estimated_weight_kg": "12.50",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "requested")
        self.assertEqual(
            response.data["estimated_weight_provenance"],
            "user_entered_estimate",
        )
        self.assertTrue(response.data["has_location"])
        request = CollectionRequest.objects.get()
        self.assertEqual(request.requested_by_id, self.citizen.id)
        event = request.status_events.get()
        self.assertIsNone(event.from_status)
        self.assertEqual(event.to_status, "requested")

    def test_create_without_consent_stores_no_coordinates(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            REQUESTS_API,
            {
                "note": "no gps",
                "location_consent": False,
                "latitude": "6.524400",
                "longitude": "3.379200",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["location_consent"]["code"],
            "consent_required",
        )
        self.assertFalse(CollectionRequest.objects.exists())

    def test_create_cannot_link_another_users_report(self):
        report = WasteReport.objects.create(
            owner=self.other, description="their stuff"
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            REQUESTS_API,
            {
                "note": "x",
                "waste_report": report.id,
                "location_consent": False,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["waste_report"]["code"], "not_owner"
        )

    def test_list_is_scoped_and_detail_hides_other_users(self):
        mine = make_request(self.citizen, note="mine")
        make_request(self.other, note="theirs")
        self.client.force_authenticate(self.citizen)
        response = self.client.get(REQUESTS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [row["id"] for row in response.data["results"]]
        self.assertEqual(ids, [mine.id])
        detail = self.client.get(f"{REQUESTS_API}{mine.id}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        hidden = self.client.get(f"{REQUESTS_API}{mine.id + 999}/")
        self.assertEqual(hidden.status_code, status.HTTP_404_NOT_FOUND)
        # Someone else's real id must 404 for this caller too.
        theirs = CollectionRequest.objects.get(note="theirs")
        leak = self.client.get(f"{REQUESTS_API}{theirs.id}/")
        self.assertEqual(leak.status_code, status.HTTP_404_NOT_FOUND)

    def test_staff_see_every_request(self):
        make_request(self.citizen)
        make_request(self.other)
        self.client.force_authenticate(self.dispatcher)
        response = self.client.get(REQUESTS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 2)

    def test_mine_filter_returns_active_assignments(self):
        mine = make_request(
            self.collector, status_value=CollectionRequestStatus.SCHEDULED
        )
        other = make_request(
            self.other, status_value=CollectionRequestStatus.SCHEDULED
        )
        assign_request(mine, self.collector, actor=self.dispatcher)
        self.client.force_authenticate(self.collector)
        response = self.client.get(f"{REQUESTS_API}?mine=1")
        self.assertEqual(
            [row["id"] for row in response.data["results"]], [mine.id]
        )
        self.assertNotIn(
            other.id, [row["id"] for row in response.data["results"]]
        )

    def test_events_timeline_is_visible_to_owner(self):
        request = make_request(self.citizen)
        request.transition_to(
            CollectionRequestStatus.SCHEDULED, actor=self.dispatcher
        )
        self.client.force_authenticate(self.citizen)
        response = self.client.get(f"{REQUESTS_API}{request.id}/events/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["to_status"], "scheduled"
        )


class TransitionApiTests(APITestCase):
    def setUp(self) -> None:
        self.owner = make_user("owner@example.com")
        self.stranger = make_user("stranger@example.com")
        self.dispatcher = make_user(
            "dispatch@example.com", role="administrator"
        )
        self.collector = make_user("coll@example.com", role="collector")

    def _post(self, user, request, payload):
        self.client.force_authenticate(user)
        return self.client.post(
            f"{REQUESTS_API}{request.id}/transition/", payload, format="json"
        )

    def test_owner_cancels_own_requested_request(self):
        request = make_request(self.owner)
        response = self._post(
            self.owner, request, {"to_status": "cancelled", "note": "changed"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "cancelled")
        request.refresh_from_db()
        # The request was created directly on the model (no API event),
        # so exactly ONE event exists: the cancellation itself.
        self.assertEqual(request.status_events.count(), 1)

    def test_owner_cannot_cancel_after_scheduling(self):
        request = make_request(self.owner)
        request.transition_to(
            CollectionRequestStatus.SCHEDULED, actor=self.dispatcher
        )
        response = self._post(
            self.owner, request, {"to_status": "cancelled"}
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_cannot_jump_to_completed(self):
        request = make_request(self.owner)
        response = self._post(
            self.owner, request, {"to_status": "completed"}
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_owner_citizen_gets_404(self):
        request = make_request(self.owner)
        response = self._post(
            self.stranger, request, {"to_status": "cancelled"}
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_collector_without_assignment_gets_403(self):
        request = make_request(
            self.owner, status_value=CollectionRequestStatus.SCHEDULED
        )
        request.transition_to(
            CollectionRequestStatus.ASSIGNED, actor=self.dispatcher
        )
        response = self._post(
            self.collector, request, {"to_status": "in_progress"}
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_collector_progresses_own_assignment(self):
        request = make_request(
            self.owner, status_value=CollectionRequestStatus.SCHEDULED
        )
        assign_request(request, self.collector, actor=self.dispatcher)
        first = self._post(
            self.collector, request, {"to_status": "in_progress"}
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        second = self._post(
            self.collector, request, {"to_status": "completed"}
        )
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["status"], "completed")

    def test_collector_cannot_skip_states(self):
        request = make_request(
            self.owner, status_value=CollectionRequestStatus.SCHEDULED
        )
        assign_request(request, self.collector, actor=self.dispatcher)
        response = self._post(
            self.collector, request, {"to_status": "completed"}
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_dispatcher_illegal_transition_is_400_with_code(self):
        request = make_request(
            self.owner, status_value=CollectionRequestStatus.SCHEDULED
        )
        response = self._post(
            self.dispatcher, request, {"to_status": "requested"}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["to_status"]["code"],
            "illegal_transition",
        )

    def test_dispatcher_can_do_any_legal_transition(self):
        request = make_request(self.owner)
        response = self._post(
            self.dispatcher, request, {"to_status": "scheduled"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "scheduled")


class AssignApiTests(APITestCase):
    def setUp(self) -> None:
        self.owner = make_user("owner@example.com")
        self.dispatcher = make_user(
            "dispatch@example.com", role="plant_manager"
        )
        self.collector_a = make_user("a@example.com", role="collector")
        self.collector_b = make_user("b@example.com", role="collector")
        self.citizen = make_user("citizen@example.com")
        self.request = make_request(
            self.owner, status_value=CollectionRequestStatus.SCHEDULED
        )

    def test_citizen_cannot_assign(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.post(
            f"{REQUESTS_API}{self.request.id}/assign/",
            {"collector_id": self.collector_a.id},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_assign_and_reassign_keep_history(self):
        self.client.force_authenticate(self.dispatcher)
        first = self.client.post(
            f"{REQUESTS_API}{self.request.id}/assign/",
            {"collector_id": self.collector_a.id},
            format="json",
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["status"], "assigned")
        self.assertEqual(
            first.data["active_collector"]["id"], self.collector_a.id
        )
        second = self.client.post(
            f"{REQUESTS_API}{self.request.id}/assign/",
            {"collector_id": self.collector_b.id},
            format="json",
        )
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(
            second.data["active_collector"]["id"], self.collector_b.id
        )
        assignments = list(self.request.assignments.order_by("created_at"))
        self.assertEqual(len(assignments), 2)
        self.assertFalse(assignments[0].active)
        self.assertTrue(assignments[1].active)

    def test_assign_to_non_collector_is_400(self):
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            f"{REQUESTS_API}{self.request.id}/assign/",
            {"collector_id": self.citizen.id},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["collector_id"]["code"],
            "not_a_collector",
        )

    def test_terminal_request_cannot_be_assigned(self):
        self.request.transition_to(
            CollectionRequestStatus.ASSIGNED, actor=self.dispatcher
        )
        self.request.transition_to(
            CollectionRequestStatus.IN_PROGRESS, actor=self.dispatcher
        )
        self.request.transition_to(
            CollectionRequestStatus.COMPLETED, actor=self.dispatcher
        )
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            f"{REQUESTS_API}{self.request.id}/assign/",
            {"collector_id": self.collector_a.id},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["details"]["status"]["code"], "terminal")


# ---------------------------------------------------------------------
# API: vehicles, collectors, clustering
# ---------------------------------------------------------------------


class OperationsApiTests(APITestCase):
    def setUp(self) -> None:
        self.dispatcher = make_user(
            "dispatch@example.com", role="administrator"
        )
        self.citizen = make_user("citizen@example.com")
        self.collector = make_user("coll@example.com", role="collector")

    def test_vehicle_create_requires_dispatcher(self):
        self.client.force_authenticate(self.citizen)
        denied = self.client.post(
            VEHICLES_API,
            {"plate_number": "PYR-9", "capacity_kg": "500.00"},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            VEHICLES_API,
            {"plate_number": "PYR-9", "capacity_kg": "500.00"},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        listed = self.client.get(VEHICLES_API)
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listed.data["results"]), 1)

    def test_collectors_directory(self):
        self.client.force_authenticate(self.dispatcher)
        response = self.client.get(COLLECTORS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [row["email"] for row in response.data["results"]],
            ["coll@example.com"],
        )

    def test_clustering_run_via_api_counts_honestly(self):
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000000",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        make_request(
            self.dispatcher,
            lat="0.000000",
            lon="0.000500",
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        make_request(
            self.dispatcher,
            lat=None,
            lon=None,
            consent=False,
            status_value=CollectionRequestStatus.SCHEDULED,
        )
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(CLUSTERING_API, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["eligible_count"], 2)
        self.assertEqual(response.data["excluded_no_location"], 1)
        self.assertEqual(response.data["batch_count"], 1)
        self.assertEqual(response.data["noise_count"], 0)
        self.assertEqual(
            response.data["algorithm"], "dbscan-haversine-v1"
        )

    def test_clustering_requires_dispatcher(self):
        self.client.force_authenticate(self.citizen)
        denied = self.client.post(CLUSTERING_API, {}, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        listed = self.client.get(CLUSTERING_API)
        self.assertEqual(listed.status_code, status.HTTP_403_FORBIDDEN)

    def test_clustering_rejects_bad_parameters(self):
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            CLUSTERING_API, {"eps_m": -1}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["parameters"]["code"], "invalid"
        )


# ---------------------------------------------------------------------
# API: routes
# ---------------------------------------------------------------------


class RouteApiTests(APITestCase):
    def setUp(self) -> None:
        self.dispatcher = make_user(
            "dispatch@example.com", role="plant_manager"
        )
        self.collector_a = make_user("a@example.com", role="collector")
        self.collector_b = make_user("b@example.com", role="collector")
        self.citizen = make_user("citizen@example.com")

    def _scheduled(self, collector_user, lon: str) -> CollectionRequest:
        return make_request(
            collector_user,
            lat="0.000000",
            lon=lon,
            status_value=CollectionRequestStatus.SCHEDULED,
        )

    def test_plan_route_via_api_returns_ordered_stops(self):
        a = self._scheduled(self.citizen, "0.000000")
        b = self._scheduled(self.citizen, "0.001000")
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
                "request_ids": [b.id, a.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["solver"],
                         "nearest-neighbour-haversine-v1")
        self.assertTrue(response.data["feasible"])
        self.assertEqual(
            [s["request"] for s in response.data["stops"]],
            [a.id, b.id],
        )
        self.assertIn(
            "NOT GNN/DRL", response.data["assumptions"]["label"]
        )
        self.assertEqual(response.data["stops"][0]["sequence"], 1)

    def test_plan_for_non_collector_is_400(self):
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.citizen.id,
                "service_date": "2026-12-01",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["collector_id"]["code"],
            "not_a_collector",
        )

    def test_plan_requires_dispatcher(self):
        self.client.force_authenticate(self.collector_a)
        response = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_plan_without_candidates_is_400(self):
        self.client.force_authenticate(self.dispatcher)
        response = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
                "request_ids": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["request_ids"]["code"],
            "no_routable_requests",
        )

    def test_route_visibility_is_scoped(self):
        self._scheduled(self.citizen, "0.000000")
        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
            },
            format="json",
        )
        route_id = created.data["id"]

        # Collector B must not see collector A's route.
        self.client.force_authenticate(self.collector_b)
        hidden = self.client.get(f"{ROUTES_API}{route_id}/")
        self.assertEqual(hidden.status_code, status.HTTP_404_NOT_FOUND)
        own_list = self.client.get(ROUTES_API)
        self.assertEqual(own_list.data["results"], [])

        # Collector A (owner) sees it in list + detail.
        self.client.force_authenticate(self.collector_a)
        own_detail = self.client.get(f"{ROUTES_API}{route_id}/")
        self.assertEqual(own_detail.status_code, status.HTTP_200_OK)
        own_list = self.client.get(ROUTES_API)
        self.assertEqual(len(own_list.data["results"]), 1)

    def test_override_via_api_appends_audit_and_recomputes(self):
        a = self._scheduled(self.citizen, "0.000000")
        b = self._scheduled(self.citizen, "0.001000")
        c = self._scheduled(self.citizen, "0.002000")
        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
                "request_ids": [a.id, b.id, c.id],
            },
            format="json",
        )
        route_id = created.data["id"]
        response = self.client.post(
            f"{ROUTES_API}{route_id}/override/",
            {
                "stop_request_ids": [c.id, b.id, a.id],
                "note": "driver radio",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [s["request"] for s in response.data["stops"]],
            [c.id, b.id, a.id],
        )
        audits = response.data["audit_events"]
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0]["action"], "manual_reorder")
        self.assertEqual(audits[0]["note"], "driver radio")
        self.assertEqual(
            [s["request_id"] for s in audits[0]["before"]["stops"]],
            [a.id, b.id, c.id],
        )

    def test_override_requires_dispatcher(self):
        self._scheduled(self.citizen, "0.000000")
        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
            },
            format="json",
        )
        route_id = created.data["id"]

        self.client.force_authenticate(self.collector_a)
        response = self.client.post(
            f"{ROUTES_API}{route_id}/override/",
            {"stop_request_ids": [CollectionRequest.objects.first().id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_override_set_is_400(self):
        a = self._scheduled(self.citizen, "0.000000")
        b = self._scheduled(self.citizen, "0.001000")
        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
                "request_ids": [a.id, b.id],
            },
            format="json",
        )
        route_id = created.data["id"]
        response = self.client.post(
            f"{ROUTES_API}{route_id}/override/",
            {"stop_request_ids": [a.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["details"]["stop_request_ids"]["code"],
            "invalid_stop_set",
        )

    def test_planning_twice_excludes_already_planned_requests(self):
        self._scheduled(self.citizen, "0.000000")
        self.client.force_authenticate(self.dispatcher)
        payload = {
            "collector_id": self.collector_a.id,
            "service_date": "2026-12-01",
        }
        first = self.client.post(ROUTES_API, payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        second = self.client.post(ROUTES_API, payload, format="json")
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            second.data["details"]["request_ids"]["code"],
            "no_routable_requests",
        )

    def test_completed_requests_complete_the_route_via_api(self):
        a = self._scheduled(self.citizen, "0.000000")
        b = self._scheduled(self.citizen, "0.001000")
        self.client.force_authenticate(self.dispatcher)
        created = self.client.post(
            ROUTES_API,
            {
                "collector_id": self.collector_a.id,
                "service_date": "2026-12-01",
                "request_ids": [a.id, b.id],
            },
            format="json",
        )
        route_id = created.data["id"]

        # Dispatcher drives the state machine to completion
        # (scheduled -> assigned -> in_progress -> completed).
        for request in (a, b):
            for target in ("assigned", "in_progress", "completed"):
                response = self.client.post(
                    f"{REQUESTS_API}{request.id}/transition/",
                    {"to_status": target},
                    format="json",
                )
                self.assertEqual(
                    response.status_code, status.HTTP_200_OK, response.data
                )
        detail = self.client.get(f"{ROUTES_API}{route_id}/")
        self.assertEqual(detail.data["status"], "completed")
