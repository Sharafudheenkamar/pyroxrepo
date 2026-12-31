# PyroX Development Progress

**Project:** PyroX -- An AI-Driven Pyrolysis Management System\
**Repository status:** Phases 0-11 complete (backend foundation;
SQLite is now the local default and PostgreSQL remains supported;
existing PostgreSQL data transfer is blocked pending source access;
Flutter foundation + waste reporting running on a physical
Android device; YOLOv11 pipeline + OCR/hybrid rule engine with honest
unavailable states and a persisted classification API; Random Forest
suitability pipeline with honest `not_trained` state and labelled rule
fallback; classification history, immutable corrections, review queue,
versioned dataset export and a real-data statistics dashboard;
collection requests with consent-gated location, state machine,
assignment, haversine DBSCAN clustering and an honestly-labelled
nearest-neighbour route baseline with audited manual override; plant
management with explicit material decisions, provenance-carrying
capacity snapshots and an explainable rules-based recommender that
serves an honest `faiss: used=false` assessment; Phase 10 adds
XGBoost fuel status gating with no rule fallback, an admin-approved
versioned EcoCredit formula with an immutable idempotent ledger,
baseline forecasts over real persisted series with TFT honestly
`not_trained`, and carbon estimates refused without an approved
methodology; Phase 11 closes with end-to-end + security regression
tests, a written hardening review, performance indexes, Docker/
deployment config, a verified backup/restore drill, monitoring notes
and an idempotent honest demo seed + guide). Physical-device smoke is
DONE (Samsung SM A336E, Android 16 - full module walkthrough +
decimal-fix flows verified end-to-end on 2026-11-18, see the
[2026-11-18] entry); Docker build remains BLOCKED (no Docker) --
recorded as BLOCKED, never PASS.\
**Last updated:** 2026-11-30\
**Rule:** Update this file during every development session. Never mark
a task DONE without implementation, integration, tests and
documentation.

## Overall status

-   [x] Project requirements organized into planning documents.
-   [x] Initial architecture and technology choices documented.
-   [x] AI/ML data and validation constraints documented.
-   [x] Phase 0 workspace inspection and repository initialization by
    OpenCode.
-   [x] Phase 1 Django backend foundation.
-   [x] Phase 2 Flutter foundation.
-   [x] Phase 3 waste reporting.
-   [x] Phase 4 YOLOv11 dataset/training/inference pipeline (real
    checkpoint training BLOCKED on dataset -- pipeline refuses honestly;
    the shipped seven-class polymer weights are a separate artifact
    whose metadata is stale, see
    `ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md`).
-   [x] Phase 5 OCR and hybrid decision engine (persisted job ->
    evidence -> decision API; real OCR inference verified live on a
    rendered marking with easyocr 1.7.2; YOLO now reports `ready` and
    real polymer inference is verified live with the shipped
    seven-class weights; the Flutter report form auto-analyses a
    captured/selected photo and pre-selects the matching category only
    when the decision is not unknown).
-   [x] Phase 6 Random Forest recyclability pipeline (schema/validator/
    train/eval scripts + stateless status/assess API; real RF training
    BLOCKED on reviewed ground-truth labels -- never faked).
-   [x] Phase 7 history, corrections and dashboard (paginated
    user-scoped history, immutable correction events + review queue,
    versioned reviewed-dataset export, live analytics APIs + Flutter
    dashboard; physical-device smoke deferred -- device off USB).
-   [x] Phase 8 collection and route management (consent-gated requests
    + state machine + immutable events, assignment, haversine DBSCAN
    clustering, nearest-neighbour route baseline with capacity/
    time-window violations and audited manual override, Flutter
    list/detail/route screens; physical-device smoke deferred -- device
    off USB).
-   [x] Phase 9 plant management and recommendations (explicit
    material accept/reject rows where no row = unspecified = never
    assumed, capacity snapshots with provenance rule-derived into
    availability, explainable `rules-filter-ranker-v1` recommender
    that filters before ranking distance and serves an honest
    `faiss: used=false` assessment; physical-device smoke deferred --
    device off USB).
-   [x] Phase 10 XGBoost, EcoCredits and TFT forecasting (status-only
    XGBoost fuel gate with no rule fallback, admin-approved versioned
    EcoCredit formula `credits = factor * quantity_kg` with an
    immutable idempotent ledger, `baseline-naive-v1` forecasts over
    real persisted series with TFT honestly `not_trained`, carbon
    estimates refused without an approved methodology carrying
    baseline/factor/source/geography; physical-device smoke deferred --
    device off USB).
-   [x] Phase 11 hardening and deployment (16 end-to-end + security
    regression tests -> 396 backend green, `docs/HARDENING.md` review,
    3 performance index migrations, Dockerfile + compose `web` service
    (build BLOCKED -- no Docker), verified backup/restore drill,
    monitoring notes, idempotent `seed_demo` + `docs/DEMO_GUIDE.md`;
    physical-device smoke BLOCKED -- no device attached).

## Phase details

### Phase 0 -- Planning and repository initialization

**Status:** DONE (2026-11-12)

Tasks: - \[x\] Create project plan. - \[x\] Create system architecture
document. - \[x\] Create AI/ML implementation plan. - \[x\] Create
database/API plan. - \[x\] Create decision log. - \[x\] Create testing
strategy. - \[x\] Create deployment guide scaffold. - \[x\] Create
dataset annotation guide. - \[x\] Create master OpenCode prompt. - \[x\]
OpenCode inspects workspace and reconciles these files. - \[x\] OpenCode
creates AGENTS.md, .gitignore, .env.example, CHANGELOG.md and code
skeleton. - \[x\] Run initial checks and record actual outputs.

### Phase 1 -- Backend foundation

**Status:** DONE (2026-11-12) - \[x\] Django project and settings.
- \[x\] PostgreSQL configuration. - \[x\] DRF and API schema. - \[x\]
User roles/authentication. - \[x\] Health endpoint. - \[x\] Migrations
and tests.

### Phase 2 -- Flutter foundation

**Status:** DONE (2026-11-12) - \[x\] Flutter project
(`flutter create --org com.pyrox`). - \[x\] Theme/navigation/state
management (Material 3, Riverpod, go_router with auth redirects). -
\[x\] Typed API client (dio, JWT refresh retry, secure storage). -
\[x\] Authentication screens (splash/login/register/home wired to
`/api/v1/auth/*` and `/me/`). - \[x\] Tests and static analysis (22
widget/unit tests, `flutter analyze` clean, `dart format` clean).

### Phase 3 -- Waste reporting

**Status:** DONE (2026-11-13) - \[x\] Report/image models
(`WasteCategory`, `WasteReport`, `ReportImage`,
`BinRecommendationRule`, migrations 0001 + seeded categories 0002). -
\[x\] Secure upload (10 MB limit, Pillow sniffing/decode validation,
JPEG/PNG/WebP only, SHA-256, private storage behind access-controlled
image content endpoint; decisions D-016/D-017). - \[x\] Report APIs
(list/create/retrieve/patch/delete, status transitions, filters,
ownership + IDOR protection, consent-gated location, weight
provenance). - \[x\] Flutter report flow (form with camera/gallery +
preview, GPS consent switch, weight/unit/source, multipart submit;
list and detail screens with authenticated image bytes; home entry
points). - \[x\] Tests: 39 backend (`test_waste_reports.py`) + 7
Flutter flow tests; `python manage.py test` 68 OK, `flutter test`
29/29, `flutter analyze` clean, `dart format` clean. - \[x\]
Physical-device smoke: submit photo report from Samsung SM_A336E,
verified `POST /api/v1/waste-reports/ 201` and stored media file.

### Phase 4 -- YOLOv11

**Status:** DONE (2026-11-13) - \[x\] Dataset guide + class map
(`docs/DATASET_ANNOTATION_GUIDE.md` sections 6-10: 6 fixed object
classes, YOLO format, layout, splits, validation). - \[x\] Dataset
validation script (`ml/scripts/validate_dataset.py`, exits 0/1/2). -
\[x\] Training script with recorded config/seed/versions
(`ml/scripts/train_yolo.py`, deterministic seed 42, `run_metadata.json`
writer, `--dry-run`). - \[x\] Evaluation script writing real metrics +
weights hash (`ml/scripts/eval_yolo.py`). - \[x\] Inference adapter
(`backend/ai/` -- `ModelStatus` states, `YoloDetector`, provenance). -
\[x\] **\[H\]** Training refuses without a validated dataset; no
weights -> `not_trained` (verified by real runs, exit 2). - \[ \] Real
checkpoint training and verification -- **BLOCKED: no annotated dataset
exists yet** (obtain/annotate per guide, then install
`ml/requirements.txt`).

### Phase 5 -- OCR and hybrid

**Status:** DONE (2026-11-13) - \[x\] EasyOCR adapter with lazy import
and injectable reader (`backend/ai/ocr_adapter.py`) + Pillow
preprocessing with recorded steps (`backend/ai/preprocess.py`). -
\[x\] Resin-code normalization preserving raw text/confidence
(`backend/ai/resin_codes.py`). - \[x\] `HybridDecisionService` with
§5.5 fields and evidence states (`backend/ai/decision.py`). -
\[x\] Provisional threshold + rules/model versions per result;
heuristic scores labelled "heuristic score (uncalibrated)". - \[x\]
Conflict -> manual review; OCR absence never negative evidence. -
\[x\] API: `POST/GET /api/v1/classifications/` (+ controlled image
endpoint) persisting raw evidence + decision. - \[x] Tests: 61 new
(147 backend total); live smoke 201/200/404/401 verified. - \[x\] Real
easyocr inference run live: `easyocr 1.7.2` + `torch 2.15.0` in
`.venv`, rendered `PET`/`HDPE` marking OCR'd end-to-end (2
observations, conf 1.0, both normalized to resin codes); lazy settings
readers made standalone-safe. - \[ \] Real YOLO detector inference --
**BLOCKED: no trained weights / ultralytics not installed** (never
faked).

### Phase 6 -- Random Forest

**Status:** DONE (2026-11-13) - \[x\] Feature schema shared by ML
scripts and serving adapter (`backend/ai/tabular_schema.py`). -
\[x\] Ground-truth label definition (accepted / requires_sorting /
not_accepted + provenance columns, guide section 4). - \[x\] Header-only
CSV template (`ml/templates/` + README). - \[x\] Data validation
(`ml/scripts/validate_labels.py`, exit 0/1/2, JSON report). -
\[x\] Baseline and Random Forest training with seeded `source_event`
group split (`ml/scripts/train_rf.py`, exits 0/1/2/3, `--dry-run`
never trains, `run_metadata.json` with sha256 + `metrics_scope`). -
\[x\] Evaluation vs majority baseline with per-class precision/recall/
F1 + confusion matrix (`ml/scripts/eval_rf.py`, `not_trained` exit 2
without artifacts; no calibration claimed -- probabilities labelled
"uncalibrated"). - \[x\] Inference integration:
`backend/ai/rf_adapter.py` (`ready`/`not_trained`/
`insufficient_data`/`not_configured`) + stateless
`backend/apps/recyclability/` (`GET /status/`, `POST /assess/`) with
provisional `rf-rules-v1` **rule_derived** fallback and disclaimer. -
\[ \] Real RF training on PyroX labels -- **BLOCKED: no reviewed
ground-truth CSV** (template header-only by design; >= 50 real rows
required; never faked).

### Phase 7 -- History and analytics

**Status:** DONE (2026-11-13) - \[x\] Classification history
(`GET /classifications/` paginated, user-scoped, ISO date + category +
evidence + review filters; compact list rows, full detail with derived
`corrected_category`/`correction_count`). - \[x\] Immutable correction
events (`ClassificationCorrection`: `original_category` snapshotted,
`save()` refuses updates, API POST-only -> 405 on PUT/PATCH/DELETE,
job row + `decision` never modified; reviewer roles enforced
403). - \[x\] Review queue (`needs_human_review` AND unreviewed,
oldest first, administrator/plant_manager only). - \[x\] Reviewed
dataset export (`manage.py export_reviewed_dataset`: versioned
timestamped CSV + `.meta.json` sha256, refuses with 0 rows,
documented as object-class labels NOT RF ground truth). - \[x\] Real
statistics APIs (`apps/analytics` stateless: `GET /analytics/summary/`
+ `GET /analytics/trends/?days=` live ORM aggregations, weights split
by provenance, `integrity.hardcoded_values: false`). - \[x\] Flutter
dashboard (`mobile/lib/features/dashboard/`, `/dashboard` route:
loading/empty/error+retry, per-section chart states, zero-dependency
bar charts, 7/14/30-day window switcher, no fallback parsing --
malformed data shows the error state instead of a number). - \[ \]
Physical-device smoke of the dashboard -- **BLOCKED: `RZCT402G2WT` off
USB this session** (deferred honestly; re-run `adb reverse tcp:8010
tcp:8010` + install on re-plug; no emulator substitution).

### Phase 8 -- Collection and routes

**Status:** DONE (2026-11-13) - \[x\] Collection requests
(`CollectionRequest` consent-gated location: coordinates only persist
with `location_consent`, 400 `consent_required` otherwise; priority +
time windows + user-entered weight with `estimated_weight_provenance`;
citizen list scoped to own rows, non-owner detail 404). - \[x]
Collector/vehicle assignment (`Vehicle`; append-only `Assignment` with
partial unique one-active-per-request; dispatcher-only `assign/`
endpoint; `active_collector` served on detail). - \[x] DBSCAN
clustering (`ClusteringRun`+`Batch`; sklearn DBSCAN
`metric='haversine'`+`algorithm='ball_tree'`, eps metres -> radians
over 6371008.8 m; honest eligible/excluded/noise/batch counts;
algorithm `dbscan-haversine-v1`; dispatcher-only). - \[x] Route
baseline and map (`Route`+`RouteStop` unique sequence;
`nearest-neighbour-haversine-v1` with rule-derived travel/service/
arrival times, capacity check on user-entered estimates + time-window
`window_ok`, server-computed `violations[]`/`feasible`, full
`assumptions` payload labelled "baseline -- NOT GNN/DRL optimisation";
manual `override/` does a two-phase sequence update + appends immutable
`RouteAuditEvent`; Flutter `/routes/:id` zero-dependency CustomPaint
schematic). - \[x] Status tracking and tests (immutable `StatusEvent`
timeline; owner/dispatcher/collector transition matrix enforced
server-side via `COLLECTOR_TRANSITIONS`; route status derived from
request states; 70 tests in `test_collection.py`, 282 backend total,
42 Flutter with 9 new collection flows, 44-check live smoke).

### Phase 9 -- Plants

**Status:** DONE (2026-11-14) - \[x\] Plant profiles (`Plant`:
decimal lat/lng with range validators, contact, `operating_status`,
nameplate `daily_capacity_kg` documented as a reference figure, free-
text `receiving_constraints`; admin-only CRUD with 403 for citizen/
plant_manager, list filters `operating_status`/`material`). -
\[x\] Accepted material rules (`PlantAcceptedMaterial` explicit
accept/reject rows unique per plant+category; **no row =
unspecified = never assumed**, `is_accepted=False` = explicit
refusal; `GET/PUT /plants/{id}/materials/` replace-all semantics,
duplicate category 400 `duplicate_category`). - \[x\] Capacity/
availability (`CapacitySnapshot` with provenance
`measured`/`user_entered`/`rule_derived` + `recorded_by` attribution;
`save()` runs `full_clean()` so `available>total` raises
`exceeds_total`; availability rule-derived from the LATEST snapshot --
no snapshot = `capacity_unknown`, never a guessed number; write =
administrator|plant_manager, history = any authenticated). -
\[x\] Explainable recommendation (`services.py`
`rules-filter-ranker-v1`: status -> explicit compatibility ->
availability (covers requested weight) BEFORE haversine distance
ranking; no origin -> name order, `distance_km: null`, ranking says
"not distance-ranked"; every result/exclusion carries `{code,
message}` reasons; `GET /plants/recommend/` validates `material`
required/unknown, `origin_pair_required`, `invalid`). - \[x\] FAISS
assessment/integration if justified -- **not used**: responses serve
`faiss: {used: false, reason}` naming decision D-018 (no embedding
corpus exists; a filter + haversine rank answers this directly and
FAISS is not claimed as necessary for nearest-neighbour lookup).
Flutter `mobile/lib/features/plants/` (list/detail/create-edit with
tri-state Accept/Reject/Unset material editor/recommend screen),
routes `/plants*` + home entry. 47 backend + 49 Flutter tests,
59/59 live smoke; physical-device smoke deferred (device off USB).

### Phase 10 -- Predictions

**Status:** DONE (2026-11-14) - \[x\] Fuel target/data requirements
(`ai/xgb_adapter.py`: target `fuel_output_kg` with units/assumptions
recorded ONLY in trained-artifact metadata; explicit data
requirements -- labelled input/output history, process context,
recorded units, documented train/eval split -- served with every
status). - \[x\] EcoCredit formula approval (`apps/credits/`: only
`factor_x_quantity_v1` = `credits = factor * quantity_kg` executable;
rules versioned per name, **inactive until admin `approve/` stamps
who/when** and supersedes same-name versions; no universal credit
value exists). - \[x\] XGBoost pipeline (status gate
`ready`/`not_trained`/`insufficient_data` (< `XGB_MIN_TRAINING_ROWS`
=100 rows)/`not_configured`; **no rule fallback -- `predict()` serves
`value: None` with status until a trained model genuinely loads**).
- \[x\] Time-series data assessment (`ai/forecasting.py`
`assess_series`: observations vs `FORECAST_MIN_DAYS`=14, missing
calendar days, cleanliness; series built from REAL `WasteReport`
counts with honest zero-filled days). - \[x\] TFT or documented
baseline (`baseline-naive-v1` last-value naive labelled
`provenance=rule_derived` + assumptions "NOT an ML model"; refuses
with `values=[]` on insufficient series; `Forecast` rows store
methodology/version/assessment/TFT status and `clean()` enforces
no-values-when-insufficient / values-required-when-baseline;
`tft_status()` always `not_trained`). - \[x\] Carbon methodology
documentation (`CarbonMethodology` requires baseline, boundaries,
emission factor, `factor_source`, geography; inactive until admin
approval, one active at a time; `/carbon/estimates/` computes
`kg_co2e = weight_kg * factor` with the full provenance chain or
**refuses `methodology_not_configured`**). - \[x\] **\[H\]** every
estimate labelled (rule_derived/manual_admin/model_predicted served
on every row; Flutter `/credits` renders served balance, ledger
provenance labels and the explicit formula -- nothing computed
client-side). 51 new backend tests (380 total), 72 ML, 53 Flutter
(4 new), `flutter analyze` clean, 68/68 live smoke;
physical-device smoke deferred (device off USB).

### Phase 11 -- Release

**Status:** DONE (2026-11-14) - \[x\] End-to-end tests
(`backend/tests/test_e2e_flows.py` -- 6 journeys: reporting with
honest classification status, collection lifecycle with events,
plant recommendation with reason codes + `faiss used=false`, credit
rule->approve->posting->ledger, forecast + carbon sourced estimate
24.0000, anonymous 401 denial over 20 endpoints). - \[x\] Security
review (`docs/HARDENING.md` + `tests/test_security.py` -- 10 guards:
IDOR 404 cross-user + ledger scoping, mass assignment ignored at
register/PATCH, upload size+sniff rejection, DEBUG=False host
handling, 429 throttle with `code: throttled`; log hygiene and secret
handling documented). - \[x\] Performance review (3 new index
migrations: `waste/0003` `-created_at`, `predictions/0003`
`-generated_at`, `credits/0002` `account,-created_at`; no N+1 found;
further scaling deferred until real traffic -- no capacity claims
without measurements). - \[x\] Deployment configuration
(`backend/Dockerfile` with gunicorn 27.0.1 added to requirements,
`docker-compose.yml` `web` service with env names verified against
settings, `.env.example` throttle vars; **build/run BLOCKED -- Docker
absent**, config written not claimed tested). - \[x\] Backup/restore
guide (`docs/DEPLOYMENT_GUIDE.md` -- **drill actually run**: pg_dump
146,068 B exit 0 -> restore into `pyrox_restore_test` -> counts
matched 7/1/1/2 -> dropdb; live DB untouched). - \[x\] Demo guide
(`manage.py seed_demo` idempotent across 3 runs -- balance exactly
`12.5000`, tx_count 1, run 3 all zeros; **no synthetic predictions
created**; `docs/DEMO_GUIDE.md` with API + device tours and honesty
talking points) + monitoring/logging section (health/readiness
probes, console logs, alert list). 16 new backend tests -> **396
green**, 72 ML, 53 Flutter, analyze clean; live check with seeded
data passed; physical-device smoke **BLOCKED** (no adb device), Docker
**BLOCKED** -- both never marked PASS.

## Session log

### 2026-11-12 -- Planning kit authored

-   **Phase:** Planning preparation.
-   **Changes:** Added master prompt, project plan, architecture, AI/ML
    plan, database/API plan, decisions, testing, deployment and dataset
    annotation documents.
-   **Tests:** No application code exists in this kit; no application
    tests run.
-   **Blockers:** Actual workspace has not yet been inspected by
    OpenCode. Dataset source, licence, class taxonomy, local bin rules,
    plant data, EcoCredit formula and deployment provider remain to be
    confirmed.
-   **Next task:** Open the extracted kit in OpenCode and run Phase 0
    using `MASTER_PROMPT.md`.

### 2026-11-12 -- Phase 0: workspace inspection and repository initialization

-   **Phase:** 0 (Discovery and planning) -- DONE.
-   **Files created/changed:** `AGENTS.md`, `.gitignore`,
    `.env.example`, `docker-compose.yml`, `README.md` (rewritten),
    `CHANGELOG.md`, `docs/IMPLEMENTATION_CHECKLIST.md`,
    `docs/DECISIONS.md` (added D-008..D-012), `backend/README.md`,
    `mobile/README.md`, `ml/README.md`, `.gitkeep` placeholders,
    `DEVELOPMENT_PROGRESS.md` (this update).
-   **Workspace inspection results:** 11 planning/kit files existed
    (README, MASTER_PROMPT, DEVELOPMENT_PROGRESS, CHANGELOG + 8 docs);
    no application code; not a git repository. Tooling found: Python
    3.13.5, pip 26.2.1, Django 5.2.17 preinstalled, git 2.49.0 with
    global identity configured, Flutter 3.47.4 / Dart 3.13.3, PostgreSQL
    17 and 18 Windows services running but password-protected
    (`scram-sha-256`), Docker NOT installed, `psql` not on PATH.
-   **Checks executed (actual results):**
    -   `python --version` -> Python 3.13.5.
    -   `flutter --version` -> Flutter 3.47.4 stable, Dart 3.13.3.
    -   `git --version` -> 2.49.0; `git config user.name/email` ->
        configured (Suhairmk / suhairsuha876@gmail.com).
    -   `docker --version` -> command not found (BLOCKED for Compose).
    -   `psql -U postgres -h 127.0.0.1` with default guess
        `postgres` -> `FATAL: password authentication failed`; only one
        attempt made, no further credential guessing.
    -   `yaml.safe_load(docker-compose.yml)` -> services `db`, `redis`
        parsed OK.
    -   `git init` + `git add -A` + commit `afef914` -> 28 files,
        2406 insertions.
-   **Blockers/assumptions:** PostgreSQL credentials for this machine
    are unknown (D-009); Docker unavailable, so Compose cannot run
    locally. Planned approach: configure PostgreSQL via env vars and
    use the documented `USE_SQLITE_FALLBACK` switch for local
    bootstrap/tests until credentials are supplied. No application
    tests exist yet (no code); test runs start in Phase 1.
-   **Next actionable task:** Phase 1 -- create the Django project
    (`config` settings from env, DRF, `/api/v1/`, health endpoint,
    custom user + roles, JWT auth), migrations and tests; then run
    `python manage.py migrate` and `python manage.py test` and record
    outputs here.

### 2026-11-12 -- Phase 1: backend foundation

