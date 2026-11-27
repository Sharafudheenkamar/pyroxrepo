"""Dashboard page: AI-Based Waste Collection Optimization.

Server-side actions (the DRF API is JWT-only, so a session page cannot
call it -- docs/DECISIONS.md D-006): every button POSTs here and the
view runs the REAL algorithm through ``apps.optimization.services``.

Honesty rules for this page:

* nothing is rendered as "done" until the corresponding stage has run
  in this request or exists in the database (a fresh page shows empty
  states, never plausible-looking numbers);
* every algorithm error is surfaced as a flash message (validation,
  not-trained, service-unavailable) instead of being swallowed;
* sample vs real data is labelled explicitly and never mixed silently;
* the map only draws what the stages actually produced.
"""
from __future__ import annotations

import json

from django.conf import settings
from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from apps.optimization import drl, gnn, services
from apps.optimization.locations import (
    OptimizationInputError,
    collect_locations,
    latest_clustering_run,
)
from apps.optimization.models import (
    DrlTrainingRun,
    GnnTrainingRun,
    GraphRun,
    RouteOptimizationRun,
)

from .views import dashboard_required  # reuse the same role gate

SOURCE_LABELS = {"all": "All requests", "sample": "Sample/demo", "real": "Real"}


def _safe_source(raw) -> str:
    source = (raw or "sample").strip()
    return source if source in SOURCE_LABELS else "sample"


def _cluster_choices(source: str) -> list[dict]:
    """Clusters of the latest run for this source (for the select)."""
    run = latest_clustering_run(source)
    if run is None:
        return []
    from apps.optimization.locations import cluster_summary

    summary = cluster_summary(run)
    choices = [
        {
            "label": c["label"],
            "request_count": c["request_count"],
            "total_quantity_kg": c["total_quantity_kg"],
        }
        for c in summary["clusters"]
    ]
    if summary["noise_count"]:
        choices.append(
            {
                "label": -1,
                "request_count": summary["noise_count"],
                "total_quantity_kg": sum(
                    m["quantity_kg"] for m in summary["noise"]
                ),
            }
        )
    return choices


def _map_payload(source: str, cluster_label) -> dict:
    """Markers/edges/route for the Leaflet map -- only what exists."""
    locations, _ = collect_locations(
        source=source, cluster_label=cluster_label
    )
    markers = [
        {
            "id": loc.request_id,
            "code": loc.code,
            "label": loc.label,
            "lat": loc.latitude,
            "lon": loc.longitude,
            "quantity_kg": loc.quantity_kg,
            "quantity_source": loc.quantity_source,
            "composition": loc.composition,
            "contamination_percent": loc.contamination_percent,
            "priority": loc.priority,
            "is_demo": loc.is_demo,
        }
        for loc in locations
    ]

    # DBSCAN colours come from the latest run's persisted assignments.
    clustering = latest_clustering_run(source)
    labels: dict[int, int] = {}
    if clustering is not None:
        from apps.optimization.locations import cluster_summary

        summary = cluster_summary(clustering)
        for bucket in summary["clusters"]:
            for member in bucket["members"]:
                labels[member["request_id"]] = bucket["label"]
        for member in summary["noise"]:
            labels[member["request_id"]] = -1
    for marker in markers:
        marker["cluster"] = labels.get(marker["id"])

    # Graph edges (node index -> marker) from the latest graph run.
    edges = []
    graph = GraphRun.objects.order_by("-created_at").first()
    if graph is not None and graph.node_ids:
        by_id = {m["id"]: m for m in markers}
        for edge in graph.edges:
            a_id = graph.node_ids[edge["source"]]
            b_id = graph.node_ids[edge["target"]]
            if a_id in by_id and b_id in by_id:
                edges.append(
                    {
                        "from": [by_id[a_id]["lat"], by_id[a_id]["lon"]],
                        "to": [by_id[b_id]["lat"], by_id[b_id]["lon"]],
                        "distance_km": edge["distance_km"],
                    }
                )

    # Route polylines from the latest optimization run.
    routes = []
    route_run = RouteOptimizationRun.objects.order_by("-created_at").first()
    if route_run is not None:
        by_id = {m["id"]: m for m in markers}
        depot = None
        if route_run.depot is not None:
            depot = [
                float(route_run.depot.latitude),
                float(route_run.depot.longitude),
            ]
        for key, colour in (("drl_plan", "#d34f07"), ("baseline_plan", "#4a5bd4")):
            plan = getattr(route_run, key) or {}
            trips = []
            for trip in plan.get("trips", []):
                points = [depot] if depot else []
                for idx in trip.get("stops", []):
                    # stops are POSITIONS in the node list of that run
                    node_id = (
                        route_run.node_ids[idx]
                        if 0 <= idx < len(route_run.node_ids)
                        else None
                    )
                    marker = by_id.get(node_id)
                    if marker:
                        points.append([marker["lat"], marker["lon"]])
                if depot:
                    points.append(depot)
                if len(points) >= 2:
                    trips.append(points)
            routes.append(
                {"kind": key, "colour": colour, "trips": trips}
            )

    return {"markers": markers, "edges": edges, "routes": routes}


