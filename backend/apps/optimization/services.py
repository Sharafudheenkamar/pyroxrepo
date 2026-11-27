"""Orchestration for the 4-stage optimization workflow.

Each ``*_stage`` function runs ONE real algorithm, persists its result
and returns a JSON-safe dict for the dashboard/API. Stages are
connected: DBSCAN produces clusters -> a cluster selects the node set ->
the graph is built on exactly those nodes -> the GNN is trained on that
graph and its edge predictions become the DRL cost matrix -> the DRL
policy and the nearest-neighbour baseline are measured over the same
stops, depot and matrix.

Errors are typed (``OptimizationInputError`` -> validation error;
``GnnNotTrained``/``DrlNotTrained`` -> conflict; ``*Unavailable`` ->
503) so a missing model is reported honestly instead of being faked.
"""
from __future__ import annotations

from decimal import Decimal

from django.conf import settings

from apps.collection.clustering import run_clustering
from apps.collection.models import ClusteringRun

from . import drl, gnn
from .graph import (
    EDGE_FEATURE_NAMES,
    NODE_FEATURE_NAMES,
    build_edges,
    graph_stats,
    validate_graph,
)
from .locations import (
    OptimizationInputError,
    cluster_summary,
    collect_locations,
    latest_clustering_run,
)

DEFAULT_EPS_KM = 3.0
DEFAULT_MIN_SAMPLES = 2


def _depot():
    from .models import Depot

    depot = Depot.objects.filter(active=True).order_by("-is_illustrative", "name").first()
    if depot is None:
        raise OptimizationInputError(
            "No depot configured. Run 'python manage.py seed_collection_demo' "
            "or create a depot first."
        )
    return depot


def _vehicle_capacity(explicit) -> float:
    if explicit is not None:
        try:
            value = float(explicit)
        except (TypeError, ValueError):
            raise OptimizationInputError("capacity_kg must be a number.")
        if not 1 <= value <= 100_000:
            raise OptimizationInputError(
                "capacity_kg must be in [1, 100000]."
            )
        return value
    return float(settings.OPTIMIZATION_VEHICLE_CAPACITY_KG)


# ---------------------------------------------------------------------------
# Stage 1/2: DBSCAN
# ---------------------------------------------------------------------------
def dbscan_stage(
    *,
    eps_km: float | None,
    min_samples: int | None,
    source: str,
    created_by,
) -> dict:
    if eps_km is None:
        eps_km = DEFAULT_EPS_KM
    try:
        eps_km = float(eps_km)
    except (TypeError, ValueError):
        raise OptimizationInputError("eps_km must be a number.")
    if not 0.001 <= eps_km <= 100:
        raise OptimizationInputError("eps_km must be in [0.001, 100].")
    if min_samples is None:
        min_samples = DEFAULT_MIN_SAMPLES
    try:
        min_samples = int(min_samples)
    except (TypeError, ValueError):
        raise OptimizationInputError("min_samples must be an integer.")
    if not 2 <= min_samples <= 100:
        raise OptimizationInputError("min_samples must be in [2, 100].")
    if source not in ("all", "sample", "real"):
        raise OptimizationInputError(
            "source must be one of: all, sample, real."
        )

    run = run_clustering(
        eps_m=eps_km * 1000.0,
        min_samples=min_samples,
        created_by=created_by,
        source=source,
    )
    return cluster_summary(run)


def latest_dbscan_stage(source: str = "all") -> dict | None:
    run = latest_clustering_run(source)
    if run is None:
        return None
    return cluster_summary(run)


