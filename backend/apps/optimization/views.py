"""Optimization API endpoints (`/api/v1/optimization/`).

Visibility / permission rules (backend-enforced):

* listing locations and reading saved results requires an operational
  role (administrator / plant_manager / collector) -- cluster geometry
  and pickup locations reveal other people's areas;
* running an algorithm (DBSCAN, graph build, GNN train/predict, DRL
  train, route optimize) additionally requires the dispatcher role
  (administrator / plant_manager), mirroring the collection endpoints;
* errors use the shared PyroX contract ``{code, message, details?}``;
* internal ML artifact FILE NAMES are returned, never filesystem paths.
"""
from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.collection.models import ClusteringRun

from . import drl, gnn, services
from .locations import OptimizationInputError, collect_locations


class ServiceUnavailable(APIException):
    """503 with an already-normalized PyroX error body."""

    status_code = 503
    default_code = "service_unavailable"
    default_detail = {
        "code": "service_unavailable",
        "message": "The requested service is unavailable right now.",
    }


def _is_operational(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_administrator
            or user.is_plant_manager
            or user.is_collector
        )
    )


def _is_dispatcher(user) -> bool:
    return bool(
        user and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    )


def _operational_or_403(user) -> None:
    if not _is_operational(user):
        raise PermissionDenied(
            "Operational role required (administrator, plant_manager or "
            "collector)."
        )


def _dispatcher_or_403(user) -> None:
    if not _is_dispatcher(user):
        raise PermissionDenied(
            "Dispatcher role required (administrator or plant_manager)."
        )


def _error(exc: Exception) -> APIException:
    if isinstance(exc, OptimizationInputError):
        return ValidationError({"parameters": {"code": "invalid", "message": str(exc)}})
    if isinstance(exc, (gnn.GnnNotTrained, drl.DrlNotTrained)):
        return ValidationError(
            {"model": {"code": "not_trained", "message": str(exc)}}
        )
    if isinstance(exc, (gnn.GnnUnavailable, drl.DrlUnavailable)):
        return ServiceUnavailable(str(exc))
    if isinstance(exc, services.OptimizationInputError):
        return ValidationError({"parameters": {"code": "invalid", "message": str(exc)}})
    return APIException(str(exc))


def _source(data, default="all"):
    source = data.get("source", default)
    if source not in ("all", "sample", "real"):
        raise ValidationError(
            {
                "source": {
                    "code": "invalid",
                    "message": "Must be 'all', 'sample' or 'real'.",
                }
            }
        )
    return source


def _int_or_none(value, field: str):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError(
            {field: {"code": "invalid", "message": "Must be an integer."}}
        )


class LocationsView(APIView):
    """GET /optimization/locations/?source=&cluster_label="""

    def get(self, request):
        _operational_or_403(request.user)
        source = _source(request.query_params, "all")
        cluster_label = _int_or_none(
            request.query_params.get("cluster_label"), "cluster_label"
        )
        try:
            locations, excluded = collect_locations(
                source=source, cluster_label=cluster_label
            )
        except OptimizationInputError as exc:
            raise _error(exc) from exc
        return Response(
            {
                "source": source,
                "cluster_label": cluster_label,
                "count": len(locations),
                "excluded_no_location": excluded,
                "locations": [loc.as_dict() for loc in locations],
                "data_notice": (
                    "Sample locations (is_demo=true) are fictional "
                    "academic-demo records; real requests are never "
                    "mixed in silently -- filter with ?source=."
                ),
            }
        )