-   **Phase:** 1 (Backend foundation) -- DONE.
-   **Files created/changed:** `backend/manage.py`,
    `backend/config/{__init__,settings,urls,views,wsgi,asgi,api,pagination}.py`,
    `backend/apps/accounts/{__init__,apps,models,serializers,views,urls,permissions,admin}.py`,
    `backend/apps/accounts/migrations/0001_initial.py`,
    `backend/requirements/requirements.txt`,
    `backend/tests/{__init__,test_health,test_auth,test_permissions}.py`,
    `infra/scripts/start-pg-dev.ps1`, `infra/scripts/stop-pg-dev.ps1`,
    `.env` (local, git-ignored), `.gitignore`, `.env.example`,
    `docs/DECISIONS.md` (D-013..D-015), `docs/DEPLOYMENT_GUIDE.md`,
    `AGENTS.md`, `README.md`, `CHANGELOG.md`.
-   **Implementation summary:** Django 5.2 project with env-driven
    settings (django-environ), PostgreSQL by default +
    `USE_SQLITE_FALLBACK` switch; DRF with JWT (simplejwt access +
    refresh, logout blacklists refresh), custom email-based `User`
    with 4 roles (self-registration always `citizen`, role is
    read-only in serializers = mass-assignment protection), profile
    GET/PATCH `/me/`, role permission classes, OpenAPI schema
    (drf-spectacular) at `/api/v1/schema/` + Swagger UI at
    `/api/v1/docs/`, liveness `/api/v1/system/health/` and readiness
    `/api/v1/system/ready/` (real DB probe), consistent JSON error
    shape `{code, message, details?}` including Django-level
    404/405/500 handlers, page pagination, anon/user throttling
    (disabled only under the test runner).
-   **Database:** dedicated dev PostgreSQL 18 cluster in
    `infra/pgdata` on 127.0.0.1:5440 (trust auth, localhost only,
    git-ignored), started via WMI to dodge a Windows job-object issue
    (D-014). `python manage.py migrate` applied all migrations to
    database `pyrox` successfully.
-   **Tests/commands executed (actual results):**
    -   `python manage.py check` -> "System check identified no
        issues (0 silenced)."
    -   `python manage.py makemigrations accounts` ->
        `0001_initial.py` created.
    -   `python manage.py migrate` -> all migrations OK (PostgreSQL).
    -   `python manage.py test` -> **Ran 29 tests, OK, exit code 0**
        (health/readiness, register/login/refresh/logout blacklist,
        RBAC classes, error shape, mass-assignment, privacy consent
        timestamps, OpenAPI schema).
    -   Live smoke test on `127.0.0.1:8010`: health `200 ok`,
        ready `200 database=ok`, register `201 id=1 role=citizen`,
        login `200` with access+refresh tokens (Django access log
        confirms 200/200/201/200).
-   **Blockers/assumptions:** Port 8000 is occupied by an unrelated
    project (`php -S 127.0.0.1:8000`) -> PyroX dev server uses
    **8010** (D-015). Docker unavailable (Compose not runnable
    locally). PostgreSQL credentials unknown -> dev cluster with trust
    auth on localhost only (D-014); production auth must differ.
-   **Next actionable task:** Phase 2 -- `flutter create` the app
    under `mobile/`, Material 3 theme, Riverpod, go_router with
    role-aware redirects, typed API client with JWT refresh, login /
    register screens wired to `/api/v1/auth/*`, then run
    `flutter analyze` and `flutter test` and record results here.

### 2026-11-12 -- Phase 2: Flutter foundation

-   **Phase:** 2 (Flutter foundation) -- DONE.
-   **Files created/changed:** `mobile/pubspec.yaml`,
    `mobile/analysis_options.yaml`, `mobile/.gitignore`,
    `mobile/android/` (cleartext debug manifest), `mobile/lib/main.dart`,
    `mobile/lib/app/{app,router,theme}.dart`,
    `mobile/lib/core/config/app_config.dart`,
    `mobile/lib/core/api/{api_client,api_exception}.dart`,
    `mobile/lib/core/models/`,
    `mobile/lib/core/storage/token_storage.dart`,
    `mobile/lib/core/widgets/{state_views,app_widgets}.dart`,
    `mobile/lib/features/auth/{repository,controller}.dart`,
    `mobile/lib/features/auth/screens/{splash,login,register}.dart`,
    `mobile/lib/features/home/home_screen.dart`,
    `mobile/test/core/`, `mobile/test/features/`,
    `mobile/test/helpers/fake_adapter.dart`,
    `DEVELOPMENT_PROGRESS.md`, `CHANGELOG.md`.
-   **Implementation summary:** `flutter create --org com.pyrox`
    under `mobile/`; Material 3 theme; Riverpod providers; go_router
    with auth-state redirects (splash -> login -> home); typed dio API
    client with auth header, single-flight JWT refresh + request retry
    (separate refresh dio), consistent `ApiException` mapping;
    flutter_secure_storage token persistence with in-memory test
    implementation; login/register screens wired to the real
    `/api/v1/auth/*` endpoints; home screen renders live `/api/v1/me/`
    data (name, email, role, privacy-consent state) with
    loading/empty/error/retry state widgets.
-   **Tests/commands executed (actual results):**
    -   `flutter analyze` -> **"No issues found!" (ran in 23.5s),
        exit 0**.
    -   `flutter test` -> **"All tests passed!" 22 tests, exit 0**
        (models, API exception mapping, api client refresh/retry,
        auth flows end-to-end with fake adapter).
    -   `dart format --set-exit-if-changed lib test` -> exit 0.
    -   Live device smoke test on physical Samsung SM-A336E
        (Android 16, API 36): `adb reverse tcp:8010 tcp:8010` +
        `flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8010`;
        app built/installed/launched; login screen rendered; UI-driven
        sign-in with a real account returned Django log
        `POST /api/v1/auth/login/ 200` + `GET /api/v1/me/ 200`; home
        screen displayed the real profile ("Welcome, Device Smoke",
        role Citizen).
    -   Emulator smoke run (`Medium_Phone_API_36`) also built and
        launched the app successfully, but the emulator's `screencap`
        returned byte-identical black frames (host-GPU capture issue),
        so visual verification was done on the physical device instead.
-   **Blockers/assumptions:** Physical device used because the
    emulator display capture is broken in this environment; the
    device reaches the host via `adb reverse` (127.0.0.1:8010), and
    production must use HTTPS (D-015 still applies). A Samsung
    software-update dialog appeared during UI automation and was
    dismissed (never installed).
-   **Next actionable task:** Phase 3 -- waste reporting: `waste`
    app with `WasteCategory`/`WasteReport`/`ReportImage`/
    `BinRecommendationRule` models + migrations, private media storage
    with MIME/size/decode validation, report CRUD APIs with ownership
    checks, location consent flag + weight source provenance, Flutter
    report form (camera/gallery, preview, consent, weight+unit,
    submit) and list/detail screens; then run `python manage.py test`
    and `flutter test` and record results here.

### 2026-11-13 -- Phase 3: waste reporting

-   **Phase:** 3 (Waste reporting) -- DONE.
-   **Files created/changed:** `backend/apps/waste/` (`models.py`,
    `services.py`, `serializers.py`, `views.py`, `urls.py`,
    `admin.py`, `migrations/0001_initial.py`,
    `migrations/0002_seed_categories.py`),
    `backend/tests/test_waste_reports.py`, `backend/config/settings.py`
    (`MEDIA_ROOT`, `MAX_UPLOAD_SIZE`), `backend/requirements/`
    (`Pillow==13.0.0`), `mobile/lib/core/media/media_picker.dart`,
    `mobile/lib/core/location/location_service.dart`,
    `mobile/lib/features/reports/` (models, repository, controllers,
    form/list/detail screens), `mobile/lib/app/router.dart` (routes),
    `mobile/lib/features/home/home_screen.dart` (entry points),
    `mobile/lib/main.dart` (providers),
    `mobile/android/app/src/main/AndroidManifest.xml` (location
    permissions), `mobile/pubspec.yaml` (`image_picker`,
    `geolocator`, `http_parser`), `mobile/test/features/
    reports_flow_test.dart`, `mobile/test/helpers/fake_adapter.dart`
    (multipart capture), `docs/DECISIONS.md` (D-016, D-017),
    `docs/IMPLEMENTATION_CHECKLIST.md`, `CHANGELOG.md`,
    `DEVELOPMENT_PROGRESS.md` (this update).
-   **Implementation summary:** Django `waste` app with
    `WasteCategory`/`WasteReport`/`ReportImage`/
    `BinRecommendationRule` models, report state machine
    (`submitted -> under_review -> resolved|rejected`), weight
    provenance triple (`weight_value`/`weight_unit`/`weight_source`
    -> `weight_kg`), consent-gated lat/lng as decimals (D-017), 7
    resin categories seeded by data migration; upload pipeline with
    10 MB limit + Pillow content sniffing (JPEG/PNG/WebP only,
    error codes `file_too_large`/`invalid_image`/
    `unsupported_format`/`image_too_large`), SHA-256 checksums,
    private storage served only via the access-controlled
    `/waste-reports/{id}/images/{pk}/content/` endpoint (D-016, no
    raw paths); report APIs with IDOR protection (citizens own-only,
    staff all, 404 on invisible detail), status transitions, filters,
    pagination; Flutter report form (camera/gallery preview, GPS
    consent switch, weight+unit+source, multipart submit) plus list
    and detail screens with authenticated image bytes, router routes
    and home-screen entry points.
