"""AI-based waste collection optimization tests (DBSCAN / GNN / DRL).

What this file proves, all against the test database:

1. **DBSCAN** uses real haversine clustering: clusters and noise (label
   -1) are persisted per run, parameters and data source are recorded,
   sample and real requests are never mixed by a scoped run, an empty
   input produces an honest empty run (not a crash), and the stage
   validates its parameters.
2. **Graph** builds only edges inside the distance threshold, the
   bidirectional ``edge_index`` is valid for GNN message passing, and
   node features are the documented 9 normalized values (finite).
3. **GNN** is a REAL PyTorch Geometric model: simulated labels are
   seeded and reproducible, training records measured loss/MAE, the
   artifact round-trips (train -> load -> predict), a non-edge pair is
   reported ``not_connected`` instead of receiving an invented number,
   and an untrained model raises ``GnnNotTrained``.
4. **DRL** enforces capacity INSIDE the environment (the illegal pickup
   is refused and the state does not change), penalises invalid
   actions, refills on depot return so overflowing clusters split into
   trips, produces plans whose per-trip waste never exceeds capacity,
   and the baseline comparison only claims a winner the numbers
   support (``not_comparable`` when the plans serve different waste).
5. **API permissions** are enforced by the backend: anonymous 401,
   citizen 403, collector read-only (403 on run), dispatcher can run.
6. **Integration**: the seeded 20 sample locations flow through
   DBSCAN -> graph -> GNN -> DRL -> route comparison, and the FAISS
   recommendation pipeline is untouched (legacy endpoint still reports
   ``rules-filter-ranker-v1`` with ``faiss.used == False``, the
   aggregate plant check still runs through the FAISS service).
"""
from __future__ import annotations

import io
import math
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.collection.clustering import haversine_m, run_clustering
from apps.collection.models import (
    ClusterAssignment,
    ClusteringRun,
    CollectionRequest,
    CollectionRequestStatus,
    Priority,
)
from apps.optimization import drl, gnn, services
from apps.optimization.graph import (
    EDGE_FEATURE_NAMES,
    NODE_FEATURE_NAMES,
    bidirectional_edge_index,
    build_edges,
    graph_stats,
    node_feature_matrix,
)
from apps.optimization.locations import (
    Location,
    OptimizationInputError,
    cluster_summary,
    collect_locations,
)
from apps.optimization.models import (
    Depot,
    DrlTrainingRun,
    GraphRun,
    GnnTrainingRun,
    RouteOptimizationRun,
)
from apps.plants.faiss_service import FAISS_METHOD

User = get_user_model()

LOCATIONS_API = "/api/v1/optimization/locations/"
DBSCAN_RUN_API = "/api/v1/optimization/dbscan/run/"
RESULTS_API = "/api/v1/optimization/results/"
LEGACY_RECOMMEND_API = "/api/v1/plants/recommend/"

PASSWORD = "OptPass2026!"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def make_user(email: str, role: str = "citizen") -> User:
    return User.objects.create_user(
        email=email, password=PASSWORD, role=role
    )


def make_request(
    user: User,
    *,
    lat: str | None,
    lon: str | None,
    qty: str = "50",
    demo: bool = True,
    code: str = "",
    priority: str = Priority.NORMAL,
    status_value: str = CollectionRequestStatus.SCHEDULED,
    note: str = "",
) -> CollectionRequest:
    return CollectionRequest.objects.create(
        requested_by=user,
        is_demo_request=demo,
        code=code,
        note=note,
        priority=priority,
        status=status_value,
        location_consent=lat is not None,
        latitude=Decimal(lat) if lat is not None else None,
        longitude=Decimal(lon) if lon is not None else None,
        estimated_weight_kg=Decimal(qty),
    )


def make_location(
    index: int,
    lat: float,
    lon: float,
    *,
    qty: float = 50.0,
    code: str = "",
    label: str = "",
    contamination: float = 5.0,
) -> Location:
    return Location(
        request_id=index + 1,
        code=code or f"S{index:03d}",
        label=label or f"Point {index}",
        latitude=lat,
        longitude=lon,
        quantity_kg=qty,
        quantity_source="user_entered_estimate",
        composition={"hdpe": qty * 0.6, "pp": qty * 0.4},
        contamination_percent=contamination,
        priority="normal",
        priority_norm=1 / 3,
        status="scheduled",
        is_demo=True,
    )


class ArtifactDirMixin:
    """Point artifact directories at throwaway temp dirs.

    The integration test rebuilds the FAISS plant index as part of the
    pipeline regression, so ``FAISS_INDEX_DIR`` must be isolated too --
    otherwise the test overwrites the checked-in ``backend/artifacts/
    faiss`` index with the test database's (empty) corpus.
    """

    def setUp(self):  # noqa: D102
        super().setUp()
        self.artifact_dir = Path(
            tempfile.mkdtemp(prefix="pyrox-opt-test-")
        )
        self._settings_override = override_settings(
            OPTIMIZATION_ARTIFACT_DIR=self.artifact_dir,
            FAISS_INDEX_DIR=str(self.artifact_dir / "faiss"),
        )
        self._settings_override.enable()
        self.addCleanup(self._settings_override.disable)
        self.addCleanup(shutil.rmtree, self.artifact_dir, True)


