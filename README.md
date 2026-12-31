# PyroX -- An AI-Driven Pyrolysis Management System

PyroX is an integrated waste-reporting, plastic-identification,
recyclability-assessment, waste-collection and pyrolysis-**management**
platform: citizens report plastic waste with photos and location,
AI-assisted classification (YOLOv11 + OCR + explicit rule-based
evidence reconciliation) produces a transparent result with recorded
uncertainty, collectors handle pickup logistics, and plant managers see
material-compatible intake recommendations.

PyroX does **not** run pyrolysis and does not certify any process.
All operational, environmental, safety and regulatory decisions must be
validated by qualified plant operators and the applicable authorities.

## Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Django 5.2 LTS, Django REST Framework, JWT auth |
| Database | SQLite by default; PostgreSQL available by explicit configuration |
| Frontend | Flutter (Material 3, Riverpod), Android-first |
| AI/ML | Ultralytics YOLO11 (serving weights in `backend/ml/artefacts/models/`), EasyOCR, scikit-learn RandomForest, DBSCAN; XGBoost/TFT/FAISS/GNN are data-gated optional components |
| Tooling | Git, `.env` config, Docker Compose (optional), pytest, `flutter analyze`/`flutter test` |

## Repository layout

``` text
backend/   Django project (config/, apps/, ai/, tests/, requirements/)
mobile/    Flutter application
ml/        datasets, configs, scripts, artifacts, reports (binaries git-ignored)
infra/     docker and helper scripts
docs/      planning, architecture, API, ML, testing, deployment docs
```

## Quick start (local development)

1.  **Environment file**

    ```powershell
    Copy-Item .env.example .env
    # edit .env -- set DJANGO_SECRET_KEY
    ```

2.  **Database** -- SQLite is used by default at
    `backend/db.sqlite3`; no separate database service is required.
    Existing PostgreSQL data is not automatically copied. Follow the
    non-destructive transfer procedure in
    `docs/DEPLOYMENT_GUIDE.md` before switching an existing installation.

3.  **Backend**

    ```powershell
    cd backend
    python -m venv ..\.venv
    ..\.venv\Scripts\Activate.ps1
    pip install -r requirements\requirements.txt
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver 127.0.0.1:8010   # API: /api/v1/  -  dashboards: /dashboard/
    ```

    The server-rendered dashboards for `administrator` and
    `plant_manager` accounts are at
    `http://127.0.0.1:8010/dashboard/` (`docs/DECISIONS.md` D-006).
    Sign-in is session-based and role-checked on the server: citizens
    and collectors are refused with 403, and a dashboard session never
    grants access to the JWT API.
    The `Django Admin` navigation option opens `/admin/` for staff
    administrators. Create the initial staff superuser with
    `python manage.py createsuperuser`.

    To explicitly use PostgreSQL, set `DATABASE_ENGINE=postgresql`
    and configure `POSTGRES_*` in `.env` before running Django.
    Docker Compose configures PostgreSQL explicitly.

4.  **Flutter app**

    ```powershell
    cd mobile
    flutter pub get
    flutter analyze
    flutter test
    flutter run                     # point the app at http://10.0.2.2:8000 for the Android emulator
    ```

5.  **Tests**

    ```powershell
    cd backend; python manage.py test
    cd mobile;  flutter analyze; flutter test
    ```

Exact, verified commands are maintained in `DEVELOPMENT_PROGRESS.md`
as phases complete.

## Documentation map

-   `MASTER_PROMPT.md` -- primary build instructions (read in full).
-   `AGENTS.md` -- agent-facing architecture, commands, conventions,
    safety rules.
-   `docs/PROJECT_PLAN.md` -- scope, roles, journeys, milestones.
-   `docs/SYSTEM_ARCHITECTURE.md` -- components and data flow.
-   `docs/AI_ML_IMPLEMENTATION_PLAN.md` -- datasets, training,
    evaluation, honesty constraints.
-   `docs/ML_WORKFLOWS_FOR_USERS.md` -- beginner guide to each ML method,
    model readiness, and what citizens, collectors, plant managers,
    administrators and ML maintainers do.
-   `docs/ADMIN_DASHBOARD_BEGINNER_GUIDE.md` -- administrator's guide
    to the dashboard sections, permissions, workflows and data caveats.
-   `docs/DATABASE_API_PLAN.md` -- entities and API contract.
-   `docs/IMPLEMENTATION_CHECKLIST.md` -- phase checklist with
    acceptance criteria and dependency order.
-   `docs/TESTING_STRATEGY.md`, `docs/DEPLOYMENT_GUIDE.md`,
    `docs/DATASET_ANNOTATION_GUIDE.md`, `docs/DECISIONS.md`.
-   `DEVELOPMENT_PROGRESS.md` -- live progress log (always current).
-   `CHANGELOG.md` -- notable changes.

## Project status

Development is phased (Phase 0 -> 11). Current phase and exact test
results are recorded in `DEVELOPMENT_PROGRESS.md`. No model is
presented as trained or deployed unless that is recorded there with
real metrics; features without real data report `not_trained` /
`not_configured` rather than fabricated output.

## Non-negotiable rule

A feature is complete only when implemented, integrated, tested and
documented, with `DEVELOPMENT_PROGRESS.md` updated. A screen with
hard-coded sample values is not a completed feature.

---

# FAISS plant recommendation (academic spec, sections A--K)

A second recommender coexists with the legacy rules endpoint. Both
filter for eligibility first; the new one ranks the survivors with a
real `faiss.IndexFlatL2`. The legacy `GET /api/v1/plants/recommend/`
is untouched and still serves `method="rules-filter-ranker-v1"` with
`faiss: {used: false}`; the FAISS flow is a separate additive API
(`POST /api/v1/plants/faiss-recommend/`, method
`faiss-indexflatl2-v1`).

