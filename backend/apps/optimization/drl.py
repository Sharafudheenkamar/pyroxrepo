"""Stage 4: Deep Reinforcement Learning route optimization.

Environment (Gymnasium): ``WasteCollectionEnv``

* STATE (observation, fixed size 4n+3 for n stops): current node
  one-hot (n+1, index 0 = depot), visited flags (n), remaining
  quantities / capacity (n), remaining capacity / capacity (1),
  current-node distance-to-each-stop / max distance (n), trip counter
  normalized (1) -- i.e. (n+1) + n + n + 1 + n + 1.
* ACTION (Discrete(n+1)): 0..n-1 = drive to and collect stop i
  (matrix column i+1); n = return to the depot (end current trip /
  end episode).
* CAPACITY IS ENFORCED IN THE ENVIRONMENT: selecting a stop whose
  quantity exceeds the remaining capacity is refused (invalid-action
  penalty, no state change) -- the illegal pickup never happens, it is
  not merely discouraged by reward.
* Already-visited stops are likewise refused.
* REWARD (constants documented at module top): +10 * (collected kg /
  capacity) per pickup; - (leg cost / max cost) per move (normalized
  travel penalty); -1 per invalid action; +5 completion bonus when
  every stop is collected and the vehicle is back at the depot;
  -3 * (share of stops left uncollected) at truncation.
* Depot start: every episode begins at the depot. Returning to the
  depot refills the capacity and starts a NEW trip, so a cluster whose
  total exceeds the vehicle capacity is served as multiple feasible
  trips -- capacity is never exceeded.
* Episode ends (terminated) when all stops are collected and the
  vehicle is back at the depot; or truncated at ``max_steps``.

Training: Stable-Baselines3 PPO with a fixed seed. Reward history is
recorded per episode from the real environment returns. The artifact is
saved under ``settings.OPTIMIZATION_ARTIFACT_DIR`` (file name only is
stored in the DB).

Baseline: deterministic nearest-neighbour over the SAME cost matrix,
depot and capacity rules (also multi-trip). Comparisons are computed
from the two measured plans; nothing is claimed better unless the
numbers say so.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from django.conf import settings

from .locations import Location, OptimizationInputError


class DrlUnavailable(Exception):
    """Gymnasium / Stable-Baselines3 missing (503, honest)."""


class DrlNotTrained(Exception):
    """No trained PPO artifact exists (409, honest)."""


# --- reward shaping constants (documented, not tuned per-run) -----------
# Pickup reward is scaled by capacity share so collecting is always
# worth more than the normalized travel cost of reaching the stop;
# the completion bonus makes "serve everything and return" the best
# terminal state; the truncation penalty makes an incomplete episode
# worse than a complete one.
PICKUP_REWARD = 10.0
COMPLETION_BONUS = 5.0
INCOMPLETE_PENALTY = 3.0
INVALID_ACTION_PENALTY = -1.0


def _require_sb3():
    try:
        import gymnasium as gym
        from stable_baselines3 import PPO
    except ImportError as exc:  # pragma: no cover - env-dependent
        raise DrlUnavailable(
            "Gymnasium and Stable-Baselines3 are required for the DRL "
            "stage but are not installed in this environment."
        ) from exc
    return gym, PPO


def _artifact_dir() -> Path:
    path = Path(settings.OPTIMIZATION_ARTIFACT_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def artifact_path(name: str) -> Path:
    if not name or "/" in name or "\\" in name or ".." in name:
        raise OptimizationInputError("Invalid model artifact name.")
    return _artifact_dir() / name


# ---------------------------------------------------------------------------
# Cost matrix (shared by DRL and the baseline so comparisons are fair)
# ---------------------------------------------------------------------------
def build_cost_matrix(
    locations: list[Location],
    *,
    depot_lat: float,
    depot_lon: float,
    gnn_costs: dict[tuple[int, int], float] | None = None,
) -> tuple[np.ndarray, str]:
    """(n+1)x(n+1) matrix of TRAVEL DISTANCE-KM proxies.

    Index 0 is the depot, 1..n are stops. When a GNN prediction exists
    for a pair, its predicted MINUTES are converted back to a distance
    proxy at the configured speed so both routes optimize the same
    quantity; otherwise the haversine distance is used. The returned
    ``cost_source`` states which case applied: "gnn", "haversine", or
    "gnn+haversine" (mixed).
    """
    from apps.collection.clustering import haversine_m

    n = len(locations)
    speed = float(settings.COLLECTION_ROUTE_SPEED_KMH) or 30.0
    matrix = np.zeros((n + 1, n + 1), dtype=np.float64)
    used_gnn = False
    used_haversine = False

    coords = [(depot_lat, depot_lon)] + [
        (loc.latitude, loc.longitude) for loc in locations
    ]
    for i in range(n + 1):
        for j in range(i + 1, n + 1):
            gnn_key = None
            if i > 0 and j > 0 and gnn_costs:
                gnn_key = tuple(sorted((i - 1, j - 1)))
                if gnn_key in gnn_costs:
                    km = gnn_costs[gnn_key] / 60.0 * speed  # min -> km proxy
                    used_gnn = True
                else:
                    km = haversine_m(*coords[i], *coords[j]) / 1000.0
                    used_haversine = True
            else:
                km = haversine_m(*coords[i], *coords[j]) / 1000.0
                used_haversine = True
            matrix[i][j] = matrix[j][i] = km

    if used_gnn and used_haversine:
        source = "gnn+haversine"
    elif used_gnn:
        source = "gnn"
    else:
        source = "haversine"
    return matrix, source


# ---------------------------------------------------------------------------
# Gymnasium environment
# ---------------------------------------------------------------------------
def make_env(
    *,
    locations: list[Location],
    capacity_kg: float,
    cost_matrix: np.ndarray,
    max_steps: int | None = None,
):
    """Build the custom Gymnasium environment for one stop set."""
    gym, _ = _require_sb3()

    class WasteCollectionEnv(gym.Env):
        metadata = {"render_modes": []}

        def __init__(self):
            super().__init__()
            self.n = len(locations)
            if self.n < 1:
                raise OptimizationInputError(
                    "The DRL environment needs at least one stop."
                )
            if capacity_kg <= 0:
                raise OptimizationInputError("capacity_kg must be > 0.")
            self.capacity = float(capacity_kg)
            self.cost = np.asarray(cost_matrix, dtype=np.float64)
            if self.cost.shape != (self.n + 1, self.n + 1):
                raise OptimizationInputError(
                    "Cost matrix shape does not match the stop set."
                )
            # Reward shaping uses a NORMALIZED travel penalty (cost /
            # max cost) so a leg can never outweigh the pickup reward
            # for the stop it reaches -- otherwise the cheapest policy
            # is to sit still, which is exactly what an unshaped run
            # produced during development.
            self._max_cost = float(self.cost.max()) or 1.0
            self.max_steps = int(
                max_steps if max_steps is not None else 10 * (self.n + 1) + 20
            )
            self.observation_space = gym.spaces.Box(
                low=0.0, high=1.0, shape=(4 * self.n + 3,), dtype=np.float32
            )
            self.action_space = gym.spaces.Discrete(self.n + 1)
            self.quantities = np.array(
                [max(float(loc.quantity_kg), 0.0) for loc in locations],
                dtype=np.float64,
            )
            # Stops that can never fit even in an empty vehicle are
            # tracked so they can be reported as unserved, not hidden.
            self._reset_state()

        # -- internals ----------------------------------------------------
        def _reset_state(self):
            self.current = 0  # 0 = depot
            self.visited = np.zeros(self.n, dtype=bool)
            self.remaining_qty = self.quantities.copy()
            self.remaining_cap = self.capacity
            self.steps = 0
            self.trip_count = 0
            self.collected_kg = 0.0
            self.route: list[int] = []  # node indices in visit order
            self.trip_boundaries: list[int] = [0]

        def _obs(self) -> np.ndarray:
            onehot = np.zeros(self.n + 1, dtype=np.float64)
            onehot[self.current] = 1.0
            visited = self.visited.astype(np.float64)
            qty = np.divide(
                self.remaining_qty,
                self.capacity,
                out=np.zeros(self.n),
                where=self.capacity > 0,
            )
            dists = self.cost[self.current][1:].copy()
            maxd = dists.max() if dists.size and dists.max() > 0 else 1.0
            dists = dists / maxd
            obs = np.concatenate(
                [
                    onehot,
                    visited,
                    qty,
                    [self.remaining_cap / self.capacity],
                    dists,
                    [min(self.trip_count / 10.0, 1.0)],
                ]
            )
            return obs.astype(np.float32)

        def _terminated(self) -> bool:
            return bool(self.visited.all() and self.current == 0)

        def reset(self, *, seed=None, options=None):
            super().reset(seed=seed)
            self._reset_state()
            return self._obs(), {}

        def step(self, action: int):
            action = int(action)
            self.steps += 1
            reward = 0.0
            info: dict = {"invalid": False}

            if not 0 <= action <= self.n:
                return self._obs(), INVALID_ACTION_PENALTY, False, True, {
                    "invalid": True,
                    "reason": "action_out_of_range",
                }

            if action == self.n:
                # Return to depot: refill and start a new trip.
                if self.current == 0:
                    reward = INVALID_ACTION_PENALTY
                    info = {"invalid": True, "reason": "already_at_depot"}
                else:
                    distance = float(self.cost[self.current][0])
                    reward -= distance / self._max_cost  # normalized travel
                    self.current = 0
                    self.remaining_cap = self.capacity
                    self.trip_count += 1
                    self.trip_boundaries.append(len(self.route))
                    if self._terminated():
                        reward += COMPLETION_BONUS  # all stops + depot
                        info["completed"] = True
            else:
                # Actions 0..n-1 select stops 1..n (matrix indices);
                # action n is the depot. Getting this mapping wrong
                # makes action 0 hit idx=-1 (negative indexing) and
                # collect the last stop for free -- hence the explicit
                # mapping and the guard.
                idx = action          # 0-based stop index
                stop = action + 1     # matrix column for that stop
                if self.visited[idx]:
                    reward = INVALID_ACTION_PENALTY
                    info = {"invalid": True, "reason": "already_visited"}
                elif self.remaining_qty[idx] > self.remaining_cap + 1e-9:
                    # Capacity enforced IN THE ENVIRONMENT: the pickup
                    # is refused; the state does not change.
                    reward = INVALID_ACTION_PENALTY
                    info = {
                        "invalid": True,
                        "reason": "exceeds_remaining_capacity",
                    }
                else:
                    distance = float(self.cost[self.current][stop])
                    reward -= distance / self._max_cost
                    collected = float(self.remaining_qty[idx])
                    self.remaining_cap -= collected
                    self.collected_kg += collected
                    self.remaining_qty[idx] = 0.0
                    self.visited[idx] = True
                    self.current = stop
                    self.route.append(stop)
                    reward += PICKUP_REWARD * (
                        collected / self.capacity
                    )  # pickup reward

            terminated = self._terminated()
            truncated = False
            if not terminated and self.steps >= self.max_steps:
                truncated = True
                unvisited_share = float((~self.visited).mean())
                reward -= INCOMPLETE_PENALTY * unvisited_share
                info["reason"] = "max_steps_reached"
            if terminated:
                info["completed"] = True

            return self._obs(), float(reward), terminated, truncated, info

    return WasteCollectionEnv()


# ---------------------------------------------------------------------------
# PPO training
# ---------------------------------------------------------------------------
class _EpisodeRewardRecorder:
    """SB3 callback collecting REAL per-episode returns from the env."""

    def __init__(self):
        self.rewards: list[float] = []
        self._running = 0.0

    # SB3-compatible callback surface
    def init_callback(self, model) -> None:
        self.model = model

    def on_step(self) -> bool:
        infos = self.locals.get("infos", []) if hasattr(self, "locals") else []
        rewards = self.locals.get("rewards", []) if hasattr(self, "locals") else []
        for reward, info in zip(rewards, infos):
            self._running += float(reward)
            if info.get("episode") or info.get("terminated") or info.get(
                "truncated"
            ):
                self.rewards.append(round(self._running, 4))
                self._running = 0.0
        return True

    def on_rollout_end(self) -> None:
        pass


def train_ppo(
    *,
    locations: list[Location],
    capacity_kg: float,
    cost_matrix: np.ndarray,
    episodes: int,
    seed: int,
    artifact_name: str | None = None,
) -> dict:
    """Train PPO on one stop set; return MEASURED training statistics."""
    _, PPO = _require_sb3()
    if not 1 <= episodes <= 10_000:
        raise OptimizationInputError("episodes must be in [1, 10000].")

    env = make_env(
        locations=locations,
        capacity_kg=capacity_kg,
        cost_matrix=cost_matrix,
    )

    # Episode counting: the env reports completion via info flags; we
    # wrap step() to record every episode return exactly as observed.
    episode_returns: list[float] = []
    pending = {"r": 0.0}

    original_step = env.step

    def counting_step(action):
        obs, reward, terminated, truncated, info = original_step(action)
        pending["r"] += float(reward)
        if terminated or truncated:
            episode_returns.append(round(pending["r"], 4))
            pending["r"] = 0.0
        return obs, reward, terminated, truncated, info

    env.step = counting_step  # type: ignore[method-assign]

    model = PPO(
        "MlpPolicy",
        env,
        verbose=0,
        seed=seed,
        n_steps=256,
        batch_size=64,
        learning_rate=3e-4,
        gamma=0.99,
    )
    # Chunked learning: keep training until the requested number of
    # COMPLETE episodes has actually been observed (or the safety cap
    # is hit), so the reported episode count is the real one rather
    # than a timestep guess. A minimum number of optimizer updates is
    # enforced because a handful of rollouts cannot train a policy --
    # observed during development (40 episodes alone left the policy
    # at its random-init behaviour).
    chunk = 512
    min_chunks = 20  # >= 20 * 256-step rollouts of gradient updates
    cap = int(episodes * max(env.max_steps, 32) * 2) + 1024
    trained_steps = 0
    chunks_done = 0
    while (
        len(episode_returns) < episodes or chunks_done < min_chunks
    ) and trained_steps < cap:
        model.learn(
            total_timesteps=chunk, reset_num_timesteps=False, callback=None
        )
        trained_steps += chunk
        chunks_done += 1
    env.close()

    name = artifact_name or f"ppo_route_seed{seed}.zip"
    model.save(str(_artifact_dir() / name))

    returns = episode_returns
    return {
        "method": "ppo-stable-baselines3-v1",
        "seed": seed,
        "episodes_completed": len(returns),
        "episodes_requested": episodes,
        "timesteps": int(trained_steps),
        "reward_history": returns,
        "mean_episode_reward": (
            round(sum(returns) / len(returns), 4) if returns else None
        ),
        "best_episode_reward": round(max(returns), 4) if returns else None,
        "artifact_name": name,
        "note": (
            "Reward history contains the actual episode returns recorded "
            "during training on this environment."
        ),
    }


def load_ppo(artifact_name: str):
    _, PPO = _require_sb3()
    path = artifact_path(artifact_name)
    if not path.exists():
        raise DrlNotTrained(
            "Trained PPO artifact not found on disk. Train the model "
            "first."
        )
    return PPO.load(str(path))


# ---------------------------------------------------------------------------
# Route extraction from a trained policy
# ---------------------------------------------------------------------------
def route_from_policy(
    *,
    locations: list[Location],
    capacity_kg: float,
    cost_matrix: np.ndarray,
    artifact_name: str,
) -> dict:
    """Roll out the trained policy deterministically; measure the plan."""
    model = load_ppo(artifact_name)
    env = make_env(
        locations=locations,
        capacity_kg=capacity_kg,
        cost_matrix=cost_matrix,
    )
    obs, _ = env.reset()
    terminated = truncated = False
    invalid_actions = 0
    while not (terminated or truncated):
        action, _ = model.predict(obs, deterministic=True)
        obs, _reward, terminated, truncated, info = env.step(int(action))
        if info.get("invalid"):
            invalid_actions += 1
    plan = _plan_from_env(env, locations, cost_matrix, capacity_kg)
    plan["invalid_actions_during_rollout"] = invalid_actions
    plan["completed"] = bool(terminated)
    env.close()
    return plan


def _plan_from_env(
    env,
    locations: list[Location],
    cost_matrix: np.ndarray,
    capacity_kg: float,
) -> dict:
    """Convert an environment trajectory into trip plans + measurements.

    ``env.route`` holds stop numbers (1..n) in visit order and
    ``env.trip_boundaries`` holds the route index at which each trip
    began (the first entry is 0); the final segment runs to the end of
    the route even when the episode was truncated before returning to
    the depot.
    """
    route = list(env.route)
    boundaries = list(env.trip_boundaries)
    if not boundaries or boundaries[0] != 0:
        boundaries = [0] + boundaries
    segments = [
        route[start:end]
        for start, end in zip(boundaries, boundaries[1:] + [len(route)])
    ]

    trips: list[dict] = []
    total_distance = 0.0
    for t, trip_nodes in enumerate(segments):
        if not trip_nodes:
            continue
        distance = float(cost_matrix[0][trip_nodes[0]])
        waste = 0.0
        order = []
        for k, node in enumerate(trip_nodes):
            if k > 0:
                distance += float(cost_matrix[trip_nodes[k - 1]][node])
            waste += float(locations[node - 1].quantity_kg)
            order.append(node - 1)
        distance += float(cost_matrix[trip_nodes[-1]][0])  # return depot
        total_distance += distance
        trips.append(
            {
                "trip": t + 1,
                "stops": order,
                "order_labels": [locations[i].label for i in order],
                "distance_km": round(distance, 4),
                "waste_kg": round(waste, 2),
                "capacity_utilization": (
                    round(waste / capacity_kg, 4) if capacity_kg else None
                ),
            }
        )

    visited_idx = [n - 1 for n in route]
    served = set(visited_idx)
    unserved = []
    for i, loc in enumerate(locations):
        if i not in served:
            reason = (
                "quantity_exceeds_vehicle_capacity"
                if loc.quantity_kg > capacity_kg
                else "not_visited_by_policy"
            )
            unserved.append(
                {
                    "index": i,
                    "label": loc.label,
                    "quantity_kg": loc.quantity_kg,
                    "reason": reason,
                }
            )

    waste_total = sum(t["waste_kg"] for t in trips)
    return {
        "trips": trips,
        "trip_count": len(trips),
        "locations_visited": len(served),
        "locations_unserved": len(unserved),
        "unserved": unserved,
        "total_distance_km": round(total_distance, 4),
        "total_waste_kg": round(waste_total, 2),
        "capacity_kg": capacity_kg,
        "capacity_utilization": (
            round(waste_total / (len(trips) * capacity_kg), 4)
            if trips and capacity_kg
            else 0.0
        ),
        "feasible": all(
            t["waste_kg"] <= capacity_kg + 1e-6 for t in trips
        ),
    }


# ---------------------------------------------------------------------------
# Nearest-neighbour baseline (same cost matrix, same capacity rules)
# ---------------------------------------------------------------------------
def nearest_neighbour_route(
    *,
    locations: list[Location],
    capacity_kg: float,
    cost_matrix: np.ndarray,
) -> dict:
    """Deterministic NN heuristic: greedily take the closest feasible
    unvisited stop; return to the depot when nothing fits (new trip)."""
    n = len(locations)
    unvisited = set(range(1, n + 1))
    trips: list[dict] = []
    total_distance = 0.0
    current = 0
    remaining_cap = capacity_kg
    order: list[int] = []
    trip_start_distance = 0.0
    trip_waste = 0.0
    trip_nodes: list[int] = []

    def close_trip():
        nonlocal current, remaining_cap, total_distance, trip_nodes
        nonlocal trip_waste, trip_start_distance
        if not trip_nodes:
            return
        distance = trip_start_distance + float(cost_matrix[trip_nodes[-1]][0])
        total_distance += distance
        trips.append(
            {
                "trip": len(trips) + 1,
                "stops": [x - 1 for x in trip_nodes],
                "order_labels": [locations[x - 1].label for x in trip_nodes],
                "distance_km": round(distance, 4),
                "waste_kg": round(trip_waste, 2),
                "capacity_utilization": (
                    round(trip_waste / capacity_kg, 4)
                    if capacity_kg
                    else None
                ),
            }
        )
        current = 0
        remaining_cap = capacity_kg
        trip_nodes = []
        trip_waste = 0.0
        trip_start_distance = 0.0

    while unvisited:
        feasible = [
            s
            for s in unvisited
            if locations[s - 1].quantity_kg <= remaining_cap + 1e-9
        ]
        if not feasible:
            if remaining_cap >= capacity_kg - 1e-9:
                # Empty vehicle and nothing fits: those stops can never
                # be served by this vehicle -- report, do not fake.
                break
            close_trip()
            continue
        nxt = min(
            feasible,
            key=lambda s: (
                round(float(cost_matrix[current][s]), 6),
                locations[s - 1].label,
                s,
            ),
        )
        if trip_nodes:
            trip_start_distance += float(cost_matrix[current][nxt])
        else:
            trip_start_distance = float(cost_matrix[0][nxt])
        current = nxt
        trip_nodes.append(nxt)
        trip_waste += float(locations[nxt - 1].quantity_kg)
        remaining_cap -= float(locations[nxt - 1].quantity_kg)
        unvisited.discard(nxt)
        order.append(nxt - 1)
        if not unvisited:
            close_trip()
            break
        # If no unvisited stop fits any more, close the trip.
        if not any(
            locations[s - 1].quantity_kg <= remaining_cap + 1e-9
            for s in unvisited
        ):
            close_trip()

    served = set(order)
    unserved = []
    for i, loc in enumerate(locations):
        if i not in served:
            unserved.append(
                {
                    "index": i,
                    "label": loc.label,
                    "quantity_kg": loc.quantity_kg,
                    "reason": (
                        "quantity_exceeds_vehicle_capacity"
                        if loc.quantity_kg > capacity_kg
                        else "not_served_by_baseline"
                    ),
                }
            )

    waste_total = sum(t["waste_kg"] for t in trips)
    return {
        "trips": trips,
        "trip_count": len(trips),
        "locations_visited": len(served),
        "locations_unserved": len(unserved),
        "unserved": unserved,
        "total_distance_km": round(total_distance, 4),
        "total_waste_kg": round(waste_total, 2),
        "capacity_kg": capacity_kg,
        "capacity_utilization": (
            round(waste_total / (len(trips) * capacity_kg), 4)
            if trips and capacity_kg
            else 0.0
        ),
        "feasible": all(
            t["waste_kg"] <= capacity_kg + 1e-6 for t in trips
        ),
        "method": "nearest-neighbour-baseline-v1",
    }


def compare_plans(drl_plan: dict, baseline_plan: dict) -> dict:
    """Measured comparison -- only claims a winner the numbers support.

    Distance is ONLY declared comparable when both plans collected the
    same total waste; a plan that leaves stops unserved cannot "win" on
    distance by simply driving less. In that case the distance winner
    is reported as ``not_comparable`` with the reason.
    """
    drl_d = drl_plan["total_distance_km"]
    base_d = baseline_plan["total_distance_km"]
    drl_w = drl_plan["total_waste_kg"]
    base_w = baseline_plan["total_waste_kg"]

    same_waste = math.isclose(drl_w, base_w, rel_tol=1e-9, abs_tol=1e-9)
    if not same_waste:
        distance_winner = "not_comparable"
        distance_note = (
            "Distance is not comparable: the two plans collected "
            "different amounts of waste "
            f"({drl_w} kg vs {base_w} kg). Driving less while serving "
            "less is not an improvement."
        )
    elif math.isclose(drl_d, base_d, rel_tol=1e-9, abs_tol=1e-9):
        distance_winner = "equal"
        distance_note = "Both plans cover the same distance."
    elif drl_d < base_d:
        distance_winner = "drl"
        distance_note = "DRL covers less distance for the same waste."
    else:
        distance_winner = "baseline"
        distance_note = (
            "The nearest-neighbour baseline covers less distance for "
            "the same waste."
        )

    if math.isclose(drl_w, base_w, rel_tol=1e-9, abs_tol=1e-9):
        waste_winner = "equal"
    elif drl_w > base_w:
        waste_winner = "drl"
    else:
        waste_winner = "baseline"

    speed = float(settings.COLLECTION_ROUTE_SPEED_KMH) or 30.0
    return {
        "drl_distance_km": drl_d,
        "baseline_distance_km": base_d,
        "distance_delta_km": round(base_d - drl_d, 4),
        "distance_winner": distance_winner,
        "distance_note": distance_note,
        "drl_time_min": round(drl_d / speed * 60.0, 2),
        "baseline_time_min": round(base_d / speed * 60.0, 2),
        "time_note": (
            "Estimated from great-circle distance at the configured "
            "average speed -- not measured road time."
        ),
        "drl_waste_kg": drl_w,
        "baseline_waste_kg": base_w,
        "waste_winner": waste_winner,
        "drl_capacity_utilization": drl_plan["capacity_utilization"],
        "baseline_capacity_utilization": baseline_plan["capacity_utilization"],
        "drl_locations_visited": drl_plan["locations_visited"],
        "baseline_locations_visited": baseline_plan["locations_visited"],
        "drl_unserved": drl_plan["locations_unserved"],
        "baseline_unserved": baseline_plan["locations_unserved"],
        "drl_trip_count": drl_plan["trip_count"],
        "baseline_trip_count": baseline_plan["trip_count"],
        "summary": _summary(distance_winner, waste_winner, distance_note),
    }


def _summary(
    distance_winner: str, waste_winner: str, distance_note: str
) -> str:
    if waste_winner == "equal" and distance_winner == "equal":
        return "Both plans are identical on distance and collected waste."
    parts = []
    if waste_winner == "drl":
        parts.append("DRL collects more waste")
    elif waste_winner == "baseline":
        parts.append("The baseline collects more waste")
    else:
        parts.append("Both plans collect the same waste")
    if distance_winner == "not_comparable":
        parts.append(f"distance comparison: {distance_note}")
    elif distance_winner == "drl":
        parts.append("and DRL covers less distance")
    elif distance_winner == "baseline":
        parts.append("but the baseline covers less distance")
    else:
        parts.append("and both cover the same distance")
    return "; ".join(parts) + "."