# ---------------------------------------------------------------------------
# Stage 3a: graph
# ---------------------------------------------------------------------------
def graph_stage(
    *,
    source: str,
    cluster_label: int | None,
    threshold_km: float | None,
    created_by,
) -> dict:
    from .models import GraphRun

    if threshold_km is None:
        threshold_km = settings.OPTIMIZATION_GRAPH_THRESHOLD_KM
    try:
        threshold_km = float(threshold_km)
    except (TypeError, ValueError):
        raise OptimizationInputError("threshold_km must be a number.")
    if not 0.01 <= threshold_km <= 500:
        raise OptimizationInputError("threshold_km must be in [0.01, 500].")
    if cluster_label is not None:
        try:
            cluster_label = int(cluster_label)
        except (TypeError, ValueError):
            raise OptimizationInputError("cluster_label must be an integer.")
        if cluster_label < -1:
            raise OptimizationInputError("cluster_label must be >= -1.")

    locations, excluded = collect_locations(
        source=source, cluster_label=cluster_label
    )
    validate_graph(locations, edges := build_edges(locations, threshold_km))
    stats = graph_stats(locations, edges)

    run = GraphRun.objects.create(
        source=source,
        cluster_label=cluster_label,
        threshold_km=Decimal(str(threshold_km)),
        node_ids=[loc.request_id for loc in locations],
        edges=edges,
        node_count=stats["node_count"],
        edge_count=stats["edge_count"],
        node_feature_names=NODE_FEATURE_NAMES,
        edge_feature_names=EDGE_FEATURE_NAMES,
        excluded_no_location=excluded,
        created_by=created_by,
    )
    return _graph_payload(run, locations, edges, stats)


def _graph_payload(run, locations, edges, stats) -> dict:
    return {
        "graph_run_id": run.pk,
        "source": run.source,
        "cluster_label": run.cluster_label,
        "threshold_km": float(run.threshold_km),
        "node_ids": run.node_ids,
        "edges": edges,
        "node_feature_names": NODE_FEATURE_NAMES,
        "edge_feature_names": EDGE_FEATURE_NAMES,
        "stats": stats,
        "excluded_no_location": run.excluded_no_location,
        "locations": [loc.as_dict() for loc in locations],
        "created_at": run.created_at.isoformat(),
        "road_note": (
            "Edges use GREAT-CIRCLE (haversine) distance only. Road "
            "network connectivity is not available in this project and "
            "is not invented; straight-line distance is never "
            "presented as road distance."
        ),
    }


def latest_graph_stage() -> tuple | None:
    from .models import GraphRun

    run = GraphRun.objects.order_by("-created_at").first()
    if run is None:
        return None
    locations, _ = collect_locations(
        source=run.source, cluster_label=run.cluster_label
    )
    # Node set must match what was persisted (rows may have changed).
    if [loc.request_id for loc in locations] != run.node_ids:
        locations = _locations_for_node_ids(run, locations)
    stats = graph_stats(locations, run.edges)
    return _graph_payload(run, locations, run.edges, stats)


def _locations_for_node_ids(run, locations):
    from apps.collection.models import CollectionRequest

    order = {rid: i for i, rid in enumerate(run.node_ids)}
    qs = CollectionRequest.objects.filter(
        pk__in=run.node_ids
    ).select_related("submission")
    rebuilt = []
    for req in qs:
        from .locations import Location, PRIORITY_ORDER

        if req.latitude is None or req.longitude is None:
            continue
        sub = req.submission
        qty = (
            float(req.estimated_weight_kg)
            if req.estimated_weight_kg is not None
            else (float(sub.total_kg) if sub and sub.total_kg else 0.0)
        )
        comp = (
            {
                s: float(q)
                for s, q in sub.composition().items()
                if s in ("hdpe", "pp", "ldpe", "pet") and float(q) > 0
            }
            if sub
            else {}
        )
        rebuilt.append(
            Location(
                request_id=req.pk,
                code=req.code or "",
                label=(
                    sub.location_text
                    if sub and sub.location_text
                    else f"Request #{req.pk}"
                ),
                latitude=float(req.latitude),
                longitude=float(req.longitude),
                quantity_kg=qty,
                quantity_source=(
                    "user_entered_estimate"
                    if req.estimated_weight_kg is not None
                    else "submission_total" if sub else "none"
                ),
                composition=comp,
                contamination_percent=(
                    float(sub.contamination_percent) if sub else 0.0
                ),
                priority=req.priority,
                priority_norm=PRIORITY_ORDER.get(req.priority, 1 / 3),
                status=req.status,
                is_demo=bool(req.is_demo_request),
            )
        )
    rebuilt.sort(key=lambda loc: order.get(loc.request_id, 10**9))
    return rebuilt