## A. Feature schema -- one shared 13-dimension space

Plant capability vectors and waste query vectors share ONE dimension
with per-dimension semantics. Every value is clipped to [0, 1],
`float32`. Dimensions 0--7 are binary flags in the same units
("plant accepts" vs "waste present"); dimensions 8--12 are the same
physical quantity on both sides divided by a FIXED scale (never
data-dependent, so vectors are stable across rebuilds).

| # | Name | Plant value | Waste value | Scale |
|---|------|-------------|-------------|-------|
| 0 | hdpe | 1 accepts / 0 else | 1 present / 0 else | binary |
| 1 | pp | 1 accepts / 0 else | 1 present / 0 else | binary |
| 2 | ldpe | 1 accepts / 0 else | 1 present / 0 else | binary |
| 3 | lldpe | 1 accepts / 0 else | 1 present / 0 else | binary |
| 4 | pet | 1 accepts / 0 else | 1 present / 0 else | binary |
| 5 | ps | 1 accepts / 0 else | 1 present / 0 else | binary |
| 6 | pvc | 1 accepts / 0 else | 1 present / 0 else | binary |
| 7 | other | 1 accepts / 0 else | 1 present / 0 else | binary |
| 8 | min_quantity | min_waste_kg / 1000 | total_kg / 1000 | 0..1 over 1000 kg |
| 9 | batch_capacity | batch (fallback daily) / 5000 | total_kg / 5000 | 0..1 over 5000 kg |
| 10 | available_capacity | available_kg / 5000 | total_kg / 5000 | 0..1 over 5000 kg |
| 11 | contamination | limit_percent / 100 | contamination_percent / 100 | 0..1 over 100 % |
| 12 | collection | radius_km / 100 (0 if no service) | 1.0 if collection required else 0.0 | 0..1 over 100 km (waste side: demand flag) |

## B. Code map

- `backend/ai/faiss_adapter.py` -- schema, `plant_feature_vector()`,
  `waste_feature_vector()`, `content_hash()`, `FaissPlantIndex`
  (create/search/rebuild/persist, NaN and dimension guards). The only
  module that imports `faiss`; no Django imports (pure adapter).
- `backend/apps/plants/faiss_service.py` -- the 6-step pipeline:
  waste input -> feature extraction -> index (approved corpus) ->
  eligibility filtering -> FAISS search -> weighted top-3 ranking.
- `backend/apps/plants/management/commands/seed_faiss_demo.py` --
  idempotent demo seeder (36 fictional plants + W001--W007).
- Endpoints: `POST /api/v1/plants/faiss-recommend/`,
  `GET /api/v1/plants/faiss-index/`,
  `POST /api/v1/plants/<pk>/approval/`,
  `POST /api/v1/waste-submissions/`,
  `POST /api/v1/collection-requests/<pk>/plant-action/`.
- Web: `/dashboard/faiss-demo/` (6-step page), plant dashboard
  `/dashboard/plants/<pk>/requests/`, approval buttons on the plants
  page.

## C. Demo plant corpus (fictional, `is_demo=True`)

`python manage.py seed_faiss_demo` idempotently creates **36**
fictional plants (spec asks for >= 30) across Kerala and South India:
the ten spec table records P001--P010 (Green Energy/Kozhikode,
Eco Pyrolysis/Malappuram, Plastic Recovery/Kannur, Future
Fuel/Thrissur, Clean Energy/Ernakulam, Recycle Tech/Wayanad,
Sustainable Fuel/Palakkad, Green Process/Kottayam, Eco
Waste/Thiruvananthapuram, Modern Pyrolysis/Alappuzha), 19 further
diverse plants (incl. PVC specialists and out-of-state Coimbatore,
Mangaluru, Madurai, Bengaluru, Hyderabad, Ooty, Puducherry), plus 5
filter-demonstration plants (pending approval, rejected approval, not
accepting, paused, zero available capacity). 91 material rows, 36
capacity snapshots. Re-running creates 0 rows. Sample wastes W001
(Kozhikode, HDPE 100 + PP 50, 3 %), W002 (Kannur, HDPE 200, 4 %),
W003 (Malappuram, PP 100 + LDPE 100, 5 %), W004 (Thrissur, HDPE 100 +
PP 100, **12 % contamination**), W005 (Ernakulam, HDPE 400 + PP 300,
2 %), W006 (Kozhikode, HDPE 100 + PP 50 + PVC 20, 2 %), W007
(Kozhikode, PVC 200, 2 %).

## D. Eligibility filtering (mandatory, before FAISS counts)

Hard rules, each reported with a machine-readable reason:
approval == approved; operating_status == active; accepting requests;
an EXPLICIT accept row for EVERY submitted plastic (absent row =
unspecified, never assumed); total >= minimum quantity; total <= batch
capacity (fallback: daily; neither registered = excluded); latest
capacity snapshot exists and covers the total; contamination limit
registered and covers the submitted percentage; when collection is
required: origin present, radius registered, and **haversine** distance
<= radius (geography is never done with FAISS; the Yes/No
collection-service flag is a ranking signal, not a hard filter).
The index corpus is APPROVED plants only, so unapproved plants can
never be retrieved at all.

## E. Ranking formula (weights served in every response)