-   **Tests/commands executed (actual results):**
    -   `python manage.py test` -> **68 tests OK, exit 0** (39 new
        in `test_waste_reports.py`: upload validation for bad MIME,
        oversize, corrupt file; ownership/IDOR permissions; report
        lifecycle; consent/provenance).
    -   `flutter analyze` -> **"No issues found!" (ran in 71.9s),
        exit 0**.
    -   `flutter test` -> **"All tests passed!" 29 tests, exit 0**
        (7 new flow tests in `reports_flow_test.dart`).
    -   `dart format --set-exit-if-changed lib test` -> applied 7
        files, second run **exit 0 (0 changed)**.
    -   Fixed real product bug found by tests: report form submit
        button stayed disabled forever after a server-side validation
        error (error path never reset `_submitting`).
    -   Fixed real device bug found by smoke run: DRF `DecimalField`
        values serialize as JSON **strings** (`"2.500"`), so
        `WasteReport.fromJson` threw `type 'String' is not a subtype
        of type 'num?'` on device after a successful `201`; added a
        tolerant `_toDouble()` helper (accepts num or String) for
        `weight_value`/`weight_kg`/`latitude`/`longitude`/
        `location_accuracy_m`; `reports_flow_test.dart` fixture
        updated to the real API format (decimal strings); re-verified
        analyze clean, 29/29 tests, format stable.
    -   Physical-device smoke on Samsung SM-A336E (serial
        `RZCT402G2WT`, API 36): `adb reverse tcp:8010 tcp:8010` +
        `flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8010`
        -- **PASSED end-to-end**: report created from device (photo +
        GPS) -> Django `POST /api/v1/waste-reports/ 201`, image stored
        `backend/media/reports/1/07e50ec58eef4ca1ad58f7640b19c413.png`
        (1,498,734 bytes), GPS 11.26550/75.78734 (+/-14 m); fresh
        login as `smoke.device2` -> home "Welcome, Device Smoke";
        "My reports" list renders the report ("Submitted - 2026-11-13
        - 2.5 kg (entered by reporter)") proving the decimal-string
        fix; detail screen shows the photo via the authenticated image
        endpoint, weight provenance, location and timestamps.
-   **Blockers/assumptions:** Docker unavailable (D-014 dev cluster
    on port 5440 used); emulator screencap broken (physical device
    used per requirement); PostGIS unavailable -> decimals (D-017).
-   **Next task:** Phase 4 -- YOLOv11 dataset/training pipeline
    (dataset guide + taxonomy, validation script, train/eval scripts
    with recorded config/seed/versions; no training without a valid
    dataset).

### 2026-11-13 -- Phase 4: YOLOv11 dataset and training pipeline

-   **Phase:** 4 (YOLOv11 dataset/training/inference pipeline) -- DONE
    (full pipeline + adapter shipped; real training correctly BLOCKED:
    no dataset exists yet).
-   **Files created/changed:** `docs/DATASET_ANNOTATION_GUIDE.md`
    (extended: sections 6-10 -- class map, YOLO format, directory
    layout, split guidance, validation rules), `ml/configs/
    yolo_baseline.yaml`, `ml/scripts/validate_dataset.py`,
    `ml/scripts/train_yolo.py`, `ml/scripts/eval_yolo.py`,
    `ml/tests/test_validate_dataset.py`,
    `ml/tests/test_train_eval_refusal.py`, `ml/requirements.txt`,
    `ml/README.md`, `backend/ai/` (`__init__.py`, `types.py`,
    `yolo_adapter.py`), `backend/tests/test_ai_adapter.py`,
    `backend/config/settings.py` (`YOLO_WEIGHTS_PATH`,
    `YOLO_CONFIDENCE_THRESHOLD`), `docs/IMPLEMENTATION_CHECKLIST.md`,
    `CHANGELOG.md`, `DEVELOPMENT_PROGRESS.md` (this update).
-   **Implementation summary:** 6-class object taxonomy (fixed IDs 0-5,
    no resin classes without ground truth) documented with YOLO label
    format, dataset layout and split/leakage guidance;
    `validate_dataset.py` checks data.yaml/names/splits, label format,
    class ranges, in-bounds normalized boxes, decodability,
    per-split/per-class counts and cross-split leakage, exiting 0/1/2;
    `train_yolo.py` refuses without a validated dataset (exit 2 with a
    guide pointer; "Training on synthetic or fabricated annotations is
    forbidden"), lazy-imports ultralytics, seeds random/numpy/torch +
    Ultralytics deterministically (seed 42) and writes
    `ml/artifacts/<run>/run_metadata.json` (UTC timestamp, config
    sha256, dataset stats, python/ultralytics/torch versions, per-
    artifact sha256, real results summary); `eval_yolo.py` reports
    `not_trained`/`insufficient_data`/`not_configured` instead of
    inventing metrics and writes real metrics + weights sha256 to
    `ml/reports/eval_<run>_<ts>.json`; `backend/ai/` ships typed
    `ModelStatus`/`Detection`/`DetectionResult` (provenance
    `model_predicted` only when the model actually ran, otherwise
    `none`) and `YoloDetector` with status policy
    (empty path -> `not_configured`, missing file -> `not_trained`,
    ultralytics missing -> `not_configured`, no classes ->
    `insufficient_data`, exception -> `error`), lazy import, injectable
    `predictor_factory` for tests, tensor/`.tolist()`-tolerant box
    mapping and a traceable `model_version` from `run_metadata.json`;
    ML deps documented with source/licence/size in
    `ml/requirements.txt` and deliberately not installed.
-   **Tests/commands executed (actual results):**
    -   `python -m unittest discover -s ml\tests -v` -> **30 tests OK,
        exit 0** (validator fixtures built with Pillow: valid stats,
        missing/malformed/out-of-range/bad-coord labels, zero boxes,
        missing data.yaml/names/splits, undecodable image, duplicate
        stems, byte-identical leakage; train/eval refusal paths).
    -   `python manage.py test` -> **86 tests OK, exit 0** (68 existing
        + 18 new `backend/tests/test_ai_adapter.py` covering every
        status path, box mapping with injected predictor, error paths,
        JSON-safe serialization -- no ultralytics required).
    -   `python ml\scripts\validate_dataset.py ml\datasets\default`
        -> **exit 2**: "ERROR: no dataset found ... see
        docs/DATASET_ANNOTATION_GUIDE.md sections 6-9".
    -   `python ml\scripts\train_yolo.py --dry-run` -> **exit 2**:
        "no dataset found ... Training on synthetic or fabricated
        annotations is forbidden."
    -   `python ml\scripts\eval_yolo.py` -> **exit 2**:
        "status: not_trained ... Train first: train_yolo.py".
    -   `python -m py_compile` on all 10 new/changed Python files ->
        OK.
    -   Flutter untouched this phase (no mobile changes to analyze).
-   **Blockers/assumptions:** No annotated YOLO dataset exists ->
    real checkpoint training/evaluation is **BLOCKED, not PASS** until
    a dataset is obtained and annotated per
    `docs/DATASET_ANNOTATION_GUIDE.md`; ultralytics/torch/numpy are
    **not installed** in `.venv` (documented with source/licence/size
    in `ml/requirements.txt`; install only when about to train, ~200 MB
    CPU torch); Docker/emulator blockers unchanged (D-014 dev cluster,
    physical device).
-   **Next task:** Phase 5 -- OCR and hybrid decision engine (EasyOCR
    adapter + preprocessing, resin-code normalization, rule engine,
    confidence/unknown policy, conflict review, API integration).

### 2026-11-13 -- Phase 5: OCR and hybrid decision engine

-   **Phase:** 5 (OCR + hybrid decision engine) -- DONE (pipeline +
    persisted API shipped; real OCR inference verified live with
    easyocr 1.7.2 -- never faked).
-   **Files created/changed:** `backend/ai/preprocess.py`,
    `backend/ai/ocr_adapter.py`, `backend/ai/resin_codes.py`,
    `backend/ai/decision.py`, `backend/ai/__init__.py` (exports),
    `backend/apps/classification/` (`models.py`, `services.py`,
    `serializers.py`, `views.py`, `urls.py`, `admin.py`, `apps.py`,
    `migrations/0001_initial.py`), `backend/config/settings.py`
    (`INSTALLED_APPS`, `OCR_LANGUAGES`,
    `CLASSIFICATION_UNKNOWN_THRESHOLD`,
    `CLASSIFICATION_THRESHOLD_VERSION`,
    `CLASSIFICATION_RULES_VERSION`), `backend/config/urls.py`,
    `backend/tests/test_decision_engine.py`,
    `backend/tests/test_ocr_adapter.py`,
    `backend/tests/test_classification_api.py`,
    `ml/requirements.txt` (easyocr documented), docs
    (`IMPLEMENTATION_CHECKLIST`, `CHANGELOG`,
    `DEVELOPMENT_PROGRESS`).
-   **Implementation summary:** Pillow-only preprocessing pipeline
    (crop -> mode -> resize -> contrast -> denoise) recording applied
    steps and mapping region coords back to source pixels;
    `EasyOcrAdapter` with lazy import (`not_configured` + explicit
    "OCR absence never blocks classification" detail), injectable
    `reader_factory`, per-detection region reads, confidence floor and
    `OcrObservation`/`OcrResult` evidence types; `resin_codes.py`
    normalizes raw OCR text to PET/HDPE/PVC/LDPE/PP/PS/OTHER (word
    names, separated P.P, `7 OTHER`; bare digits rejected; raw text
    untouched; alias + digit-disagreement notes); `HybridDecisionService`
    returns the MASTER §5.5 fields with evidence states
    (consistent/conflicting/incomplete/no_detection/manual_review),
    declared-vs-OCR and non-plastic-vs-resin conflict rules, manual
    confirmation provenance (`human_confirmed`), provisional threshold
    gating (`0.55`/`provisional-v1`, settings-driven), `rules-v1` +
    `model_version` recorded, `classification_confidence` always null
    without calibration and `heuristic_score` labelled "heuristic score
    (uncalibrated)"; `classification` app persists every run as
    `ClassificationJob` (private-storage image, raw evidence arrays,
    full decision payload, query columns, reproducibility metadata)
    behind `POST/GET /api/v1/classifications/` +
    `GET /api/v1/classifications/{id}/image/` with IDOR protection and
    orphan-binary cleanup on pipeline failure.
-   **Tests/commands executed (actual results):**
    -   `python manage.py test` -> **147 tests OK, exit 0** (86
        existing + 61 new: decision-engine rules incl.
        consistent/conflicting/no-detection/OCR-only/unknown/manual,
        resin normalization cases, preprocessing geometry, OCR adapter
        status/mapping/error paths, API contract + permissions +
        persistence + cleanup).
    -   `python manage.py migrate` -> `classification.0001_initial...
        OK`; `manage.py check` clean.
    -   Live smoke on 127.0.0.1:8010 (single listener): login `200`
        -> **`POST /api/v1/classifications/ 201`** persisting an
        honest result (`yolo_status=not_configured`,
        `ocr_status=not_configured`, `evidence_status=incomplete`,
        `unknown_reason=models_unavailable(yolo=not_configured)`,
        `classification_confidence=null`, threshold
        `0.55`/`provisional-v1`, provenance all `none`/`rule_derived`);
        `GET {id}/ 200` returns the identical persisted decision;
        `GET {id}/image/ 200 image/png` (498 bytes round-trip);
        freshly registered second user -> **404** on detail and image;
        anonymous -> **401** `authentication_failed`.
    -   `py_compile` clean on all 18 new/changed Python files.
-   **Blockers/assumptions:** Real EasyOCR inference **PASSED live**
    (2026-11-13 retry with UTF-8 console): `easyocr 1.7.2` +
    `torch 2.15.0` + `numpy 2.5.4` installed in `.venv`; first real
    read downloaded detection + recognition models to the user cache
    and OCR'd a rendered `PET`/`HDPE` marking (observations `'PET'`
    conf 1.0 and `'HDPE'` conf 1.0, source-pixel crop refs, both
    normalized via `find_resin_matches`). The run exposed a
    standalone-script bug -- lazy Django-settings readers raised
    `ImproperlyConfigured` outside the server; fixed with
    try/except fallbacks in `ai/{ocr_adapter,yolo_adapter,decision}.py`
    (console needs `PYTHONIOENCODING=utf-8`/`-X utf8` because easyocr
    progress bars emit `█`). Real YOLO detector inference remains
    **BLOCKED, not PASS** -- `ultralytics` not installed and PyroX
    weights require a real annotated dataset (Phase 4). No fabricated
    OCR/detection output is produced anywhere -- unavailable models
    yield explicit statuses. Docker/emulator blockers unchanged
    (D-014 dev cluster, physical device `RZCT402G2WT`).
-   **Next task:** Phase 6 -- Random Forest recyclability (feature
    schema, annotation CSV template, validation, training/evaluation
    pipeline with explicit `not_trained`/`insufficient_data` states,
    provisional rule assessment clearly labelled).

### 2026-11-13 -- Phase 6: Random Forest recyclability/suitability

-   **Phase:** 6 (Random Forest suitability) -- DONE (pipeline +
    stateless status/assess API shipped; real RF training BLOCKED on
    reviewed ground-truth labels -- never faked).
-   **Files created/changed:** `backend/ai/tabular_schema.py`,
    `backend/ai/rf_adapter.py`, `backend/ai/__init__.py` (export),
    `backend/apps/recyclability/` (`__init__.py`, `apps.py`,
    `serializers.py`, `views.py`, `urls.py` -- no models/migrations
    by design), `backend/config/settings.py` (`INSTALLED_APPS`,
    `RF_ARTIFACT_DIR`, `RF_MIN_TRAINING_ROWS`, `RF_RULES_VERSION`),
    `backend/config/urls.py`, `ml/templates/
    rf_ground_truth_template.csv` + `ml/templates/README.md`,
    `ml/configs/rf_baseline.yaml`, `ml/scripts/{validate_labels,
    train_rf,eval_rf}.py`, `ml/requirements.txt` (scikit-learn
    documented), `ml/README.md`, `ml/tests/test_rf_pipeline.py`,
    `backend/tests/{test_rf_service,test_recyclability_api}.py`,
    `docs/DATASET_ANNOTATION_GUIDE.md` (section 4: source_event +
    target vocabulary + validator), `AGENTS.md` (layout +
    recyclability), docs (`IMPLEMENTATION_CHECKLIST`, `CHANGELOG`,
    `DEVELOPMENT_PROGRESS`).
-   **Implementation summary:** shared pure-python schema (guide
    section 4 columns + `source_event` split key) with validation,
    deterministic one-hot encoder (median impute, unseen -> all-zero),
    seeded group split keeping whole events together, majority
    baseline and PRF/confusion metrics -- imported by both ML scripts
    and the serving adapter so they cannot drift; header-only template
    (no fabricated rows); `validate_labels` (exit 0/1/2 + JSON report +
    50-row gate); `train_rf` (validation gate -> group split ->
    `insufficient_data` exit 3 when the TRAINING side < `min_training_rows`
    -> seeded `RandomForestClassifier` -> artifacts +
    `run_metadata.json` with split events, CSV sha256, versions and
    `metrics_scope: NOT a claim of real-world accuracy`; `--dry-run`
    never trains; `--out` keeps test runs out of the real artifact
    dir); `eval_rf` (`not_trained` exit 2 without artifacts, <10 rows
    `insufficient_data` exit 3, no invented numbers);
    `RandomForestAdapter` statuses `ready`/`not_trained`/
    `insufficient_data` (artifacts with recorded rows < 50 refused)/
    `not_configured` (corrupt), rule fallback `rf-rules-v1`
    (`rule_derived`, disclaimer, `null` label + `needs_human_review`
    on missing/unrecognised input, never a silent "accepted"), model
    path `model_predicted` with "uncalibrated model probability";
    stateless `GET /api/v1/recyclability/status/` + `POST
    /api/v1/recyclability/assess/` with the PyroX field-error
    contract.
-   **Tests/commands executed (actual results):**
    -   `python manage.py test` -> **173 tests OK, exit 0** (147
        existing + 26 new: rule verdicts, artifact gates incl.
        under-trained refusal + corrupt-artifact `not_configured`,
        real sklearn fixture model predict_proba plumbing, settings
        flow, API auth/contract/statelessness).
    -   `python -m unittest discover -s ml\tests` -> **72 tests OK,
        exit 0** (42 existing + 30 new: schema/template identity,
        14 validation cases, encoder determinism/one-hot width/
        imputation, group-split leakage + determinism + single-event
        refusal, hand-checked accuracy/PRF/majority tie-break, and all
        script refusals + a real seeded train/eval on synthetic
        fixture rows -- mechanics only, never presented as accuracy).
    -   `py_compile` clean on all 16 new/changed Python files; config
        YAML parses.
    -   Real refusals: `validate_labels` missing file -> **exit 2**
        (guide pointer); `train_rf` on the header-only template ->
        **exit 1** "zero data rows"; `eval_rf` without artifacts ->
        **`status: not_trained` exit 2**, no metrics printed.
    -   Live smoke on 127.0.0.1:8010 (adb reverse re-established for
        `RZCT402G2WT`): `GET /api/v1/recyclability/status/ **200**`
        = `not_trained`, `model_version: null`, no metric fields;
        `POST /api/v1/recyclability/assess/ **200**` =
        `provenance: rule_derived`, `rules_version: rf-rules-v1`,
        disclaimer, `probability: null` (clean PET -> `accepted`);
        invalid `weight_source` -> **400**
        `details.weight_source.code=invalid_choice`; negative weight
        -> **400** `details.weight_g.code=invalid_value`; unknown
        polymer -> `suitability_label: null` +
        `needs_human_review: true`; anonymous -> **401**.
-   **Blockers/assumptions:** Real RF training/evaluation **BLOCKED,
    not PASS** -- no reviewed ground-truth CSV exists (template is
    header-only by design; >= 50 training rows after the
    `source_event` split required). scikit-learn 1.9.1 + joblib 1.6.0
    installed in `.venv` (documented in `ml/requirements.txt`).
    Fixture-trained artifacts stay in temp dirs (tests use `--out`),
    so `ml/artifacts/rf` remains empty and the API stays honestly
    `not_trained`. Physical device dropped off USB after the server
    restart (adb reverse deferred -- no Phase 6 mobile work depends on
    it; re-run `adb reverse tcp:8010 tcp:8010` when re-plugged).
    Docker/emulator blockers unchanged (D-014 dev cluster).
-   **Next task:** Phase 7 -- history, corrections and dashboard
    (classification history, immutable correction events, reviewed
    dataset export, real statistics APIs, Flutter dashboard).

### 2026-11-13 -- Phase 7: History, corrections and dashboard

-   **Phase:** 7 (history, corrections, reviewed-dataset export, real
    statistics APIs + Flutter dashboard) -- DONE (physical-device
    smoke deferred: device off USB all session -- never faked).
-   **Files created/changed:** backend:
    `apps/classification/models.py` (+`CorrectionCategory`,
    +immutable `ClassificationCorrection`), migration
    `0002_classificationcorrection` (applied), `serializers.py`
    (list/detail/correction serializers with derived correction
    fields), `views.py` (ListCreate history + filters,
    correction list/create, review queue, `_reviewer_or_403`),
    `urls.py`, `management/commands/export_reviewed_dataset.py`;
    new `apps/analytics/` (`__init__`, `apps`, `services`, `views`,
    `urls` -- stateless, no migrations); `config/settings.py` +
    `config/urls.py` (analytics wired); tests
    `tests/test_corrections.py` + `tests/test_analytics_api.py`.
    Flutter: new `mobile/lib/features/dashboard/`
    (`dashboard_models.dart`, `dashboard_repository.dart`,
    `dashboard_controller.dart`, `dashboard_screen.dart`),
    `lib/app/router.dart` (`/dashboard`),
    `lib/features/home/home_screen.dart` (entry button), test
    `test/features/dashboard_flow_test.dart`. Docs:
    `docs/IMPLEMENTATION_CHECKLIST.md`, `CHANGELOG.md`,
    `DEVELOPMENT_PROGRESS.md`.
-   **Implementation summary:** corrections are separate immutable
    review events (original prediction snapshotted at creation;
    `save()` raises on update; API has no update route -> 405; job
    row and `decision` JSON byte-identical after correction; derived
    `corrected_category`/`correction_count` only on read
    serializers); reviewer = administrator or plant_manager enforced
    server-side (403 otherwise); review queue = flagged + unreviewed;
    history paginated and user-scoped with ISO-date/category/evidence/
    review filters; export command writes versioned CSV + `.meta.json`
    (sha256, id ranges, "NOT Random Forest ground truth" note) and
    refuses with zero reviewed rows; `apps/analytics` computes every
    number live via ORM (`summary` + zero-filled `trends`, weights
    never merged across `scale_measured`/`user_entered`/`unknown`,
    `integrity.hardcoded_values: false`); Flutter dashboard parses the
    payloads strictly (no defaults -> malformed data = error state),
    renders stat cards, provenance-separated weight card, horizontal
    breakdown bars, a zero-dependency dual-bar daily chart with
    7/14/30-day switcher, integrity footer, and full loading/empty/
    error+retry states.
-   **Tests/commands executed (actual results):**
    -   `python manage.py test` -> **212 tests OK, exit 0** (173
        existing + 39 new: immutability at model/method/field level,
        405s, byte-identical original decision, stacked corrections,
        role gates, history scoping/filters/pagination, queue
        membership + 403/401, export refusal/dry-run/determinism/
        sha256, analytics numbers vs hand-computed fixtures).
    -   `python manage.py check` -> **no issues, exit 0**; migration
        `0002` applied to dev DB.
    -   Live smoke (127.0.0.1:8010): queue 200 (1) -> citizen queue
        **403** -> correction **201** with
        `original_category: "unknown"` -> PUT **405** -> detail
        `predicted=unknown corrected=plastic_bottle corrections=1`,
        `decision.predicted_category` untouched -> queue **0**;
        `analytics/summary 200` (1 report, 2.5 kg `user_entered`,
        1 classification, 1 correction, `hardcoded_values: false`);
        `analytics/trends?days=7 200` zero-filled (1/1 today); anon
        **401**; `export_reviewed_dataset` exit 0 ->
        `reviewed_corrections_20261113T153941795785.{csv,meta.json}`
        (sha256 `bf3f32483761f5e0ed48908e05bef6db0720ee565c6e90e71c65f
        f0194f70673`, git-ignored).
    -   `flutter analyze` -> **No issues found**; `flutter test` ->
        **33 tests OK** (29 existing + 4 new: loading -> API-traced
        numbers, window switching sends the exact `days` query,
        honest empty state, error state persists across riverpod
        auto-retries then Retry recovers).
-   **Blockers/assumptions:** Physical-device dashboard smoke
    **BLOCKED, not PASS** -- `RZCT402G2WT` did not re-enumerate over
    USB after the earlier adb kill-server; no emulator substitution
    (per user preference for the physical device). Re-run `adb
    reverse tcp:8010 tcp:8010` and install when re-plugged. Learned:
    riverpod 3.5 (flutter_riverpod 3.5.0) **auto-retries failed
    providers** (max 10 retries, 200 ms -> 6.4 s backoff, Exceptions
    only) while preserving `hasError`; dashboard cascade checks
    `hasError` first so the error UI stays stable (documented in
    CHANGELOG "Fixed"). YOLO/RF data blockers unchanged.
-   **Next task:** Phase 8 -- collection and route planning
    (CollectionRequest/Assignment/Vehicle/Route/StatusEvent/Batch
    models + state machine, DBSCAN with geodesic distance, route
    baseline, assignment APIs + Flutter task list/map, manual
    overrides).

### 2026-11-13 -- Phase 8: Collection and route planning

-   **Phase:** 8 (collection requests + state machine, assignment,
    haversine DBSCAN clustering, nearest-neighbour route baseline with
    audited manual override, Flutter list/detail/route screens) --
    DONE (physical-device smoke deferred: device off USB all session --
    never faked).
-   **Files created/changed:** backend: new `apps/collection/`
    (`__init__`, `apps`, `models`, `clustering`, `routing`,
    `services`, `serializers`, `views`, `urls`, migration
    `0001_initial` applied) + `config/settings.py` (`COLLECTION_*`
    constants, INSTALLED_APPS) + `config/urls.py` wired; tests
    `backend/tests/test_collection.py` (70); scikit-learn==1.9.1 added
    to `requirements/requirements.txt`. Flutter: new
    `mobile/lib/features/collection/` (`collection_models.dart`,
    `collection_repository.dart`, `collection_controller.dart`,
    `collection_list_screen.dart`, `request_form_screen.dart`,
    `request_detail_screen.dart`, `route_list_screen.dart`,
    `route_detail_screen.dart`); routes registered in
    `mobile/lib/app/router.dart` (`/collection`, `/collection/new`
    before `/collection/:id`, `/routes`, `/routes/:id`); home-screen
    entry buttons (`collectionEntry`, `routesEntry`); test
    `mobile/test/features/collection_flow_test.dart` (9 flows). Docs:
    `docs/IMPLEMENTATION_CHECKLIST.md` Phase 8 -> \[x\], `CHANGELOG.md`
    Phase 8 entry, this file.
-   **Tests:** `python manage.py test --noinput` -> **282 tests OK
    (exit 0)** (212 existing + 70 new: consent gating incl. 400
    `consent_required`, owner/dispatcher/collector transition matrix,
    non-owner 404, assignment partial-unique + role gates, haversine
    clustering counts/determinism, solver determinism + capacity/
    time-window violations + assumptions payload, override audit
    immutability, collector scoping, derived route completion).
    `manage.py check` -> no issues. ML `unittest discover` -> **72
    tests OK**. `flutter analyze` -> **No issues found**; `flutter
    test` -> **42 tests OK** (33 existing + 9 new). Live smoke
    `phase8_smoke.ps1` on 127.0.0.1:8010 -> **44/44 PASS** (logins,
    consent-gated creates, scoping, scheduling, cancel rules,
    timeline, clustering `eligible=2 batches=1 dbscan-haversine-v1`,
    plan 201 with "NOT GNN/DRL" label + 94.0 m + feasible, collector
    scoping + plan 403, override 200 + `manual_reorder` audit,
    assignment + progression, route auto-completed, citizen route
    detail 404).
-   **Blockers/assumptions:** Physical-device smoke **BLOCKED, not
    PASS** -- `RZCT402G2WT` off USB all session; no emulator
    substitution. Re-run `adb reverse tcp:8010 tcp:8010` + install on
    re-plug. Real PyroX YOLO training still BLOCKED on annotated
    dataset; real RF training BLOCKED on reviewed ground-truth CSV.
    Learned this phase: (1) PowerShell curl.exe native arg passing
    strips embedded double quotes -- write JSON bodies to temp files
    and use `--data-binary @file` (the smoke script now does this
    automatically); (2) `RouteStop` reorder needs a **two-phase
    sequence update** (temp range 1_000_000+) or the
    `unique_sequence_per_route` constraint raises IntegrityError on
    the swap; (3) Riverpod 3 auto-retry keeps `hasError` true while
    `isLoading` is true -- all four new screens check `hasError`
    BEFORE `isLoading` (same dashboard lesson); (4) Django-layer
    `ValidationError` dict values must be `str`/`ValidationError`
    instances, not plain nested dicts (DRF-only shape); (5) dev smoke
    collector account created: `collector.smoke@example.com`
    (pk=6, role=collector).
-   **Next task:** Phase 9 -- plant management and recommendations
    (plant profiles, accepted-material rules, capacity/availability,
    explainable recommendation service, FAISS assessment only if
    justified).

### 2026-11-14 -- Phase 9: Plant management and recommendations

-   **Phase:** 9 (plant profiles, explicit accepted-material rules,
    provenance-carrying capacity snapshots, explainable rules-based
    recommender with honest FAISS assessment, Flutter plant screens)
    -- DONE (physical-device smoke deferred: device off USB -- never
    faked).
-   **Files created/changed:** backend: new `apps/plants/`
    (`__init__`, `apps`, `models`, `services`, `serializers`, `views`,
    `urls`, migration `0001_initial` applied) + `config/settings.py`
    (INSTALLED_APPS) + `config/urls.py` wired; tests
    `backend/tests/test_plants.py` (47). Flutter: new
    `mobile/lib/features/plants/` (`plant_models.dart`,
    `plant_repository.dart`, `plant_controller.dart`,
    `plant_list_screen.dart`, `plant_detail_screen.dart`,
    `plant_form_screen.dart`, `recommend_screen.dart`); routes
    registered in `mobile/lib/app/router.dart` (`/plants`,
    `/plants/recommend`, `/plants/new` before `/plants/:id`,
    `/plants/:id/edit`); home-screen entry (`plantsEntry`);
    `ApiClient.put()` added (`core/api/api_client.dart`); test
    `mobile/test/features/plants_flow_test.dart` (7 flows). Docs:
    `docs/IMPLEMENTATION_CHECKLIST.md` Phase 9 -> \[x\], `CHANGELOG.md`
    Phase 9 entry, `docs/DECISIONS.md` D-018, this file.
-   **Tests:** `python manage.py test --noinput` -> **329 tests OK
    (exit 0)** (282 existing + 47 new: model invariants incl.
    `exceeds_total` on `full_clean()`, role matrix (admin CRUD only;
    citizen/manager 403; anonymous 401), replace-all materials +
    duplicate/unknown 400s, snapshot roles/provenance/invariants,
    recommend 400 contract (`required`/`unknown`/
    `origin_pair_required`/`invalid`), filter behaviour with exact
    reason codes (`material_unspecified`/`material_rejected`/
    `capacity_unknown`/`capacity_full`/`insufficient_capacity`/
    `operating_status`), distance ranking vs null-without-origin,
    haversine great-circle checks). `manage.py check` -> no issues;
    `migrate` OK. ML `unittest discover` -> **72 tests OK**.
    `flutter analyze` -> **No issues found**; `flutter test` ->
    **49 tests OK** (42 existing + 7 new). Live smoke
    `phase9_smoke.ps1` on 127.0.0.1:8010 -> **59/59 PASS** (3 logins
    incl. new dev admin `admin.smoke@example.com`/`AdminSmoke2026`
    pk=7; 403 gates; materials replace-all + duplicate 400; snapshot
    manager 201/citizen 403/exceeds_total 400; recommend validation
    400s; pet recommended with reasons, hdpe rejected excluded,
    no-snapshot excluded `capacity_unknown`, closed excluded
    `operating_status`; FAISS `used:false` + D-018 reason; no origin
    -> null distances + "not distance-ranked"; filters; delete
    403/204/404).
-   **Blockers/assumptions:** Physical-device smoke **BLOCKED, not
    PASS** -- `RZCT402G2WT` off USB all session; no emulator
    substitution. Re-run `adb reverse tcp:8010 tcp:8010` + install on
    re-plug. Real PyroX YOLO training still BLOCKED on annotated
    dataset; real RF training BLOCKED on reviewed ground-truth CSV.
    Learned this phase: (1) `SegmentedButton` asserts
    `selected.length > 0 || emptySelectionAllowed` -- the tri-state
    Unset state uses `emptySelectionAllowed: true` (empty selection =
    omit the row = unspecified); (2) `find.descendant` EXCLUDES the
    root finder, so keys placed directly on `Text` widgets need plain
    `find.textContaining` matchers, not `find.descendant(of:
    find.byKey(...))`; (3) Dart local functions must be declared
    before use (a `reveal` helper referenced `_scrollContainer` declared
    below it -- compile error); (4) home screen scrolls with
    `SingleChildScrollView` while feature screens use lazy `ListView`
    -- test reveal helpers must probe both container types; (5)
    reason rows render with a `-- ` bullet prefix in the UI so exact
    text assertions must include it; (6) Django-layer model
    `save()`-time `ValidationError` on snapshot create must be caught
    in the view and mapped via `_api_error` to the `{code, message,
    details}` contract (`exceeds_total`).
-   **Next task:** Phase 10 -- fuel, EcoCredits and forecasting
    (documented formulas/data requirements, XGBoost pipeline gated on
    labelled data, EcoCredit versioned admin-approved formula,
    TFT/forecast baseline with honest `not_trained`, carbon
    methodology docs; no invented estimates).

### 2026-11-14 -- Phase 10: Fuel, EcoCredits and forecasting

-   **Phase:** 10 (XGBoost fuel status gate, versioned admin-approved
    EcoCredit formula + immutable idempotent ledger, forecast series
    assessment + documented baseline with TFT honestly `not_trained`,
    carbon methodology lifecycle with refusal without approval,
    Flutter credits screen) -- DONE (physical-device smoke deferred:
    device off USB -- never faked).
-   **Files created/changed:** backend: new `ai/xgb_adapter.py`
    (status-only gate, no rule fallback for fuel) + `ai/forecasting.py`
    (`assess_series`, `baseline_forecast` `baseline-naive-v1`,
    `tft_status`); new `apps/credits/` (models with `full_clean()` in
    `save()` + immutable transaction `save()`/`delete()` raising,
    services `approve_rule`/`compute_rule_amount`/`post_transaction`
    with `select_for_update` + idempotency, serializers with
    `min_value` guards, admin-gated views, urls, migrations
    `0001_initial`); new `apps/predictions/` (`Forecast` +
    `CarbonMethodology` models with clean() invariants, services
    `daily_report_series`/`run_forecast`/`estimate_carbon`/
    `available_predictions`/`model_status`, views, urls, migrations);
    `config/settings.py` (INSTALLED_APPS + `XGB_ARTIFACT_DIR`,
    `XGB_MIN_TRAINING_ROWS=100`, `FORECAST_MIN_DAYS=14`,
    `FORECAST_BASELINE_VERSION`), `config/urls.py` wired; migration
    `collection/0002` (field alters) recorded; tests
    `backend/tests/test_credits.py` (26) + `tests/test_predictions.py`
    (25). Flutter: new `mobile/lib/features/credits/`
    (`credit_models.dart`, `credit_repository.dart`,
    `credit_controller.dart`, `credits_screen.dart`); route `/credits`
    in `router.dart`; home-screen `creditsEntry`; test
    `mobile/test/features/credits_flow_test.dart` (4 flows). Docs:
    `docs/IMPLEMENTATION_CHECKLIST.md` Phase 10 -> \[x\], `CHANGELOG.md`
    Phase 10 entry, this file.
-   **Tests:** `python manage.py test --noinput` -> **380 tests OK
    (exit 0)** (329 existing + 51 new: credits -- model invariants,
    approval supersedes same-name version, `factor * quantity_kg`
    computation, ledger immutability (update/delete raise),
    idempotent retry never double-credits, negative-balance refusal,
    per-type sign rules, role matrix 401/403, server-side amount
    ignoring client `amount`, provenance `rule_derived` vs
    `manual_admin`, own-scoped account/ledger; predictions --
    forecasting helpers (short series refused, missing-day counting,
    honest baseline labelling, TFT never ready), Forecast clean()
    invariants (insufficient forbids values), zero-filled real-series
    baseline, `unsupported_target`/403 gates, honest
    `/predictions/` + `/system/model-status/` statuses, carbon
    refusal `methodology_not_configured` at model + API level, full
    methodology lifecycle with supersede and full-provenance
    estimate). `manage.py check` -> no issues; `migrate` OK (added
    `collection.0002` + `predictions.0002` field alters). ML
    `unittest discover` -> **72 tests OK**. `flutter analyze` ->
    **No issues found**; `flutter test` -> **53 tests OK** (49
    existing + 4 new credit flows: served balance/ledger provenance/
    explicit formula, honest empty state, error + Retry recovery,
    home entry navigation). Live smoke `phase10_smoke.ps1` on
    127.0.0.1:8010 -> **68/68 PASS** (3 logins; account/ledger
    scoping; citizen 403s; rule 201 inactive v1/v2 + approve stamps;
    rule-derived post 201 amount 30.0000 computed server-side with
    client `amount:999` ignored; idempotent retry 200 same row;
    inactive rule 400 `rule_not_active`; over-revoke 400
    `negative_balance`; fuel `not_trained` no provenance/units; carbon
    `methodology_not_configured`; model-status four models xgb+tft
    `not_trained`; forecast 403/400 gates; 7-day window
    `insufficient_data` zero values; 30-day `baseline-naive-v1`
    `rule_derived` 7 points + TFT `not_trained`; carbon lifecycle
    refusal then 10kg -> 15.0000 kg CO2e with factor/source/geography/
    baseline/approver; anonymous 401s).
-   **Blockers/assumptions:** Physical-device smoke **BLOCKED, not
    PASS** -- `RZCT402G2WT` off USB all session; no emulator
    substitution. Re-run `adb reverse tcp:8010 tcp:8010` + install on
    re-plug. Real PyroX YOLO training BLOCKED on annotated dataset;
    real RF training BLOCKED on reviewed ground-truth CSV; XGBoost
    fuel BLOCKED on labelled historical input/output dataset (adapter
    honestly `not_trained`, **no rule fallback by design** -- a
    rule-derived fuel number would need its own reviewed formula);
    TFT BLOCKED on a reviewed long clean time series (baseline served
    instead, explicitly labelled not-an-ML-model). Learned this phase:
    (1) Django `JSONField` requires `blank=True` to accept `[]`/
    `{}` through `full_clean()` -- an insufficient `Forecast` stores
    `values=[]` and would otherwise raise on save; (2) when
    `save()` runs `full_clean()`, a duplicate unique constraint is
    reported as Django `ValidationError` BEFORE the DB constraint --
    tests must expect that, not `IntegrityError`; (3) the smoke
    creates an active carbon methodology in the dev DB, so a re-run
    needs cleanup first (the pre-approval refusal checks assume no
    active methodology); (4) DRF `DecimalField` needs an explicit
    `min_value` in the serializer or a `0` factor reaches
    `full_clean()` and becomes a 500 instead of a 400.
-   **Next task:** Phase 11 -- hardening and deployment (end-to-end
    tests, security review, performance review, deployment
    configuration, backup/restore guide, demo guide).

### 2026-11-14 -- Phase 11: Hardening and deployment

-   **Phase:** 11 (end-to-end + security regression tests, written
    hardening review, performance indexes, Docker/deployment config,
    verified backup/restore drill, monitoring notes, idempotent demo
    seed + guide) -- DONE (physical-device smoke BLOCKED: no adb
    device attached; Docker build BLOCKED: no Docker -- neither
    marked PASS).
-   **Files created/changed:** backend: new `tests/test_e2e_flows.py`
    (6 journey tests) + `tests/test_security.py` (10 guards); new
    `Dockerfile` (python:3.13-slim + gunicorn entrypoint);
    `requirements/requirements.txt` (+`gunicorn==27.0.1`); new
    `apps/accounts/management/commands/seed_demo.py` (+`__init__.py`
    files); index migrations `waste/0003`, `predictions/0003`,
    `credits/0002` from Meta index additions in `apps/waste/models.py`,
    `apps/predictions/models.py`, `apps/credits/models.py`. Root:
    `docker-compose.yml` (+`web` service). Docs: new
    `docs/HARDENING.md` + `docs/DEMO_GUIDE.md`;
    `docs/DEPLOYMENT_GUIDE.md` (Docker / backup-restore / monitoring
    sections); `.env.example` (throttle vars);
    `docs/IMPLEMENTATION_CHECKLIST.md` Phase 11 -> \[x\]; `CHANGELOG.md`
    Phase 11 entry; this file.
-   **Tests:** `python manage.py test --noinput` -> **396 tests OK
    (exit 0)** (380 existing + 16 new: E2E journeys -- register role
    spoof ignored -> login -> report upload -> honest classification
    status with empty detections; collection create -> cancel ->
    events timeline; admin plant+materials+snapshot -> citizen
    recommend with reason codes + excluded plants; credit rule ->
    approve -> server-computed amount -> citizen balance/ledger;
    manager forecast `baseline-naive-v1` + admin methodology ->
    citizen estimate 20x1.2=**24.0000** with factor/source; anonymous
    401 over 14 GET + 6 POST. Security -- cross-user report/collection
    **404** + no foreign ids in lists + credit ledger scoped;
    register ignores `role`/`is_superuser`; `PATCH /me/` role
    unchanged; oversized PNG + non-image both **400
    `validation_error`**; DEBUG=False bad host **400** / good host
    200; anon 2/min -> third login **429 `throttled`**). `check` ->
    no issues; `migrate` OK (3 index migrations). ML `unittest
    discover` -> **72 OK**. `flutter analyze` -> No issues found;
    `flutter test` -> **53 OK**.
-   **Commands actually run (non-test):** backup/restore drill --
    `pg_dump -Fc` exit 0 (146,068 B) -> `createdb
    pyrox_restore_test` -> `pg_restore` exit 0 -> counts matched
    (7 users / 1 report / 1 credit tx / 2 forecasts) -> `dropdb`
    exit 0, live DB untouched. `manage.py seed_demo` 3x -- run 1
    created (4 users, 3 reports, 1 plant, 1 rule, 1 methodology),
    runs 2-3 all zeros; citizen balance exactly `12.5000`,
    `tx_count=1` (idempotent, no double credit). Live server check
    (127.0.0.1:8010): health ok, demo login, account `12.5000`,
    `/predictions/` honest (`fuel not_trained` provenance null,
    `baseline_available` rule_derived, carbon `configured` with demo
    source), 3 plants served.
-   **Blockers/assumptions:** Docker build/run **BLOCKED, not PASS**
    -- Docker not installed; `backend/Dockerfile` + compose `web`
    service written to documented conventions (env names verified
    against `config/settings.py`) but never claimed tested.
    Physical-device smoke **BLOCKED, not PASS** -- `adb devices`
    lists no attached device (adb found at
    `%LOCALAPPDATA%\Android\Sdk\platform-tools`); no emulator
    substitution. Learned this phase: (1) `override_settings(
    REST_FRAMEWORK=...)` cannot re-enable DRF throttling in tests --
    `APIView.throttle_classes` is bound at class-definition time and
    the test runner clears it, so the test patches `LoginView.
    throttle_classes` directly with a tiny-rate `AnonRateThrottle`;
    (2) the anonymous-denied list must not include `/auth/register/`
    (it is intentionally `AllowAny` -- public by design); the real
    analytics paths are `/analytics/summary/` and
    `/analytics/trends/`; (3) compose env names must mirror what
    settings reads (`POSTGRES_*`, not `DB_*`), and in-container
    `REPO_ROOT` resolves to `/` so `MEDIA_ROOT` must be an absolute
    `/app/media` path; (4) a seed counter that is never incremented
    would print `0 = already present` for something just created --
    capture the `get_or_create`/`post_transaction` created flags so
    the command's output stays truthful.
-   **Next task:** Project complete (Phases 0-11). Remaining BLOCKED
    items to re-check when the environment allows: physical-device
    smoke (re-plug `RZCT402G2WT`, re-run `adb reverse tcp:8010
    tcp:8010`), Docker build/run, and real model training once
    labelled datasets exist (YOLO/RF/XGB/TFT keep honest
    `not_trained`/`not_configured` until then).

## Required update format for future sessions

Append a dated entry containing: - Phase/task and status. - Files
created/changed. - What is implemented. - Commands/tests run and actual
results. - Blockers/assumptions. - Exact next task.
## [2026-11-14] Physical-device run - status: DONE (end-to-end verified on device)

- **Phase/task:** Physical-device smoke previously BLOCKED; completed end-to-end (launch + login + key screens + real API traffic) on `RZCT402G2WT` (SM A336E, Android 16/API 36).
- **Files changed:** none (runtime only; no source edits). `.tmp/` runtime scratch logs git-ignored.
- **What is running:**
  - PostgreSQL dev cluster on `127.0.0.1:5440` (already listening).
  - Django backend `python manage.py runserver 127.0.0.1:8010 --noreload` (background shell); health `GET /api/v1/system/health/` -> 200 `{"status":"ok","service":"pyrox-api"}`.
  - `adb reverse tcp:8010 tcp:8010` active (`UsbFfs tcp:8010 tcp:8010`).
  - Flutter debug APK built **with** `--dart-define=API_BASE_URL=http://127.0.0.1:8010`, installed (`adb install -r` -> Success) and launched (`am start -n com.pyrox.pyrox/.MainActivity`, topResumedActivity).
- **End-to-end device->API verification (backend log, all 200):**
  - `POST /api/v1/auth/login/` (demo.citizen@pyrox.example, driven via `adb shell input`) + `GET /api/v1/me/` -> app renders "Welcome, Demo Citizen".
  - Statistics dashboard: `GET /analytics/trends/?days=7` + `GET /analytics/summary/` -> real aggregations (4 reports, 2.50 kg with scale_measured/user_entered/unknown provenance split, status counts).
  - EcoCredits: `GET /credits/account/` + `/credits/transactions/` + `/credits/rules/` -> balance 12.5000, rule-derived transaction provenance, approved/pending rule states.
  - Plants: `GET /plants/` -> 3 plants with `(measured)` / `No capacity data recorded` labels.
  - Report waste form: `GET /waste-categories/` -> full form (photo, weight provenance, condition/contamination, location consent).
  - Screenshots: `%TEMP%\opencode\pyrox_final_home.png`, `pyrox_final_report_form.png`.
- **Commands/tests run and actual results:**
  - `flutter build apk --debug --dart-define=API_BASE_URL=http://127.0.0.1:8010` -> exit 0, ~174s.
  - `adb install -r app-debug.apk` -> Success; `am start` -> PID running, topResumedActivity.
  - UI driven by `uiautomator dump` + `adb shell input tap/text/keyevent` (no manual touch needed).
- **Lessons:**
  - **A build without `--dart-define=API_BASE_URL` targets the emulator default `http://10.0.2.2:8010` (app_config.dart) and fails on a physical device with "Could not reach the server" - always pass the dart-define for device runs.**
  - Keyboard open shifts login-form coordinates between typing and tapping -> dismiss keyboard (`input keyevent 111`) and re-dump before the final tap, or the tap lands on the wrong button.
  - Per-keystroke DEL spawns get dropped; use one `input keyevent 123 67 67 ...` call. XML puts `hint` after `bounds` - parse per-node, any attribute order.
  - adb link is flaky on this machine: `adb shell`/`adb reverse` can hang while `adb devices` works; if the device drops after `kill-server`, poll `adb devices` (~90s) until it re-enumerates.
- **Blockers/assumptions:** Docker build/run and real model training remain BLOCKED (no Docker / no labelled datasets); honest `not_trained`/`not_configured` unchanged.
- **Next task:** Project complete (Phases 0-11, device run DONE). Optional: repeat walkthrough per `docs/DEMO_GUIDE.md` after any UI change.

## [2026-11-14] Role cross-verification + UI polish (validations, password visibility, role-differentiated dashboards) - status: DONE

- **Phase/task:** Post-completion hardening pass requested by the user: (1) cross-verify every role module's functions against the live API, (2) perfect the UI (validations, password visibility), (3) make the four role dashboards visually distinct.
- **Files changed:**
  - `backend/apps/accounts/serializers.py` - login now resolves the typed email with `email__iexact` before `authenticate()`, so mobile-keyboard auto-capitalization no longer causes spurious 401s; unknown addresses pass through unchanged and still fail `authentication_failed`.
  - `backend/tests/test_auth.py` - 2 new tests: `test_login_email_is_case_insensitive`, `test_login_unknown_email_still_fails`.
  - `mobile/lib/core/widgets/app_widgets.dart` - `AppTextField` is now stateful; every `obscureText` field gets an automatic Show/Hide password `IconButton` (tooltip flips `Show password`/`Hide password`); autocorrect + suggestions disabled on password fields.
  - `mobile/lib/features/auth/register_screen.dart` - stronger validators: first/last name required + max 150 chars; password >= 8 chars with >= 1 letter and >= 1 digit; confirm required (`Confirm your password`) before match check (`Passwords do not match`).
  - `mobile/lib/features/home/home_screen.dart` - rewritten as a role-aware dashboard: per-role `_RoleStyle` (citizen green/park "Your impact"; collector blue/local_shipping "Field tasks"; plant_manager teal/factory "Operations"; administrator purple/shield "Oversight"), gradient hero (Welcome + email + role chip + tagline), role-specific promoted primary cards, "All modules" grid for the remaining entries, role operations-hint card + privacy-consent state, real pull-to-refresh wired to `refreshProfile()` (`GET /me/`). The hero is a FIXED banner outside the `ListView` so `Welcome, {name}`/email render at any scroll offset. All 7 module entries remain present for every role - the backend is the security boundary (hiding a button is not security), differentiation is visual only.
- **Role x endpoint cross-verification (live probes, 21 GET + 15 POST x 4 roles):**
  - Reads: all 200 for all roles except `classifications/review-queue/` (citizen/collector 403, manager/admin 200) and `clustering/runs` GET (citizen 403) - both intended.
  - Writes: routes create (manager/admin), plants create (admin only), capacity-snapshots (manager/admin), credits rules/transactions/carbon approve (admin only), forecasts + clustering POST (manager/admin), assign (manager/admin), transition (own-scope: citizen 404, others 400 validation), waste-reports + collection-requests create allowed for all roles (400/201 as designed); `plants/recommend/` is GET-only (405 on POST).
  - Probe side effects cleaned: deleted the 4 collection requests, 2 forecasts and 2 clustering runs the probe created. EcoCredit rule 1 and carbon methodology 1 were re-approved by the probe (approved_at re-stamped 2026-11-14 04:03 UTC by demo.admin; still active - functional state unchanged, recorded honestly here).
  - Script: `%TEMP%\opencode\pyrox_role_matrix.ps1` (re-running creates DB rows - clean up 201s if reused).
- **Commands/tests run and actual results:**
  - `flutter analyze` -> "No issues found".
  - `flutter test` -> 53/53 passed (fixing 2 `reports_flow_test` failures: the test helper jump-scroll pushed the old in-list hero past the sliver cache extent so `Welcome, Ada Lovelace` vanished after `context.pop()`; fixed by moving the hero outside the scroll view).
  - `python manage.py test --noinput` -> **Ran 398 tests ... OK** (396 existing + 2 new auth tests).
  - `flutter build apk --debug --dart-define=API_BASE_URL=http://127.0.0.1:8010` -> exit 0 (122.3s); `adb install -r` -> Success on `RZCT402G2WT`.
  - **Device verification (uiautomator dump + screencap, real API traffic):** all four dashboards logged in and dumped - citizen ("Your impact", Report waste + EcoCredits promoted), collector ("Field tasks", Collection requests + Routes), plant manager ("Operations", Plants + Statistics dashboard), administrator ("Oversight", Statistics dashboard + Collection requests); each shows its own hero color/icon/tagline + role chip. Password visibility toggled on the login field: `•••••••••••••` -> `DemoPass2026!` with tooltip flipping Show/Hide. Screenshots: `%TEMP%\opencode\pyrox_{citizen,collector,manager,admin}_home.png`.
  - **Live login fix check (restarted `--noreload` server):** mixed-case `Demo.Citizen@Pyrox.Example` -> 200; unknown email -> 401 `authentication_failed`; health -> `{"status":"ok"}`.
- **Blockers/assumptions:** Docker build/run (no Docker) and real model training (no labelled datasets) remain BLOCKED, never PASS. No web dashboard exists (D-006) - `/admin/` is not mounted and has no superuser; offer still open if the user wants it.
- **Next task:** Commit this session's changes; then optional follow-ups: mount Django `/admin/` if desired, or further UI refinement per user feedback.

## [2026-11-17] TrashNet++ licensed dataset prepared + validated for YOLO training (D-021) - status: DONE (training NOT started - awaiting confirmation)

- **Phase/task:** User request - "can you train the models as perfect"; reviewed public dataset options (CoxPWD 2025 / TACO / TrashNet++ / Mendeley bottle / AI Hub Korea / Datumo), user selected **TrashNet++**, then prepared it as a valid PyroX YOLO dataset. Honest framing kept throughout: a licensed dataset yields *trained + honestly evaluated* models, never "perfect" ones. `docs/DECISIONS.md` D-021 added; pending item "Dataset sources and final class taxonomy" resolved.
- **Files created:**
  - `ml/scripts/convert_trashnetpp.py` - deterministic converter (no randomness): copies `ml/datasets/_trashnetpp_source/YOLO Formet` splits into guide section 8 layout, remaps the source's 7 classes onto a documented 2-class subset of the fixed map, drops ` - Copy` export artifacts only after verifying each is byte-identical (SHA-256) to its original, writes explicit empty `.txt` background files, repairs an over-long line only when its first 5 fields are a valid in-bounds bbox (recorded), emits `data.yaml` + `conversion_manifest.json` (mapping, counts, source commit, checksums). Refuses to run if the source taxonomy changes.
  - `ml/tests/test_convert_trashnetpp.py` - 13 unit tests (fixture-built on disk): remap + verbatim coordinates, manifest contents, background files, copy-drop safety (identical / differing / orphan aborts), taxonomy guard, repair + refusal cases, byte-level determinism across `--force` runs, non-empty-output guard.
  - `docs/DATASET_CARD_TRASHNETPP.md` - dataset card per guide section 5: source + download date (2026-11-17, commit `d77c18c0`, DOI 10.17632/mr67c82zw7.2), licence/attribution (CC BY 4.0) + the separate AGPL-3.0 note for Ultralytics, conversion counts, full class-mapping table with evidence, split method, 7 known limitations, version + `data.yaml` SHA-256 `c265402029d79ac1a8884775c233627857c8a5b7c4b7cf21b81f1bbe84768b74`.
  - Dataset itself at `ml/datasets/trashnetpp_pyrox/` (git-ignored) + source clone at `ml/datasets/_trashnetpp_source/` (git-ignored).
- **Files changed:**
  - `docs/DECISIONS.md` - new D-021; pending "Dataset sources and final class taxonomy" struck through as resolved by D-021.
  - `DEVELOPMENT_PROGRESS.md` (this entry).
- **What is implemented:**
  - Class mapping (evidence-based, crops sampled and visually reviewed): `Plastics` -> `other_plastic_object` (0) because the single source class mixes bottles/baskets/plates/basins with no sub-labels; `Cable`, `E-waste`, `Glass`, `Medical Waste`, `Metal`, `can` -> `non_plastic_unknown` (1) (medical-waste boxes are scene-level). Resulting `data.yaml` lists exactly the 2 present classes in fixed-map ID order, contiguous from 0 (guide section 6 subset rule + validator rule).
  - Serving compatibility **verified in code**, not assumed: `backend/ai/decision.py` `_is_non_plastic` ORs `class_id in {5}` with `label in {"non_plastic_unknown"}` (lines 424-425), so the renumbered ID 1 is handled by the label branch; a repo-wide grep confirmed no other backend code keys off numeric class IDs (labels come from the trained model's own `names`).
  - Conversion result: train 1,825 img / 4,648 boxes / 9 background, val 515 / 1,260 / 1, box counts **identical in and out** (converter never invents or drops a box), 13 ` - Copy` duplicates dropped (all verified byte-identical), 1 malformed 27-field line repaired and recorded, 0 orphan labels. Boxes per class: `other_plastic_object` 1,760, `non_plastic_unknown` 4,825 (2.7:1, documented).
- **Commands/tests run and actual results:**
  - `python ml/scripts/convert_trashnetpp.py --force` -> **EXIT 0** (output above: 2,600 images, 6,585 boxes, `data.yaml` sha256 `c26540...68b74`).
  - `python ml/scripts/validate_dataset.py ml/datasets/trashnetpp_pyrox` -> **EXIT 0**, "RESULT: dataset VALID (safe to train)"; 0 errors, 0 warnings (no leakage, no missing labels, no empty classes).
  - `python ml/scripts/train_yolo.py --config ml/configs/yolo_baseline.yaml --dataset ml/datasets/trashnetpp_pyrox --dry-run` -> **EXIT 0**, "dataset validation: PASSED ... RESULT: dry run OK (pre-flight passed, training not started)"; it honestly reports `ultralytics: NOT INSTALLED`.
  - `python -m unittest discover -s ml/tests` -> **Ran 85 tests in 9.119s ... OK, EXITCODE=0** (72 existing + 13 new converter tests; one initial test-side KeyError on manifest key `boxes_out` fixed).
  - One earlier converter run correctly **failed with EXIT 1** on the malformed source line (fail-safe behaviour, not a silent skip) before the documented repair path was added.
- **Blockers/assumptions:** Real YOLO training **has not started** - explicitly awaiting user confirmation, per the agreed plan. `ml/requirements.txt` (ultralytics etc.) is not installed yet; the machine has **no GPU** (torch 2.15.0+cpu, 4 CPU cores), so the configured 100 epochs x 1,825 images will be a long CPU run - epochs/device to be agreed with the user first. RF/XGBoost training stays BLOCKED (no dataset meeting the >=50/100-row gates; this image dataset is not RF ground truth). Docker build/run stays BLOCKED. "Perfect" models remain unclaimable: the outcome will be real held-out metrics on this dataset's test split only (domain-shift caveat in the card).
- **Next task:** Ask the user to confirm (a) installing `ml\requirements.txt` and (b) the training run parameters (epochs/device given 4-core CPU), then train, then `eval_yolo.py` on the test split and record real metrics in `ml/reports/`. Commit this session's files (converter, tests, dataset card, decisions, progress).

## [2026-11-14] PyroX web dashboards for administrator + plant manager (D-006 superseded) - status: DONE

- **Phase/task:** User request - "i want also build web dashboards (name like app) for admin and manager in django". Build a PyroX-branded, server-rendered dashboard for the two operational roles, with the same honesty rules as the app. `docs/DECISIONS.md` D-006 updated (superseded by the explicit request).
- **Files created:**
  - `backend/apps/web/` (no models, no migrations - `apps.analytics` pattern): `__init__.py`, `apps.py`, `forms.py`, `views.py`, `urls.py`, `static/web/dashboard.css`, `templates/web/{base,login,forbidden,overview,collection,plants,review,users,credits}.html`.
  - `backend/tests/test_web_dashboard.py` - 40 tests.
- **Files changed:**
  - `backend/config/urls.py` - `path("dashboard/", include("apps.web.urls"))`, `/` redirects to the dashboard sign-in, module docstring updated.
  - `backend/config/settings.py` - `apps.web` added to `INSTALLED_APPS`, `LOGIN_URL = "/dashboard/login/"`, `CSRF_TRUSTED_ORIGINS` default now also lists port 8010 (dev server port on this machine; 8000 is taken).
  - `docs/DECISIONS.md` (D-006), `README.md` (run instructions now point at `/dashboard/`).
- **What is implemented:**
  - Pages: `/dashboard/` overview, `/collection/`, `/plants/`, `/review/`, administrator-only `/users/` + `/credits/` + `POST /credits/{id}/approve/`, `/login/`, `POST /logout/`.
  - Security: `dashboard_required` / `admin_required` guard EVERY view independently (302 to sign-in when anonymous, branded 403 otherwise); the nav bar only hides links. Login is POST + CSRF, case-insensitive (`email__iexact` resolve then `authenticate()`), returns one identical generic message for an unknown email and a wrong password, and is cache-throttled at 10 attempts / 5 min per IP (429; counter cleared by a successful sign-in). Session and JWT realms stay separate: a dashboard session gets 401 on `/api/v1/`.
  - Honesty: figures come from `analytics.services.dashboard_summary()` / `trends()` or a live ORM aggregate computed in the request; an empty database renders zeros plus empty-state copy; weight provenance (`scale_measured` / `user_entered` / `unknown`) and user-entered collection estimates stay explicitly labelled; stored classifier versions such as `yolo=not_configured|ocr=not_configured` are printed verbatim.
  - Approval delegates to `credits.services.approve_rule` (the API's service): stamps approver + timestamp, activates that version, deactivates older versions of the same rule name; a second POST leaves history untouched (warning message).
- **Commands/tests run and actual results:**
  - `python manage.py check` -> "System check identified no issues (0 silenced)".
  - `python manage.py test --noinput` -> **Ran 438 tests in 473.995s ... OK, EXITCODE=0** (398 existing + 40 new). Log: `%TEMP%\opencode\pyrox_full_test.log`. New coverage: anonymous redirects, citizen/collector 403 on all 6 pages (with an existing session), manager shared-only, admin all + approve GET = 405, seeded-vs-computed equality for every overview number, empty-DB zeros, queue parity with the API worklist, approval persistence/supersession/idempotence, throttle 401 x10 then 429, CSRF enforced, session-vs-API separation.
  - **Live verification** against `runserver 127.0.0.1:8010 --noreload` (restarted so the new app registers): `/` -> 302 `/dashboard/login/`; `/dashboard/` -> 302 `.../?next=/dashboard/`; sign-in page 200.
    - `demo.admin@pyrox.example` -> Operations overview showing live values: 4 reports, 2.500 kg (scale_measured 0.000 / user_entered 2.500 / unknown 0.000), 1 classification job + 1 correction, 11 accounts, 3 plants, zero-filled 30-day activity with bars.
    - Plants: `Demo Pyrolysis Plant` 500.00 kg snapshot `Measured`, `Smoke Pyro Plant 003609` 400.00 kg `Measured`, `Smoke NoCap Plant 003609` -> "No capacity data recorded".
    - Credit rules: 3 versions, 0 pending, real states `Approved · Active` / `Approved · Superseded` with approver e-mail + timestamp. Accounts: 11 users, role counts citizen 5 / collector 2 / manager 2 / admin 2.
    - Collection: 4 total, 1 open, 33.00 kg estimated ("user-entered estimate, not a measurement"), status counts 1/0/0/0/2/1. Review queue: 0 flagged -> honest empty state.
    - `DEMO.MANAGER@pyrox.example` (mixed case) -> 200 overview; nav shows only Overview/Collection/Plants/Review queue; `/dashboard/users/` -> branded 403 "Access refused" naming the signed-in plant manager.
    - `demo.citizen@pyrox.example` -> 403 on the sign-in form ("This account does not have web dashboard access"), no session cookie created, next request still redirected to sign-in.
    - Logout -> flash "You have been signed out." + redirect; overview afterwards -> 302. Screenshots: `%TEMP%\opencode-browser-*\0\screenshot.png` (overview, plants, credit rules, citizen refusal, manager 403).
  - **Bugs found and fixed during verification:** (1) multi-line `{# ... #}` comments are NOT stripped by Django's template lexer and were printing as visible page text -> rewritten single-line; (2) narrow viewports squeezed data tables into three-line cells -> `.scroll .table { min-width }` plus non-wrapping monospace dates; (3) "report(s)" copy -> `pluralize`.
- **Blockers/assumptions:** Docker build/run (no Docker) and real model training (no labelled datasets) remain BLOCKED, never PASS. Django `/admin/` is still unmounted and has no superuser (the original "Django Admin first" half of D-006 is not implemented - offer still open). The login throttle uses the process-local cache (locmem), so a multi-worker deployment would need a shared cache for the same per-IP limit.
- **Next task:** Commit this session's changes; optional follow-ups: mount `/admin/` with a superuser, or dashboard style/behaviour tweaks on feedback.
## [2026-11-17] Switch backend database to SQLite - status: BLOCKED (data transfer)

- **Phase/task:** User requested switching the Django backend database to SQLite without losing existing data.
- **Files changed:** `backend/config/settings.py`, `.env.example`, `docker-compose.yml`, `README.md`, `docs/DECISIONS.md`, `docs/DEPLOYMENT_GUIDE.md`, and this progress file.
- **Implementation summary:** SQLite is the default (`backend/db.sqlite3`); `DATABASE_ENGINE=postgresql` explicitly selects PostgreSQL, and Docker Compose sets that value. Added a backup-first PostgreSQL fixture export / staging SQLite import procedure with per-model count comparison, `PRAGMA integrity_check`, media-preservation notes, and a guarded cutover. D-022 records the decision and supersedes D-009. The fresh SQLite database currently has 0 users and 7 seeded waste categories.
- **Tests/commands executed (actual results):** `manage.py check` -> no issues; `manage.py migrate --noinput` -> all migrations applied to SQLite; `manage.py test --noinput` -> **438 tests OK** (533.701 seconds); `PRAGMA integrity_check` -> `ok`; `git diff --check` -> clean. Effective `DATABASES['default']['ENGINE']` -> `django.db.backends.sqlite3`.
- **Blockers/assumptions:** The existing PostgreSQL source was not reachable at `127.0.0.1:5440` (TCP probe false); the read-only migration-status probe hung and was stopped. No export or import was attempted, so no PostgreSQL data was modified or lost, but its records are not yet present in SQLite. Complete the documented transfer once the original PostgreSQL source is available; preserve the source and backup until count verification and app checks pass.
- **Next task:** Start or reconnect the original PostgreSQL instance, back it up, follow the SQLite transfer procedure in `docs/DEPLOYMENT_GUIDE.md`, and verify source-vs-fixture-vs-SQLite counts before cutover.

## [2026-11-17] Add Django Admin option to admin dashboard - status: DONE

- **Phase/task:** User requested an option in the PyroX administrator dashboard to open Django's default admin panel.
- **Files changed:** `backend/config/urls.py`, `backend/apps/web/templates/web/base.html`, `backend/tests/test_web_dashboard.py`, `docs/DECISIONS.md`, `docs/DEPLOYMENT_GUIDE.md`, `README.md`, and this progress file.
- **Findings:** `django.contrib.admin` is installed and the custom `UserAdmin` plus domain model admins are registered, but `/admin/` is not mounted. Django Admin uses the built-in active + `is_staff` access gate. The PyroX `administrator` role alone does not grant `is_staff`; `createsuperuser` sets administrator role and Django staff/superuser flags.
- **Implementation summary:** Mounted Django Admin at `/admin/`. Added a `Django Admin` dashboard navigation link for active session users who have the administrator role and `is_staff`; Django's built-in checks still enforce active/staff status and model permissions. Documented initial access via `createsuperuser`.
- **Tests/commands executed (actual results):** `manage.py check` -> no issues; `manage.py test tests.test_web_dashboard --noinput` -> **42 tests OK** (193.982 seconds), including anonymous/non-staff denial, staff superuser access, and conditional dashboard navigation; `git diff --check` -> clean.
- **Blockers/assumptions:** Existing non-staff administrator accounts do not gain Django Admin access automatically. A superuser must grant staff status, and model permissions remain Django's standard boundary; role-based accounts are not silently promoted to superusers.
- **Next task:** Run `python manage.py createsuperuser` on the intended database if there is not already a staff superuser, then open `/admin/` or use the dashboard link.

## [2026-11-18] Citizen decimal-places upload fix, YOLO weights wiring + training relaunch - status: DONE (backend/API live-verified; physical-device smoke DONE)

- **Phase/task:** User reported citizens cannot upload a collection request ("Ensure that there are no more than 6 decimal places."), asked to classify waste with YOLO instead of full manual verification, to explain the working flow, and to run the tests. Also relaunched the 30-epoch TrashNet++ YOLO training that a server restart had killed in epoch 1 (no weights were ever saved).
- **Files created:**
  - `backend/apps/core/` (`__init__.py`, `fields.py`) - shared `RoundedDecimalField`: quantizes input (half-up) to the declared `decimal_places` BEFORE DRF precision validation, so high-precision device GPS/keyboard input is stored rounded instead of rejected; range (`min_value`/`max_value`), `max_digits` and `full_clean()` checks are unchanged and still 400 on genuinely invalid values.
  - `backend/tests/test_numeric_rounding.py` - 8 regression tests (collection create high-precision/rounding + out-of-range + below-minimum; waste create/patch rounding + out-of-range; plant write rounding + out-of-range).
- **Files changed:**
  - `backend/apps/waste/serializers.py` - create+update: lat/lng now rounded fields; `location_accuracy_m` (7,1) and `weight_value` (10,3) declared explicitly as rounded (they were auto-generated and had the same bug class).
  - `backend/apps/collection/serializers.py` - create: explicit rounded `latitude`/`longitude`/`location_accuracy_m`/`estimated_weight_kg` with the model's range/minimum validators re-attached (validation not weakened).
  - `backend/apps/plants/serializers.py` - `PlantWriteSerializer` lat/lng/daily_capacity_kg and `CapacitySnapshotCreateSerializer` available_kg/total_kg rounded (same bug class for manager inputs).
  - `backend/config/settings.py` - `YOLO_WEIGHTS_PATH` default `ml/artifacts/yolo11n_baseline/best.pt`, resolved against `REPO_ROOT` when relative (adapter `Path.is_file()` must not depend on the CWD).
  - `.env.example` - dead keys replaced with the real knobs: `YOLO_MODEL_PATH` -> `YOLO_WEIGHTS_PATH` + `YOLO_CONFIDENCE_THRESHOLD`, `CLASSIFICATION_MIN_*`/`CLASSIFICATION_PROVISIONAL_THRESHOLD` -> `CLASSIFICATION_UNKNOWN_THRESHOLD`/`CLASSIFICATION_THRESHOLD_VERSION`/`CLASSIFICATION_RULES_VERSION`, `OCR_ENABLED` -> `OCR_LANGUAGES` (none of the old names were ever read by the backend; `RECYCLABILITY_MODEL_PATH` also dead).
  - `backend/tests/test_classification_api.py` - unconfigured-path test now forces `YOLO_WEIGHTS_PATH=""` (settings default changed), plus a new honest `not_trained` test for a configured-but-missing weights file.
  - `ml/scripts/train_yolo.py` - `resolve_project()` helper: a relative `project` from the config is resolved against the repo root, because ultralytics nests relative projects under ITS OWN runs directory while the script writes metadata/reads weights at `project/name` (would have reported "training finished but produced no weight files" after a real run). Regression tests x3.
  - `ml/tests/test_train_eval_refusal.py` - 3 new path-resolution tests; one pre-existing test made environment-aware now that ultralytics is installed (garbage weights -> EXIT 1 honest failure instead of assuming ImportError).
  - `docs/DECISIONS.md` - D-023 (rounding at the API boundary, constraint: never masks invalid data) and D-024 (`YOLO_WEIGHTS_PATH`, status semantics, dead keys). Also carries the uncommitted D-022/D-009 text from the earlier SQLite session.
  - `mobile/lib/features/home/home_screen.dart` - `_SecondaryTile` fixed after a REAL on-device RenderFlex overflow (1.4 px bottom, caught by the debug build's rendering exception): gap 8 -> 6 and the 2-line label wrapped in `Flexible` so larger system font scales can never overflow the fixed grid cell.
- **What is implemented:**
  - Rounding is applied at the API boundary (the layer that was rejecting valid input), before DRF validators and before the model `full_clean()` in `CollectionRequestCreateSerializer.validate()`.
  - YOLO wiring: settings default path + repo-relative resolution, so once `ml/artifacts/yolo11n_baseline/best.pt` exists the adapter flips `not_trained` -> `ready` with zero config; while training runs the pipeline honestly reports `not_trained` and degrades to `incomplete`/`manual_intake`, never a synthetic prediction.
  - Training relaunch: same config (30 epochs, 640 px, batch 16, seed 42, deterministic), `save_dir` verified in the log as `D:\2026 projects\pyrox\ml\artifacts\yolo11n_baseline` (the path fix), dataset pre-validated (1,825 train / 515 val images). Duplicate leftover train/test processes from killed shells were terminated first (CPU was at 96% with 4 competing runs).
  - Working flow (documented for the user): upload -> size/sniff validation -> YOLO detect (if `ready`) -> OCR over YOLO regions (if available) -> hybrid decision engine (evidence provenance recorded, thresholds versioned) -> auto category when evidence is sufficient/confident, otherwise `needs_human_review`/`manual_intake`; original classification results immutable, corrections are separate review events.
- **Commands/tests run and actual results:**
  - `python manage.py test --noinput` -> **Ran 449 tests in 1460.842s ... OK, exit=0** (440 prior + 8 rounding + 1 classification; suite ran alongside training on a saturated CPU).
  - `python -m unittest discover -s ml/tests` -> **Ran 88 tests in 8.930s ... OK, exit=0** (85 prior + 3 project-path tests).
  - `flutter analyze` (x2, before and after the on-device overflow fix) -> **No issues found!, exit=0** (184.2s and 68.6s).
  - `flutter test` -> **+53 All tests passed!, exit=0**.
  - Live API against `runserver 0.0.0.0:5000` (192.168.220.39): login `demo.citizen` OK after `manage.py seed_demo` (idempotent; users=4, reports=3, requests=1, plants=1, ...); POST `/api/v1/collection-requests/` with 15-decimal GPS -> **HTTP 201** storing rounded `latitude=17.441067`, `longitude=-99.123457`, `location_accuracy_m=3.7`, `estimated_weight_kg=12.35`; same payload with lat 91.x -> **HTTP 400** "less than or equal to 90" (rounding does not mask invalid data); POST `/api/v1/waste-reports/` multipart with `51.507400987654321` / `500.123456` -> **HTTP 201** storing `51.507401` / `500.123` / accuracy `4.7`; POST `/api/v1/classifications/` (real PNG) -> **HTTP 201** with `yolo_status=not_trained`, `ocr_status=ready`, `evidence_status=incomplete`, `unknown_reason=models_unavailable(yolo=not_trained,ocr=ready)`, `recommendation=manual_intake` - honest degradation, no fabricated prediction (this previously reported `not_configured` because the `.env` key was dead).
  - `git diff --check` -> exit 0 (CRLF warnings only); `.env` confirmed untracked (no secret leakage).
  - **Physical-device smoke pass (Samsung SM A336E, Android 16, `RZCT402G2WT`, `flutter run --dart-define=API_BASE_URL=http://127.0.0.1:5000/` + `adb reverse tcp:5000` - LAN ping from phone is 100% loss, so the tunnel is required; user's `app_config.dart` untouched):**
    - Login as `demo.citizen` -> home "Welcome, Demo Citizen".
    - **Collection request (the original bug flow):** New request -> note, weight `12.345678`, Share pickup location ON, GPS captured `11.26548, 75.78737 +/-14 m` -> "Collection request submitted." -> server row id=4 stored `latitude=11.265476`, `longitude=75.787370`, `location_accuracy_m=14.4`, `estimated_weight_kg=12.35` (device -> server rounding confirmed end-to-end; previously this flow 400'd on 6-decimal GPS).
    - **Waste report with photo:** description + gallery photo + weight `77.7777777` + "Share my location" ON -> "Report submitted." -> server row id=6 stored `weight_value=77.778` (3 dp), image stored (id=3), `location_consent=true`; the report form is consent-gated: coordinates are only stored after the explicit "Capture current location" tap, and the detail screen honestly shows "Location: Shared (no coordinates captured)" when the user only toggles consent - correct behaviour, not a data bug.
    - **Module screens:** My reports (shows `77.778 kg`, `500.123 g` with provenance labels), Statistics dashboard (real aggregations: 6 reports, 78.30 kg split self-reported 77.80 / scale 0.50 / unknown 0.00, honest provenance note), EcoCredits (real ledger: balance 12.5000, approved formula v1, rule-derived transaction with provenance), Plants (Demo Pyrolysis Plant, 500 kg available (measured)), Routes (honest empty state "No routes planned yet..."). Classification is API-only in the app (no on-device classify button) and was verified live over HTTP (see above); the dashboard's classification card renders its real stats.
    - **Bug found and fixed during the smoke:** debug build threw `A RenderFlex overflowed by 1.4 pixels on the bottom` in `_SecondaryTile` (home_screen.dart:489); fixed with gap 6 + `Flexible` label; `flutter analyze` clean after the fix; screenshots in `C:\Users\THIS PC\AppData\Local\Temp\opencode\` (`screen1.png`, `collection_list.png`, `my_reports.png`, `report_detail.png`, `statistics.png`, `ecocredits.png`, `plants.png`, `routes.png`).
    - No unhandled Dart exceptions in the `flutter run` log besides the overflow above (gralloc/warning noise from the device GPU driver only).
- **Blockers/assumptions:** Real YOLO serving status stays `not_trained` until the 30-epoch CPU run finishes (~1.5-2 days; machine must stay on - it has been killed by server restarts twice and relaunched each time with identical config). RF/XGBoost training stays BLOCKED (no dataset meeting the >=50/100-row gates). Docker build/run stays BLOCKED (no Docker). Device connectivity assumption: the phone cannot reach the host LAN IP, so device runs require `adb reverse tcp:5000 tcp:5000` (re-add after any `adb kill-server`) and the `--dart-define` override; do not change `app_config.dart` for this.
- **Next task:** (a) wait for the YOLO training to finish, then `eval_yolo.py --run ml/artifacts/yolo11n_baseline --dataset ml/datasets/trashnetpp_pyrox --split test` for real held-out metrics and confirm the adapter flips to `ready`; (b) commit this session's files in two commits: (1) the earlier uncommitted SQLite-default + Django-Admin session files, (2) this session's fix + the shared DECISIONS/progress text - both excluding the user's `mobile/lib/core/config/app_config.dart`.

## [2026-11-18] Dashboard "Add account" form (administrator-only role assignment) - status: DONE

- **Phase/task:** User reported "there is no 'add user' button for admin". Investigation showed self-registration (`POST /api/v1/auth/register/`) always forces `citizen` (mass-assignment protection: `role` in `read_only_fields` + forced in `create()`), the dashboard `/dashboard/users/` page was read-only (counts + table), and the only creation UI was Django Admin at `/admin/` which requires `is_staff` (only `admin@gmail.com` has it; the demo admin does not). User chose the dashboard form over unlocking `/admin/`.
- **Files changed:**
  - `backend/apps/web/forms.py` - new `WebUserCreateForm`: email (case-insensitive uniqueness, mirroring the case-insensitive web login), first/last name, `role` from `User.Role.choices`, password validated with Django's same validators as public registration; `save()` calls `User.objects.create_user(...)` so the password is hashed.
  - `backend/apps/web/views.py` - `users` view now `@require_http_methods(["GET", "POST"])`: GET renders the page (passes `roles=User.Role.choices` - the template never hardcodes roles), POST runs the form, flashes success ("created as <role>") or an error listing the validation failures, and redirects (PRG - no duplicate submits). Still behind `@admin_required`; a non-admin POST gets 403 in the backend.
  - `backend/apps/web/templates/web/users.html` - new "Add account" card (email/first/last/role select/password, `{% csrf_token %}`, posts to `{% url 'web:users' %}`) between the role-chips card and the accounts table.
  - `backend/apps/web/static/web/dashboard.css` - `.field input` selector extended to `.field select` (same border/radius/font/focus ring) so the role dropdown matches the rest of the form.
  - `backend/tests/test_web_dashboard.py` - new `AccountCreationTests` (8 tests): form renders with CSRF + model-derived role options; administrator can create all four roles with a hashed password; citizen/collector/manager sessions get 403 and create nothing; anonymous POST redirects to login and creates nothing; CSRF-enforced client gets 403; duplicate email rejected case-insensitively; weak password rejected; unknown role rejected (all failures leave the DB unchanged).
- **What is implemented:** The complete "add user" workflow the user asked for: an administrator signs into `/dashboard/users/`, fills the Add account form, and the account exists with the chosen role and can immediately sign in to the mobile app or dashboard. This is now the only in-app role-assignment path (public self-registration stays citizen-only). No Django-admin/`is_staff` dependency.
- **Commands/tests run and actual results:**
  - `python manage.py test tests.test_web_dashboard --noinput` -> **Ran 50 tests in 318.989s ... OK, exit=0** (42 prior + 8 new).
  - `python manage.py test --noinput` (full suite, AFTER the feature) -> **Ran 457 tests in 1261.128s ... OK, exit=0** (449 prior + 8 new; one logged `ERROR django.request ... RuntimeError: rule engine exploded` is the intentional fixture at `tests/test_classification_api.py:346` that proves internal error text never reaches API clients - asserted at line 357 - not a failure).
  - Live against `runserver 0.0.0.0:5000` (restarted `--noreload` to load the new view): admin session GET renders the form (Add account + role select + CSRF present); POST create -> flash `Account live.check2@pyrox.test created as Collector.`; duplicate email in different case -> `Account not created. An account with this email already exists.`; weak password -> `Account not created. This password is too short...`; new `plant_manager` account logged into the JWT API -> 200 with `role claim = plant_manager`; plant-manager dashboard session POST -> **403**, nothing created. Verification accounts deleted afterward (DB back to its 6 original users). Browser screenshot of the live page captured in the session.
- **Blockers/assumptions:** Assumes the web login's case-insensitive email semantics should also apply to account creation (enforced in `clean_email`). Password strength is Django's `AUTH_PASSWORD_VALIDATORS` - same rules as the API register endpoint, so an account created here can also be self-registered-equivalent strong. No email delivery exists in this project, so the admin shares the temporary password out-of-band (documented in the form's note).
- **Next task:** Done - committed as `202eb43` (forms/views/template/CSS/tests + this progress file; the user's `mobile/lib/core/config/app_config.dart` excluded and untouched). YOLO training still running; revisit its eval when the 30-epoch run finishes.

## [2026-11-18] Backend startup environment package mismatch - status: DONE

- **Phase/task:** Fix Django startup failing because the global Python 3.13 environment imports the unrelated legacy `environ` distribution instead of the required `django-environ`.
- **Files changed:** `DEVELOPMENT_PROGRESS.md` (session tracking only); `backend/requirements/requirements.txt` already correctly declares `django-environ==0.14.0`. Replaced the unrelated `environ==1.0` in the active global Python 3.13 environment with that pinned dependency.
- **Commands/tests run:** `python -m pip uninstall -y environ` and `python -m pip install django-environ==0.14.0` completed successfully. From `backend`, `python -c "import environ; print('environ module:', environ.__file__)"` resolved to `site-packages\environ\__init__.py`; `python manage.py check` -> **System check identified no issues (0 silenced).**
- **Blockers/assumptions:** This fixes the Python 3.13 interpreter shown in the traceback. Any separate virtual environment must install `backend/requirements/requirements.txt`.
- **Next task:** Re-run the Django command that originally failed.

## [2026-11-20] Route planning: vehicle selector removed (user request) - status: DONE

- **Phase/task:** Web dashboard route planning asks for the collector only -- the optional vehicle dropdown was removed per user request ("remove the vehicle option. only select collector name for planning route").
- **Changes:** `backend/apps/web/forms.py` -- `vehicle` ModelChoiceField deleted from `RoutePlanForm`, now-unused `Vehicle` import dropped (kept `CollectionRequestStatus`); `backend/apps/web/templates/web/routes.html` -- vehicle `<div class="field">` block removed from the plan form; `backend/apps/web/views.py` -- `vehicle=` kwarg dropped from the `plan_route(...)` call (`plan_route` defaults `vehicle=None`, unchanged).
- **Deliberately untouched:** the `Vehicle` model, `POST /api/v1/vehicles/` API, `Route.vehicle` column in the results table and `select_related("vehicle")` all stay (the column just renders empty, which is honest -- no vehicle is ever set now). Service-date field kept (pre-filled today).
- **Commands/tests run and actual results:**
  - `python manage.py check` -> "System check identified no issues (0 silenced).", **exit 0**.
  - `python manage.py test tests.test_web_dashboard` -> **Found 88 test(s) ... Ran 88 tests in 655.943s -- OK, exit 0** (no test referenced the vehicle field; none broke).
- **Docs:** `DEVELOPMENT_PROGRESS.md` updated.
- **Blockers/assumptions:** none. No commit yet (git activity deferred per user instruction).
- **Next task:** Same as before -- backfill C+D tests + commit when the user allows git activity.

## [2026-11-20] YOLO training completed (30 epochs) + held-out eval + weight-path bugs fixed - status: DONE

- **Phase/task:** Finish the Phase 4 YOLOv11 baseline training, produce honest held-out metrics, and make the backend actually serve the trained detector.
- **Training result (real, ran to completion):** 30 epochs, batch 4, seed 42, deterministic, CPU-only, **12.511 hours** (started 2026-11-19 17:49, finished 2026-11-20 06:21). Two earlier attempts died of CPU OOM at batch 16 (epoch 1, iter 2) and batch 8 (epoch 1, iter 7); batch 4 completed without a crash. Weights: `ml/artifacts/yolo11n_baseline/weights/best.pt` + `last.pt` (5.25 MB each).
- **Metrics -- val split (used only for model selection, 515 images / 1260 boxes):** precision 0.661, recall 0.556, mAP50 0.606, mAP50-95 0.343. Per class: `other_plastic_object` P 0.649 / R 0.539 / mAP50 0.574; `non_plastic_unknown` P 0.673 / R 0.572 / mAP50 0.637.
- **Metrics -- test split (held out: never trained on, never used to pick the model; 260 images / 677 boxes):** precision **0.697**, recall **0.528**, mAP50 **0.589**, mAP50-95 **0.325**; inference 151.0 ms/image on this CPU. Report: `ml/reports/eval_yolo11n_baseline_20261120T005510Z.json`. The val/test gap is small, so the model is not obviously overfit to the validation split.
- **Bugs found and fixed (all the same root cause -- nobody had run a real training to completion before):**
  1. `ml/scripts/train_yolo.py` -- the post-run artifact check looked for `run_dir/best.pt`, but ultralytics writes `run_dir/weights/best.pt`. A fully successful 12.5 h run therefore printed `ERROR: training finished but produced no weight files`, exited 1, and wrote `"artifacts": {}` into `run_metadata.json`. Fixed to check `weights/`; both files found, metadata backfilled with the script's own `sha256_file`.
  2. `ml/scripts/eval_yolo.py` -- `find_weights()` had the identical bug, so evaluation reported `not_trained` and exited 2. Now checks `weights/` first, then the run dir (older hand-placed layouts keep working).
  3. Backend: `YOLO_WEIGHTS_PATH` default in `config/settings.py` and `.env.example` pointed at `.../yolo11n_baseline/best.pt` (no `weights/`), so a completed run would still have reported `not_trained`; `ai/yolo_adapter.py` also looked for `run_metadata.json` only *beside* the weights, which would have dropped the `@sha256` provenance suffix. Default corrected, `.env.example` annotated, and the adapter now falls back to one level up (same-dir first, so existing tests are unaffected).
- **Commands/tests run and actual results:**
  - `eval_yolo.py --split test` (after fix 2) -> `RESULT: evaluation completed`, **exit 0**, metrics above.
  - Fix verification -> `FIX_FOUND: ['best.pt', 'last.pt']`, `METADATA_ARTIFACTS: 2`.
  - `python manage.py test tests.test_ai_adapter` -> **Ran 18 tests ... OK, exit 0.**
  - `GET /api/v1/system/model-status/` (authenticated, after backend restart) -> `yolo_detection: "ready"`, detail `null`; `rf_recyclability` / `xgb_fuel` / `tft_forecast` all honestly `not_trained` with their real reasons.
  - **Live end-to-end inference:** `POST /api/v1/classifications/` with a real held-out test image -> **201**, `yolo_status: ready`, a genuine detection `non_plastic_unknown` @ 0.524748, bbox `[232.13, 5.22, 532.35, 609.63]`, `model_version: yolo=best.pt@a8fc8c25d856|ocr=easyocr==1.7.2` (the sha256 provenance path works). Because 0.5247 < the 0.55 threshold the decision honestly returned `unknown` / `needs_human_review: true` with `heuristic_score_label: "heuristic score (uncalibrated)"` -- no inflated claim from a barely-above-chance detection.
- **Docs:** `docs/DECISIONS.md` D-024 corrected (the recorded default path was wrong) with a dated correction note listing all three fixes; `DEVELOPMENT_PROGRESS.md` updated.
- **Blockers/assumptions:** RF / XGBoost / TFT still `not_trained` (no dataset meeting their gates -- unchanged, never faked). Docker and real SMTP still BLOCKED. Full `flutter test` + Phases C+D commit still deferred per user instruction. Sleep was not an issue: the machine stayed up for the whole 12.5 h run.
- **Next task:** Backfill tests + commit Phases C+D and today's fixes when the user allows git activity; consider whether these three path fixes deserve their own regression test.

## [2026-11-19] On-device smoke of Phases C+D + drawer sign-out bug fix + YOLO batch reduction - status: DONE

- **Phase/task:** Physical-device smoke run for the D-025 Phase C+D screens on the connected Samsung SM A336E (Android 16), fixing the one bug it exposed, plus keeping the background YOLO training alive on this 8 GB machine.
- **Files changed:**
  - `mobile/lib/core/widgets/app_drawer.dart` - sign-out confirm bug fix: the dialog's confirm handler called `Navigator.pop()` first, which disposed the drawer (the dialog's context), so the `!context.mounted` guard returned before `auth.logout()` ran -- the dialog closed but nothing happened. Fix captures the `AuthController` before popping and awaits `auth.logout()` without the mounted gate (the controller is a provider, not a widget, so it stays valid after dispose).
  - `ml/configs/yolo_baseline.yaml` - `batch: 16 -> 8 -> 4` with dated notes recording both measured crashes.
- **What is implemented/verified on device (real server log + screenshots):**
  - **Forgot password:** typed collector address on the Reset password screen -> `POST /api/v1/auth/password-reset/ -> 200` (14:58:46) -> generic success card "If that address has an account, a reset link has been sent..." (no account enumeration).
  - **Drawer sign-out (the bug):** drawer -> Sign out -> confirm -> `POST /api/v1/auth/logout/ -> 200` (15:57:53) -> clean login screen. Before the fix the confirm dialog closed and silently did nothing.
  - **Collector login:** `POST /auth/login/ -> 200` (15:55:44, 16:04:53). (The earlier 401s were invisible junk characters left in the email field by failed clear attempts, not a code defect -- direct API login with the same credentials returned 200 throughout.)
  - **Report review status transition:** Report review screen -> Start review on "smoke waste report" -> `POST /api/v1/waste-reports/6/status/ -> 200` (16:13:20) + list refresh; direct API read confirms `report6_status=under_review`; on-device screenshot shows the Under review chip with Reject/Resolve actions.
  - Also re-verified this run: profile save, change-password (wrong-current 400 + success auto-signout), "Stay signed in" cancel, AppBar sign-out.
- **YOLO training crashes + fixes:** the batch-16 run died in epoch 1 with `RuntimeError ... DefaultCPUAllocator: not enough memory: you tried to allocate 32768000 bytes` (measured: only ~619 MB free of 8 GB with dev processes running). Batch reduced 16 -> 8, dated note added, run restarted -- it then died a SECOND time at epoch 1, iteration 7/229, in the backward pass (17 MB alloc failed), so batch reduced again 8 -> 4 with a second dated note (iterations/epoch 115 -> 230 -> 458; per-epoch wall time rises proportionally). This 8 GB machine runs Chrome/Copilot/VS Code alongside training (Memory Compression ~1.8 GB, ~900 MB free with training dead), so headroom is minimal. Batch-4 run restarted; epoch-1 survival still to be confirmed.
- **Commands/tests run and actual results:**
  - `flutter analyze` (after the drawer fix) -> **No issues found! (ran in 259.6s), exit=0.**
  - On-device smoke items above are read from the live `runserver` request log (`sh_1f39df25d001GHNLAHbM5GlLPs.out`) plus pulled screenshots -- no item is marked verified without a matching server 2xx or API read.
- **Blockers/assumptions:** Full `flutter test` suite + commits still deferred per user instruction (fast-track). YOLO `ready` still blocked on the ~1.5-2 day CPU run completing; machine must stay on. Server restarts kill the background runserver/training/flutter-run shells -- each must be restarted and `adb reverse tcp:5000 tcp:5000` re-set.
- **Next task:** Confirm the batch-8 run clears epoch 1 without OOM, then backfill tests + commit Phases C+D (excluding the user's `mobile/lib/core/config/app_config.dart`) when the user allows git activity.

## [2026-11-19] Phases C+D - drawer/profile/change-password and password reset - status: DONE

- **Phase/task:** D-025 follow-up, Phases C and D built together (fast track, per user instruction to skip per-phase commits/testing rounds): shared drawer with profile + change-password + confirmed sign-out, password rotation endpoint with full session revocation, and end-to-end password reset (API + web pages + email link).
- **Files changed:**
  - `backend/apps/accounts/serializers.py` - `ChangePasswordSerializer` (current-password verification + Django validator chain on the new one), `PasswordResetRequestSerializer`, `PasswordResetConfirmSerializer` (uid + token + new password).
  - `backend/apps/accounts/views.py` - `_revoke_all_refresh_tokens()` helper (blacklists every `OutstandingToken` for a user); `ChangePasswordView` (`POST /auth/change-password/`, authenticated, revokes all sessions on success); `PasswordResetRequestView` (`POST /auth/password-reset/`, AllowAny, `ScopedRateThrottle` scope `password_reset`, case-insensitive lookup, **identical generic 200 whether or not the address exists** - no enumeration, emails via `send_mail` with Django's `default_token_generator`); `PasswordResetConfirmView` (`POST /auth/password-reset/confirm/`, single-use + expiry via `check_token`, honest 400 on bad/expired links, revokes all refresh tokens after the reset).
  - `backend/apps/accounts/urls.py` - the three new routes.
  - `backend/config/settings.py` - `password_reset` throttle rate (`THROTTLE_PASSWORD_RESET_RATE`, default 5/min); env-driven `EMAIL_BACKEND` (console default - dev never pretends to send), `EMAIL_HOST/PORT/HOST_USER/HOST_PASSWORD/USE_TLS`, `DEFAULT_FROM_EMAIL`, `PASSWORD_RESET_TIMEOUT_SECONDS` (default 3 days).
  - `backend/apps/web/views.py` + `urls.py` + templates - `password_reset.html` (request form), `password_reset_confirm.html` (new-password form, honest expired/used state), `login.html` gains "Forgot password?"; both pages public and share the SAME token generator as the API, so an app-requested link opens the web page and vice versa; confirm also revokes all refresh tokens.
  - `.env.example` - EMAIL_*, `THROTTLE_PASSWORD_RESET_RATE`, `PASSWORD_RESET_TIMEOUT_SECONDS` documented.
  - `mobile/lib/core/widgets/app_drawer.dart` - **new** shared drawer: header from real `/me/` data (name, email, role), Profile, Change password, Sign out behind a confirm dialog (`cancelSignOut`/`confirmSignOut` keys); added to all 8 top-level screens (home, my reports, report review, collection, routes, plants, EcoCredits, statistics dashboard).
  - `mobile/lib/features/auth/profile_screen.dart` - **new**; edits first/last name + phone via `PATCH /me/`; email shown read-only.
  - `mobile/lib/features/auth/change_password_screen.dart` - **new**; current/new/confirm with match + length rules; success revokes all sessions server-side and the controller signs the device out (lands on login with the message).
  - `mobile/lib/features/auth/forgot_password_screen.dart` - **new**; public screen, generic success card (same honesty rule as the backend), link expiry note.
  - `mobile/lib/features/auth/auth_repository.dart` - `updateProfile`, `changePassword`, `requestPasswordReset`; `auth_controller.dart` - `updateProfile`, `changePassword` (revokes + local sign-out on success).
  - `mobile/lib/app/router.dart` - `/profile`, `/change-password`, `/forgot-password` routes; `appRedirect` now treats `/forgot-password` as a public screen (signed-out allowed, signed-in bounced to home).
  - `mobile/lib/features/auth/login_screen.dart` - "Forgot password?" button (`forgotPasswordLink`).
- **What is implemented:** Every app account can now manage itself without leaving the app (profile edit, password rotation with global sign-out, reset request), and the reset link works end-to-end into the dashboard pages. Backend enforces everything: current-password check, validator chain, single-use expiring tokens, throttle, no account enumeration, all-refresh-tokens revocation on both change and reset.
- **Commands/tests run and actual results:**
  - `python manage.py check` (first run) -> **ImportError: OutstandingToken** (lives in `rest_framework_simplejwt.token_blacklist.models`, not `.models`); fixed. Rerun -> **System check identified no issues (0 silenced).**
  - `flutter analyze` -> **No issues found! (ran in 67.9s), exit=0.**
  - Live API+web smoke vs restarted `runserver 0.0.0.0:5000 --noreload` -> **14/14 PASS**: login; change-password refused on wrong current (400) and accepted on correct (200); the OLD refresh token then blacklisted (401 on `/auth/refresh/`); weak new password refused by validators; reset request returns the identical generic message for existing vs unknown addresses; web reset page 200; login page carries the Forgot link; API confirm with garbage uid/token 400; unauthenticated change-password 401; citizen password restored. (The run's one printed FAIL was a line-wrap artifact of the checker, and one earlier stale-link FAIL was the smoke script changing the same password after minting the link - `default_token_generator` correctly invalidated it.)
  - Full emailed-link flow (console backend link -> web confirm POST with CSRF -> login) -> **6/0 PASS**: form renders, CSRF accepted, new password set, login with it succeeds, the same link refused a second time (single-use), citizen password restored afterwards.
- **Blockers/assumptions:** Real email delivery remains BLOCKED until SMTP is configured in `.env` (console backend logs the link instead - used above for verification); Docker still BLOCKED (no Docker). Per user instruction: full `flutter test` suite and commits deferred while development is fast-tracked; YOLO training continues in background.
- **Next task:** Connect the physical Android device for an on-device smoke run of the drawer/profile/change-password/forgot-password flows (adb reverse to the local API), then backfill the test suite + commit when the user has time.

## [2026-11-19] Phase B - Flutter app scoped to citizen + collector (D-025) - status: DONE

- **Phase/task:** D-025 split, Phase B: scope the mobile app to citizen + collector only - role module map, manager/admin screens removed from the app, router role guards, login/session refusal for dashboard-only roles, and the collector report-review screen that replaces the admin status actions.
- **Files changed:**
  - `mobile/lib/features/auth/auth_repository.dart` - `dashboardOnlyRoles = {'administrator','plant_manager'}` + `dashboardOnlyMessage`; `login()` now throws `ApiException(code: 'role_not_supported')` and clears the just-stored tokens when `GET /me/` returns a dashboard role (documented as a client scope rule, NOT a security boundary).
  - `mobile/lib/features/auth/auth_controller.dart` - `initialize()` refuses a stored manager/admin session at startup (tokens cleared + honest message, lands on login); `refreshProfile()` applies the same gate mid-session via `_repo.logout()`.
  - `mobile/lib/features/home/home_screen.dart` - new `_manageReports` module (`Review reports` -> `/reports/manage`, key `manageReportsEntry`); pure `_modulesFor(role)` map (collector: collection, routes, review, plants; citizen: the six citizen modules); `_styleFor`/`_roleLabel` stripped of administrator/plant-manager branches; secondary grid now built from the role map.
  - `mobile/lib/app/router.dart` - exported pure `appRedirect({initialized, isAuthenticated, role, location})` with role guards (citizen blocked from `/routes*` + `/reports/manage`; collector blocked from `/reports`, `/reports/new`, `/collection/new`, `/credits`, `/dashboard`); new `/reports/manage` route before `/reports/:id`; removed `/plants/new` + `/plants/:id/edit` routes and the `plant_form` import; router `redirect` now delegates to `appRedirect`.
  - `mobile/lib/features/reports/report_models.dart` - `WasteReport.transitions` (mirror of backend `REPORT_STATUS_TRANSITIONS`) + `nextStatuses` getter.
  - `mobile/lib/features/reports/reports_repository.dart` - `changeStatus(id, {status})` -> `POST /waste-reports/{id}/status/`.
  - `mobile/lib/features/reports/report_manage_screen.dart` - **new** collector review list: per-status transition buttons (`reportStatus_{id}_{target}`), snackbar `Report #N -> <status>.`, honest "Terminal state" note, empty/error/retry states; illegal moves surface the backend's verbatim 400.
  - `mobile/lib/features/collection/request_detail_screen.dart` - dispatcher branch + `_AssignCard` removed (assignment is a dashboard action); `_labelFor` trimmed to cancel/start/complete.
  - `mobile/lib/features/collection/route_list_screen.dart` - rewritten read-only (no plan FAB/dialog; empty state `No routes planned yet.`).
  - `mobile/lib/features/collection/route_detail_screen.dart` - `_RouteBody` is now stateless; reorder/override controls and audit-write path removed; audit trail kept read-only; unused imports dropped.
  - `mobile/lib/features/plants/plant_list_screen.dart` / `plant_detail_screen.dart` - admin FAB, edit button and capacity-record dialog removed; read-only doc comments; unused imports dropped. `plant_form_screen.dart` **deleted**.
  - `mobile/lib/features/plants/plant_repository.dart` - read-only: `createPlant`/`updatePlant`/`replaceMaterials`/`createSnapshot` removed.
  - `mobile/lib/features/collection/collection_repository.dart` - dispatcher methods removed (`assign`, `fetchCollectors`, `fetchVehicles`, `runClustering`, `planRoute`, `overrideRoute`); `collection_controller.dart` - `collectorsProvider`/`vehiclesProvider` removed; `collection_models.dart` - `Vehicle`, `Collector`, `ClusteringBatch`, `ClusteringRun` removed (grep-verified zero remaining references in `lib/`).
  - Tests: new `test/features/app_scope_test.dart` (9 tests: 7 pure `appRedirect` matrix + 2 home-module widget tests); `auth_flow_test.dart` +2 (administrator login refusal with token wipe; restored plant-manager session refusal at startup); `reports_flow_test.dart` +1 collector review-screen flow (transition POST body, snackbar, list refetch, terminal-state row); `collection_flow_test.dart` - plan tests rewritten to read-only assertions (`planRouteFab` absent, `POST /routes/5/override/` count 0, reorder keys absent); `plants_flow_test.dart` - list/detail tests now citizen-scoped (`newPlantFab`/`recordCapacityButton`/`editPlantButton` absent), admin create-form test deleted.
  - `docs/DECISIONS.md` - D-025 status line updated (Phase A `1c4bd79` + Phase B done; C/D still to come).
- **What is implemented:** The app serves citizen + collector only. Manager/admin accounts are refused at three points (fresh login, session restore, mid-session `/me/` refresh) with tokens cleared and an honest message; the role matrix is enforced by the pure `appRedirect` guards and rendered by `_modulesFor`. Every dispatcher/manager capability the app lost now exists in the dashboard (Phase A `1c4bd79`), and the one collector-owned write the app gained (report status) calls the existing collector/admin endpoint. No backend permission changed: this is UI scoping, not a security boundary - the API still enforces every role and state machine itself.
- **Commands/tests run and actual results:**
  - `flutter analyze` (first run) -> **2 issues**: `library_private_types_in_public_api` at `home_screen.dart:136` (`modulesFor` returning `List<_Module>`) and `undefined_function paginated` in the new reports test (helper there is `listJson`). Both fixed (`_modulesFor`, `listJson`).
  - `flutter analyze` (rerun) -> **No issues found! (ran in 36.3s), exit=0.**
  - `flutter test` (full suite) -> **All tests passed! (01:32), exit=0** - **62 tests** (53 prior + 9 in `app_scope_test`; verified by counting `test(`/`testWidgets(` across `test/` = 62, matching the runner's `+62`).
  - `flutter test test/features/app_scope_test.dart` (direct confirmation) -> **All tests passed!,9/9** (the interleaved full-suite progress log never flushed these names, so the file was re-run on its own to record real output).
- **Blockers/assumptions:** No backend tests re-run this phase (backend untouched - `git status` shows only `mobile/` + docs changes); the 495-test suite from Phase A remains the backend baseline. Device smoke for the scoped app is deferred to Phase E. YOLO training continues in the background (does not affect these results).
- **Next task:** Phase C - shared drawer (Profile, Change password, Sign out with confirmation) on all top-level screens, `PATCH /me/` profile edits, new `POST /auth/change-password/` (revokes all refresh tokens -> app signs out) + tests; then Phase D (password reset), Phase E (full-suite verification + docs).

## [2026-11-19] Phase A - web dashboard operations (waste reports, collection actions, routes, plant management) - status: DONE

- **Phase/task:** D-025 split (mobile app = citizen + collector; manager/admin operations live in the web dashboard), Phase A: build the dashboard operations half first so the app can be scoped afterwards without losing any capability.
- **Files changed:**
  - `backend/apps/web/views.py` - new Phase A views: `reports` (GET list with `?status=` filter + live per-status counts; POST status move is **administrator-only**, validated against `waste.models.REPORT_STATUS_TRANSITIONS`; plant managers get the same page read-only and a backend 403 on POST), `collection_detail` (GET details/history; POST `action=assign` via `collection.services.assign_request` and `action=transition` via `CollectionRequest.transition_to`, then the same `maybe_complete_route` rule the API uses), `routes` (GET list + POST plan via `routing.plan_route`), `route_detail` (GET stops/assumptions/violations/audit; POST move-up/move-down via `routing.reorder_route`, only while `planned`), `plant_new`/`plant_edit` (`@admin_required`, `PlantForm`), `plant_capacity` (`@dashboard_required`, `CapacitySnapshotForm`, stamped with `recorded_by`), `plant_materials` (`@admin_required`, replace-all). Shared helper `_flash_validation` turns any Django `ValidationError` into one honest flash message (`.messages` flattens dict errors; field codes never leak).
  - `backend/apps/web/forms.py` - new `ReportStatusActionForm`, `CollectionAssignForm`, `CollectionTransitionForm`, `RoutePlanForm` (collector + service date + optional vehicle, initial date = today), `PlantForm` (ModelForm - model validators/unique name carry over), `CapacitySnapshotForm` (ModelForm runs `model.clean()` so `available_kg <= total_kg` is refused in the form), `PlantMaterialsForm` (two multi-checkbox sets, `clean()` refuses a category in both).
  - `backend/apps/web/urls.py` - `reports/`, `collection/<pk>/`, `routes/`, `routes/<pk>/`, `plants/new/`, `plants/<pk>/edit|capacity|materials/`.
  - `backend/apps/web/templates/web/` - new `reports.html`, `collection_detail.html`, `routes.html`, `route_detail.html`, `plant_form.html`, `plant_capacity.html`, `plant_materials.html`; `base.html` nav gains "Waste reports" + "Routes" (and correct active states for sub-pages); `collection.html` gains an "Open" link column; `plants.html` gains an "Add plant" link (admin) and a Capacity/Edit/Materials action column.
  - `backend/apps/web/static/web/dashboard.css` - `.field textarea`, `.inline-form`, `.actions`, `.materials-grid`, `.assumptions`, `.chip a`.
  - `backend/tests/test_web_dashboard.py` - `SHARED_PAGES`/`ADMIN_PAGES` extended with `web:reports`, `web:routes`, `web:plant-new`; nav-link test; 4 new classes (`WasteReportsPageTests` 8, `CollectionDetailTests` 9, `RoutesPageTests` 9, `PlantsManagementTests` 11) - **38 new tests** (file 50 -> 88) covering role gates (403 for citizen/collector/manager where applicable), CSRF on every POST, legal vs illegal transitions with DB assertions, terminal-state guards, route auto-completion, reorder + audit event, honest empty states, form validation (duplicate name, coordinate range, capacity invariant, material in both sets) and replace-all semantics.
  - `docs/DECISIONS.md` - new **D-025** documenting the split (role matrix, UI-only not a permission change, endpoints unchanged); the stale "Whether a separate web-based admin dashboard is required" pending item is marked resolved.
- **What is implemented:** Every desk operation the app will lose in Phase B now exists in the dashboard: report status management, request assignment + status transitions with audit history, route planning + stop reordering with recorded assumptions, plant profile CRUD, capacity snapshots with provenance, accepted-materials editing. All of it delegates to the SAME services/tables the API uses (`assign_request`, `transition_to`, `plan_route`, `reorder_route`, `approve_rule` pattern), so web and API behaviour cannot drift. Backend gates: `dashboard_required` (admin+manager) or `admin_required` per view - links are never the security boundary.
- **Commands/tests run and actual results:**
  - `python manage.py check` -> **System check identified no issues (0 silenced).**
  - `python manage.py test tests.test_web_dashboard --noinput` (first run) -> **Ran 88 tests ... FAILED (failures=1, errors=11)** - all 12 were test bugs, not product bugs: 11x `IntegrityError: UNIQUE constraint failed: waste_wastecategory.slug` because migration `0002_seed_categories` already seeds `pet` (test now creates `phase-a-pet`), and 1x `assertContains("not a measurement")` failed because the template wraps that sentence across a newline (assertion now matches `user-entered estimate`).
  - Rerun of the two fixed classes -> **Ran 20 tests in 218.620s ... OK, exit=0.**
  - `python manage.py test tests.test_web_dashboard --noinput` (full file, after fixes) -> **Ran 88 tests in 982.270s ... OK, exit=0.**
  - `python manage.py test --noinput` (FULL backend suite, after the feature) -> **Ran 495 tests in 2537.393s ... OK, exit=0** (457 prior + 38 new; the logged `RuntimeError: rule engine exploded` request error remains the intentional fixture at `tests/test_classification_api.py:346`, asserted at line 357 - not a failure).
  - Live against `runserver 0.0.0.0:5000 --noreload` (restarted to load the new views), scripted HTTP + ORM verification as `demo.admin@` and `demo.manager@` -> **26/26 PASS, exit=0**: login 302; reports page renders action forms + lists the row; legal transition 302 + persisted in ORM + flash; illegal transition refused with flash and no change; collection list + detail 200; routes page 200; invalid plan POST -> honest "Route not planned"; plan with nothing routable -> honest "No routable requests" and **0 routes created**; plants/new 200; plant edit persisted; capacity snapshot persisted with `recorded_by=demo.admin@` + `provenance=measured`; materials replace-all persisted; manager: reports page read-only (no `name="report_id"`), status POST **403** (no change), plants/new **403**, capacity + routes 200. Scratch report/plant/snapshot/material rows deleted afterwards; DB back to its 6 users.
- **Blockers/assumptions:** Route planning was NOT executed live because the dev DB has no routable requests - the honest-error path was verified live instead and the success path is covered by 3 tests (`plan_route` itself is also covered by `tests/test_collection.py`). No backend permission changed (D-025): `POST /waste-reports/` and `POST /collection-requests/` remain open to any authenticated role - the app hides those buttons in Phase B, the backend still enforces every state machine.
- **Next task:** Phase B - scope the Flutter app to citizen + collector (role module map, remove manager/admin screens, router guards, login refusal for manager/admin) with rewritten `collection_flow`/`plants_flow`/`auth_flow` tests; then Phase C (drawer/profile/change-password), Phase D (password reset), Phase E (full-suite verification + docs).


## [2026-11-20] Plant registration minimum details (8-field form) - status: DONE

- **Phase/task:** Plant registration reduced to the user's 8-field "Minimum plant registration details" table: Plant name, Location, Accepted plastic types, Minimum waste quantity, Maximum processing capacity, Maximum contamination allowed, Collection radius, Contact details.
- **Changes:** `backend/apps/plants/models.py` (+`contact_person,state,district,city,batch_capacity_kg,accepts_mixed_plastic,provides_collection_service,vehicle_capacity_kg,pickup_charge,approval_status,accepting_requests,is_demo`, migration `plants/0003`; `PlantApprovalStatus` choices), `apps/plants/forms.py` rewritten around the 8 fields (`accepted_materials` MultiChoiceField with `to_field_name="slug"`), `apps/plants/serializers.py` (read/write serializers expose the new fields; `approval_status`/`is_demo` read-only - approval only via the dedicated endpoint, demo rows seeder-only), `apps/web/views.py` `plant_new` now saves materials + creates an initial `CapacitySnapshot` with `provenance="user_entered"` (no availability is ever invented).
- **Commands/tests run and actual results:**
  - `python manage.py makemigrations plants waste collection` -> 3 migrations created, exit 0.
  - `python manage.py migrate` -> applied, `manage.py check` -> 0 issues.
  - `python manage.py test tests.test_plants` -> **Ran 11 tests (PlantsManagementTests) ... OK, exit 0** (~85 s).
- **Docs:** this entry; FAISS spec sections in `README.md`.
- **Blockers/assumptions:** none. Commit deferred per user instruction.
- **Next task:** FAISS recommendation implementation (spec sections 1-16).

## [2026-11-20] FAISS plastic-waste identification + plant recommendation (academic spec) - status: DONE

- **Phase/task:** Full spec implementation: shared 13-dim feature schema, real `faiss.IndexFlatL2`, eligibility-before-search pipeline, top-3 explainable ranking, waste submissions, plant request workflow, demo seeder, web demo page, 22 test scenarios, README sections A-K.
- **Files created/changed:**
  - `backend/ai/faiss_adapter.py` (NEW) - `FEATURE_SCHEMA`, `PLANT_FEATURE_DIMENSION=13`, `plant_feature_vector()`, `waste_feature_vector()`, `content_hash()`, `FaissPlantIndex` (create/search/rebuild/persist, atomic save, NaN/dimension/empty guards).
  - `backend/apps/plants/faiss_service.py` (NEW) - `recommend()` 6-step trace, `recommend_for_submission()`, `index_status()`, `_eligibility()` (9 hard rules), `RANKING_WEIGHTS` (sum 1.0), `NO_MATCH_MESSAGE`.
  - Endpoints: `POST /api/v1/plants/faiss-recommend/` (submission id w/ IDOR 404 guard OR inline composition), `GET /api/v1/plants/faiss-index/`, `POST /api/v1/plants/<pk>/approval/` (admin), `POST /api/v1/waste-submissions/` + detail, `POST /api/v1/collection-requests/<pk>/plant-action/` (accept/reject/schedule/complete).
  - Models: `WasteSubmission` (8 composition columns, `total_kg` recomputed, contamination, coords, `prefill_source`/`yolo_prefill` provenance, `is_demo`, unique `code`) -> `waste/0004`; LLDPE category seed -> `waste/0005`; `CollectionRequest.plant/submission/is_demo_request` + `ACCEPTED`/`REJECTED` states -> `collection/0003`.
  - Web: `/dashboard/faiss-demo/` (6-step template), `/dashboard/plants/<pk>/requests/` plant dashboard (spec 8), approval buttons on plants page (spec 9), nav link, `plant_approval` POST.
  - Seeder `python manage.py seed_faiss_demo`: **36 fictional demo plants** (P001-P010 + 21 diverse + 5 filter-demos), 91 material rows, 36 snapshots, **W001-W007** - verified idempotent (2nd run: 0 created).
  - `backend/requirements/requirements.txt`: +`faiss-cpu==1.16.0`, +`numpy==2.5.4`; `.gitignore` +`backend/artifacts/`, `*.faiss`; settings +`FAISS_INDEX_DIR`.
  - `backend/tests/test_faiss_recommend.py` (NEW, 51 tests covering the 22 spec scenarios).
  - `README.md` sections A-K (schema table, code map, 36-plant corpus, eligibility rules, formula, worked W001 example with ACTUAL output, W001-W007 results, install/run, tests, demo output, academic explanation).
- **Key design decisions:** index corpus = APPROVED plants only; content-hash rebuild; eligibility (materials/min qty/batch/available/contamination/haversine radius/approval/active/accepting) enforced BEFORE FAISS; collection-service flag is a ranking signal not a hard filter (spec 6D rule 6 = radius); L2 served raw (never a percentage); legacy `GET /plants/recommend/` untouched (`rules-filter-ranker-v1`, `faiss.used=false`); demo requests return `demo_notice` and make no real commitment.
- **Commands/tests run and actual results:**
  - `python manage.py test tests.test_faiss_recommend` -> **Ran 51 tests in 79.433s ... OK, exit 0.**
  - `python manage.py test tests.test_plants tests.test_collection` -> **Ran 117 tests in 232.845s ... OK, exit 0.**
  - `python manage.py test tests.test_e2e_flows` -> **Ran 6 tests in 27.220s ... OK.**
  - End-to-end smoke (Django test client + DRF APIClient, since deleted): GET/POST faiss-demo run+request 200 with all 6 steps rendered, plants page 200 w/ Approve buttons, plant-requests 200, approval POST 302, API faiss-recommend 200 (`faiss-indexflatl2-v1`, used=True), faiss-index 200 (count 35), submissions list 200 (7) - **ALL SMOKE CHECKS PASSED**.
  - Dynamic W001-W007 evaluation: W001 -> Green Energy 0.736216 / Kozhikode PVC 0.499643 / Eco Pyrolysis 0.470605; W002 -> Kannur Coastal Energy; W003 -> Eco Pyrolysis; **W004 (12% contamination) -> NO MATCH**; W005 -> Clean Energy; W006/W007 -> Kozhikode PVC.
- **Docs:** README sections A-K; this entry.
- **Blockers/assumptions:** RF/XGBoost training still BLOCKED (no reviewed dataset); Docker/SMTP BLOCKED; full `flutter test`, C+D backfill and all commits still deferred per user instruction ("avoid testing and git activities, complete development fast" - the FAISS spec's own 22 scenarios were nonetheless implemented and run because the spec mandates them).
- **Next task:** When the user allows git: backfill C+D tests and commit everything EXCLUDING `mobile/lib/core/config/app_config.dart`.

## [2026-11-20] AI-based waste collection optimization (DBSCAN + GNN + DRL) - status: DONE

- **Phase/task:** The pasted spec: 20 sample locations near Kozhikode, geographic DBSCAN clustering, a REAL PyTorch Geometric GNN for edge travel-cost estimation, a REAL Gymnasium + Stable-Baselines3 DRL route optimizer with capacity enforced inside the environment, a connected 4-stage workflow on a new dashboard page, and the FAISS plant recommender preserved (optimization augments, never replaces it).
- **Files created/changed:**
  - `backend/apps/optimization/` (NEW app): `models.py` (`Depot`, `GraphRun`, `GnnTrainingRun`, `DrlTrainingRun`, `RouteOptimizationRun` - artifact file NAMES only, never filesystem paths), `locations.py` (source-scoped `Location` collection + `cluster_summary`), `graph.py` (9 node features, 2 edge features, haversine threshold edges, bidirectional `edge_index`), `gnn.py` (seeded SIMULATED labels, `GCNConv(9->32)+GCNConv(32->32)+MLP` edge regressor, train/predict, `GnnNotTrained`/`GnnUnavailable`), `drl.py` (`WasteCollectionEnv`, PPO train/rollout, nearest-neighbour baseline, honest `compare_plans`), `services.py` (one `*_stage` per stage), `views.py`+`urls.py` (11 endpoints), `management/commands/seed_collection_demo.py`.
  - `backend/apps/collection/models.py` + `clustering.py`: `ClusterAssignment`, `ClusteringRun.source`, `CollectionRequest.code`; `run_clustering(..., source=all|sample|real)` persists per-run labels (incl. -1) and re-batches only the in-scope population (migrations `collection/0004`, `0005`).
  - `backend/apps/web/optimization_views.py` + `templates/web/optimization.html` + nav link: `/dashboard/optimization/` "AI-Based Waste Collection Optimization" with Run DBSCAN / Build Graph / Train GNN / Run GNN Prediction / Train PPO / Run DRL Optimization / FAISS plant check, sample-vs-real filter, loading/error/success states and a Leaflet map (cluster-coloured markers, graph edges, DRL solid vs baseline dashed routes) that draws only what actually ran.
  - Settings: `OPTIMIZATION_ARTIFACT_DIR` (`ml/artifacts/optimization`, already git-ignored), `OPTIMIZATION_GRAPH_THRESHOLD_KM=3.0`, `OPTIMIZATION_GNN_EPOCHS=300`, `OPTIMIZATION_GNN_SEED=42`, `OPTIMIZATION_DRL_EPISODES=200`, `OPTIMIZATION_DRL_SEED=42`, `OPTIMIZATION_VEHICLE_CAPACITY_KG=250`; `config/urls.py` includes `apps.optimization.urls` under `/api/v1/`.
  - `backend/requirements/requirements.txt`: +`torch==2.15.0`, +`torch-geometric==2.8.1`, +`gymnasium==1.4.0`, +`stable-baselines3==2.9.2`.
  - `backend/tests/test_optimization.py` (NEW, 42 tests), `README.md` sections L-R.
- **Key design decisions:** sample codes are S001-S020 because W001-W007 are taken by the FAISS submissions (spec W-ids kept as display labels, e.g. `Kozhikode Beach (W001)`); dashboard actions run server-side because the DRF API is JWT-only; GNN labels are documented SIMULATED travel costs (`random.Random(f"{seed}:{a}:{b}")` multiplier 1.0-1.5 over haversine) and are labelled `simulated` everywhere; edges are great-circle only (no road network is invented); DRL reward constants are documented (`PICKUP_REWARD=10.0`, `COMPLETION_BONUS=5.0`, `INCOMPLETE_PENALTY=3.0`, `INVALID_ACTION_PENALTY=-1.0`, normalized travel penalty) and the observation size is `4n+3` with action `0..n-1` -> stop `i` and action `n` -> depot; capacity is refused IN the env (state unchanged) and depot return refills so overflowing clusters split into trips; `compare_plans` returns `distance_winner="not_comparable"` when the two plans collected different waste; aggregate plant check uses the quantity-weighted batch contamination (worst location reported alongside) through the EXISTING `faiss_service.recommend`.
- **Commands/tests run and actual results:**
  - `python manage.py check` -> **System check identified no issues (0 silenced).**
  - `python manage.py seed_collection_demo` (x2) -> run1 **`20 requests, 20 submissions, 1 vehicle, 1 depot created`**, run2 **`0 requests, 0 submissions, 0 vehicle, 0 depot created`** (idempotent, real data untouched).
  - Full 4-stage pipeline over the dev DB: 20 locations -> DBSCAN eps 3 km / min 2 -> **2 clusters + 9 noise** (cluster 0: 9 members 395 kg, cluster 1: 2 members 115 kg) -> graph **9 nodes / 13 edges / 0 isolated / mean edge 1.9833 km** -> GNN **300 epochs, train 10 / val 3, train_loss 0.236429, val_loss 0.155996, val_mae 0.370883 min**, artifact `gnn_edge_cost_seed42.pt`, pair (S001,S002) straight-line 0.159 min vs GNN 0.4307 min -> PPO **368 episodes / 10240 timesteps / mean reward 0.6196 / best 15.4913** -> route **DRL 6 trips 39.2499 km 395 kg 0 unserved (feasible)** vs **NN 2 trips 29.4391 km 395 kg** -> `distance_winner=baseline` (honest: the baseline wins on distance) -> aggregate FAISS check 395 kg, batch contamination 6.0% (worst 12%) -> 0 eligible plants for cluster 0.
  - `python manage.py test tests.test_optimization` -> **Ran 42 tests in 141.865s ... OK, exit 0.**
  - Dashboard smoke (Django test client, scratch script since deleted): GET 200 with all 4 stages + map + comparison tables rendered, POST `dbscan`/`plant_check`/`optimize`/`gnn_predict` all 200 with success flashes, anonymous 302 - **ALL CHECKS PASSED**.
  - Regression: `python manage.py test tests.test_collection` -> **Ran 70 tests in 178.573s ... OK.**; `python manage.py test tests.test_web_dashboard` -> **Ran 88 tests in 323.652s ... OK** (one stale assertion fixed: `allowed_targets` expectation updated to the 5 legal `requested` targets after the FAISS state-machine change); earlier combined 209-test run had that single now-fixed failure; `tests.test_faiss_recommend` passed inside the combined run. `manage.py check` re-run at the end -> 0 issues.
- **Docs:** README sections L-R (code map, sample data, stage honesty rules, ACTUAL captured output, API permission table, tests, academic explanation); this entry.
- **Blockers/assumptions:** RF/XGBoost training BLOCKED (no dataset meeting gates); Docker/SMTP BLOCKED; full `flutter test`, C+D backfill tests and all commits still deferred per user instruction. `mobile/lib/core/config/app_config.dart` untouched.
- **Next task:** Deliver the 13-item implementation report (done in-session); commits when the user allows git (excluding `mobile/lib/core/config/app_config.dart`).

## [2026-11-21] Phase 10 completed: XGBoost fuel prediction, TFT waste forecasting, carbon savings (potential vs verified) and EcoCredit 3-state estimates - status: DONE

- **Phase/task:** The pasted MASTER IMPLEMENTATION PROMPT: real XGBoost fuel-yield training + evaluation + artifact-gated serving, genuine pytorch-forecasting TFT (7300-row dataset, chronological split, 7/30/90-day forecasts), carbon savings split into potential vs verified, EcoCredit pre-ledger estimates with a 3-state machine, actual-production recording + administrator verification, predicted-vs-actual comparison, 2 new dashboard pages, tests, README sections + Section 19 presentation guide, and the 21-item implementation report.
- **Files created/changed:**
  - `ml/scripts/`: `generate_xgboost_dataset.py` (1000 train / 200 test rows, 18 features, group-aware `batch_id` split), `train_xgboost.py` (8-combo grid on validation MAE, writes `run_metadata.json` with units/assumptions/metrics/data_source), `eval_xgboost.py`, `generate_tft_dataset.py` (20 locations x 365 days = 7300 rows + chronological 185/90/90 splits), `tft_lib.py` (single source of truth, imported by backend serving), `train_tft.py` (real TFT, early stopping, seed 42), `evaluate_tft.py` (test span evaluated once), `forecast_waste.py`, `estimate_carbon_savings.py`.
  - `ml/artifacts/xgb_fuel/` (model.joblib + run_metadata.json), `ml/artifacts/tft/` (checkpoints + run_metadata.json), reports `ml/reports/eval_xgboost_*.json`, `eval_tft_20261121T051540Z.json`, `sample_waste_forecast_results.{csv,json}`, `carbon_savings_sample.{csv,json}` (all git-ignored binaries/datasets stay ignored).
  - `backend/ai/xgb_adapter.py`: status now serves recorded `validation_metrics` (under `tuning`), `test_metrics`, `metrics_scope` verbatim from run_metadata; still hard-gated (`ready`/`not_trained`/`insufficient_data`/`not_configured`), no rule fallback.
  - `backend/ai/forecasting.py`: artifact-aware `tft_status()` (file-based, no torch import) + `TFTServingAdapter` (heavy load only when trained, module cache keyed by run_metadata mtime, polymer-sum consistency check, no absolute ML paths in payloads).
  - `backend/apps/predictions/`: models `FuelProductionPrediction`, `TFTForecast`, `CarbonSavingsEstimate` (+ migration `0004`); services `predict_fuel_yield`, `predicted_vs_actual`, `tft_forecast_status`, `run_tft_forecast` (persists location x horizon rows), `forecast_run_totals`, `estimate_carbon_savings`, `carbon_savings_overview`, `verified_carbon_savings`; serializers/views/urls for `system/tft-status/`, `predictions/waste-forecast/`, `predictions/fuel/`, `predictions/fuel/predictions/`, `predictions/fuel/compare/`, `carbon/savings/`.
  - `backend/apps/plants/`: `ActualProductionRecord` (unique plant+day, verified/verified_by/verified_at, optional prediction link) + `verify_production_record()` service, `ActualProductionRecordListCreateView` (GET any authenticated, POST admin/plant_manager) + `ActualProductionRecordVerifyView` (admin, idempotent), plant `reactor_type`/`technology`/`temperature_c`, URLs `plants/production/` and `plants/production/<pk>/verify/` (migrations `0004`, `0005`).
  - `backend/apps/credits/`: `EcoCreditEstimate` model + migration `0003`, services `_estimate_state`/`create_credit_estimate`/`issue_credit_estimate` (idempotency key `estimate-{pk}`), serializers, `CreditEstimateListCreateView` + `CreditEstimateIssueView`, URLs `credits/estimates/` and `credits/estimates/<pk>/issue/`.
  - `backend/config/settings.py`: `TFT_ARTIFACT_DIR`, `TFT_FORECAST_INPUTS`, `TFT_MIN_TRAIN_WINDOWS`, `CARBON_RECOVERY_RATE=0.65`, `CARBON_RECOVERY_RATE_LABEL`.
  - `backend/apps/web/forecast_views.py` (NEW) + `templates/web/fuel.html` + `templates/web/forecast.html` + nav links ("Fuel yield", "Forecast & carbon") + URLs `dashboard/fuel/`, `dashboard/forecast/`; server-rendered SVG charts (no new JS dependency), POST actions run the real adapters.
  - `backend/tests/test_predictions.py` (artifact pinning `NO_ARTIFACTS` + `Phase10ServingApiTests`), `backend/tests/test_plants.py` (`ProductionRecordTests`), `backend/tests/test_credits.py` (`CreditEstimateTests`); `README.md` sections S-Y + Section 19 presentation guide; this entry.
- **Key design decisions:** honesty gates first (a non-ready model returns status + `prediction: null`/409, never a number, and stores nothing); no rule-based fuel fallback; TFT serving imports `ml/scripts/tft_lib.py` so training and serving cannot drift; carbon potential and verified are separate fields/panels (`potential_not_verified` while `verified_kg_co2e=0`); recovery rate 0.65 is labelled illustrative and backend estimates use ONLY an admin-approved active `CarbonMethodology`; `model_predicted` quantities are permanently `estimated` and unissuable; verification is a separate admin action from recording; fuel prediction listing is own-only for non-privileged users (IDOR); tests pin both artifact dirs to empty temp dirs so `not_trained` assertions are machine-independent; API errors keep the `{code, message, details}` contract.
- **Commands/tests run and actual results:**
  - XGB training: grid val MAE `10.6563, 10.9690, 10.6612, 12.0542, 10.4831, 10.3898 (best), 12.1317, 10.6127`; validation **MAE 10.3898 / RMSE 14.3187 / R2 0.9602 (n=200)**; held-out test **MAE 9.2789 / RMSE 12.8031 / R2 0.9628 (n=200)**; `model_version xgb=3.4.1|seed=42|rows=1000`; scope note "held-out SYNTHETIC test batches ... NOT real-plant accuracy".
  - TFT training: **18 epochs (early stop), 140.5 s, best val_loss 42.959339, 720 train windows, seed 42**; validation `total_kg` **MAE 14.5173 / MAPE 15.0198 %**; one-shot test `total_kg` **MAE 32.7519 / RMSE 41.9671 / MAPE 23.2824 %**, pooled **MAE 12.3705 / 90 % coverage 62.04 %**.
  - Forecast: **7 d 13,559.56 kg / 30 d 57,946.60 kg / 90 d 173,562.57 kg** (20 locations, 60 rows); backend `POST /predictions/waste-forecast/` persisted 60 rows with **identical totals 13,559.56 / 57,946.60 / 173,562.57 kg** (first call ~44 s load+inference, cached after).
  - Carbon: potential **13,220.595 / 56,497.965 / 169,223.505 kg CO2e** (7/30/90 d, recovery 0.65 illustrative), **verified 0.000** (`potential_not_verified`).
  - `python manage.py migrate` -> OK (predictions 0004, plants 0004/0005, credits 0003); `python manage.py check` -> **System check identified no issues (0 silenced)**.
  - `python manage.py test tests.test_predictions tests.test_credits tests.test_plants` -> **Ran 115 tests in 168.740s ... OK, exit 0**.
  - `python manage.py test tests.test_web_dashboard` -> **Ran 88 tests in 376.751s ... OK, exit 0**.
  - Dashboard smoke (Django test client against the dev DB, scratch script since deleted): admin GET `/dashboard/fuel/` **200 (6059 bytes, test MAE 9.27886 + synthetic tag rendered)**, `/dashboard/forecast/` **200 (8693 bytes)**; citizen GET both -> **403**; script exit 0.
- **Docs:** README sections S-Y (gates, code map, commands, ACTUAL outputs, API permission table, dashboard pages, tests, academic explanation) + **Section 19 academic presentation guide** with the real numbers and a 2-minute demo script; this entry; 21-item implementation report delivered in-session.
- **Blockers/assumptions:** XGB/TFT models here are trained on SYNTHETIC demonstration datasets (labelled everywhere; real-data retraining remains gated on a reviewed plant dataset); Docker/SMTP BLOCKED; full `flutter test`, C+D backfill tests and all commits still deferred per user instruction ("avoid testing and git activities, complete development fast" - key backend suites were run because the prompt mandates recorded test results). `mobile/lib/core/config/app_config.dart` untouched.
- **Next task:** When the user allows git: commit everything EXCLUDING `mobile/lib/core/config/app_config.dart`; optional Flutter-side screens for the new endpoints.

## [2026-11-23] Run backend and Flutter on connected Android phone - status: BLOCKED

- **Phase/task:** Start the Django API and Flutter app on the attached Android phone.
- **Files changed:** `DEVELOPMENT_PROGRESS.md` (this entry only).
- **What is implemented:** Nothing started; the current Linux environment lacks the project runtime tools.
- **Commands/tests run and actual results:**
  - `flutter --version` -> `flutter: command not found`.
  - `adb devices -l` -> `adb: command not found`; no device enumeration or USB reverse is possible here.
  - `python3 backend/manage.py runserver 0.0.0.0:5000 --noreload` -> blocked: Django is not installed for system Python 3.12.
  - `.venv/pyvenv.cfg` identifies the existing environment as Windows Python 3.13.5, unusable from this Linux shell.
- **Blockers/assumptions:** No Flutter SDK, Android platform-tools/ADB, or compatible Linux Python environment is available on PATH or in the usual SDK locations. The current mobile API default is `http://192.168.220.39:5000/`, while this host reports `192.168.220.41`; a device run will need the right LAN API URL or an ADB reverse tunnel.
- **Next task:** Make Flutter, ADB, and Python 3.13/Django available in this environment (or run from the configured Windows development environment), then start the backend, connect/verify the device, launch Flutter with the matching API URL, and verify an API health request from the phone.

## [2026-11-23] Linux runtime setup for device run - status: IN PROGRESS

- **Phase/task:** User approved preparing this Linux environment to run the Django backend and Flutter on Android.
- **Files changed:** `DEVELOPMENT_PROGRESS.md` (this entry only).
- **What is implemented:** Environment probes confirm Ubuntu 24.04, adequate disk space, network access to official SDK sources, and user-level install permissions. Root installation is unavailable without a sudo password; no Android handset appears on the USB bus.
- **Commands/tests run and actual results:**
  - `sudo -n true` -> blocked (password required); will avoid system-wide package changes.
  - `lsusb` -> only internal hub, card reader, webcam, Bluetooth, and mouse; no phone enumerated.
  - `ping -c 1 -W 2 192.168.220.39` -> 1/1 replies (TTL 128; remote host, not confirmed to be the handset).
  - Official Flutter, Android SDK, Python, and Java download endpoints responded successfully.
- **Blockers/assumptions:** Proceed with user-scoped SDK/runtime setup; device will need to be attached or discoverable over a usable network path before `flutter run` can deploy.
- **Next task:** Install user-scoped Python 3.13, Flutter stable, Android SDK/ADB, and a JDK; then validate available Android targets and start both services if reachable.

## [2026-11-25] Optimization dashboard map tile access - status: DONE

- **Phase/task:** Resolve the optimization dashboard tiles blocked by OpenStreetMap's public volunteer tile server.
- **Files changed:** `backend/apps/web/templates/web/optimization.html`, `backend/tests/test_web_dashboard.py`, `README.md`, and this entry.
- **What is implemented:** Replaced the public OSM tile URL with CARTO light raster tiles, retained OpenStreetMap and CARTO attribution, and added a visible status message if basemap tiles fail while preserving route/marker overlays.
- **Commands/tests run and actual results:**
  - `python manage.py test tests.test_web_dashboard.OptimizationMapTests` (from `backend/`) -> **Ran 1 test in 17.653s ... OK, exit 0**; Django system check reported no issues.
  - CARTO sample tile request -> **HTTP 200**.
- **Blockers/assumptions:** The browser needs network access to CARTO's basemap endpoint; real-user tile loading depends on that provider being reachable.
- **Next task:** None for this issue.

## [2026-11-25] Remove map basemap API-key dependency - status: DONE

- **Phase/task:** Correct the dashboard basemap after CARTO tiles prompted the user for an API key.
- **Files changed:** `backend/apps/web/templates/web/optimization.html`, `backend/tests/test_web_dashboard.py`, `README.md`, and this entry.
- **What is implemented:** Replaced CARTO with the no-key OpenStreetMap Germany raster tile endpoint, retained OpenStreetMap attribution, and kept visible tile-error feedback.
- **Commands/tests run and actual results:**
  - `python manage.py test tests.test_web_dashboard.OptimizationMapTests` (from `backend/`) -> **Ran 1 test in 20.338s ... OK, exit 0**; Django system check reported no issues.
  - Sample `tile.openstreetmap.de` tile request -> **HTTP 200 image/png**.
- **Blockers/assumptions:** Tile rendering depends on the viewer being able to reach the no-key tile host; the browser should be refreshed to load the updated template.
- **Next task:** None for this issue.

## [2026-11-25] Beginner ML workflows and user guide - status: DONE

- **Phase/task:** Explain PyroX machine-learning techniques and end-to-end workflows for beginner users and each application role.
- **Files changed:** `docs/ML_WORKFLOWS_FOR_USERS.md` (new), `README.md`, and this entry.
- **What is implemented:** Added a role-by-role guide for citizens, collectors, plant managers, administrators and ML/data maintainers; plain-language coverage of YOLO, OCR, evidence rules, Random Forest, DBSCAN, GNN, PPO/DRL, rules/FAISS, XGBoost, TFT, carbon and credits; readiness/data provenance notes; evaluation glossary; safe training steps and current-integration caveats.
- **Evidence checked:** Read the project brief, AI/ML and dataset guides, implementation source, API permission gates, README model notes and the model adapters. Current local status check returned YOLO `not_configured` (Ultralytics absent), RF `not_trained`, XGBoost `not_configured` (XGBoost dependency absent), and TFT metadata `trained` on synthetic data.
- **Tests/commands:** Documentation-only change; no documentation test runner is configured. `git diff --check -- docs/ML_WORKFLOWS_FOR_USERS.md README.md DEVELOPMENT_PROGRESS.md` -> passed with no whitespace errors.
- **Blockers/assumptions:** Runtime model readiness varies by installation; the guide directs readers to the live model-status endpoint. Current Flutter source has waste reporting but no dedicated classification UI or automatic report-to-classification call.
- **Next task:** None for this documentation request.

## [2026-11-25] Administrator dashboard beginner guide - status: DONE

- **Phase/task:** Explain the requested web dashboard modules and administrator workflows for beginners.
- **Files changed:** `docs/ADMIN_DASHBOARD_BEGINNER_GUIDE.md` (new), `README.md`, and this entry.
- **What is implemented:** Added page-by-page explanations for Collection, Waste reports, Routes, Plants, FAISS Demo, Optimization, Fuel Yield, Forecast & Carbon, Review Queue, Accounts and Credit Rules; includes routes, access levels, step-by-step actions, key terms, provenance/model limitations, and UI-specific caveats.
- **Evidence checked:** Read the corresponding Django URLs, views, templates and service permission guards. Confirmed, among other items, that review queue is a list-only page, Fuel Yield is read-only, credit rules page approves but does not create rules, FAISS demo can create collection requests, and most operational pages are shared with plant managers while Accounts/Credit Rules are administrator-only.
- **Tests/commands:** Documentation-only change; no documentation test runner is configured. `git diff --check -- docs/ADMIN_DASHBOARD_BEGINNER_GUIDE.md README.md DEVELOPMENT_PROGRESS.md` -> passed with no whitespace errors.
- **Blockers/assumptions:** Carbon methodology creation/approval is a separate administrator API workflow and is not a form on the Forecast & Carbon page. The guide describes the checked-in dashboard UI and API permissions, which can vary by deployment configuration.
- **Next task:** None for this documentation request.

## [2026-11-26] Flutter map location selection - status: DONE

- **Phase/task:** Let citizens select their current position or another point on a map in location-enabled Flutter forms.
- **Files changed:** `mobile/lib/core/location/location_picker_dialog.dart` (new), `mobile/lib/features/reports/report_form_screen.dart`, `mobile/lib/features/collection/request_form_screen.dart`, `mobile/pubspec.yaml`, `mobile/test/core/location_picker_dialog_test.dart` (new), `mobile/test/features/reports_flow_test.dart`, `mobile/test/features/collection_flow_test.dart`, and this entry.
- **What is implemented:** Added a shared OpenStreetMap picker with a current-GPS button and tap-to-place marker. Report and collection forms expose map selection only after location consent; users can change a prior selection. Map-selected points carry no fabricated GPS accuracy.
- **Commands/tests:** `flutter test test/core/location_picker_dialog_test.dart test/features/reports_flow_test.dart test/features/collection_flow_test.dart` (from `mobile/`) -> 18 tests passed. `flutter analyze --no-fatal-infos --no-pub` (from `mobile/`) -> exit 0; 36 informational Flutter Material import deprecations under installed Flutter 3.50.0, no errors/warnings. Scoped `git diff --check` -> passed.
- **Blockers/assumptions:** Map tiles use the existing no-key OpenStreetMap Germany tile endpoint and need network access. The current-location option needs device location permission; tapping a map point does not.
- **Next task:** None for this request.


## [2026-11-27] Flutter registration check - status: DONE

- **Phase/task:** Check the Flutter registration flow and run its registration test plus the backend registration tests.
- **Files changed:** `mobile/lib/features/auth/register_screen.dart` (stable field keys), `mobile/test/features/auth_flow_test.dart` (select the registration form fields explicitly), and this entry.
- **What is implemented:** The registration UI and repository send email, password, first name and last name, then sign in and fetch the new user's profile. The widget test previously matched multiple email/password fields because the login screen remains behind the pushed registration route. Added registration field keys and changed the test to target those fields directly.
- **Commands/tests run and actual results:** `myenv/bin/python manage.py test tests.test_auth` -> **18 tests passed**. Flutter 3.50.0 / Dart 3.14.0 copied to `/tmp` because the installed SDK directory is read-only; with `--no-version-check`, `flutter test --no-pub test/features/auth_flow_test.dart --plain-name 'register flow creates the account and signs in'` -> **1 test passed**; `flutter analyze --no-fatal-infos --no-pub` -> **No issues found**. `git diff --check -- mobile/lib/features/auth/register_screen.dart mobile/test/features/auth_flow_test.dart DEVELOPMENT_PROGRESS.md` -> passed.
- **Blockers/assumptions:** The sandbox blocks Flutter test-runner loopback sockets, so the widget test ran with approved socket access. No live user/account was created; backend registration was covered by the automated tests. Flutter CLI reported the SDK's 3.50.0 stable / Dart 3.14.0, differing from the project's pinned target versions.
- **Next task:** None for this request.

## [2026-11-27] Full local run: Flutter citizen/collector + web manager/admin - status: DONE

- **Phase/task:** Run the whole project locally end-to-end and fix the errors found: citizen and collector roles in the Flutter app, plant manager and administrator roles in the Django web dashboard.
- **Files changed:** `backend/tests/test_waste_reports.py` (category expectation updated to 8 incl. `lldpe`), `backend/tests/test_optimization.py` (`ArtifactDirMixin` now also isolates `FAISS_INDEX_DIR`), `mobile/lib/core/config/app_config.dart` (default API base URL now `http://10.0.2.2:8010/`), `mobile/lib/features/collection/route_detail_screen.dart` (`Expanded` around the feasibility label, plus `dart format`), `mobile/test/features/auth_flow_test.dart` (pump frame count 10 -> 40, plus `dart format`), `mobile/pubspec.lock` (from `flutter pub get`), `backend/db.sqlite3` (local demo data/password state only), and this entry.
- **What is implemented/fixed:** Installed the missing Python dependencies (`faiss-cpu`, `scikit-learn`, `torch`, `torch-geometric`, `stable-baselines3`, etc.) so the dashboard/API import path no longer fails; ran migrations and the idempotent demo seeds; reset the four demo account passwords to the documented `DemoPass2026!`; verified API login + `/me/` and role endpoints for all four roles; verified the web dashboard for administrator (all 11 pages) and plant manager (manager pages 200, administrator-only pages 403); built and launched the Flutter app on the physical SM A336E over `adb reverse tcp:8010`; walked citizen (home, reports list/detail, report form, collection list/detail, statistics, plants list/detail, EcoCredits) and collector (home, routes list/detail, report review, collection requests) screens with live backend data; fixed the route-detail `RenderFlex` overflow by making the feasibility text flexible. The full backend run also exposed a test-isolation bug: `PipelineIntegrationTests` rebuilt the FAISS index into the real tracked `backend/artifacts/faiss/` directory (count 35 -> 0); the mixin now points `FAISS_INDEX_DIR` at the temp dir, the tracked artifact was restored, and the affected classes were re-run with the artifact left untouched.
- **Commands/tests run and actual results:**
  - `python -m pip install -r requirements\requirements.txt` -> `Successfully installed ... faiss-cpu-1.16.0 ... scikit-learn-1.9.1 ... torch-2.15.0 ...` (dependency install only).
  - `python manage.py check` -> `System check identified no issues (0 silenced).`
  - `python manage.py migrate --noinput` -> migrations applied; `python manage.py seed_demo` and `seed_faiss_demo` -> completed idempotently.
  - API smoke (PowerShell, real HTTP): login + `/me/` for citizen/collector/manager/admin -> 200 with the expected roles; citizen `/waste-reports/`, `/collection-requests/`, `/analytics/summary/`, `/credits/account/` -> 200; collector `/collection-requests/`, `/routes/`, `/waste-reports/` -> 200; manager `/plants/`, `/analytics/summary/`, `/plants/recommend/` -> 200; admin `/analytics/summary/`, `/system/model-status/` -> 200.
  - Web dashboard in the browser at `http://127.0.0.1:8010/dashboard/`: administrator login -> overview plus all 11 section pages loaded with correct titles and no 500s; plant-manager login -> dashboard pages loaded, `/dashboard/users/` correctly returned 403.
  - `flutter analyze` (from `mobile/`) -> `No issues found!`
  - `flutter test` (from `mobile/`) -> **64 tests passed**.
  - `python manage.py test --verbosity 1` (from `backend/`) -> **Ran 606 tests in 730.460s / OK**.
  - `python manage.py test tests.test_optimization.GnnStageTests tests.test_optimization.DrlTrainingTests tests.test_optimization.PipelineIntegrationTests` -> **Ran 12 tests in 32.399s / OK**; `git status backend/artifacts` -> clean (no artifact modification), `plants_meta.json` still count 35.
  - Device smoke: `flutter run -d RZCT402G2WT --dart-define=API_BASE_URL=http://127.0.0.1:8010` -> app installed/launched; citizen and collector walkthroughs rendered real API data; after the fix the run log contains no `EXCEPTION`, `RenderFlex` or `overflowed` entries.
- **Blockers/assumptions:** SQLite (`backend/db.sqlite3`) is the active database because `.env` does not set `DATABASE_ENGINE`; PostgreSQL remains available by configuration. The device reaches the host through `adb reverse tcp:8010 tcp:8010` and the explicit `--dart-define` URL; production must use HTTPS. The route detail still reports the honestly-labelled nearest-neighbour baseline (e.g. 16774.5 km on the seeded demo route), not a real road route. The unrelated unstaged `.env.example` deletion present in the working tree was left untouched.
- **Next task:** None for this request.

## [2026-11-27] Collector route map on OpenStreetMap (flutter_map) - status: DONE

- **Phase/task:** Show collector routes on a real map in the Flutter app using `flutter_map` + OpenStreetMap, with no Google Maps API key.
- **Files changed:** `mobile/lib/features/collection/route_detail_screen.dart` (the `CustomPaint` schematic is replaced by a `FlutterMap` with an OSM `TileLayer`, numbered stop markers in visit order, a `Polyline` through the stored coordinates, a fitted camera, OSM attribution, an honest straight-segment caption, origin handling and a no-coordinate empty state; stat values scale down instead of wrapping), `mobile/test/features/collection_flow_test.dart` (map assertions, a no-coordinate honesty test, and a scroll helper that drags below the map so the map pan gesture does not swallow it), `mobile/android/app/src/main/AndroidManifest.xml` (`INTERNET` permission in every build type), and this entry.
- **What is implemented:** The collector route detail now opens on a real OpenStreetMap background with numbered circular markers for every stop that has stored coordinates (red when the time window is missed), a polyline in visit order, a camera fitted to the stored coordinates, OpenStreetMap attribution, and a caption that says the line is straight segments between stored coordinates -- not a road route. A recorded origin is pinned only when it is near the stops and not already one of them; the seeded routes record the first stop as the origin, so the map says "Recorded start point is at stop 1" instead of drawing a duplicate pin. Stops without coordinates are skipped and counted, and a route with no coordinates shows an honest placeholder instead of invented points. Route #1 remains a world-scale view because its stored stops really are in Mexico and India; no coordinates were invented.
- **Evidence checked:** Real collector API data: route #1 has 2 stops, 16,774.5 km, origin at stop 1 (Mexico -> Kerala); route #2 has 20 stops, 105.1 km, origin at stop 1 (Kerala). On the SM A336E, route #2 rendered OSM tiles with markers 1-20, the polyline and the origin note; route #1 rendered the world view with markers 1-2 and the honest caption. The run log contained no `EXCEPTION`, `RenderFlex` or `overflowed` entries.
- **Commands/tests run and actual results:**
  - `dart format lib\features\collection\route_detail_screen.dart test\features\collection_flow_test.dart` -> formatted.
  - `flutter analyze --no-pub` -> **No issues found!**
  - `flutter test --no-pub` -> **65 tests passed** (64 before this change plus the new no-coordinate map test).
  - `flutter run -d RZCT402G2WT --dart-define=API_BASE_URL=http://127.0.0.1:8010` -> built/installed the debug APK; collector Routes -> Route #1 and Route #2 both rendered the map with no runtime exceptions.
  - `git -c core.whitespace=cr-at-eol diff --check` -> clean. Plain `git diff --check` only reports the committed CRLF line endings of `AndroidManifest.xml` (the file is stored with CRLF in the index); there are no real trailing spaces.
- **Blockers/assumptions:** OSM tiles need network access and attribution (both present); the public OSM tile service is suitable for development/demo but production should self-host or use a proper tile provider. The polyline is straight segments, not road geometry; real road routing would need a routing engine (OSRM/Valhalla or a keyed service). The map is not cached for offline use. The route #1 distance/time remain the honestly-labelled nearest-neighbour baseline from the seeded data.
- **Next task:** Optional: add an "Open in Google Maps" handoff via `url_launcher` for turn-by-turn navigation, and/or a routing engine for real road geometry.

## [2026-11-30] Photo-driven plastic identification in the report form - status: DONE (device smoke BLOCKED)

- **Phase/task:** Identify the plastic type from a captured or selected report photo with the shipped YOLO11 weights and auto-select the matching waste category in Flutter.
- **Files changed:** `backend/ai/decision.py`, `backend/ai/yolo_adapter.py`, `backend/requirements/requirements.txt`, `backend/tests/test_decision_engine.py`, `backend/tests/test_ai_adapter.py`, `mobile/lib/features/reports/classification_models.dart` (new), `mobile/lib/features/reports/report_form_screen.dart`, `mobile/lib/features/reports/reports_repository.dart`, `mobile/test/features/reports_flow_test.dart`, `ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md` (new), `docs/DECISIONS.md` (D-026), `docs/ML_WORKFLOWS_FOR_USERS.md`, `ml/requirements.txt`, `CHANGELOG.md`, and this entry.
- **What is implemented:**
  - The report form sends every captured or selected photo to `POST /api/v1/classifications/`, shows a loading state, the detector labels/confidence, OCR text/resin code, evidence status and model version, and offers retry after a failure.
  - The matching seeded category is pre-selected only when `is_unknown=false` and the evidence is `consistent` or `incomplete`; low-confidence, conflicting, unavailable and no-detection results are shown honestly with manual override (and an explicit "Use suggested category" action for a non-auto result). A classification failure never blocks submitting the report.
  - The decision engine normalizes the shipped detector's numbered labels (`1-PET` ... `7-OTHER`) to resin codes, treats `OTHER` as broad plastic that cannot corroborate a specific polymer, adds visual-vs-OCR and visual-vs-declared conflicts, and no longer treats a hardcoded class id as "non-plastic".
  - The YOLO adapter derives `model_version` from the actual weights SHA-256 (`best.pt@42425d04ea02`) instead of the stale metadata; `ultralytics`, `torchvision` and `easyocr` are pinned as backend runtime dependencies.
  - Phone-width fixes in the report form: long camera filenames ellipsize and dropdowns use `isExpanded` so a 384 dp layout does not overflow.
- **Commands/tests run and actual results:**
  - `python manage.py test tests.test_decision_engine tests.test_ai_adapter` (from `backend/`) -> **Ran 61 tests ... OK** (targeted run before the final full suite).
  - `python manage.py test --verbosity 1` (from `backend/`) -> **Ran 614 tests in 776.784s ... OK, exit 0** (606 tests before this change).
  - `flutter analyze` (from `mobile/`) -> **No issues found!**
  - `flutter test test\features\reports_flow_test.dart` (from `mobile/`) -> **12 tests passed**, including auto-selection, low-confidence suggestion, failure-does-not-block and the phone-width regression.
  - `flutter test` (from `mobile/`) -> **69 tests passed** (65 before this change).
  - Live API after restart: clear PET photo -> **201**, `predicted_category=PET`, `visual_polymer_code=PET`, `is_unknown=false`, `model_version=yolo=best.pt@42425d04ea02|ocr=easyocr==1.7.2`; borderline PP photo -> **201**, `predicted_category=PP`, `visual_polymer_code=PP`, `is_unknown=true`, `unknown_reason=low_confidence`, `needs_human_review=true`.
  - `git -c core.whitespace=cr-at-eol diff --check` -> clean.
- **Blockers/assumptions:** Physical-device smoke is **BLOCKED**: `adb devices -l` reports no devices after the SM A336E disconnected following the APK install, so photo -> analysis -> auto-selected category -> submit is not verified on hardware. The shipped weights are a real seven-class polymer detector, but `run_metadata.json` and the checked-in `data.yaml` still describe the earlier two-class run, so the weights cannot be reproduced as-is (see `ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md`). No training data exists for LLDPE, so the detector cannot output it, and backend OCR/declared-resin matching does not currently include LLDPE. Predictions are model estimates, not laboratory identification.
- **Next task:** Reconnect the phone, run `adb reverse tcp:8010 tcp:8010`, launch with `--dart-define=API_BASE_URL=http://127.0.0.1:8010`, and verify photo -> analysis -> auto-selected category -> submit with no overflow; later, build a reviewed seven-class polymer dataset (including LLDPE if required) and retrain.

## [2026-11-30] Backend YOLO `best.pt` loading + OCR-independent detection - status: DONE (device UI smoke not run)

- **Phase/task:** Load the user's trained seven-class YOLO11 weights from `backend/ml/artefacts/models/best.pt`, run real inference on uploaded photos, expose detector availability separately from optional OCR, and fix the Flutter report-form status/result UI.
- **Root causes fixed:**
  - The backend default still pointed at the repo-level training artifact (`ml/artifacts/yolo11n_baseline/weights/best.pt`), and relative paths were resolved against the repo root, so the weights the user placed under `backend/ml/artefacts/models/` were never read.
  - `run_classification()` constructed a new `YoloDetector` (and OCR adapter) for every upload, so the Ultralytics model was not cached per process.
  - Detector load failures were not distinguished from a missing file and the actual exception was not surfaced; the Flutter message treated "YOLO not ready" and "OCR not configured" as one condition.
  - `OCR_ENABLED` existed in `.env` but was never read by the backend.
- **Files changed:** `backend/ai/yolo_adapter.py`, `backend/ai/ocr_adapter.py`, `backend/apps/classification/services.py`, `backend/apps/classification/serializers.py`, `backend/apps/classification/management/commands/check_yolo.py` (new), `backend/apps/predictions/services.py`, `backend/config/settings.py`, `.env`, `.gitignore`, `backend/ml/artefacts/models/README.md` (new), `backend/tests/test_ai_adapter.py`, `backend/tests/test_ocr_adapter.py`, `backend/tests/test_classification_api.py`, `backend/tests/test_predictions.py`, `mobile/lib/features/reports/classification_models.dart`, `mobile/lib/features/reports/report_form_screen.dart`, `mobile/test/features/reports_flow_test.dart`, `docs/DECISIONS.md` (D-027), `docs/ML_WORKFLOWS_FOR_USERS.md`, `ml/README.md`, `README.md`, `CHANGELOG.md`, and this entry.
- **What is implemented:**
  - Default `YOLO_WEIGHTS_PATH=BASE_DIR/ml/artefacts/models/best.pt`; `YOLO_FALLBACK_WEIGHTS_PATH=.../last.pt` is used only when `best.pt` is missing. Relative paths resolve against `backend/`; an absolute path is used as-is. The legacy repo-root path is accepted only when the backend-root file does not exist.
  - One `YoloDetector` per process (`lru_cache` keyed by path/confidence/fallback); the Ultralytics `YOLO` object is loaded lazily once behind an `RLock` and reused. Load and inference exceptions are logged with the real type/message and reported as `error` with that detail.
  - The actual class map is read from the model: zero-based `0..6` -> `1-PET`, `2-HDPE`, `3-PVC`, `4-LDPE`, `5-PP`, `6-PS`, `7-OTHER`. No class numbering is assumed in application code.
  - OCR is independent: `OCR_ENABLED=false` or missing easyocr reports OCR `not_configured`; OCR crashes are caught and the YOLO decision still persists. No OCR text is fabricated.
  - The API keeps its existing fields and adds derived read-only fields: `detection_available`, `ocr_available`, `detection_model`, `detection_confidence`, `yolo_detail`, `ocr_detail`. Adapter details are stored in the existing `decision` JSON (no migration/schema change). `/system/model-status/` reports YOLO with its real weights name/version plus a separate optional OCR row.
  - Flutter shows "AI plastic detection available · best.pt", the predicted polymer and raw confidence; OCR unavailable is a separate visual-only note. The detector-unavailable warning includes the server detail and leaves manual category selection available. The "model prediction, not laboratory identification" warning is unchanged.
- **Commands/tests run and actual results:**
  - `python manage.py check_yolo --json` -> `ready`, `best.pt@42425d04ea02`, classes `{0:1-PET ... 6:7-OTHER}`, dependencies ultralytics/torch/PIL/easyocr all true.
  - `python manage.py check_yolo --image media/reports/1/f97da3cccca94c8fb19359a831051e85.jpg --json` -> real inference, `5-PP` confidence `0.656403`, class id `4` (zero-based), exit 0.
  - Real pipeline with `override_settings(OCR_ENABLED=False)` on the same photo (DB transaction rolled back, stored file deleted) -> YOLO `ready`, OCR `not_configured`, `detection_available=true`, `ocr_available=false`, predicted `PP`, model `best.pt@42425d04ea02`.
  - `YOLO_WEIGHTS_PATH`/fallback pointed at missing files -> `check_yolo` status `not_trained` with both paths in the detail, exit 1. A corrupt `.pt` -> status `error` with the real `TypeError`/`UnpicklingError` detail, exit 1.
  - Fresh `runserver 127.0.0.1:8010 --noreload` + real HTTP register/login/upload -> 201, `yolo_status=ready`, `detection_available=true`, `detection_model=best.pt`, `detection_confidence=0.656403`, `predicted_category=PP`, `decision.yolo_model=best.pt@42425d04ea02`. OCR was also ready in this environment (`8 line(s)`), confirming the two statuses are independent. Smoke user and stored image were deleted afterwards.
  - `python manage.py test -v 1` (from `backend/`) -> **Ran 622 tests in 656.981s / OK** (614 before this change).
  - `flutter analyze` (from `mobile/`) -> **No issues found!**
  - `flutter test` (from `mobile/`) -> **71 tests passed**, including the new OCR-unavailable and detector-failure report-form tests.
- **Blockers/assumptions/notes:** Physical-device UI smoke was not run in this session (`adb devices -l` now lists the SM A336E, but no automated photo-picker flow was driven); widget tests cover the UI paths. The deployed `backend/ml/artefacts/models/best.pt` is a copy of the existing real seven-class weights (SHA-256 `42425d04ea02…`), not the COCO `yolo11n.pt`; local `.pt` files are git-ignored. Predictions remain model estimates, not laboratory identification. The smoke test touched `backend/db.sqlite3` even though its job/user rows were removed.
- **Next task:** Optional physical-device walkthrough: `adb reverse tcp:8010 tcp:8010`, run the app with `--dart-define=API_BASE_URL=http://127.0.0.1:8010`, capture/select a photo and confirm the shown category/confidence, then submit.