# ---------------------------------------------------------------------------
# 1. DBSCAN
# ---------------------------------------------------------------------------
class DbscanStageTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@opt.test", "administrator")
        self.citizen = make_user("citizen@opt.test", "citizen")

    def _four_near_and_one_far(self, *, demo: bool = True):
        coords = [
            ("11.2500", "75.7800"),
            ("11.2520", "75.7810"),
            ("11.2540", "75.7820"),
            ("11.2560", "75.7830"),
        ]
        for i, (lat, lon) in enumerate(coords):
            make_request(
                self.citizen, lat=lat, lon=lon, qty=str(40 + i),
                demo=demo, code=f"T{i:03d}",
            )
        make_request(
            self.citizen, lat="11.4500", lon="75.9500", qty="70",
            demo=demo, code="FAR",
        )

    def test_haversine_metric_is_great_circle_not_planar(self):
        """A 0.01 deg latitude gap is ~1.11 km, not "0.01 units"."""
        metres = haversine_m(11.25, 75.78, 11.26, 75.78)
        self.assertAlmostEqual(metres / 1000.0, 1.112, places=1)

    def test_clusters_and_noise_are_persisted(self):
        self._four_near_and_one_far()
        run = run_clustering(
            eps_m=1000, min_samples=2, created_by=self.admin,
            source="sample",
        )
        summary = cluster_summary(run)

        self.assertEqual(summary["eligible_count"], 5)
        self.assertEqual(summary["excluded_no_location"], 0)
        self.assertEqual(summary["cluster_count"], 1)
        self.assertEqual(summary["noise_count"], 1)
        self.assertEqual(run.batch_count, 1)

        cluster = summary["clusters"][0]
        self.assertEqual(cluster["request_count"], 4)
        self.assertEqual(
            sorted(m["code"] for m in cluster["members"]),
            ["T000", "T001", "T002", "T003"],
        )
        self.assertEqual(
            summary["noise"][0]["code"], "FAR"
        )

        # Raw labels (including -1) are stored for the UI.
        labels = set(
            ClusterAssignment.objects.filter(run=run)
            .values_list("label", flat=True)
        )
        self.assertEqual(labels, {0, -1})
        self.assertEqual(
            ClusterAssignment.objects.filter(run=run).count(), 5
        )

    def test_run_records_parameters_and_source(self):
        self._four_near_and_one_far()
        run = run_clustering(
            eps_m=1000, min_samples=3, created_by=self.admin,
            source="sample",
        )
        self.assertEqual(float(run.eps_m), 1000.0)
        self.assertEqual(run.min_samples, 3)
        self.assertEqual(run.source, "sample")
        self.assertEqual(float(run.earth_radius_m), 6371008.8)
        self.assertEqual(run.created_by, self.admin)

    def test_scoped_run_never_touches_real_requests(self):
        self._four_near_and_one_far(demo=True)
        real = make_request(
            self.citizen, lat="11.2510", lon="75.7805", qty="60",
            demo=False, code="REAL1",
        )
        run = run_clustering(
            eps_m=1000, min_samples=2, created_by=self.admin,
            source="sample",
        )
        real.refresh_from_db()
        self.assertIsNone(real.batch)
        self.assertFalse(
            ClusterAssignment.objects.filter(
                run=run, request=real
            ).exists()
        )
        # The demo population was clustered as usual.
        self.assertEqual(run.eligible_count, 5)

    def test_empty_input_is_an_honest_empty_run(self):
        run = run_clustering(
            eps_m=1000, min_samples=2, created_by=self.admin,
            source="sample",
        )
        self.assertEqual(run.eligible_count, 0)
        self.assertEqual(run.batch_count, 0)
        self.assertEqual(run.noise_count, 0)
        self.assertEqual(
            ClusterAssignment.objects.filter(run=run).count(), 0
        )

    def test_requests_without_coordinates_are_excluded_not_guessed(self):
        make_request(self.citizen, lat=None, lon=None, code="GEO0")
        make_request(
            self.citizen, lat="11.2500", lon="75.7800", code="GEO1"
        )
        run = run_clustering(
            eps_m=1000, min_samples=2, created_by=self.admin,
            source="sample",
        )
        self.assertEqual(run.eligible_count, 1)
        self.assertEqual(run.excluded_no_location, 1)

    def test_invalid_source_and_parameters_rejected(self):
        with self.assertRaises(ValueError):
            run_clustering(
                eps_m=1000, min_samples=2, created_by=self.admin,
                source="everyone",
            )
        with self.assertRaises(ValueError):
            run_clustering(
                eps_m=0, min_samples=2, created_by=self.admin,
                source="sample",
            )
        with self.assertRaises(ValueError):
            run_clustering(
                eps_m=1000, min_samples=1, created_by=self.admin,
                source="sample",
            )

    def test_stage_validates_inputs_before_running(self):
        with self.assertRaises(OptimizationInputError):
            services.dbscan_stage(
                eps_km=0, min_samples=2, source="sample",
                created_by=self.admin,
            )
        with self.assertRaises(OptimizationInputError):
            services.dbscan_stage(
                eps_km=3, min_samples=1, source="sample",
                created_by=self.admin,
            )
        with self.assertRaises(OptimizationInputError):
            services.dbscan_stage(
                eps_km=3, min_samples=2, source="nope",
                created_by=self.admin,
            )