@dashboard_required
@require_http_methods(["GET", "POST"])
def optimization(request: HttpRequest) -> HttpResponse:
    """AI-Based Waste Collection Optimization (4 stages)."""
    source = _safe_source(
        request.POST.get("source")
        if request.method == "POST"
        else request.GET.get("source")
    )
    context: dict = {
        "source": source,
        "source_labels": SOURCE_LABELS,
        "stage_results": {},
    }

    if request.method == "POST":
        action = request.POST.get("action")
        cluster_raw = (request.POST.get("cluster_label") or "").strip()
        cluster_label = int(cluster_raw) if cluster_raw.lstrip("-").isdigit() else None
        try:
            if action == "dbscan":
                summary = services.dbscan_stage(
                    eps_km=request.POST.get("eps_km") or services.DEFAULT_EPS_KM,
                    min_samples=request.POST.get("min_samples")
                    or services.DEFAULT_MIN_SAMPLES,
                    source=source,
                    created_by=request.user,
                )
                context["stage_results"]["dbscan"] = summary
                context["cluster_choices"] = _cluster_choices(source)
                messages.success(
                    request,
                    f"DBSCAN ran: {summary['cluster_count']} cluster(s), "
                    f"{summary['noise_count']} noise point(s), "
                    f"{summary['eligible_count']} location(s) clustered.",
                )
            elif action == "graph":
                payload = services.graph_stage(
                    source=source,
                    cluster_label=cluster_label,
                    threshold_km=request.POST.get("threshold_km"),
                    created_by=request.user,
                )
                context["stage_results"]["graph"] = payload
                messages.success(
                    request,
                    f"Graph built: {payload['stats']['node_count']} nodes, "
                    f"{payload['stats']['edge_count']} edges.",
                )
            elif action == "gnn_train":
                payload = services.gnn_train_stage(
                    epochs=request.POST.get("epochs"),
                    seed=request.POST.get("seed"),
                    graph_run_id=None,
                    created_by=request.user,
                )
                context["stage_results"]["gnn_train"] = payload
                messages.success(
                    request,
                    f"GNN trained ({payload['epochs']} epochs): "
                    f"train loss {payload['train_loss_mse']}, "
                    f"val loss {payload['val_loss_mse']}, "
                    f"val MAE {payload['val_mae_min']} min "
                    f"({payload['label_source']} labels).",
                )
            elif action == "gnn_predict":
                payload = services.gnn_predict_stage(
                    pairs=None, gnn_run_id=None, graph_run_id=None
                )
                context["stage_results"]["gnn_predict"] = payload
                messages.success(
                    request,
                    f"Predicted travel cost for "
                    f"{len(payload['predictions'])} graph edge(s).",
                )
            elif action == "drl_train":
                payload = services.drl_train_stage(
                    source=source,
                    cluster_label=cluster_label,
                    capacity_kg=request.POST.get("capacity_kg"),
                    episodes=request.POST.get("episodes"),
                    seed=request.POST.get("seed"),
                    created_by=request.user,
                )
                context["stage_results"]["drl_train"] = payload
                messages.success(
                    request,
                    f"PPO trained: {payload['episodes_completed']} episodes "
                    f"({payload['timesteps']} timesteps), mean reward "
                    f"{payload['mean_episode_reward']}.",
                )
            elif action == "optimize":
                payload = services.route_optimize_stage(
                    source=source,
                    cluster_label=cluster_label,
                    capacity_kg=request.POST.get("capacity_kg"),
                    created_by=request.user,
                )
                context["stage_results"]["optimize"] = payload
                comp = payload["comparison"]
                messages.success(
                    request,
                    "Route optimized. " + comp["summary"],
                )
            elif action == "plant_check":
                payload = services.plant_compatibility_stage(
                    source=source, cluster_label=cluster_label
                )
                context["stage_results"]["plant_check"] = payload
                step4 = payload["trace"]["steps"]["step4_eligibility_filtering"]
                messages.success(
                    request,
                    f"FAISS plant check for the aggregate batch: "
                    f"{step4['eligible']} eligible plant(s).",
                )
            else:
                messages.error(request, "Unknown action.")
        except (
            OptimizationInputError,
            ValueError,
            gnn.GnnNotTrained,
            drl.DrlNotTrained,
        ) as exc:
            messages.error(request, str(exc))
        except (gnn.GnnUnavailable, drl.DrlUnavailable) as exc:
            messages.error(request, str(exc))
        except Exception as exc:  # pragma: no cover - unexpected
            messages.error(
                request,
                f"The algorithm could not run: {type(exc).__name__}: {exc}",
            )

    # --- always-rendered page state (real DB reads) ---------------------
    locations, excluded = collect_locations(source=source)
    context["locations"] = locations
    context["excluded_no_location"] = excluded
    context["location_count"] = len(locations)
    context["sample_count"] = sum(1 for loc in locations if loc.is_demo)
    context["real_count"] = len(locations) - context["sample_count"]
    context["cluster_choices"] = _cluster_choices(source)

    # Per-location DBSCAN label for the table (None = no run yet).
    clustering = latest_clustering_run(source)
    labels: dict[int, int] = {}
    if clustering is not None:
        from apps.optimization.locations import cluster_summary

        summary = cluster_summary(clustering)
        for bucket in summary["clusters"]:
            for member in bucket["members"]:
                labels[member["request_id"]] = bucket["label"]
        for member in summary["noise"]:
            labels[member["request_id"]] = -1
    for loc in locations:
        loc.cluster = labels.get(loc.request_id)

    context["dbscan_latest"] = services.latest_dbscan_stage(source)
    graph_payload = services.latest_graph_stage()
    context["graph_latest"] = graph_payload
    context["gnn_latest"] = GnnTrainingRun.objects.order_by(
        "-created_at"
    ).first()
    context["drl_latest"] = DrlTrainingRun.objects.order_by(
        "-created_at"
    ).first()
    drl_latest = context["drl_latest"]
    if drl_latest is not None and drl_latest.reward_history:
        history = drl_latest.reward_history
        context["drl_latest_mean"] = round(
            sum(history) / len(history), 4
        )
        context["drl_latest_best"] = round(max(history), 4)
    else:
        context["drl_latest_mean"] = None
        context["drl_latest_best"] = None
    context["route_latest"] = RouteOptimizationRun.objects.order_by(
        "-created_at"
    ).first()

    # The comparison tables render the run from THIS request when one
    # just happened, otherwise the latest stored run (never fabricated).
    if "optimize" not in context["stage_results"]:
        stored = context["route_latest"]
        if stored is not None:
            context["stage_results"]["optimize"] = {
                "drl": stored.drl_plan,
                "baseline": stored.baseline_plan,
                "comparison": stored.comparison,
                "depot": (
                    {
                        "name": stored.depot.name,
                        "latitude": float(stored.depot.latitude),
                        "longitude": float(stored.depot.longitude),
                        "is_illustrative": stored.depot.is_illustrative,
                    }
                    if stored.depot is not None
                    else None
                ),
                "cluster_label": stored.cluster_label,
                "cost_source": stored.cost_source,
                "capacity_kg": float(stored.capacity_kg),
            }

    # Top edge predictions on demand only if a model + graph exist.
    if context["gnn_latest"] is not None and graph_payload is not None:
        try:
            context["gnn_predictions"] = services.gnn_predict_stage(
                pairs=None,
                gnn_run_id=context["gnn_latest"].pk,
                graph_run_id=graph_payload["graph_run_id"],
            )
            context["gnn_predicted_count"] = len(
                context["gnn_predictions"]["predictions"]
            )
            context["gnn_not_connected_count"] = len(
                context["gnn_predictions"]["not_connected"]
            )
        except (OptimizationInputError, gnn.GnnNotTrained) as exc:
            context["gnn_predictions_error"] = str(exc)

    context["map_payload_json"] = json.dumps(
        _map_payload(source, None), default=str
    )
    context["depot"] = _active_depot()
    context["vehicle_capacity_default"] = settings.OPTIMIZATION_VEHICLE_CAPACITY_KG
    return render(request, "web/optimization.html", context)


def _active_depot():
    from apps.optimization.models import Depot

    return Depot.objects.filter(active=True).order_by(
        "-is_illustrative", "name"
    ).first()
