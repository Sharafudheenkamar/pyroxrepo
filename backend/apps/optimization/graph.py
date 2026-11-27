"""Stage 2: distance-threshold bidirectional graph over locations.

Nodes are collection requests; an (undirected) edge exists when the
haversine distance between two locations is <= ``threshold_km``. The
edge is stored once and expanded to BOTH directions for the GNN
(``edge_index``), so the graph stays sparse -- no all-to-all
connectivity.

Node features (9, all normalized, documented in README):

0. latitude  -- min-max normalized over the node set
1. longitude -- min-max normalized over the node set
2. total waste quantity (kg) / 1000
3. HDPE (kg) / 1000
4. PP (kg) / 1000
5. LDPE (kg) / 1000
6. PET (kg) / 1000
7. contamination percent / 100
8. collection priority (low=0, normal=1/3, high=2/3, urgent=1)

Edge features (2): haversine distance (km) and an estimated travel time
in minutes derived from that straight-line distance at the configured
average speed. Road-network connectivity is NOT available in this
project, so it is documented as absent rather than invented. Straight-
line distance is never presented as road distance.
"""
from __future__ import annotations

import math

from django.conf import settings

from apps.collection.clustering import haversine_m

from .locations import Location, OptimizationInputError

NODE_FEATURE_NAMES = [
    "latitude_norm",
    "longitude_norm",
    "total_waste_kg_norm",
    "hdpe_kg_norm",
    "pp_kg_norm",
    "ldpe_kg_norm",
    "pet_kg_norm",
    "contamination_percent_norm",
    "priority_norm",
]

EDGE_FEATURE_NAMES = ["distance_km", "estimated_travel_time_min"]

QUANTITY_SCALE_KG = 1000.0


def node_feature_matrix(locations: list[Location]) -> list[list[float]]:
    """9 normalized features per node (see module docstring)."""
    if not locations:
        return []
    lats = [loc.latitude for loc in locations]
    lons = [loc.longitude for loc in locations]
    lat_span = max(lats) - min(lats)
    lon_span = max(lons) - min(lons)

    rows: list[list[float]] = []
    for loc in locations:
        comp = loc.composition or {}
        rows.append(
            [
                # Degenerate span (single point / identical coords) ->
                # 0.5 midpoint, never a divide-by-zero.
                (loc.latitude - min(lats)) / lat_span if lat_span > 1e-9 else 0.5,
                (loc.longitude - min(lons)) / lon_span if lon_span > 1e-9 else 0.5,
                min(loc.quantity_kg / QUANTITY_SCALE_KG, 1.0),
                min(float(comp.get("hdpe", 0.0)) / QUANTITY_SCALE_KG, 1.0),
                min(float(comp.get("pp", 0.0)) / QUANTITY_SCALE_KG, 1.0),
                min(float(comp.get("ldpe", 0.0)) / QUANTITY_SCALE_KG, 1.0),
                min(float(comp.get("pet", 0.0)) / QUANTITY_SCALE_KG, 1.0),
                min(loc.contamination_percent / 100.0, 1.0),
                loc.priority_norm,
            ]
        )
    return rows


def travel_time_min(distance_km: float) -> float:
    """Straight-line travel time estimate at the configured speed.

    Explicitly an ESTIMATE from great-circle distance -- not road time.
    """
    speed = float(settings.COLLECTION_ROUTE_SPEED_KMH) or 30.0
    return round(distance_km / speed * 60.0, 3)


def build_edges(
    locations: list[Location], threshold_km: float
) -> list[dict]:
    """Undirected edges for pairs within ``threshold_km`` (haversine)."""
    if threshold_km <= 0:
        raise OptimizationInputError("threshold_km must be > 0.")
    edges: list[dict] = []
    for i in range(len(locations)):
        for j in range(i + 1, len(locations)):
            a, b = locations[i], locations[j]
            dist_km = haversine_m(
                a.latitude, a.longitude, b.latitude, b.longitude
            ) / 1000.0
            if dist_km <= threshold_km:
                edges.append(
                    {
                        "source": i,
                        "target": j,
                        "distance_km": round(dist_km, 4),
                        "estimated_travel_time_min": travel_time_min(dist_km),
                    }
                )
    return edges


def bidirectional_edge_index(edges: list[dict], n_nodes: int) -> list[list[int]]:
    """[[sources...], [targets...]] with both directions per edge."""
    src: list[int] = []
    dst: list[int] = []
    for e in edges:
        src.extend([e["source"], e["target"]])
        dst.extend([e["target"], e["source"]])
    if not src:
        # Isolated nodes still need a valid (empty) edge_index.
        return [[], []]
    for node in src + dst:
        if not 0 <= node < n_nodes:
            raise OptimizationInputError("Edge references an unknown node.")
    return [src, dst]


def validate_graph(locations: list[Location], edges: list[dict]) -> None:
    if not locations:
        raise OptimizationInputError(
            "No collection locations with coordinates in this scope."
        )
    if len(locations) < 2 and edges:
        raise OptimizationInputError("Edges cannot exist with < 2 nodes.")


def graph_stats(locations: list[Location], edges: list[dict]) -> dict:
    distances = [e["distance_km"] for e in edges]
    return {
        "node_count": len(locations),
        "edge_count": len(edges),
        "isolated_nodes": _isolated(locations, edges),
        "min_edge_km": min(distances) if distances else None,
        "max_edge_km": max(distances) if distances else None,
        "mean_edge_km": (
            round(sum(distances) / len(distances), 4) if distances else None
        ),
    }


def _isolated(locations: list[Location], edges: list[dict]) -> list[int]:
    touched = set()
    for e in edges:
        touched.add(e["source"])
        touched.add(e["target"])
    return [i for i in range(len(locations)) if i not in touched]


def edge_feature_vector(edge: dict) -> list[float]:
    return [
        edge["distance_km"],
        edge["estimated_travel_time_min"],
    ]


def assert_finite(matrix: list[list[float]]) -> None:
    for row in matrix:
        for value in row:
            if not math.isfinite(value):
                raise OptimizationInputError(
                    "Non-finite feature value (NaN/inf) in graph data."
                )