``` text
score = 0.35*faiss_similarity + 0.15*material_fit
      + 0.20*capacity_headroom + 0.20*proximity
      + 0.05*collection + 0.05*cost                 (sums to 1.0)

faiss_similarity  = 1/(1+L2)          L2 = raw IndexFlatL2 distance
material_fit      = accepted/submitted (1.0 for every eligible plant)
capacity_headroom = (available-total)/available
proximity         = 1/(1+haversine_km)   (0 when coordinates unknown)
collection        = 1.0 if service else 0.5
cost              = 1/(1+pickup_charge/100)
```

L2 is always reported **raw** -- never a percentage, never an
"accuracy". Top 3 are returned, each with plain-language explanations.

## F. Worked example -- W001 (actual output, 2026-11-20)

Query vector (13 dims) from the real pipeline:

``` text
[1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.15, 0.03, 0.03, 0.03, 1.0]
```

Registered 37 / approved 35 / indexed 35; eligible 3, excluded 34.

| Rank | Plant | score | raw L2 | haversine km |
|------|-------|-------|--------|--------------|
| 1 | Green Energy Plant | 0.736216 | 1.0442 | 0.0 |
| 2 | Kozhikode PVC Recycling Plant | 0.499643 | 2.5138 | 2.55 |
| 3 | Eco Pyrolysis Plant | 0.470605 | 2.0268 | 39.23 |

Rank 1 components: faiss_similarity 0.489189, material_fit 1.0,
capacity_headroom 0.7, proximity 1.0, collection 0.5, cost 1.0.

## G. Sample-waste behaviour (evaluated dynamically, no hardcoded ids)

| Waste | Contamination | Outcome |
|-------|---------------|---------|
| W001 | 3 % | 3 eligible / 3 recommended (table above) |
| W002 | 4 % | 1 recommended: Kannur Coastal Energy (0.467011) |
| W003 | 5 % | 1 recommended: Eco Pyrolysis Plant (0.640569) |
| W004 | 12 % | **NO MATCH** -- contamination exceeds every registered limit; every plant listed with its exclusion reason |
| W005 | 2 % | 1 recommended: Clean Energy Plant (0.590269) |
| W006 | 2 % | 1 recommended: Kozhikode PVC Recycling Plant (0.527643) |
| W007 | 2 % | 1 recommended: Kozhikode PVC Recycling Plant (0.448833) |

## H. Install and run

```powershell
cd backend
pip install -r requirements\requirements.txt        # includes faiss-cpu==1.16.0, numpy
python manage.py migrate                            # incl. LLDPE category seed
python manage.py seed_faiss_demo                    # idempotent: 36 plants + W001-W007
python manage.py runserver 127.0.0.1:8010
```

Demo page: `http://127.0.0.1:8010/dashboard/faiss-demo/` (dashboard
role required). API:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/plants/faiss-recommend/ `
  -Headers @{Authorization="Bearer <token>"} -ContentType "application/json" `
  -Body '{"composition":{"hdpe":100,"pp":50},"contamination_percent":"3","latitude":"11.258800","longitude":"75.780400","location_text":"Kozhikode","collection_required":true}'
```

Index artifacts live in `backend/artifacts/faiss/` (git-ignored; the
database stays the source of truth and the content hash triggers
automatic rebuilds).

## I. Tests

```powershell
cd backend
python manage.py test tests.test_faiss_recommend    # 51 tests, ~80 s -- PASS
python manage.py test tests.test_plants tests.test_collection  # 117 tests -- PASS
```

`tests.test_faiss_recommend.py` covers the 22 spec scenarios: vector
generation and clipping, content-hash rebuilds, real IndexFlatL2
create/search/persist, empty-index and NaN/dimension guards, every
eligibility exclusion rule, the 6-step trace, weights summing to 1.0,
raw-L2 + explanations, no-match messaging, W001--W007 evaluated
dynamically, API/IDOR scoping, submission validation (including
`yolo_prefill` requiring actual detector output), approval gating,
deactivation rebuild, duplicate-request prevention, the
accept/reject/schedule/complete state machine and demo notices.

## J. Demo output (web page, all values read from the live pipeline)

`/dashboard/faiss-demo/` renders: index status (37 registered, 35
approved, 35 indexed, dimension 13), the six steps (waste input, query
vector table, index state, eligibility table with per-plant exclusion
reasons, raw FAISS distances with eligible/not-eligible tags, ranked
top-3 with score components and explanations), a "Create collection
request for the selected plant" action, and an explicit
academic-demonstration notice whenever the selected plant is a demo
plant (no real commitment or notification is made).

## K. Academic explanation (short)

`IndexFlatL2` stores each plant's capability vector verbatim and
answers a query by exhaustive squared-Euclidean scan -- exact, not
approximate, no training required, which suits a corpus of dozens to
thousands of plants. Because L2 only compares vectors meaningfully in
a shared, normalized space, eligibility (the hard operational and
regulatory constraints) is enforced in plain Python BEFORE the index
is consulted: FAISS may only reorder plants that are already allowed
to take the batch. Distances are served raw; a similarity factor
`1/(1+L2)` is combined with capacity, proximity, service and cost
signals under published weights to produce a reproducible, explainable
ranking. Geography uses haversine exclusively -- vector space encodes
capability and scale, not coordinates.

---

# AI-based waste collection optimization (DBSCAN / GNN / DRL)

Four connected stages run over live `CollectionRequest` rows and feed
each other; the FAISS plant recommender is **augmented**, never
replaced (stage 5 calls it).

``` text
requests (sample S001-S020 or real)
   -> 1. DBSCAN (haversine, eps km + min_samples configurable)
   -> 2. cluster select -> distance-threshold bidirectional graph
   -> 3. GNN (PyTorch Geometric GCN) edge-cost predictions
   -> 4. DRL (Gymnasium + Stable-Baselines3 PPO) route
        vs nearest-neighbour baseline, same stops/depot/matrix
   -> 5. FAISS plant check on the cluster's aggregate batch
