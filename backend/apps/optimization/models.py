"""Persistence for the AI-based collection optimization pipeline.

Three stages are recorded here so a dashboard visit can show what has
ACTUALLY run (and what has not):

* ``GraphRun``      -- one distance-threshold graph build (nodes/edges).
* ``GnnTrainingRun``-- one GCN edge-regression training run with its
                       real loss/metrics and the artifact file NAME
                       (never a filesystem path).
* ``DrlTrainingRun``-- one PPO training run over a stop set with its
                       real episode reward history.
* ``RouteOptimizationRun`` -- one optimized route + the nearest-
                       neighbour baseline computed over the SAME stops,
                       depot and cost matrix, so any comparison is
                       measured, not claimed.
* ``Depot``         -- vehicle start/end point (seeded demo depot is
                       explicitly flagged as illustrative).

Nothing here stores fabricated predictions: rows only appear after the
corresponding algorithm has run.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models


class Depot(models.Model):
    """Vehicle start/end point for DRL routes."""

    name = models.CharField(max_length=120, unique=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    is_illustrative = models.BooleanField(
        default=False,
        help_text=(
            "True for seeded demonstration depots -- the coordinate is "
            "an explicitly documented illustrative point, not a "
            "verified facility."
        ),
    )
    note = models.TextField(blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        flag = " (illustrative)" if self.is_illustrative else ""
        return f"{self.name}{flag}"


class GraphRun(models.Model):
    """One distance-threshold bidirectional graph over collection points.

    Edges are stored as plain JSON (pairs + haversine distance) so the
    dashboard can redraw them without re-running the builder, and so the
    GNN stage operates on exactly this graph.
    """

    SOURCE_CHOICES = [
        ("all", "All requests"),
        ("sample", "Sample/demo requests"),
        ("real", "Real requests"),
    ]

    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default="all")
    cluster_label = models.IntegerField(
        null=True,
        blank=True,
        help_text=(
            "DBSCAN cluster this graph was built from; null = all "
            "locations in the source scope."
        ),
    )
    threshold_km = models.DecimalField(max_digits=7, decimal_places=2)
    node_ids = models.JSONField(default=list)  # [request_id, ...]
    edges = models.JSONField(
        default=list,
        help_text=(
            'List of {"source": i, "target": j, "distance_km": x} '
            "entries (undirected pair stored once)."
        ),
    )
    node_count = models.PositiveIntegerField(default=0)
    edge_count = models.PositiveIntegerField(default=0)
    node_feature_names = models.JSONField(default=list)
    edge_feature_names = models.JSONField(default=list)
    excluded_no_location = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="graph_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return (
            f"GraphRun #{self.pk} nodes={self.node_count} "
            f"edges={self.edge_count} thr={self.threshold_km}km"
        )


class GnnTrainingRun(models.Model):
    """One GCN edge-regression training run over a ``GraphRun``."""

    METHOD_CHOICES = [
        ("gcn-edge-regression-v1", "GCN + MLP edge regressor"),
    ]

    graph_run = models.ForeignKey(
        GraphRun, on_delete=models.CASCADE, related_name="gnn_runs"
    )
    method = models.CharField(max_length=64, choices=METHOD_CHOICES)
    label_source = models.CharField(
        max_length=32,
        default="simulated",
        help_text=(
            "'simulated' = travel-cost labels generated from a "
            "documented seeded simulation, NOT measured road data."
        ),
    )
    seed = models.BigIntegerField(default=42)
    epochs = models.PositiveIntegerField()
    train_examples = models.PositiveIntegerField(default=0)
    val_examples = models.PositiveIntegerField(default=0)
    train_loss = models.FloatField(null=True, blank=True)
    val_loss = models.FloatField(null=True, blank=True)
    val_mae = models.FloatField(null=True, blank=True)
    artifact_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="File name only (never a filesystem path).",
    )
    metrics = models.JSONField(default=dict)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="gnn_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"GnnTrainingRun #{self.pk} ({self.method})"


class DrlTrainingRun(models.Model):
    """One PPO training run over a concrete stop set."""

    METHOD_CHOICES = [
        ("ppo-stable-baselines3-v1", "PPO (Stable-Baselines3)"),
    ]

    source = models.CharField(max_length=16, default="sample")
    cluster_label = models.IntegerField(null=True, blank=True)
    node_ids = models.JSONField(default=list)
    depot = models.ForeignKey(
        Depot, on_delete=models.PROTECT, related_name="drl_runs", null=True, blank=True
    )
    capacity_kg = models.DecimalField(max_digits=8, decimal_places=2)
    method = models.CharField(max_length=64, choices=METHOD_CHOICES)
    seed = models.BigIntegerField(default=42)
    episodes = models.PositiveIntegerField(default=0)
    timesteps = models.PositiveIntegerField(default=0)
    reward_history = models.JSONField(
        default=list, help_text="Per-episode total reward, in run order."
    )
    artifact_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="File name only (never a filesystem path).",
    )
    cost_source = models.CharField(
        max_length=32,
        default="haversine",
        help_text="Cost matrix used: 'gnn' predictions or 'haversine' fallback.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="drl_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"DrlTrainingRun #{self.pk} episodes={self.episodes}"


class RouteOptimizationRun(models.Model):
    """One measured DRL-vs-baseline comparison over the same problem."""

    drl_run = models.ForeignKey(
        DrlTrainingRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="route_runs",
    )
    graph_run = models.ForeignKey(
        GraphRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="route_runs",
    )
    source = models.CharField(max_length=16, default="sample")
    cluster_label = models.IntegerField(null=True, blank=True)
    node_ids = models.JSONField(default=list)
    depot = models.ForeignKey(
        Depot,
        on_delete=models.PROTECT,
        related_name="route_runs",
        null=True,
        blank=True,
    )
    capacity_kg = models.DecimalField(max_digits=8, decimal_places=2)
    cost_source = models.CharField(max_length=32, default="haversine")
    #: Trip plan: [{"trip": 1, "stops": [request_id...], "order":
    #: [request_id...], "distance_km": x, "waste_kg": y}, ...]
    drl_plan = models.JSONField(default=dict)
    baseline_plan = models.JSONField(default=dict)
    comparison = models.JSONField(default=dict)
    unserved = models.JSONField(default=list)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="route_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"RouteOptimizationRun #{self.pk}"