class DbscanRunView(APIView):
    """POST /optimization/dbscan/run/ {eps_km, min_samples, source}"""

    def post(self, request):
        _dispatcher_or_403(request.user)
        try:
            payload = services.dbscan_stage(
                eps_km=request.data.get("eps_km"),
                min_samples=request.data.get("min_samples"),
                source=_source(request.data),
                created_by=request.user,
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        return Response(payload, status=201)


class DbscanLatestView(APIView):
    """GET /optimization/dbscan/latest/?source="""

    def get(self, request):
        _operational_or_403(request.user)
        source = _source(request.query_params, "all")
        try:
            payload = services.latest_dbscan_stage(source)
        except OptimizationInputError as exc:
            raise _error(exc) from exc
        if payload is None:
            raise NotFound("No DBSCAN run yet for this source.")
        return Response(payload)


class GraphBuildView(APIView):
    """POST /optimization/graph/build/ {threshold_km, source, cluster_label}"""

    def post(self, request):
        _dispatcher_or_403(request.user)
        try:
            payload = services.graph_stage(
                source=_source(request.data),
                cluster_label=_int_or_none(
                    request.data.get("cluster_label"), "cluster_label"
                ),
                threshold_km=request.data.get("threshold_km"),
                created_by=request.user,
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        return Response(payload, status=201)


class GraphLatestView(APIView):
    """GET /optimization/graph/latest/"""

    def get(self, request):
        _operational_or_403(request.user)
        payload = services.latest_graph_stage()
        if payload is None:
            raise NotFound("No graph built yet.")
        return Response(payload)


class GnnTrainView(APIView):
    """POST /optimization/gnn/train/ {epochs, seed, graph_run_id}"""

    def post(self, request):
        _dispatcher_or_403(request.user)
        try:
            payload = services.gnn_train_stage(
                epochs=_int_or_none(request.data.get("epochs"), "epochs"),
                seed=_int_or_none(request.data.get("seed"), "seed"),
                graph_run_id=_int_or_none(
                    request.data.get("graph_run_id"), "graph_run_id"
                ),
                created_by=request.user,
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        except gnn.GnnUnavailable as exc:
            raise _error(exc) from exc
        return Response(payload, status=201)


class GnnPredictView(APIView):
    """POST /optimization/gnn/predict/ {pairs?: [[i,j],...], gnn_run_id}"""

    def post(self, request):
        _operational_or_403(request.user)
        pairs = request.data.get("pairs")
        if pairs is not None and not isinstance(pairs, list):
            raise ValidationError(
                {
                    "pairs": {
                        "code": "invalid",
                        "message": "pairs must be a list of [i, j] lists.",
                    }
                }
            )
        try:
            payload = services.gnn_predict_stage(
                pairs=pairs,
                gnn_run_id=_int_or_none(
                    request.data.get("gnn_run_id"), "gnn_run_id"
                ),
                graph_run_id=_int_or_none(
                    request.data.get("graph_run_id"), "graph_run_id"
                ),
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        except gnn.GnnNotTrained as exc:
            raise _error(exc) from exc
        except gnn.GnnUnavailable as exc:
            raise _error(exc) from exc
        return Response(payload)


class GnnLatestView(APIView):
    """GET /optimization/gnn/latest/ -- training metrics (or 404)."""

    def get(self, request):
        _operational_or_403(request.user)
        from .models import GnnTrainingRun

        record = GnnTrainingRun.objects.order_by("-created_at").first()
        if record is None:
            raise NotFound("No GNN training run yet.")
        return Response(
            {
                "gnn_run_id": record.pk,
                "method": record.method,
                "label_source": record.label_source,
                "epochs": record.epochs,
                "train_examples": record.train_examples,
                "val_examples": record.val_examples,
                "train_loss_mse": record.train_loss,
                "val_loss_mse": record.val_loss,
                "val_mae_min": record.val_mae,
                "artifact_name": record.artifact_name,
                "metrics": record.metrics,
                "created_at": record.created_at.isoformat(),
            }
        )


class DrlTrainView(APIView):
    """POST /optimization/drl/train/ {source, cluster_label, capacity_kg,
    episodes, seed}"""

    def post(self, request):
        _dispatcher_or_403(request.user)
        try:
            payload = services.drl_train_stage(
                source=_source(request.data),
                cluster_label=_int_or_none(
                    request.data.get("cluster_label"), "cluster_label"
                ),
                capacity_kg=request.data.get("capacity_kg"),
                episodes=_int_or_none(
                    request.data.get("episodes"), "episodes"
                ),
                seed=_int_or_none(request.data.get("seed"), "seed"),
                created_by=request.user,
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        except drl.DrlUnavailable as exc:
            raise _error(exc) from exc
        return Response(payload, status=201)


class RouteOptimizeView(APIView):
    """POST /optimization/route/optimize/ {source, cluster_label,
    capacity_kg} -- trained PPO vs nearest-neighbour baseline."""

    def post(self, request):
        _dispatcher_or_403(request.user)
        try:
            payload = services.route_optimize_stage(
                source=_source(request.data),
                cluster_label=_int_or_none(
                    request.data.get("cluster_label"), "cluster_label"
                ),
                capacity_kg=request.data.get("capacity_kg"),
                created_by=request.user,
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        except drl.DrlNotTrained as exc:
            raise _error(exc) from exc
        except drl.DrlUnavailable as exc:
            raise _error(exc) from exc
        return Response(payload, status=201)


class PlantCheckView(APIView):
    """POST /optimization/plant-check/ {source, cluster_label}.

    Runs the EXISTING FAISS recommender on the cluster's aggregate
    waste -- optimization augments plant recommendation, it never
    replaces it.
    """

    def post(self, request):
        _operational_or_403(request.user)
        try:
            payload = services.plant_compatibility_stage(
                source=_source(request.data),
                cluster_label=_int_or_none(
                    request.data.get("cluster_label"), "cluster_label"
                ),
            )
        except (OptimizationInputError, ValueError) as exc:
            raise _error(exc) from exc
        return Response(payload)


class ResultsView(APIView):
    """GET /optimization/results/ -- latest saved rows of every stage."""

    def get(self, request):
        _operational_or_403(request.user)
        from .models import (
            DrlTrainingRun,
            GnnTrainingRun,
            GraphRun,
            RouteOptimizationRun,
        )

        clustering = ClusteringRun.objects.order_by("-created_at").first()
        graph = GraphRun.objects.order_by("-created_at").first()
        gnn_run = GnnTrainingRun.objects.order_by("-created_at").first()
        drl_run = DrlTrainingRun.objects.order_by("-created_at").first()
        route = RouteOptimizationRun.objects.order_by("-created_at").first()
        return Response(
            {
                "dbscan": (
                    {
                        "run_id": clustering.pk,
                        "eps_m": float(clustering.eps_m),
                        "min_samples": clustering.min_samples,
                        "source": clustering.source,
                        "batch_count": clustering.batch_count,
                        "noise_count": clustering.noise_count,
                        "created_at": clustering.created_at.isoformat(),
                    }
                    if clustering
                    else None
                ),
                "graph": (
                    {
                        "graph_run_id": graph.pk,
                        "node_count": graph.node_count,
                        "edge_count": graph.edge_count,
                        "threshold_km": float(graph.threshold_km),
                        "source": graph.source,
                        "cluster_label": graph.cluster_label,
                        "created_at": graph.created_at.isoformat(),
                    }
                    if graph
                    else None
                ),
                "gnn": (
                    {
                        "gnn_run_id": gnn_run.pk,
                        "method": gnn_run.method,
                        "label_source": gnn_run.label_source,
                        "train_loss_mse": gnn_run.train_loss,
                        "val_loss_mse": gnn_run.val_loss,
                        "val_mae_min": gnn_run.val_mae,
                        "created_at": gnn_run.created_at.isoformat(),
                    }
                    if gnn_run
                    else None
                ),
                "drl": (
                    {
                        "drl_run_id": drl_run.pk,
                        "method": drl_run.method,
                        "episodes": drl_run.episodes,
                        "cost_source": drl_run.cost_source,
                        "created_at": drl_run.created_at.isoformat(),
                    }
                    if drl_run
                    else None
                ),
                "route": (
                    {
                        "route_run_id": route.pk,
                        "cluster_label": route.cluster_label,
                        "cost_source": route.cost_source,
                        "comparison": route.comparison,
                        "created_at": route.created_at.isoformat(),
                    }
                    if route
                    else None
                ),
            }
        )