def load_graph_context(graph_run_id=None) -> tuple:
    """Return (GraphRun, locations, edges) for a graph run."""
    from .models import GraphRun

    if graph_run_id is not None:
        run = GraphRun.objects.filter(pk=graph_run_id).first()
        if run is None:
            raise OptimizationInputError("Unknown graph run.")
    else:
        run = GraphRun.objects.order_by("-created_at").first()
        if run is None:
            raise OptimizationInputError(
                "No graph built yet -- run 'Build Graph' first."
            )
    locations, _ = collect_locations(
        source=run.source, cluster_label=run.cluster_label
    )
    if [loc.request_id for loc in locations] != run.node_ids:
        locations = _locations_for_node_ids(run, locations)
    if len(locations) != run.node_count:
        raise OptimizationInputError(
            "The location set changed since this graph was built "
            "(requests were added or removed). Rebuild the graph."
        )
    return run, locations, run.edges


# ---------------------------------------------------------------------------
# Stage 3b: GNN
# ---------------------------------------------------------------------------
def gnn_train_stage(
    *,
    epochs: int | None,
    seed: int | None,
    graph_run_id: int | None,
    created_by,
) -> dict:
    from .models import GnnTrainingRun

    if epochs is None:
        epochs = settings.OPTIMIZATION_GNN_EPOCHS
    if seed is None:
        seed = settings.OPTIMIZATION_GNN_SEED
    try:
        epochs, seed = int(epochs), int(seed)
    except (TypeError, ValueError):
        raise OptimizationInputError("epochs and seed must be integers.")

    run, locations, edges = load_graph_context(graph_run_id)
    metrics = gnn.train_edge_gnn(
        locations=locations, edges=edges, seed=seed, epochs=epochs
    )
    record = GnnTrainingRun.objects.create(
        graph_run=run,
        method=metrics["method"],
        label_source=metrics["label_source"],
        seed=seed,
        epochs=epochs,
        train_examples=metrics["train_examples"],
        val_examples=metrics["val_examples"],
        train_loss=metrics["train_loss_mse"],
        val_loss=metrics["val_loss_mse"],
        val_mae=metrics["val_mae_min"],
        artifact_name=metrics["artifact_name"],
        metrics=metrics,
        created_by=created_by,
    )
    payload = dict(metrics)
    payload["gnn_run_id"] = record.pk
    payload["graph_run_id"] = run.pk
    return payload


def gnn_predict_stage(
    *,
    pairs: list | None,
    gnn_run_id: int | None,
    graph_run_id: int | None,
) -> dict:
    from .models import GnnTrainingRun

    if gnn_run_id is not None:
        record = GnnTrainingRun.objects.filter(pk=gnn_run_id).first()
        if record is None:
            raise OptimizationInputError("Unknown GNN training run.")
    else:
        record = GnnTrainingRun.objects.order_by("-created_at").first()
        if record is None:
            raise gnn.GnnNotTrained(
                "No trained GNN exists yet -- train the model first."
            )
    run, locations, edges = load_graph_context(
        graph_run_id if graph_run_id is not None else record.graph_run_id
    )
    parsed_pairs = None
    if pairs:
        parsed_pairs = []
        for pair in pairs:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise OptimizationInputError(
                    "Each pair must be [node_index, node_index]."
                )
            try:
                a, b = int(pair[0]), int(pair[1])
            except (TypeError, ValueError):
                raise OptimizationInputError("Node indices must be integers.")
            if not (0 <= a < len(locations) and 0 <= b < len(locations)):
                raise OptimizationInputError(
                    "Node index out of range for this graph."
                )
            if a == b:
                raise OptimizationInputError("A node cannot pair with itself.")
            parsed_pairs.append((a, b))

    payload = gnn.predict_edge_costs(
        locations=locations,
        edges=edges,
        artifact_name=record.artifact_name,
        pairs=parsed_pairs,
    )
    payload["gnn_run_id"] = record.pk
    payload["graph_run_id"] = run.pk
    payload["training_metrics"] = {
        "epochs": record.epochs,
        "train_loss_mse": record.train_loss,
        "val_loss_mse": record.val_loss,
        "val_mae_min": record.val_mae,
        "label_source": record.label_source,
    }
    return payload