```

## L. Code map

``` text
backend/apps/optimization/
  models.py      Depot, GraphRun, GnnTrainingRun, DrlTrainingRun,
                 RouteOptimizationRun (file NAMES only, never paths)
  locations.py   Location collection (source-scoped), cluster summary
  graph.py       9 node features, 2 edge features, threshold edges,
                 bidirectional edge_index
  gnn.py         simulated labels, GCN edge regressor, train/predict
  drl.py         WasteCollectionEnv, PPO train/rollout, NN baseline,
                 honest plan comparison
  services.py    one *_stage function per stage (orchestration)
  views.py       11 JWT endpoints under /api/v1/optimization/
  management/commands/seed_collection_demo.py   idempotent seeder
backend/apps/web/optimization_views.py   dashboard actions + map
backend/apps/web/templates/web/optimization.html
backend/apps/collection/clustering.py    + source scope, ClusterAssignment
```

New settings (all overridable by env): `OPTIMIZATION_ARTIFACT_DIR`
(`ml/artifacts/optimization`, git-ignored), `OPTIMIZATION_GRAPH_THRESHOLD_KM=3.0`,
`OPTIMIZATION_GNN_EPOCHS=300`, `OPTIMIZATION_GNN_SEED=42`,
`OPTIMIZATION_DRL_EPISODES=200`, `OPTIMIZATION_DRL_SEED=42`,
`OPTIMIZATION_VEHICLE_CAPACITY_KG=250`.

## M. Sample data (exactly 20 locations)

`python manage.py seed_collection_demo` creates S001--S020 (spec ids
W001--W020 kept as the display label, e.g. `Kozhikode Beach (W001)`),
each with composition, contamination, priority and a 30--90 kg
user-entered quantity, plus vehicle `DEMO-KLK-250` (250 kg) and the
explicitly **illustrative** depot at 11.2588 / 75.7804. Codes are S\*
because W001--W007 are already used by the FAISS submissions.

Honesty rules: every row is flagged demo (`is_demo_request=True`),
quantities keep provenance `user_entered_estimate`, and the seeder is
idempotent -- re-running creates 0 rows and never touches real data.

``` powershell
seed_collection_demo: 20 requests, 20 submissions, 1 vehicle, 1 depot created (existing rows untouched).
seed_collection_demo: 0 requests, 0 submissions, 0 vehicle, 0 depot created (existing rows untouched).
```

## N. Stage rules (what is real, what is labelled)

- **DBSCAN** -- `sklearn.DBSCAN(metric="haversine")` on radians,
  `eps/6371008.8`; requests without consented coordinates are excluded
  and counted; noise (`-1`) is left unbatched; every run stores its
  parameters, source scope (`all|sample|real`) and per-request
  `ClusterAssignment` rows. A scoped run never re-batches the other
  population, so sample and real data are never mixed silently.
- **Graph** -- edge iff haversine distance <= threshold (default
  3 km), stored once and expanded to both directions for message
  passing. Edges are **great-circle only**: road networks are not
  available in this project and are never invented.
- **GNN** -- real `GCNConv(9->32) + GCNConv(32->32) + MLP edge
  decoder`, backprop on an 80/20 train/val split of the edges, seed
  fixed. Training labels are **SIMULATED** travel costs
  (`label_source="simulated"`: distance at the configured average
  speed x a deterministic per-pair multiplier in [1.0, 1.5] from
  `random.Random(f"{seed}:{a}:{b}")`) -- they are never presented as
  measured road times. Reported loss/MAE are the values recorded during
  that run; artifacts are stored under `ml/artifacts/optimization/`
  and only the file name is exposed.
- **DRL** -- Gymnasium env with capacity enforced **inside** the env
  (an oversized pickup is refused with `INVALID_ACTION_PENALTY=-1.0`
  and the state does not change), depot start/return, invalid-action
  penalties, and refilled capacity on depot return so an overflowing
  cluster is served as split trips that never exceed the 250 kg
  vehicle. Reward constants are documented, not tuned per run:
  `PICKUP_REWARD=10.0`, `COMPLETION_BONUS=5.0`,
  `INCOMPLETE_PENALTY=3.0`. Observation size is `4n+3`, action
  `0..n-1` selects stop `i` and action `n` returns to the depot.
  Stable-Baselines3 PPO trains with a fixed seed until the requested
  episode count is actually observed (minimum 20 optimizer chunks).
- **Comparison** -- the nearest-neighbour baseline runs over the SAME
  stops, depot and cost matrix. Distance is only declared comparable
  when both plans collected the same waste; otherwise the winner is
  `not_comparable` with the reason (driving less while serving less is
  not an improvement).

## O. Actual output (captured 2026-11-20, dev database)

``` text
stage1 locations=20 excluded=0
stage2 clusters=2 noise=9 eligible=20
  cluster 0: n=9 kg=395.0 members=[S016, S015, S014, S006, S005, S004, S003, S002, S001]
  cluster 1: n=2 kg=115.0 members=[S009, S007]
  noise: [S020, S019, S018, S017, S013, S012, S011, S010, S008]
stage3a nodes=9 edges=13 isolated=[] mean_km=1.9833
stage3b method=gcn-edge-regression-v1 label_source=simulated train=10 val=3
         train_loss=0.236429 val_loss=0.155996 val_mae=0.370883 artifact=gnn_edge_cost_seed42.pt
pair (S001,S002): distance 0.0797 km, straight-line estimate 0.159 min,
                  GNN predicted 0.4307 min (gnn_experimental_estimate)