# ---------------------------------------------------------------------------
# 2. Graph
# ---------------------------------------------------------------------------
class GraphStageTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@opt.test", "administrator")
        self.citizen = make_user("citizen@opt.test", "citizen")
        # A: B is 0.111 km north, C is 0.111 km north of B.
        self.locs = [
            make_location(0, 11.250, 75.780, qty=40),
            make_location(1, 11.251, 75.780, qty=55),
            make_location(2, 11.252, 75.780, qty=30),
        ]

    def test_only_pairs_inside_the_threshold_become_edges(self):
        edges = build_edges(self.locs, 0.15)
        pairs = {(e["source"], e["target"]) for e in edges}
        self.assertEqual(pairs, {(0, 1), (1, 2)})  # A-C excluded
        for edge in edges:
            self.assertLessEqual(edge["distance_km"], 0.15)
            self.assertIn("estimated_travel_time_min", edge)

    def test_bidirectional_edge_index_expands_both_directions(self):
        edges = build_edges(self.locs, 0.15)
        src, dst = bidirectional_edge_index(edges, len(self.locs))
        self.assertEqual(len(src), 2 * len(edges))
        self.assertEqual(len(dst), 2 * len(edges))
        for a, b in zip(src, dst):
            self.assertNotEqual(a, b)
            self.assertTrue(0 <= a < len(self.locs))
            self.assertTrue(0 <= b < len(self.locs))
        # Every undirected pair appears in both directions.
        directed = set(zip(src, dst))
        self.assertIn((0, 1), directed)
        self.assertIn((1, 0), directed)

    def test_node_features_are_the_documented_nine_finite_values(self):
        rows = node_feature_matrix(self.locs)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(NODE_FEATURE_NAMES), 9)
        self.assertEqual(len(EDGE_FEATURE_NAMES), 2)
        for row in rows:
            self.assertEqual(len(row), 9)
            for value in row:
                self.assertTrue(math.isfinite(value))
                self.assertGreaterEqual(value, 0.0)
                self.assertLessEqual(value, 1.0)
        # Latitude is min-max normalized: extremes are 0 and 1.
        lat_idx = NODE_FEATURE_NAMES.index("latitude_norm")
        self.assertEqual(min(r[lat_idx] for r in rows), 0.0)
        self.assertEqual(max(r[lat_idx] for r in rows), 1.0)

    def test_isolated_node_is_reported_not_hidden(self):
        far = make_location(3, 12.5, 76.9, qty=10)
        locs = self.locs + [far]
        edges = build_edges(locs, 0.15)
        stats = graph_stats(locs, edges)
        self.assertEqual(stats["node_count"], 4)
        self.assertEqual(stats["edge_count"], 2)
        self.assertEqual(stats["isolated_nodes"], [3])

    def test_graph_stage_persists_run_with_features(self):
        for i, loc in enumerate(self.locs):
            make_request(
                self.citizen,
                lat=str(loc.latitude), lon=str(loc.longitude),
                qty=str(loc.quantity_kg), demo=True, code=loc.code,
            )
        payload = services.graph_stage(
            source="sample", cluster_label=None, threshold_km=0.15,
            created_by=self.admin,
        )
        self.assertEqual(payload["stats"]["node_count"], 3)
        self.assertEqual(payload["stats"]["edge_count"], 2)
        self.assertEqual(payload["node_feature_names"], NODE_FEATURE_NAMES)
        self.assertEqual(payload["edge_feature_names"], EDGE_FEATURE_NAMES)

        run = GraphRun.objects.get(pk=payload["graph_run_id"])
        self.assertEqual(run.node_count, 3)
        self.assertEqual(run.edge_count, 2)
        self.assertEqual(len(run.node_ids), 3)
        self.assertEqual(float(run.threshold_km), 0.15)
        self.assertIn("GREAT-CIRCLE", payload["road_note"])

    def test_graph_stage_rejects_bad_threshold(self):
        with self.assertRaises(OptimizationInputError):
            services.graph_stage(
                source="sample", cluster_label=None, threshold_km=0,
                created_by=self.admin,
            )