# ---------------------------------------------------------------------------
# Stage 4: DRL + baseline
# ---------------------------------------------------------------------------
def _gnn_cost_lookup(locations, edges) -> tuple[dict, str]:
    """Predicted edge minutes for the CURRENT graph, if a model exists."""
    from .models import GnnTrainingRun

    record = GnnTrainingRun.objects.order_by("-created_at").first()
    if record is None:
        return {}, "haversine"
    try:
        payload = gnn.predict_edge_costs(
            locations=locations,
            edges=edges,
            artifact_name=record.artifact_name,
            pairs=None,
        )
    except (gnn.GnnNotTrained, OptimizationInputError):
        return {}, "haversine"
    lookup: dict[tuple[int, int], float] = {}
    for row in payload["predictions"]:
        key = tuple(sorted((row["source"], row["target"])))
        lookup[key] = row["predicted_cost_min"]
    return lookup, "gnn"


def drl_train_stage(
    *,
    source: str,
    cluster_label: int | None,
    capacity_kg,
    episodes: int | None,
    seed: int | None,
    created_by,
) -> dict:
    from .models import DrlTrainingRun

    if episodes is None:
        episodes = settings.OPTIMIZATION_DRL_EPISODES
    if seed is None:
        seed = settings.OPTIMIZATION_DRL_SEED
    try:
        episodes, seed = int(episodes), int(seed)
    except (TypeError, ValueError):
        raise OptimizationInputError("episodes and seed must be integers.")
    capacity = _vehicle_capacity(capacity_kg)

    locations, _ = collect_locations(
        source=source, cluster_label=cluster_label
    )
    if not locations:
        raise OptimizationInputError(
            "No locations with coordinates in this scope -- run DBSCAN "
            "and pick a cluster first."
        )
    depot = _depot()
    costs, cost_source = _cost_matrix_for(locations, source, cluster_label)
    metrics = drl.train_ppo(
        locations=locations,
        capacity_kg=capacity,
        cost_matrix=costs,
        episodes=episodes,
        seed=seed,
    )
    record = DrlTrainingRun.objects.create(
        source=source,
        cluster_label=cluster_label,
        node_ids=[loc.request_id for loc in locations],
        depot=depot,
        capacity_kg=Decimal(str(capacity)),
        method=metrics["method"],
        seed=seed,
        episodes=metrics["episodes_completed"],
        timesteps=metrics["timesteps"],
        reward_history=metrics["reward_history"],
        artifact_name=metrics["artifact_name"],
        cost_source=cost_source,
        created_by=created_by,
    )
    payload = dict(metrics)
    payload["drl_run_id"] = record.pk
    payload["cost_source"] = cost_source
    payload["stop_count"] = len(locations)
    payload["capacity_kg"] = capacity
    payload["cluster_label"] = cluster_label
    return payload


def _cost_matrix_for(locations, source, cluster_label):
    """Cost matrix from GNN predictions when they cover this node set."""
    from .models import GraphRun

    run = None
    for candidate in GraphRun.objects.order_by("-created_at"):
        if candidate.node_ids == [loc.request_id for loc in locations]:
            run = candidate
            break
    if run is None:
        costs, gnn_flag = {}, "haversine"
    else:
        costs, gnn_flag = _gnn_cost_lookup(locations, run.edges)
    matrix, matrix_source = drl.build_cost_matrix(
        locations,
        depot_lat=float(_depot().latitude),
        depot_lon=float(_depot().longitude),
        gnn_costs=costs,
    )
    if gnn_flag == "haversine":
        matrix_source = "haversine"
    return matrix, matrix_source