stage4 episodes=368 timesteps=10240 mean_reward=0.6196 best=15.4913
        cost_source=gnn+haversine stops=9
DRL : 6 trips, 39.2499 km, 395.0 kg, 9 served, 0 unserved, feasible=True
NN  : 2 trips, 29.4391 km, 395.0 kg, 0 unserved
comparison: distance_winner=baseline, delta=-9.8108 km
            "The nearest-neighbour baseline covers less distance for the same waste."
plant-check: aggregate 395.0 kg, batch contamination 6.0% (worst location 12%)
             -> 0 eligible plants for cluster 0 (existing FAISS rules)
```

The baseline wins on distance in this run; that is the honest result
and is what the dashboard prints. Route estimates are derived from
great-circle distance at the configured average speed -- not measured
road time.

## P. API and dashboard

Endpoints (`/api/v1/optimization/`, backend-enforced permissions):

| Endpoint | Who |
| --- | --- |
| `GET  locations/` | administrator, plant_manager, collector |
| `POST dbscan/run/` | administrator, plant_manager |
| `GET  dbscan/latest/` | operational roles |
| `POST graph/build/`, `GET graph/latest/` | dispatcher / operational |
| `POST gnn/train/`, `POST gnn/predict/`, `GET gnn/latest/` | dispatcher / operational |
| `POST drl/train/`, `POST route/optimize/` | dispatcher |
| `POST plant-check/`, `GET results/` | operational |

Dashboard: `/dashboard/optimization/` ("AI-Based Waste Collection
Optimization") with a Run DBSCAN / Build Graph / Train GNN / Run GNN
Prediction / Train PPO / Run DRL Optimization / FAISS plant check
button per stage, a sample-vs-real filter, per-stage loading, error
and success states (flash messages carry the real exception text), and
a Leaflet map that draws only what has actually run: cluster-coloured
markers, graph edges, and the DRL (solid) vs baseline (dashed) route
polylines. A fresh page shows empty states -- no plausible numbers are
ever pre-filled. The basemap uses OpenStreetMap Germany raster tiles with
OpenStreetMap attribution and requires no API key; tile failures are reported
while route overlays remain visible.

## Q. Tests

``` powershell
cd backend
python manage.py test tests.test_optimization    # 42 tests -- PASS
```

Covers: haversine metric, cluster/noise persistence, parameter and
source recording, sample-vs-real isolation, empty-input honesty,
coordinate exclusion, validation; threshold edges, bidirectional
`edge_index`, the 9 finite normalized node features, isolated-node
reporting; seeded simulated labels, measured train/val metrics, artifact
round-trip, `not_connected` for a non-edge, `GnnNotTrained`;
observation shape `4n+3`, in-env capacity refusal (state unchanged),
invalid-action penalties, depot refill and trip splitting, scripted
plan measurement, NN capacity split, oversized-stop `unserved` honesty,
`not_comparable` comparison; one real PPO train -> save -> load ->
rollout; API permissions (401/403/403/201); and the full
DBSCAN -> graph -> GNN -> DRL -> FAISS chain over the seeded 20
locations with a FAISS regression (legacy endpoint still reports
`rules-filter-ranker-v1` + `faiss.used == False`, aggregate check still
runs through `faiss_service.recommend`).

## R. Academic explanation (short)

DBSCAN groups pickups by *density in geographic space*, so a cluster
means "these stops can share a trip" rather than an arbitrary k; the
haversine metric keeps that grouping honest on a sphere. The graph
converts proximity into structure -- sparse, thresholded, undirected --
so message passing flows only between stops that are actually near
each other. The GCN then learns an edge-cost function from that
structure (here: simulated travel costs, clearly labelled), giving the
router per-pair costs that a pure distance rule would miss once
congestion or terrain matters. The DRL agent solves the hard part --
sequencing with a hard capacity constraint -- by learning a policy in
an environment where illegal pickups are *impossible*, not merely
discouraged: feasibility is a property of the simulator, so every plan
it emits is capacity-safe by construction. Finally, a classical
nearest-neighbour heuristic is measured over the identical problem so
the learned policy is judged against a real baseline, and the FAISS
recommender still decides *which plant* may take the batch -- the
optimizer only sequences the pickup.

# XGBoost fuel yield, TFT waste forecasting, carbon savings and EcoCredit estimates (Phase 10)

Every number in this part was produced by an actual training run or a
real database aggregation. Synthetic-data results are labelled
`data_source: synthetic` / `is_synthetic: true` everywhere and are
**demonstration metrics, not real-plant accuracy**. Predicted values
are never treated as measurements, and predicted figures alone never
award credits.

## S. What is real, what is gated

| Piece | Behaviour |
| --- | --- |
| XGBoost fuel yield | Trained on a labelled synthetic dataset (1000 train / 200 test rows). Serving status is `ready` only when `model.joblib` + `run_metadata.json` exist AND recorded training rows >= `XGB_MIN_TRAINING_ROWS`; otherwise `not_trained` / `insufficient_data` / `not_configured` with **no number**. There is deliberately **no rule-based fallback** for fuel yield. |
| TFT waste forecast | A genuine `pytorch-forecasting` Temporal Fusion Transformer (encoder 60 / decoder 90 days, 8 targets, quantile loss 0.1/0.5/0.9). The backend serves it only when the artifact records a completed run; a forecast call without one returns the honest status (HTTP 409) and persists **nothing**. |
| Carbon savings | Always split: **potential** = forecast x recovery assumption x active admin-approved factor, stored as `potential_not_verified`; **verified** = administrator-verified actual production x the same factor, computed live (0 while no verified records exist). Without an approved methodology or a persisted run the estimate is refused (`methodology_not_configured` / `forecast_not_available`), never guessed. |
| EcoCredit estimates | 3-state pre-ledger machine `estimated -> verified -> issued`. `model_predicted` quantities are ALWAYS `estimated` and can never be issued; `measured`/`user_entered` reaches `verified` only through an administrator-verified actual-production record. Issuing is admin-only and idempotent (`estimate-{pk}`), posting exactly one immutable ledger transaction. |

## T. Code map

``` text
ml/scripts/generate_xgboost_dataset.py   synthetic labelled dataset (seed 42)
ml/scripts/train_xgboost.py              grid on validation MAE, writes run_metadata.json
ml/scripts/eval_xgboost.py               held-out test evaluation -> ml/reports/eval_xgboost_*.json
ml/scripts/generate_tft_dataset.py       20 locations x 365 days = 7300 rows + chronological splits
ml/scripts/tft_lib.py                    single source of truth (dataset + model), imported by backend serving
ml/scripts/train_tft.py                  real TFT training (early stopping) -> ml/artifacts/tft/
ml/scripts/evaluate_tft.py               one-shot test evaluation -> ml/reports/eval_tft_*.json
ml/scripts/forecast_waste.py             7/30/90-day forecast -> ml/reports/sample_waste_forecast_results.{csv,json}
ml/scripts/estimate_carbon_savings.py    potential vs verified -> ml/reports/carbon_savings_sample.{csv,json}
backend/ai/xgb_adapter.py                artifact-gated XGB serving adapter (status + predict)
backend/ai/forecasting.py                artifact-gated TFT serving adapter (status + forecast)
backend/apps/predictions/                FuelProductionPrediction, TFTForecast, CarbonSavingsEstimate models
                                         + services (predict_fuel_yield, run_tft_forecast,
                                         predicted_vs_actual, estimate_carbon_savings, ...) + API views