# ---------------------------------------------------------------------------
# 3. GNN (real PyTorch Geometric)
# ---------------------------------------------------------------------------
class GnnStageTests(ArtifactDirMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("admin@opt.test", "administrator")
        # A line of 6 points spaced 0.111 km -> 5 edges at 0.15 km.
        self.locs = [
            make_location(i, 11.250 + i * 0.001, 75.780, qty=40 + i * 5)
            for i in range(6)
        ]
        self.edges = build_edges(self.locs, 0.15)
        self.assertEqual(len(self.edges), 5)

    def test_simulated_labels_are_seeded_and_labelled(self):
        first = gnn.simulated_travel_cost_min(
            0.111, seed=42, pair_key=(0, 1)
        )
        again = gnn.simulated_travel_cost_min(
            0.111, seed=42, pair_key=(0, 1)
        )
        other = gnn.simulated_travel_cost_min(
            0.111, seed=42, pair_key=(1, 2)
        )
        self.assertEqual(first, again)  # deterministic for a seed
        self.assertNotEqual(first, other)  # per-pair multiplier
        examples = gnn.build_training_examples(
            self.locs, self.edges, seed=42
        )
        self.assertEqual(len(examples), 5)
        self.assertEqual(
            {ex["label_source"] for ex in examples}, {"simulated"}
        )

    def test_train_records_measured_metrics_and_saves_artifact(self):
        metrics = gnn.train_edge_gnn(
            locations=self.locs, edges=self.edges, seed=42, epochs=5
        )
        self.assertEqual(metrics["method"], "gcn-edge-regression-v1")
        self.assertEqual(metrics["label_source"], "simulated")
        self.assertEqual(metrics["train_examples"] + metrics["val_examples"], 5)
        self.assertEqual(metrics["train_examples"], 4)  # 80/20 split
        self.assertEqual(metrics["val_examples"], 1)
        for key in ("train_loss_mse", "val_loss_mse", "val_mae_min"):
            self.assertTrue(math.isfinite(metrics[key]), key)
        self.assertTrue(
            (self.artifact_dir / metrics["artifact_name"]).exists()
        )
        self.assertEqual(metrics["node_feature_names"], NODE_FEATURE_NAMES)
        self.assertIn("GCNConv", metrics["architecture"])

    def test_predict_roundtrip_and_missing_edge_honest(self):
        metrics = gnn.train_edge_gnn(
            locations=self.locs, edges=self.edges, seed=42, epochs=5
        )
        result = gnn.predict_edge_costs(
            locations=self.locs,
            edges=self.edges,
            artifact_name=metrics["artifact_name"],
            pairs=None,
        )
        self.assertEqual(len(result["predictions"]), 5)
        self.assertEqual(result["not_connected"], [])
        for row in result["predictions"]:
            self.assertTrue(math.isfinite(row["predicted_cost_min"]))
            self.assertEqual(
                row["prediction_kind"], "gnn_experimental_estimate"
            )
        self.assertIn("not verified", result["disclaimer"])

        # Nodes 0 and 4 are 0.444 km apart -> outside the threshold, so
        # there is no edge: the model must NOT invent a number.
        gap = gnn.predict_edge_costs(
            locations=self.locs,
            edges=self.edges,
            artifact_name=metrics["artifact_name"],
            pairs=[(0, 4)],
        )
        self.assertEqual(gap["predictions"], [])
        self.assertEqual(gap["not_connected"], [{"source": 0, "target": 4}])

    def test_predict_without_training_raises_honestly(self):
        with self.assertRaises(gnn.GnnNotTrained):
            gnn.predict_edge_costs(
                locations=self.locs,
                edges=self.edges,
                artifact_name="never_trained.pt",
            )

    def test_training_needs_at_least_four_edges(self):
        with self.assertRaises(OptimizationInputError):
            gnn.train_edge_gnn(
                locations=self.locs[:3],
                edges=build_edges(self.locs[:3], 0.15),
                seed=42,
                epochs=5,
            )

    def test_stage_persists_training_run(self):
        # No graph yet -> honest validation error, nothing persisted.
        with self.assertRaises(OptimizationInputError):
            services.gnn_train_stage(
                epochs=5, seed=42, graph_run_id=None,
                created_by=self.admin,
            )
        self.assertEqual(GnnTrainingRun.objects.count(), 0)

    def test_gnn_stage_after_graph_roundtrip(self):
        # Build a graph over real rows first.
        citizen = make_user("citizen@opt.test", "citizen")
        for loc in self.locs:
            make_request(
                citizen, lat=str(loc.latitude), lon=str(loc.longitude),
                qty=str(loc.quantity_kg), demo=True, code=loc.code,
            )
        graph_payload = services.graph_stage(
            source="sample", cluster_label=None, threshold_km=0.15,
            created_by=self.admin,
        )
        train = services.gnn_train_stage(
            epochs=5, seed=7, graph_run_id=graph_payload["graph_run_id"],
            created_by=self.admin,
        )
        self.assertEqual(train["seed"], 7)
        record = GnnTrainingRun.objects.get(pk=train["gnn_run_id"])
        self.assertEqual(record.graph_run_id, graph_payload["graph_run_id"])
        self.assertEqual(record.label_source, "simulated")
        self.assertNotIn("/", record.artifact_name)  # name, never a path

        prediction = services.gnn_predict_stage(
            pairs=[[0, 1]],
            gnn_run_id=train["gnn_run_id"],
            graph_run_id=graph_payload["graph_run_id"],
        )
        self.assertEqual(len(prediction["predictions"]), 1)
        self.assertEqual(
            prediction["training_metrics"]["label_source"], "simulated"
        )


# ---------------------------------------------------------------------------
# 4. DRL environment + baseline + comparison
# ---------------------------------------------------------------------------
class DrlEnvironmentTests(TestCase):
    def setUp(self):
        self.locs = [
            make_location(0, 11.250, 75.780, qty=80),
            make_location(1, 11.252, 75.781, qty=80),
            make_location(2, 11.254, 75.782, qty=30),
        ]
        self.matrix, source = drl.build_cost_matrix(
            self.locs, depot_lat=11.2588, depot_lon=75.7804
        )
        self.assertEqual(source, "haversine")
        self.assertEqual(self.matrix.shape, (4, 4))
        self.env = drl.make_env(
            locations=self.locs, capacity_kg=100, cost_matrix=self.matrix
        )

    def tearDown(self):
        self.env.close()

    def test_observation_shape_matches_documented_formula(self):
        obs, _ = self.env.reset()
        n = len(self.locs)
        self.assertEqual(obs.shape, (4 * n + 3,))
        self.assertEqual(
            self.env.observation_space.shape, (4 * n + 3,)
        )
        self.assertEqual(self.env.action_space.n, n + 1)
        self.assertAlmostEqual(float(obs[: n + 1].sum()), 1.0, places=5)

    def test_capacity_is_enforced_inside_the_environment(self):
        obs, _ = self.env.reset()
        # Stop 0 (80 kg) fits in a 100 kg vehicle...
        obs, reward, term, trunc, info = self.env.step(0)
        self.assertFalse(info.get("invalid"))
        self.assertEqual(self.env.remaining_cap, 20.0)
        # ...stop 1 (80 kg) does NOT: the pickup is refused and the
        # state does not change at all.
        state_before = (
            self.env.visited.copy(), self.env.current,
            self.env.remaining_cap, self.env.collected_kg,
        )
        obs, reward, term, trunc, info = self.env.step(1)
        self.assertTrue(info["invalid"])
        self.assertEqual(
            info["reason"], "exceeds_remaining_capacity"
        )
        self.assertEqual(reward, drl.INVALID_ACTION_PENALTY)
        self.assertEqual(self.env.visited.tolist(),
                         state_before[0].tolist())
        self.assertEqual(self.env.current, state_before[1])
        self.assertEqual(self.env.remaining_cap, state_before[2])
        self.assertEqual(self.env.collected_kg, state_before[3])

    def test_invalid_actions_are_penalised(self):
        # Asking for the depot while already standing on it.
        self.env.reset()
        _, reward, _, _, info = self.env.step(len(self.locs))
        self.assertTrue(info["invalid"])
        self.assertEqual(info["reason"], "already_at_depot")
        self.assertEqual(reward, drl.INVALID_ACTION_PENALTY)

        # Visiting the same stop twice.
        self.env.reset()
        self.env.step(0)
        _, reward, _, _, info = self.env.step(0)
        self.assertTrue(info["invalid"])
        self.assertEqual(info["reason"], "already_visited")
        self.assertEqual(reward, drl.INVALID_ACTION_PENALTY)

        # Out-of-range action.
        _, reward, _, truncated, info = self.env.step(99)
        self.assertTrue(info["invalid"])
        self.assertEqual(info["reason"], "action_out_of_range")
        self.assertTrue(truncated)

    def test_depot_return_refills_and_starts_a_new_trip(self):
        self.env.reset()
        self.env.step(0)              # collect 80 kg
        self.assertEqual(self.env.remaining_cap, 20.0)
        _, reward, _, _, info = self.env.step(len(self.locs))  # depot
        self.assertFalse(info.get("invalid"))
        self.assertEqual(self.env.current, 0)
        self.assertEqual(self.env.remaining_cap, 100.0)  # refilled
        self.assertEqual(self.env.trip_count, 1)
        # The second stop now fits because capacity was refilled --
        # this is how an overflowing cluster splits into trips.
        _, reward, _, _, info = self.env.step(1)
        self.assertFalse(info.get("invalid"))
        self.assertEqual(self.env.collected_kg, 160.0)

    def test_completion_requires_every_stop_and_depot_return(self):
        self.env.reset()
        for action in (0, len(self.locs), 1, len(self.locs), 2):
            _, _, terminated, _, _ = self.env.step(action)
        self.assertFalse(terminated)  # still away from the depot
        _, reward, terminated, _, info = self.env.step(len(self.locs))
        self.assertTrue(terminated)
        self.assertTrue(info.get("completed"))
        self.assertEqual(self.env.visited.all(), True)
        self.assertGreater(reward, 0)  # completion bonus applied

    def test_scripted_plan_is_measured_correctly(self):
        # Capacity 100 kg with stops of 80/80/30 kg forces three trips
        # (each single pickup fits, pairs do not).
        self.env.reset()
        for action in (0, len(self.locs), 1, len(self.locs), 2,
                       len(self.locs)):
            self.env.step(action)
        plan = drl._plan_from_env(
            self.env, self.locs, self.matrix, 100.0
        )
        self.assertEqual(plan["trip_count"], 3)
        self.assertEqual(plan["locations_visited"], 3)
        self.assertEqual(plan["locations_unserved"], 0)
        self.assertEqual(plan["total_waste_kg"], 190.0)
        self.assertTrue(plan["feasible"])
        for trip in plan["trips"]:
            self.assertLessEqual(trip["waste_kg"], 100.0)
            # Trip distance = depot -> stops -> depot, measured from
            # the same cost matrix.
            self.assertGreater(trip["distance_km"], 0.0)

    def test_nearest_neighbour_splits_trips_within_capacity(self):
        locs = [
            make_location(i, 11.25 + i * 0.002, 75.78, qty=60)
            for i in range(4)
        ]
        matrix, _ = drl.build_cost_matrix(
            locs, depot_lat=11.2588, depot_lon=75.7804
        )
        plan = drl.nearest_neighbour_route(
            locations=locs, capacity_kg=100, cost_matrix=matrix
        )
        self.assertEqual(plan["locations_visited"], 4)
        self.assertEqual(plan["locations_unserved"], 0)
        self.assertTrue(plan["feasible"])
        self.assertEqual(plan["trip_count"], 4)  # 60+60 > 100 kg
        for trip in plan["trips"]:
            self.assertLessEqual(trip["waste_kg"], 100.0)

    def test_oversized_stop_is_reported_unserved_not_faked(self):
        locs = [
            make_location(0, 11.250, 75.780, qty=40),
            make_location(1, 11.252, 75.781, qty=500),  # > capacity
        ]
        matrix, _ = drl.build_cost_matrix(
            locs, depot_lat=11.2588, depot_lon=75.7804
        )
        plan = drl.nearest_neighbour_route(
            locations=locs, capacity_kg=100, cost_matrix=matrix
        )
        self.assertEqual(plan["locations_visited"], 1)
        self.assertEqual(plan["locations_unserved"], 1)
        self.assertEqual(
            plan["unserved"][0]["reason"],
            "quantity_exceeds_vehicle_capacity",
        )
        self.assertFalse(
            any("Point 1" in t["order_labels"] for t in plan["trips"])
        )

    def test_comparison_never_claims_a_winner_the_numbers_reject(self):
        short_waste = {
            "total_distance_km": 10.0, "total_waste_kg": 50.0,
            "trip_count": 1, "locations_visited": 1,
            "locations_unserved": 5, "capacity_utilization": 0.2,
        }
        full = {
            "total_distance_km": 30.0, "total_waste_kg": 300.0,
            "trip_count": 3, "locations_visited": 6,
            "locations_unserved": 0, "capacity_utilization": 0.5,
        }
        # Serving less waste while driving less is NOT a win.
        result = drl.compare_plans(short_waste, full)
        self.assertEqual(result["distance_winner"], "not_comparable")
        self.assertIn("different amounts of waste", result["distance_note"])

        same_a = dict(full, total_distance_km=30.0)
        same_b = dict(full, total_distance_km=25.0)
        result = drl.compare_plans(same_a, same_b)
        self.assertEqual(result["distance_winner"], "baseline")
        self.assertEqual(result["waste_winner"], "equal")

        result = drl.compare_plans(same_b, same_a)
        self.assertEqual(result["distance_winner"], "drl")

        equal = drl.compare_plans(full, dict(full))
        self.assertEqual(equal["distance_winner"], "equal")
        self.assertEqual(equal["waste_winner"], "equal")


# ---------------------------------------------------------------------------
# 5. PPO training (one real training run in the suite)
# ---------------------------------------------------------------------------
class DrlTrainingTests(ArtifactDirMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.locs = [
            make_location(0, 11.250, 75.780, qty=60),
            make_location(1, 11.252, 75.781, qty=60),
            make_location(2, 11.254, 75.782, qty=40),
        ]
        self.matrix, _ = drl.build_cost_matrix(
            self.locs, depot_lat=11.2588, depot_lon=75.7804
        )

    def test_train_save_load_and_rollout(self):
        metrics = drl.train_ppo(
            locations=self.locs, capacity_kg=150,
            cost_matrix=self.matrix, episodes=10, seed=42,
        )
        self.assertEqual(metrics["method"], "ppo-stable-baselines3-v1")
        self.assertEqual(metrics["seed"], 42)
        self.assertGreater(metrics["episodes_completed"], 0)
        self.assertGreater(metrics["timesteps"], 0)
        self.assertEqual(
            len(metrics["reward_history"]),
            metrics["episodes_completed"],
        )
        for value in metrics["reward_history"]:
            self.assertTrue(math.isfinite(value))
        self.assertTrue(
            (self.artifact_dir / metrics["artifact_name"]).exists()
        )

        plan = drl.route_from_policy(
            locations=self.locs, capacity_kg=150,
            cost_matrix=self.matrix,
            artifact_name=metrics["artifact_name"],
        )
        # The environment guarantees capacity feasibility regardless of
        # what the policy learned -- that is the contract under test.
        self.assertTrue(plan["feasible"])
        for trip in plan["trips"]:
            self.assertLessEqual(trip["waste_kg"], 150.0)
        self.assertEqual(plan["locations_visited"] +
                         plan["locations_unserved"], 3)
        self.assertIn(
            plan.get("completed"), (True, False)
        )  # rollout ended honestly either way

        baseline = drl.nearest_neighbour_route(
            locations=self.locs, capacity_kg=150,
            cost_matrix=self.matrix,
        )
        comparison = drl.compare_plans(plan, baseline)
        self.assertIn(
            comparison["distance_winner"],
            {"drl", "baseline", "equal", "not_comparable"},
        )
        self.assertIn("summary", comparison)

    def test_missing_artifact_is_reported_not_faked(self):
        with self.assertRaises(drl.DrlNotTrained):
            drl.route_from_policy(
                locations=self.locs, capacity_kg=150,
                cost_matrix=self.matrix,
                artifact_name="absent_model.zip",
            )


# ---------------------------------------------------------------------------
# 6. API permissions (backend-enforced)
# ---------------------------------------------------------------------------
class OptimizationApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("admin@opt.test", "administrator")
        self.manager = make_user("manager@opt.test", "plant_manager")
        self.collector = make_user("collector@opt.test", "collector")
        self.citizen = make_user("citizen@opt.test", "citizen")
        self.citizen2 = make_user("citizen2@opt.test", "citizen")
        # Two nearby demo points so a DBSCAN run with min_samples=2
        # produces a real cluster instead of pure noise.
        make_request(
            self.citizen2, lat="11.2500", lon="75.7800",
            qty="45", demo=True, code="API1",
        )
        make_request(
            self.citizen2, lat="11.2510", lon="75.7800",
            qty="35", demo=True, code="API2",
        )

    def test_anonymous_is_rejected(self):
        response = self.client.get(LOCATIONS_API)
        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )

    def test_citizen_cannot_read_locations(self):
        self.client.force_authenticate(self.citizen)
        response = self.client.get(LOCATIONS_API)
        self.assertEqual(
            response.status_code, status.HTTP_403_FORBIDDEN
        )

    def test_collector_can_read_but_not_run(self):
        self.client.force_authenticate(self.collector)
        response = self.client.get(LOCATIONS_API, {"source": "sample"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["count"], 2)

        response = self.client.post(
            DBSCAN_RUN_API,
            {"eps_km": 3, "min_samples": 2, "source": "sample"},
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_403_FORBIDDEN
        )

    def test_dispatcher_can_run_dbscan(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            DBSCAN_RUN_API,
            {"eps_km": 3, "min_samples": 2, "source": "sample"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertEqual(data["cluster_count"], 1)
        self.assertEqual(data["noise_count"], 0)
        self.assertEqual(data["eps_km"], 3.0)

    def test_manager_is_a_dispatcher_too(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            DBSCAN_RUN_API,
            {"eps_km": 3, "min_samples": 2, "source": "sample"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_invalid_source_is_a_validation_error(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            DBSCAN_RUN_API,
            {"eps_km": 3, "min_samples": 2, "source": "everyone"},
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )
        body = response.json()
        self.assertIn("details", body)
        self.assertIn("source", body["details"])

    def test_results_endpoint_lists_real_stored_runs(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(RESULTS_API)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(
            set(data), {"dbscan", "graph", "gnn", "drl", "route"}
        )
        # Nothing has run in this test database -> honest nulls.
        self.assertIsNone(data["dbscan"])
        self.assertIsNone(data["gnn"])

        self.client.post(
            DBSCAN_RUN_API,
            {"eps_km": 3, "min_samples": 2, "source": "sample"},
            format="json",
        )
        data = self.client.get(RESULTS_API).json()
        self.assertIsNotNone(data["dbscan"])
        self.assertIsNone(data["gnn"])


# ---------------------------------------------------------------------------
# 7. Integration: seeder -> 4 stages -> FAISS regression
# ---------------------------------------------------------------------------
class PipelineIntegrationTests(ArtifactDirMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("admin@opt.test", "administrator")
        call_command("seed_collection_demo")

    def test_seeder_is_idempotent_and_demo_only(self):
        requests_total = CollectionRequest.objects.count()
        demo_codes = set(
            CollectionRequest.objects.filter(
                is_demo_request=True
            ).values_list("code", flat=True)
        )
        self.assertEqual(len(demo_codes), 20)
        self.assertTrue(all(c.startswith("S") for c in demo_codes))

        out = io.StringIO()
        call_command("seed_collection_demo", stdout=out)
        self.assertIn("0 requests", out.getvalue())
        self.assertEqual(CollectionRequest.objects.count(), requests_total)

        # No real (non-demo) request exists or was created by seeding.
        self.assertEqual(
            CollectionRequest.objects.filter(
                is_demo_request=False
            ).count(),
            0,
        )
        # The illustrative depot is flagged as such.
        depot = Depot.objects.get(name="Kozhikode demo depot")
        self.assertTrue(depot.is_illustrative)

    def test_four_stage_chain_and_faiss_regression(self):
        locations, excluded = collect_locations(source="sample")
        self.assertEqual(len(locations), 20)
        self.assertEqual(excluded, 0)
        self.assertEqual(locations[0].code, "S001")
        self.assertEqual(locations[0].quantity_source,
                         "user_entered_estimate")

        # --- Stage 1: DBSCAN ------------------------------------------
        summary = services.dbscan_stage(
            eps_km=3.0, min_samples=2, source="sample",
            created_by=self.admin,
        )
        self.assertGreaterEqual(summary["cluster_count"], 1)
        self.assertEqual(
            summary["eligible_count"], 20
        )
        big = max(
            summary["clusters"], key=lambda c: c["request_count"]
        )
        label = big["label"]

        # --- Stage 2: graph over that cluster -------------------------
        graph_payload = services.graph_stage(
            source="sample", cluster_label=label, threshold_km=3.0,
            created_by=self.admin,
        )
        stats = graph_payload["stats"]
        self.assertEqual(stats["node_count"], big["request_count"])
        self.assertGreaterEqual(stats["edge_count"], 1)
        self.assertEqual(graph_payload["source"], "sample")
        self.assertEqual(graph_payload["cluster_label"], label)

        # --- Stage 3: GNN train + predict -----------------------------
        train = services.gnn_train_stage(
            epochs=5, seed=42,
            graph_run_id=graph_payload["graph_run_id"],
            created_by=self.admin,
        )
        self.assertEqual(train["label_source"], "simulated")
        for key in ("train_loss_mse", "val_loss_mse", "val_mae_min"):
            self.assertTrue(math.isfinite(train[key]), key)
        self.assertTrue(
            (self.artifact_dir / train["artifact_name"]).exists()
        )

        prediction = services.gnn_predict_stage(
            pairs=None,
            gnn_run_id=train["gnn_run_id"],
            graph_run_id=graph_payload["graph_run_id"],
        )
        self.assertEqual(
            len(prediction["predictions"]), stats["edge_count"]
        )

        # --- Stage 4: DRL train + route vs baseline -------------------
        drl_metrics = services.drl_train_stage(
            source="sample", cluster_label=label, capacity_kg=250,
            episodes=10, seed=42, created_by=self.admin,
        )
        self.assertGreater(drl_metrics["episodes_completed"], 0)
        self.assertEqual(drl_metrics["stop_count"],
                         big["request_count"])
        self.assertEqual(drl_metrics["capacity_kg"], 250.0)

        route = services.route_optimize_stage(
            source="sample", cluster_label=label, capacity_kg=250,
            created_by=self.admin,
        )
        self.assertEqual(route["capacity_kg"], 250.0)
        self.assertTrue(route["depot"]["is_illustrative"])
        for plan_key in ("drl", "baseline"):
            plan = route[plan_key]
            self.assertTrue(plan["feasible"], plan_key)
            for trip in plan["trips"]:
                self.assertLessEqual(trip["waste_kg"], 250.0)
            self.assertEqual(
                plan["locations_visited"]
                + plan["locations_unserved"],
                big["request_count"],
            )
        comparison = route["comparison"]
        # The deterministic baseline must serve every stop (all
        # quantities are well under the 250 kg capacity); the DRL plan
        # is only asserted to be feasible and to have collected
        # something -- its quality is measured, never assumed.
        self.assertEqual(comparison["baseline_unserved"], 0)
        self.assertGreater(comparison["drl_waste_kg"], 0)
        self.assertLessEqual(
            comparison["drl_waste_kg"],
            comparison["baseline_waste_kg"],
        )
        self.assertIn(
            comparison["distance_winner"],
            {"drl", "baseline", "equal", "not_comparable"},
        )
        if comparison["distance_winner"] == "not_comparable":
            # Honest path: the plans served different waste, so the
            # note must say exactly that.
            self.assertIn(
                "different amounts of waste",
                comparison["distance_note"],
            )

        # Everything is persisted and readable back.
        self.assertTrue(
            RouteOptimizationRun.objects.filter(
                cluster_label=label
            ).exists()
        )
        self.assertTrue(
            DrlTrainingRun.objects.filter(
                cluster_label=label
            ).exists()
        )

        # --- FAISS regression: optimization never replaced it ---------
        check = services.plant_compatibility_stage(
            source="sample", cluster_label=label
        )
        self.assertEqual(check["trace"]["method"], FAISS_METHOD)
        self.assertTrue(check["trace"]["faiss"]["used"])
        self.assertEqual(
            check["location_count"], big["request_count"]
        )
        # Contamination is a quantity-weighted batch value, and the
        # worst single location is reported next to it.
        self.assertGreaterEqual(
            check["worst_location_contamination_percent"],
            check["batch_contamination_percent"],
        )
        steps = check["trace"]["steps"]
        self.assertEqual(len(steps), 6)
        self.assertIn("step6_final_ranking", steps)

    def test_legacy_recommend_endpoint_untouched(self):
        """The pre-existing rules recommender still reports honestly."""
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(self.admin)
        response = client.get(
            LEGACY_RECOMMEND_API,
            {"material": "hdpe", "latitude": "11.2588",
             "longitude": "75.7804", "weight_kg": "100"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["method"], "rules-filter-ranker-v1")
        self.assertFalse(data["faiss"]["used"])