def route_optimize_stage(
    *,
    source: str,
    cluster_label: int | None,
    capacity_kg,
    created_by,
) -> dict:
    from .models import DrlTrainingRun, RouteOptimizationRun

    capacity = _vehicle_capacity(capacity_kg)
    locations, _ = collect_locations(
        source=source, cluster_label=cluster_label
    )
    if not locations:
        raise OptimizationInputError(
            "No locations with coordinates in this scope."
        )

    training = (
        DrlTrainingRun.objects.filter(source=source)
        .order_by("-created_at")
        .first()
    )
    if training is None or training.node_ids != [
        loc.request_id for loc in locations
    ]:
        raise drl.DrlNotTrained(
            "No PPO model trained for this exact stop set -- run "
            "'Train PPO' for this cluster first."
        )

    depot = _depot()
    costs, cost_source = _cost_matrix_for(locations, source, cluster_label)
    drl_plan = drl.route_from_policy(
        locations=locations,
        capacity_kg=capacity,
        cost_matrix=costs,
        artifact_name=training.artifact_name,
    )
    baseline_plan = drl.nearest_neighbour_route(
        locations=locations,
        capacity_kg=capacity,
        cost_matrix=costs,
    )
    comparison = drl.compare_plans(drl_plan, baseline_plan)

    record = RouteOptimizationRun.objects.create(
        drl_run=training,
        source=source,
        cluster_label=cluster_label,
        node_ids=[loc.request_id for loc in locations],
        depot=depot,
        capacity_kg=Decimal(str(capacity)),
        cost_source=cost_source,
        drl_plan=drl_plan,
        baseline_plan=baseline_plan,
        comparison=comparison,
        unserved=drl_plan.get("unserved", []),
        created_by=created_by,
    )
    return {
        "route_run_id": record.pk,
        "source": source,
        "cluster_label": cluster_label,
        "capacity_kg": capacity,
        "cost_source": cost_source,
        "depot": {
            "name": depot.name,
            "latitude": float(depot.latitude),
            "longitude": float(depot.longitude),
            "is_illustrative": depot.is_illustrative,
        },
        "drl": drl_plan,
        "baseline": baseline_plan,
        "comparison": comparison,
        "locations": [loc.as_dict() for loc in locations],
        "training": {
            "drl_run_id": training.pk,
            "episodes": training.episodes,
            "mean_reward": (
                round(
                    sum(training.reward_history)
                    / len(training.reward_history),
                    4,
                )
                if training.reward_history
                else None
            ),
        },
        "created_at": record.created_at.isoformat(),
    }


def plant_compatibility_stage(*, source: str, cluster_label: int | None) -> dict:
    """FAISS check for the AGGREGATE waste of a selected cluster.

    The optimization pipeline never replaces plant recommendation: this
    simply feeds the cluster's combined composition/quantity through the
    EXISTING FAISS service so the dashboard can show which eligible
    plants could accept the aggregated batch (waste-compatibility rule).
    """
    from apps.plants.faiss_service import recommend as faiss_recommend

    locations, _ = collect_locations(
        source=source, cluster_label=cluster_label
    )
    if not locations:
        raise OptimizationInputError("No locations in this scope.")
    composition: dict[str, Decimal] = {}
    total = Decimal("0")
    worst_contamination = Decimal("0")
    weighted_contamination = Decimal("0")  # sum(qty_i * c_i)
    for loc in locations:
        for slug, value in (loc.composition or {}).items():
            composition[slug] = composition.get(slug, Decimal("0")) + Decimal(
                str(value)
            )
        total += Decimal(str(loc.quantity_kg))
        weighted_contamination += Decimal(str(loc.quantity_kg)) * Decimal(
            str(loc.contamination_percent)
        )
        worst_contamination = max(
            worst_contamination, Decimal(str(loc.contamination_percent))
        )
    if not composition or total <= 0:
        raise OptimizationInputError(
            "The selected locations have no usable composition/quantity "
            "data to check."
        )
    # Batch contamination for the aggregate = quantity-weighted mean of
    # the per-location percentages (physically the right mixing rule).
    # The worst single location is reported alongside for transparency.
    batch_contamination = (weighted_contamination / total).quantize(
        Decimal("0.01")
    )
    lat = sum(loc.latitude for loc in locations) / len(locations)
    lon = sum(loc.longitude for loc in locations) / len(locations)
    trace = faiss_recommend(
        composition=composition,
        total_kg=total,
        contamination_percent=batch_contamination,
        latitude=Decimal(str(lat)),
        longitude=Decimal(str(lon)),
        location_text=f"Aggregate of {len(locations)} collection points",
        collection_required=True,
        top_n=3,
    )
    return {
        "location_count": len(locations),
        "aggregate_composition": {k: float(v) for k, v in composition.items()},
        "aggregate_total_kg": float(total),
        "batch_contamination_percent": float(batch_contamination),
        "worst_location_contamination_percent": float(worst_contamination),
        "contamination_note": (
            "The aggregate batch contamination is the QUANTITY-WEIGHTED "
            "mean of the per-location percentages; the worst single "
            "location is reported alongside."
        ),
        "trace": trace,
        "note": (
            "Plant recommendation comes from the EXISTING FAISS "
            "pipeline; optimization only sequences the pickup."
        ),
    }