backend/apps/plants/                     ActualProductionRecord (+ admin verification), plant
                                         reactor_type/technology/temperature_c process fields
backend/apps/credits/                    EcoCreditEstimate (3-state) + issue endpoint
backend/apps/web/forecast_views.py       /dashboard/fuel/ and /dashboard/forecast/ (server-rendered SVG charts)
ml/artifacts/xgb_fuel/                   model.joblib, run_metadata.json (metrics, units, assumptions)
ml/artifacts/tft/                        checkpoints + run_metadata.json
```

## U. Datasets and training (commands actually run)

``` powershell
cd backend
python ..\ml\scripts\generate_xgboost_dataset.py   # 1000 train / 200 test rows, seed 42
python ..\ml\scripts\train_xgboost.py              # 8-combo grid on validation MAE
python ..\ml\scripts\eval_xgboost.py
python ..\ml\scripts\generate_tft_dataset.py       # 7300 rows, chronological 185/90/90 split
python ..\ml\scripts\train_tft.py                  # early-stopped real TFT training
python ..\ml\scripts\evaluate_tft.py               # test span evaluated ONCE, after training
python ..\ml\scripts\forecast_waste.py             # 7/30/90-day totals, 20 locations
python ..\ml\scripts\estimate_carbon_savings.py    # potential vs verified
```

Split hygiene (recorded in the artifacts):

* **XGBoost** -- group-aware split by `batch_id` (500 train / 100 test
  batches, disjoint: no batch leakage); 18 raw features; the grid is
  selected on validation MAE only.
* **TFT** -- chronological split, no shuffling: train 185 days
  (2025-11-21 -> 2026-05-24), validation 90 days, test 90 days
  (2026-08-23 -> 2026-11-20); 60-day encoder window; test-period
  actuals are for evaluation only and are never fed as forecast input.

## V. Actual outputs (captured 2026-11-20 / 2026-11-21)

**XGBoost** (`model_version: xgb=3.4.1|seed=42|rows=1000`):

* grid search, validation MAE (8 combos, captured training output):
  `10.6563, 10.9690, 10.6612, 12.0542, 10.4831, **10.3898 (best)**,
  12.1317, 10.6127`
* validation (best combo): **MAE 10.3898, RMSE 14.3187, R2 0.9602,
  n = 200**
* held-out test (group-disjoint batches): **MAE 9.2789, RMSE 12.8031,
  R2 0.9628, n = 200**
* scope recorded with the metrics: *"held-out SYNTHETIC test batches;
  synthetic-data demonstration metrics, NOT real-plant accuracy"*.

**TFT** (`model_version: tft=1.8.0|seed=42|train_days=185|targets=8`,
pytorch-forecasting 1.8.0 / torch 2.15.0+cpu / lightning 2.6.6):

* training: **18 epochs (early stop, patience 8), 140.5 s, best
  val_loss 42.959339, 720 train windows, seed 42**
* validation window, `total_kg`: **MAE 14.5173, RMSE 18.7173,
  MAPE 15.0198 %, 90 % coverage 74.44 %, n = 1800**; pooled over all
  8 targets: MAE 8.6910, 90 % coverage 75.14 %, n = 14400
* test span (evaluated once, after training), `total_kg`: **MAE 32.7519,
  RMSE 41.9671, MAPE 23.2824 %, 90 % coverage 35.56 %, n = 1800**;
  pooled: **MAE 12.3705, RMSE 19.7493, 90 % coverage 62.04 %,
  n = 14400** (coverage below the nominal 90 % on the unseen span is
  reported as-is, not hidden)
* forecast (origin 2026-08-22, encoder window 2026-06-24 ->
  2026-08-22, 20 locations, 60 rows): **7 d = 13,559.56 kg,
  30 d = 57,946.60 kg, 90 d = 173,562.57 kg** of predicted plastic waste
* the same numbers served by the backend (`POST
  /api/v1/predictions/waste-forecast/` persisted 60 rows):
  **13,559.56 / 57,946.60 / 173,562.57 kg** -- script and API agree
  exactly; q10/q90 columns are sums of daily marginal quantiles (not
  joint bounds), labelled as such.

**Carbon savings** (recovery assumption 0.65, explicitly
*illustrative*; factor in the sample script is an illustrative academic
factor -- the API uses only an administrator-approved
`CarbonMethodology`):

| Horizon | Forecast (kg) | Recoverable (kg) | Potential (kg CO2e) | Verified (kg CO2e) |
| --- | --- | --- | --- | --- |
| 7 d | 13,559.56 | 8,813.73 | 13,220.595 | **0.000** |
| 30 d | 57,946.60 | 37,665.31 | 56,497.965 | **0.000** |
| 90 d | 173,562.57 | 112,815.67 | 169,223.505 | **0.000** |

`verification_status: potential_not_verified` on every row -- verified
stays 0 until plant production is recorded **and** administrator-
verified.

**EcoCredit estimate example** (rule `factor_x_quantity_v1`,
factor 2.5000): `credits = 2.5000 x 100.000 kg = 250` computed
server-side; a `model_predicted` estimate stays `estimated` and the
issue attempt returns HTTP 400 `estimate_not_verifiable`.

## W. API and permissions (backend-enforced)

| Endpoint | Method | Who | Honest behaviour |
| --- | --- | --- | --- |
| `/api/v1/predictions/fuel/` | POST | administrator, plant_manager | 409 + status payload, `prediction: null` when the model is not `ready` (no row, no number) |
| `/api/v1/predictions/fuel/predictions/` | GET | own rows for citizens; all rows for administrator/plant_manager | `scope: own_only` vs `all` (IDOR prevented server-side) |
| `/api/v1/predictions/fuel/compare/` | GET | any authenticated | predicted vs actual pairs; both sides keep their own provenance |
| `/api/v1/system/tft-status/` | GET | any authenticated | artifact-gated status (`trained`/`not_trained`/`not_configured`) + recorded metrics |
| `/api/v1/predictions/waste-forecast/` | GET | any authenticated | persisted rows, filterable by `run_id`, `horizon_days`, `location_id` |
| `/api/v1/predictions/waste-forecast/` | POST | administrator, plant_manager | 201 + persisted rows; 409 with the honest status when no trained artifact exists |
| `/api/v1/carbon/savings/` | GET | any authenticated | persisted potential by horizon + live verified panel |
| `/api/v1/carbon/savings/` | POST | any authenticated | 201 potential estimate; 400 `methodology_not_configured` / `forecast_not_available` / `horizon_not_available` |
| `/api/v1/carbon/methodologies/` (+`approve/`) | POST | administrator | estimates refused while no active approved methodology exists |
| `/api/v1/plants/production/` | GET / POST | GET any authenticated; POST administrator, plant_manager | recording never verifies; one record per plant-day |
| `/api/v1/plants/production/{id}/verify/` | POST | administrator only | idempotent verification stamp; enables verified carbon savings and issuable estimates |
| `/api/v1/credits/estimates/` | GET / POST | GET own (citizen) / all (staff); POST any authenticated | amount computed server-side from the approved rule; ledger untouched on create |
| `/api/v1/credits/estimates/{id}/issue/` | POST | administrator only | 400 `estimate_not_verifiable` for `estimated`; 201 created / 200 already-issued, exactly one transaction |

Dashboard pages (session auth, admin/plant_manager, same gate as the
other pages): **`/dashboard/fuel/`** ("XGBoost fuel-yield prediction":
status, recorded validation/test metrics with their scope note,
predicted-vs-actual SVG chart + table, persisted predictions) and
**`/dashboard/forecast/`** ("TFT waste forecast & carbon savings":
status + validation metrics, Run-forecast action, horizon totals SVG,
per-location rows with a horizon selector, carbon potential-vs-verified
panel with a Create-estimate action). Charts are server-rendered SVG
(no new JS dependency); a page with no run shows empty states, never
pre-filled numbers.

## X. Tests

``` powershell
cd backend
python manage.py test tests.test_predictions tests.test_credits tests.test_plants
# -> Ran 115 tests in 168.740s ... OK (2026-11-21)
python manage.py test tests.test_web_dashboard
# -> Ran 88 tests in 376.751s ... OK (2026-11-21)
```

New coverage: TFT status honesty, fuel-predict role gate + 409-without-
model (nothing persisted), fuel-prediction ownership scoping (no IDOR),
waste-forecast 403/409 + zero persisted rows, carbon-savings refusal
codes and empty state, actual-production recording (role gate, one
record per plant-day, prediction-plant match), admin-only idempotent
verification, and the full EcoCredit 3-state machine (model-predicted
never issues, unverified record stays `estimated`, verified record
issues exactly once with an idempotent ledger transaction).

Note: tests pin `TFT_ARTIFACT_DIR` / `XGB_ARTIFACT_DIR` to empty temp
dirs (`NO_ARTIFACTS`) so the honest `not_trained` assertions hold on
any machine, including ones that have trained artifacts.

## Y. Academic explanation (short)

XGBoost answers *"how much fuel will this feedstock yield"* -- a
tabular regression where the hard part is leakage control, hence the
group-aware batch split and a grid selected on validation MAE alone;
reporting test MAE/RMSE/R2 with an explicit synthetic-data scope note
keeps an impressive-looking R2 honest. The TFT answers a different
question -- *"how much waste will arrive, when"* -- which is temporal:
an encoder reads the last 60 days, a decoder rolls 90 days forward
under a quantile loss so the model emits 10/50/90 % bands instead of a
single over-confident line, and the chronological split mirrors real
deployment (train on the past, test on the future). Carbon savings are
then deliberately two numbers, not one: *potential* combines a model
forecast with an illustrative recovery assumption (clearly
`potential_not_verified`), while *verified* is computed only from
administrator-verified production -- collapsing them would turn a
forecast into a claim. The EcoCredit estimate machine enforces the same
separation at the ledger boundary: predictions can be *estimated* but
only verified quantities can ever become *issued* credits, and even
then exactly once (idempotency key) through an administrator.

# Section 19 -- Academic presentation guide (actual outputs)

Slide-by-slide talking points. Every figure below is quoted from a real
run artifact (`ml/artifacts/*/run_metadata.json`) or report
(`ml/reports/*.json`); nothing is rounded in a flattering direction and
the synthetic scope is stated every time it applies.

**Slide 1 -- Problem and data.**
XGBoost: 1000 train / 200 test rows, 18 features, group-aware split by
`batch_id` (500/100 disjoint batches). TFT: 20 locations x 365 days =
7300 rows, chronological split 185 / 90 / 90 days + 60-day encoder
window, seed 42. Both datasets are **synthetic** and labelled as such.

**Slide 2 -- Fuel-yield model and how it was selected.**
8-combo grid on validation MAE: `10.6563, 10.9690, 10.6612, 12.0542,
10.4831, 10.3898 (best), 12.1317, 10.6127`. Best validation:
**MAE 10.3898 / RMSE 14.3187 / R2 0.9602 (n=200)**.

**Slide 3 -- Held-out test result.**
**MAE 9.2789 / RMSE 12.8031 / R2 0.9628 (n=200)** on group-disjoint
test batches. Say the scope line out loud: *"held-out SYNTHETIC test
batches; synthetic-data demonstration metrics, NOT real-plant
accuracy."*

**Slide 4 -- Serving honesty (the point of the demo).**
The adapter reports `ready` only when artifact + recorded training rows
exist; otherwise `not_trained` / `insufficient_data` with **no number
and no fallback rule**. Live demo: `POST /api/v1/predictions/fuel/`
with the artifact dir emptied -> HTTP 409, `prediction: null`.

**Slide 5 -- TFT architecture and training.**
pytorch-forecasting 1.8.0 / torch 2.15.0+cpu / lightning 2.6.6;
encoder 60 / decoder 90 days, 8 targets, quantiles 0.1/0.5/0.9,
hidden 16, 4 attention heads. Training: **18 epochs (early stop),
140.5 s, best val_loss 42.959339, 720 train windows**.

**Slide 6 -- TFT validation vs test (honest gap).**
Validation `total_kg`: **MAE 14.5173, MAPE 15.0198 %, coverage 74.44 %**.
One-shot test span: **MAE 32.7519, RMSE 41.9671, MAPE 23.2824 %,
coverage 35.56 %**; pooled over 8 targets **MAE 12.3705, coverage
62.04 %**. Point out that 90 % coverage is *not* achieved on the unseen
span -- that is reported, not hidden, and is exactly why forecasts feed
only a *potential* carbon figure.

**Slide 7 -- Forecast output.**
Origin 2026-08-22: **7 d = 13,559.56 kg, 30 d = 57,946.60 kg,
90 d = 173,562.57 kg** across 20 locations (60 rows; q10/q90 are sums
of daily marginal quantiles). The backend API persisted the identical
totals: **13,559.56 / 57,946.60 / 173,562.57 kg** -- script and serving
path agree.

**Slide 8 -- Carbon savings: two numbers, never one.**
Potential (forecast x 0.65 illustrative recovery x approved factor):
**13,220.595 / 56,497.965 / 169,223.505 kg CO2e** for 7/30/90 days,
each row `potential_not_verified`. Verified: **0.000 kg CO2e** -- no
administrator-verified actual production exists yet, and the estimate
is refused outright when no approved methodology or no forecast run
exists.

**Slide 9 -- Credits cannot be predicted into existence.**
3-state machine `estimated -> verified -> issued`: a
`model_predicted` 100 kg estimate at factor 2.5000 computes 250 credits
server-side but stays `estimated`; issuing returns HTTP 400
`estimate_not_verifiable`. A verified actual-production record reaches
`verified`, and an administrator issues it **exactly once**
(`estimate-{pk}` idempotency: 201 created, then 200 with the original
transaction, balance unchanged).

**Slide 10 -- Security and permissions.**
Every Phase 10 endpoint is enforced server-side (table in section W):
role gates for prediction/forecast/verification/issuing, own-only
listing for citizens (no IDOR), 401 anonymous, consistent
`{code, message, details}` errors.

**Slide 11 -- Limitations and next steps.**
Synthetic data only (no reviewed real plant dataset yet); XGB metrics
are demonstration metrics; TFT test coverage is below nominal; the
recovery rate is an illustrative assumption; nothing here replaces
measured production or an operator's judgement. Next: replace the
synthetic sets with reviewed plant records, re-run the same scripts, and
keep every gate exactly as it is.

**Live demo script (2 minutes).**
1. `/dashboard/fuel/` -- show status `ready`, the recorded validation
   and test metrics with their scope note, then the predicted-vs-actual
   chart (empty until production records link up).
2. `/dashboard/forecast/` -- press *Run forecast*, watch the honest
   409 flash if artifacts are removed, otherwise 60 persisted rows and
   the horizon chart; then *Create potential estimate* and show the
   potential-vs-verified panel with verified = 0.
