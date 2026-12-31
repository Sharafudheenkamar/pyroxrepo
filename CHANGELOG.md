# Changelog

All notable project changes will be recorded here.

## \[Unreleased\]

### Added

-   Initial PyroX project planning and OpenCode development kit.
-   Architecture, AI/ML, database/API, testing, deployment and dataset
    documentation.
-   Development progress tracker.
-   Phase 0 workspace initialization: `AGENTS.md`, `.gitignore`,
    `.env.example`, `docker-compose.yml`, root README rewrite,
    `docs/IMPLEMENTATION_CHECKLIST.md`, repository skeleton
    (`backend/`, `mobile/`, `ml/`, `infra/`).
-   Decision log entries D-008..D-012 (repo structure, database
    strategy, Flutter state management, token strategy, background
    tasks).

## \[2026-11-30\] Backend YOLO loading from `backend/ml/artefacts/models/`

### Added

-   `python manage.py check_yolo [--image photo.jpg] [--json]` diagnostic:
    resolved weights path, file readability, Ultralytics/torch/PIL/EasyOCR
    availability, real class map, optional inference and a non-zero exit
    when the detector is unusable.
-   Derived classification API fields `detection_available`,
    `ocr_available`, `detection_model`, `detection_confidence`,
    `yolo_detail` and `ocr_detail`; `/api/v1/system/model-status/` now
    reports the real YOLO weights name/version and OCR as a separate
    optional model row.
-   `backend/ml/artefacts/models/README.md`; local weights in that
    directory are git-ignored.

### Changed

-   Default `YOLO_WEIGHTS_PATH` is now
    `BASE_DIR/ml/artefacts/models/best.pt` (resolved against the backend
    root). `YOLO_FALLBACK_WEIGHTS_PATH` points at `last.pt`, used only
    when `best.pt` is missing.
-   The classification service caches one detector per process instead
    of constructing a new `YoloDetector` for every upload; the adapter
    loads the Ultralytics model once behind a lock, logs the real
    exception on load/inference failure and reports `error` with that
    detail.
-   `OCR_ENABLED` is now a real setting. Disabling OCR or lacking
    easyocr reports OCR `not_configured` while YOLO detection continues;
    OCR crashes are isolated from detection.
-   Flutter shows "AI plastic detection available" with the weights file
    name, the predicted polymer and raw confidence, and a separate
    OCR-unavailable note. The detector-unavailable warning (with the
    server's error detail) appears only when YOLO genuinely fails;
    manual category selection and the "model prediction, not laboratory
    identification" warning remain.

### Fixed

-   A trained `best.pt` in `backend/ml/artefacts/models/` is no longer
    reported as unavailable because the backend looked at a different
    repo-level path or because OCR was not configured.

## \[2026-11-30\] Automatic photo classification in the report form

### Added

-   Flutter report form now sends a captured or selected photo to
    `POST /api/v1/classifications/`, shows the detector/OCR evidence and
    pre-selects the matching waste category only when the backend
    decision is not unknown.
-   Typed classification models and `ReportsRepository.classifyImage()`
    in the mobile app; low-confidence, conflicting and unavailable
    results show an explicit message with retry and manual override.
-   Narrow-phone regression test for long camera filenames and expanded
    dropdowns in the report form.

### Changed

-   `backend/ai/decision.py` normalizes the shipped detector's numbered
    polymer labels (`1-PET` ... `7-OTHER`) to resin codes, applies
    visual-vs-OCR/declared conflict rules and no longer treats a
    hardcoded object class as non-plastic.
-   `backend/ai/yolo_adapter.py` derives `model_version` from the actual
    weights file SHA-256 (`best.pt@42425d04ea02`) instead of stale
    metadata.
-   `ultralytics`, `easyocr` and `torchvision` pinned as backend runtime
    dependencies; YOLO now reports `ready` and real inference is
    verified on dataset photos.
-   Documented the stale `run_metadata.json` and the real seven-class
    weights in `ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md`,
    `docs/DECISIONS.md` (D-026) and
    `docs/ML_WORKFLOWS_FOR_USERS.md`.

## \[2026-11-14\] Phase 11 -- Hardening and deployment

### Added

-   `backend/tests/test_e2e_flows.py` -- end-to-end API journey tests:
    citizen reporting (register with a spoofed `role` -> login ->
    report with real image upload -> history -> **honest classification
    status with empty detections when the model is not ready**),
    collection lifecycle (create consented request -> detail -> cancel
    -> events timeline), plant recommendation (admin creates plant +
    explicit accept/reject materials + provenance snapshot -> citizen
    gets `rules-filter-ranker-v1` results with reason codes,
    `faiss: used=false` and excluded plants), EcoCredit flow (rule ->
    admin approve -> rule-derived posting -> citizen balance `10.0000`
    and ledger with `provenance: rule_derived`), forecast + carbon
    (manager baseline forecast over the real series -> admin approves
    methodology -> citizen estimate **20 kg x 1.2 = 24.0000 kg CO2e**
    with factor/source), and anonymous denial over 14 GET + 6 POST
    endpoints (all **401**).
-   `backend/tests/test_security.py` -- security regression guards:
    `IdorTests` (cross-user report/collection detail -> **404**, no
    foreign ids in lists, credit ledger/account always scoped to the
    requester), `MassAssignmentTests` (register ignores
    `role`/`is_superuser`/`is_staff` -> created as citizen;
    `PATCH /me/` cannot change role), `UploadAbuseTests` (oversized
    valid PNG and non-image payload both -> **400
    `validation_error`**), `HostHeaderTests` (DEBUG=False: unknown
    host -> **400**, configured host -> 200), `RateLimitTests` (anon
    2/min on the real `LoginView` -> third login **429** with
    `code: throttled`; throttle cache cleared around the test since
    the test runner deliberately clears DRF's default throttle
    classes).
-   `docs/HARDENING.md` -- the full security/performance/operations
    review, with each finding mapped to its regression test, the
    performance-index table, the deployment posture and an honest
    "known limitations" list (local-cache throttling needs Redis for
    global limits; no WAF; no dependency scanning; Docker unverified).
-   Performance indexes (migrations `waste/0003`,
    `predictions/0003`, `credits/0002`): `WasteReport(-created_at)`
    (list + analytics date-range scans), `Forecast(-generated_at)`
    (list ordering), `EcoCreditTransaction(account, -created_at)`
    (ledger: filter by account, newest first). Existing indexes
    verified on classification jobs, collection status, user email and
    FK columns.
-   `backend/Dockerfile` -- python:3.13-slim image, requirements
    install, migrations then **gunicorn** (added
    `gunicorn==27.0.1` to `backend/requirements/requirements.txt`;
    `runserver` is dev-only).
-   `docker-compose.yml` -- new `web` service (build context repo
    root, dockerfile `backend/Dockerfile`; env names verified against
    `config/settings.py` -- `POSTGRES_*`, `DJANGO_*`; refuses to start
    without `DJANGO_SECRET_KEY`; `depends_on` db with healthcheck;
    `MEDIA_ROOT=/app/media` for the container path). `.env.example`
    documents `THROTTLE_ANON_RATE`/`THROTTLE_USER_RATE`.
-   `docs/DEPLOYMENT_GUIDE.md` extensions: **Docker deployment**
    section (with verification status BLOCKED -- no Docker on the dev
    machine), **Backup and restore** section with a drill actually run
    against the dev cluster, and **Monitoring and logging** (health/
    readiness probes, console-only logs with the no-secrets guarantee,
    what to alert on, provenance columns for incident review,
    env-tunable rate limits).
-   `manage.py seed_demo` (`apps/accounts/management/commands/`) --
    idempotent honest demo dataset: 4 demo users, 3 waste reports, 1
    collection request (user-entered estimate), 1 plant with explicit
    material decisions + provenance capacity snapshot, approved credit
    rule + one rule-derived posting (unique `idempotency_key`), a
    baseline forecast over the REAL report series (or honest
    `insufficient_data`), and an approved demo-labelled carbon
    methodology (one-active invariant preserved). **Creates no
    synthetic classification/prediction/fuel rows** -- model statuses
    stay honestly `not_trained`.
-   `docs/DEMO_GUIDE.md` -- seed instructions, API tour
    (including deliberately showing role spoofing being ignored and
    honest model statuses), physical-device walkthrough, honesty
    talking points and reset/cleanup steps.

### Verified

-   `python manage.py test` -> **396 tests OK (exit 0)** (380 existing
    + 16 new end-to-end/security tests); `manage.py check` -> no
    issues; `migrate` OK (3 new index migrations applied).
-   `python -m unittest discover -s ml/tests` -> **72 tests OK**;
    `flutter analyze` -> **No issues found**; `flutter test` ->
    **53 tests OK**.
-   **Backup/restore drill (run, exit 0 each step):** `pg_dump -Fc`
    (146,068 bytes) -> `createdb pyrox_restore_test` -> `pg_restore`
    -> row counts matched the source (7 users, 1 waste report, 1
    credit transaction, 2 forecasts) -> `dropdb`; the live database
    was not modified.
-   **Seed idempotency:** `seed_demo` run 3 times -- run 1 created
    (users=4, reports=3, plants=1, rules=1, methodologies=1), runs
    2-3 all zeros; verified citizen balance exactly `12.5000` with
    exactly 1 ledger row (no double-credit).
-   **Live check** on 127.0.0.1:8010 with seeded data: health ok,
    demo login ok, `GET /credits/account/` -> `12.5000`,
    `GET /predictions/` -> `fuel_yield: not_trained` (provenance
    null), `waste_reports_per_day: baseline_available`
    (`rule_derived`), `carbon_savings: configured` (demo source
    shown), 3 plants served.
-   **BLOCKED (not PASS):** Docker image build/run -- Docker not
    installed on this machine (config written, following documented
    conventions, but never claimed as tested). Physical-device smoke
    -- `adb devices` lists no attached device this session; no
    emulator substitution.

## \[2026-11-14\] Phase 10 -- Fuel, EcoCredits and forecasting

### Added

-   `apps/credits/` (migrations `0001_initial` + field alter applied):
    `EcoCreditRule` -- versioned (name+version unique), explicit
    formula where **only `factor_x_quantity_v1`
    (`credits = factor * quantity_kg`) is executable**, configurable
    positive factor with quantity unit and optional category scope,
    **inactive until an administrator approves it**
    (`POST /credits/rules/{id}/approve/` stamps `approved_by`/
    `approved_at` and supersedes other active versions of the same
    name); `EcoCreditAccount` (one per user, balance derived from the
    ledger); `EcoCreditTransaction` -- **immutable** (`save()`/`delete()`
    raise), unique `idempotency_key` (retries return the original row
    and can never double-credit), signed amounts with per-type sign
    rules, `balance_after` audit column, provenance
    `rule_derived`/`manual_admin`, negative-balance refusal.
-   Credit APIs: `GET /api/v1/credits/account/` (own balance, lazily
    created), `GET /credits/transactions/` (own ledger, newest first),
    `GET/POST /credits/rules/` (POST = administrator only; serves the
    next version, always created inactive), `POST
    /credits/rules/{id}/approve/` (administrator),
    `POST /credits/transactions/create/` (administrator; either
    `rule_id` + `quantity_kg` where the amount is computed SERVER-SIDE
    from the approved rule -- a client-supplied `amount` is ignored --
    with provenance `rule_derived`, or an explicit `amount` +
    `transaction_type` manual posting with provenance `manual_admin`;
    `idempotency_key` required; a retry returns HTTP 200 with the
    original row).
-   `ai/xgb_adapter.py` -- `XGBFuelAdapter`: status-only honest gate
    (`ready`/`not_trained`/`insufficient_data` when the artifact
    records fewer than `XGB_MIN_TRAINING_ROWS` (=100) training rows/
    `not_configured`), serving recorded units, assumptions and data
    requirements with every status. **No rule-based fallback for
    fuel**: `predict()` returns `value: None` unless a trained,
    reviewed artifact genuinely loads -- an absent model reports its
    status, never a number.
-   `ai/forecasting.py` -- `assess_series()` (observation count vs
    `FORECAST_MIN_DAYS`=14, missing calendar days, cleanliness),
    `baseline_forecast()` (documented last-value naive
    `baseline-naive-v1`, explicitly labelled `rule_derived` with
    assumptions stating "NOT an ML model"; refuses with `values: []`
    over an insufficient series), `tft_status()` (always
    `not_trained` until a reviewed dataset exists).
-   `apps/predictions/` (migrations `0001_initial` + field alter
    applied): `Forecast` -- stores target, frequency, horizon,
    status, **methodology + methodology_version + provenance**, the
    full series `assessment`, assumptions, TFT status and values;
    `clean()` forbids values on `insufficient_data` rows and requires
    them on `baseline` rows. `CarbonMethodology` -- requires baseline,
    boundaries, emission factor (>=0), `factor_source` and geography;
    starts inactive; administrator approval activates exactly one at a
    time.
-   Prediction APIs: `GET /api/v1/predictions/` (honest readiness of
    fuel/baseline-forecast/carbon with data requirements),
    `GET /system/model-status/` (real adapter states for yolo, rf,
    xgb, tft), `GET/POST /predictions/forecasts/` (POST =
    administrator|plant_manager over REAL persisted `WasteReport`
    daily counts; `unsupported_target` 400), `GET/POST
    /carbon/methodologies/` (POST admin), `POST
    /carbon/methodologies/{id}/approve/` (admin), `POST
    /carbon/estimates/` -- computes `kg_co2e = weight_kg *
    emission_factor_kg_co2e_per_kg` ONLY against the active approved
    methodology and otherwise **refuses with
    `methodology_not_configured`**; the response carries the full
    provenance chain (baseline, boundaries, factor, source/version,
    geography, approver) with the number.
-   Settings: `XGB_ARTIFACT_DIR`, `XGB_MIN_TRAINING_ROWS`,
    `FORECAST_MIN_DAYS`, `FORECAST_BASELINE_VERSION`.
-   Flutter `mobile/lib/features/credits/` -- `/credits` screen
    showing the served balance, the own-ledger transactions with
    provenance labels (`Rule-derived` / `Manual (administrator)`) and
    the explicit credit formula with approval state; route `/credits`
    + home-screen `EcoCredits` entry; `credits_flow_test.dart` (4
    flows). Read-only: admin postings/approvals stay backend-enforced
    operations.

### Verified

-   `python manage.py test` -> **380 tests OK (exit 0)** (329 existing
    + 51 new: `tests/test_credits.py` 26 -- model invariants
    (positive factor, executable formula only, name+version unique,
    version increments per name, approval supersedes same name),
    computation (`factor * quantity`, inactive-rule refusal,
    non-positive/non-numeric quantity), ledger immutability (update +
    delete raise), idempotency (retry returns original, never
    double-credits; missing key refused; negative balance refused;
    per-type sign rules), API (anonymous 401, own-scoped account +
    ledger, citizen 403 on rule/post, versioned inactive rule
    creation, zero-factor 400, approve gating, server-side amount
    computation ignoring client `amount`, inactive-rule 400, manual
    provenance, over-revoke 400 `negative_balance`, unknown user 404);
    `tests/test_predictions.py` 25 -- forecasting helpers (short
    series, missing-day counting, baseline refusal, honest labelling,
    TFT never ready, horizon bounds), model invariants (insufficient
    forbids values / baseline requires them), forecast runs (zero-
    filled real series honest baseline, short window stores no
    values, unsupported target), API (401s, honest `/predictions/`
    statuses, four-model `/system/model-status/`, 403/400 gates,
    stored-forecast list), carbon (refusal without methodology at
    model + API level, full lifecycle with supersede, negative weight
    400, citizen 403).
-   `python -m unittest discover -s ml/tests` -> **72 tests OK**;
    `manage.py check` -> no issues; `migrate` applied cleanly
    (collection 0002 field alter + predictions 0002 recorded here).
-   `flutter analyze` -> **No issues found**; `flutter test` ->
    **53 tests OK** (49 existing + 4 new credit flows).
-   Live smoke on 127.0.0.1:8010 -- **68/68 checks PASS**
    (`phase10_smoke.ps1`): 3 logins; citizen account/ledger 200 and
    scoped; citizen rule create/post **403**; admin rule 201 (inactive
    v1, explicit `credits = factor * quantity_kg`), second version 2,
    approve 200 with `approved_by`/`approved_at`; rule-derived post
    **201** with amount **30.0000 computed server-side (client
    `amount: 999` ignored)**, `provenance: rule_derived`,
    `balance_after: 30.0000`; idempotent retry **200 same row, balance
    unchanged**; inactive rule **400 `rule_not_active`**; over-revoke
    **400 `negative_balance`**; citizen ledger contains the row,
    other user's ledger does not; predictions: fuel `not_trained`
    with no provenance/units, carbon `methodology_not_configured`;
    model-status reports yolo/rf/xgb/tft with xgb+tft `not_trained`;
    forecast gates citizen **403** + `unsupported_target` **400**;
    7-day window stored `insufficient_data` with **zero values**;
    30-day window stored `baseline-naive-v1` `rule_derived` with 7
    points, TFT `not_trained`, "NOT an ML model" assumptions; carbon
    lifecycle: citizen create/approve **403**, estimate refused before
    approval **400 `methodology_not_configured`**, admin approve 200
    (supersede active), estimate **200** 10kg -> **15.0000 kg CO2e**
    carrying factor/source/geography/baseline/approver, negative
    weight **400**; `/predictions/` then reports carbon `configured`;
    anonymous **401** on predictions/account/forecasts.
-   Physical-device smoke: **BLOCKED (deferred, not PASS)** --
    `RZCT402G2WT` off USB all session; no emulator substitution.
    Re-run `adb reverse tcp:8010 tcp:8010` + install when re-plugged.

## \[2026-11-14\] Phase 9 -- Plant management and recommendations

### Added

-   `apps/plants/` (migration `0001_initial`): `Plant` (name, decimal
    lat/lng with range validators, address/contact,
    `operating_status` active/maintenance/paused/closed, nameplate
    `daily_capacity_kg` explicitly documented as a reference figure,
    free-text `receiving_constraints`), `PlantAcceptedMaterial`
    (explicit accept/reject decision per `WasteCategory`, unique per
    plant+category; **no row = unspecified = never assumed**),
    `CapacitySnapshot` (`save()` runs `full_clean()` so
    `available_kg > total_kg` raises `exceeds_total`; provenance
    `measured`/`user_entered`/`rule_derived`, `recorded_by`
    attribution, snapshot date + note).
-   Plant APIs: `GET/POST /api/v1/plants/` (optional
    `operating_status` / `material` filters), `GET/PATCH/PUT/DELETE
    /plants/{id}/` (writes **administrator only**, 403 otherwise),
    `GET/PUT /plants/{id}/materials/` (replace-all semantics;
    duplicate category 400 `duplicate_category`; unknown category
    400), `GET/POST /plants/{id}/capacity-snapshots/` (history any
    authenticated user; write administrator|plant_manager).
-   Explainable recommendation -- `apps/plants/services.py` method
    `rules-filter-ranker-v1`: filter BEFORE rank (operating status ->
    explicit material compatibility -> availability from the LATEST
    capacity snapshot covering the requested weight), then haversine
    distance over survivors **only when an origin was supplied**;
    without an origin results are name-ordered with `distance_km:
    null` and a `ranking` string that says "not distance-ranked" (no
    distance is ever invented). Every response serves `method`,
    the 4 `stages`, ranked `results` and `excluded` rows with
    machine-readable `{code, message}` reasons
    (`operating_status`, `material_unspecified`, `material_rejected`,
    `capacity_unknown`, `capacity_full`, `insufficient_capacity`,
    `plant_active`, `material_accepted`, `capacity_available`,
    `distance`) and counts.
-   FAISS assessment served with every recommendation:
    `faiss: {used: false, reason}` -- no embedding corpus or vector
    index exists for plant/material profiles and a transparent
    filter + haversine rank answers this lookup directly (decision
    **D-018**; FAISS is not claimed as necessary for nearest-
    neighbour lookup).
-   Flutter `mobile/lib/features/plants/` -- `/plants` list (status +
    honest availability labels, admin-only create FAB),
    `/plants/:id` detail (explicit material rows, capacity latest +
    provenance + snapshot history, record-capacity dialog for
    administrator/plant_manager), `/plants/new` + `/plants/:id/edit`
    form with a **tri-state material editor** (Accept / Reject / Unset
    -- Unset omits the row so compatibility stays unspecified),
    `/plants/recommend` screen (material + optional GPS origin +
    weight; renders served reasons, exclusions and the honest method/
    FAISS metadata -- no ranking computed client-side); home-screen
    `Plants` entry; `ApiClient.put()` added.

### Verified

-   `python manage.py test` -> **329 tests OK (exit 0)** (282 existing
    + 47 new in `tests/test_plants.py`: model invariants
    (latest-snapshot ordering, `exceeds_total`, unique material row,
    `is_open`), role matrix (admin CRUD, citizen/manager 403, 401
    anonymous), replace-all materials + duplicate/unknown 400s,
    snapshot roles/provenance/invariants, recommend validation 400
    contract, filter behaviour (unspecified/rejected/unknown-full/
    short/closed exclusions with exact reason codes), distance
    ranking vs null-without-origin, provenance in the capacity
    payload, haversine helper great-circle checks).
-   `python -m unittest discover -s ml/tests` -> **72 tests OK**;
    `manage.py check` -> no issues; `migrate` applied cleanly.
-   `flutter analyze` -> **No issues found**; `flutter test` ->
    **49 tests OK** (42 existing + 7 new plant flows: admin list with
    honest availability labels, citizen no-FAB, empty state,
    error + Retry recovery, detail materials/capacity provenance/
    history, recommend query assertions + served reasons/exclusions/
    FAISS note, admin create POST payload).
-   Live smoke on 127.0.0.1:8010 -- **59/59 checks PASS**
    (`phase9_smoke.ps1`): 3 logins (citizen/plant_manager/
    administrator), citizen+manager create **403**, admin create/
    patch **201/200**, replace-all materials (accept+reject rows),
    duplicate category **400**, citizen materials PUT **403**,
    snapshot manager **201** (provenance `measured`, recorder
    attributed) + citizen **403** + `available>total` **400**
    `exceeds_total`, recommend validation **400s** (`required`/
    `unknown`/`origin_pair_required`/`invalid`), pet plant recommended
    with distance + acceptance/capacity reasons, hdpe rejection
    excluded (`material_rejected`), no-snapshot plant excluded
    (`capacity_unknown`), closed plant excluded despite accepting the
    material (`operating_status`), FAISS `used:false` + D-018 reason,
    no origin -> null distances + "not distance-ranked", status/
    material list filters, citizen delete **403** / admin delete
    **204** / deleted detail **404**.
-   Physical-device smoke: **BLOCKED (deferred, not PASS)** --
    `RZCT402G2WT` off USB all session; no emulator substitution.
    Re-run `adb reverse tcp:8010 tcp:8010` + install when re-plugged.

### Fixed

-   `PlantFormScreen` no longer nests a second `Scaffold` around the
    form scaffold (would have rendered two app bars in create/edit
    mode); the error/loading branches build their own app-bar
    scaffolds directly.

## \[2026-11-13\] Phase 8 -- Collection and route planning

### Added

-   `apps/collection/` (migration `0001_initial`): consent-gated
    `CollectionRequest` (coordinates only persist with
    `location_consent`; `estimated_weight_provenance` on every
    estimate), immutable `StatusEvent` timeline, append-only
    `Assignment` (partial unique one-active-per-request), `Vehicle`,
    `ClusteringRun` + `Batch`, `Route` + `RouteStop` (unique sequence
    per route) + immutable `RouteAuditEvent`. State machine: owner
    transitions for their own requests (cancel while `requested`),
    dispatcher (administrator/plant_manager) for
    scheduling/assignment/cancel, and `COLLECTOR_TRANSITIONS`
    assigned -> in_progress -> completed restricted to the actively
    assigned collector; non-owner detail = **404** (no existence leak).
-   Collection APIs: `GET/POST /api/v1/collection-requests/`,
    `GET /collection-requests/{id}/`,
    `POST .../transition/` (validates the transition server-side),
    `GET .../events/` (immutable history),
    `POST .../assign/` (dispatcher only),
    `GET /api/v1/collectors/` (dispatcher roster), citizen list
    scoped to own rows.
-   DBSCAN clustering -- `apps/collection/clustering.py`: sklearn
    DBSCAN with `metric='haversine'` + `algorithm='ball_tree'`, eps
    converted metres -> radians (mean earth radius 6371008.8 m), so
    distances are great-circle, never raw lat/lon Euclidean; honest
    counts (`eligible_count`, `excluded_no_location`, `noise_count`,
    `batch_count`), algorithm recorded as `dbscan-haversine-v1`;
    dispatcher-only (`POST /api/v1/clustering/runs/`, citizen **403**).
-   Conventional route baseline -- `apps/collection/routing.py`:
    `nearest-neighbour-haversine-v1` with rule-derived travel/service/
    arrival times from the recorded assumptions (speed km/h, service
    seconds/stop, start hour), capacity check against vehicle kg
    limits using **user-entered estimates** (labelled
    `user_entered_estimates`, never a measurement), per-stop time
    window `window_ok`, server-computed `violations[]` + `feasible`;
    every route serves its `assumptions` payload including a label
    that explicitly says "baseline -- NOT GNN/DRL optimisation".
-   `POST /api/v1/routes/{id}/override/` -- dispatcher manual reorder:
    two-phase sequence update (temp range 1_000_000+ sidesteps
    `unique_sequence_per_route` IntegrityError), geometry and
    feasibility recomputed, immutable `RouteAuditEvent`
    (`manual_reorder`, before/after stop orders) appended and served
    in route detail.
-   Flutter `mobile/lib/features/collection/` -- `/collection` list
    (API-scoped own rows), `/collection/new` form (consent toggle;
    captured GPS sent only when consented), `/collection/:id` detail
    (status chip, role-gated transition buttons, immutable event
    timeline, dispatcher assign card hidden for citizens),
    `/routes` list (dispatcher plan FAB), `/routes/:id` detail with a
    zero-dependency `CustomPaint` schematic of the stop order,
    assumptions/violations/audit sections; home-screen entry points
    `Collection requests` + `Routes`.

### Verified

-   `python manage.py test` -> **282 tests OK (exit 0)** (212 existing
    + 70 new in `tests/test_collection.py`: consent gating 400
    `consent_required`, owner vs dispatcher vs collector transition
    matrix, non-owner 404, assignment partial-unique + role gates,
    haversine clustering counts/ordering/determinism, route solver
    determinism + capacity/time-window violations + assumptions
    payload, override audit immutability, collector route scoping,
    derived route completion from request states).
-   `python -m unittest discover -s ml/tests` -> **72 tests OK**;
    `manage.py check` -> no issues.
-   `flutter analyze` -> **No issues found**; `flutter test` ->
    **42 tests OK** (33 existing + 9 new collection flows: list
    renders exactly what the API served, honest empty state, error +
    Retry recovery, consented vs unconsented submit payloads, owner
    transition flow with citizen UI hiding dispatcher actions,
    dispatcher plan flow, citizen sees no plan FAB, route detail
    assumptions/violations/schematic + audited override).
-   Live smoke on 127.0.0.1:8010 -- **44/44 checks PASS** (`phase8_
    smoke.ps1`): 3 logins (citizen/plant_manager/collector), consent-
    gated creates, citizen scoping, dispatcher scheduling, owner cancel
    rules (**403** after scheduled), events timeline, clustering run
    (`eligible=2 batches=1 dbscan-haversine-v1`, citizen **403**),
    route plan **201** (label contains "NOT GNN/DRL", 2 stops, 94.0 m,
    feasible), collector route scoping + plan **403**, override
    **200** with `manual_reorder` audit, assignment + collector
    progression, route **auto-completed** derived from request states,
    citizen route detail **404**.
-   Physical-device smoke: **BLOCKED (deferred, not PASS)** --
    `RZCT402G2WT` off USB all session; no emulator substitution.
    Re-run `adb reverse tcp:8010 tcp:8010` + install when re-plugged.

### Fixed

-   All four collection screens now check `hasError` BEFORE `isLoading`
    (same pattern as the Phase 7 dashboard): riverpod 3.5 auto-retries
    keep `hasError` true while a retry is in flight, so a failed
    request list previously showed the loading spinner forever instead
    of the error + Retry state -- caught by the new widget test.

## \[2026-11-13\] Phase 7 -- History, corrections and dashboard

### Added

-   `ClassificationCorrection` (migration
    `classification/0002_classificationcorrection`): immutable review
    event -- `original_category` snapshotted at creation, `save()`
    raises on update, reviewer `PROTECT`ed; the original
    `ClassificationJob` row and its `decision` JSON are never modified
    by a correction.
-   Classification history: `GET /api/v1/classifications/` is now a
    paginated, user-scoped list with `date_from`/`date_to`
    (ISO-date validated), `predicted_category`, `evidence_status` and
    `needs_human_review` filters; list rows are compact
    (`ClassificationListSerializer`) while detail keeps the full
    evidence/decision payload plus DERIVED
    `corrected_category`/`correction_count`.
-   `GET/POST /api/v1/classifications/{id}/corrections/` -- list +
    create review events; reviewer roles only
    (administrator/plant_manager, others 403); **405** for
    PUT/PATCH/DELETE by design (immutability has no update path).
-   `GET /api/v1/classifications/review-queue/` -- reviewer worklist:
    `needs_human_review=True AND corrections__isnull=True`, oldest
    first, 403 for non-reviewers (backend-enforced, not hidden in UI).
-   `manage.py export_reviewed_dataset` -- versioned reviewed-dataset
    export: one row per correction, timestamped CSV + `.meta.json`
    (sha256, row count, correction id range, source table,
    `label_definition_version`, explicit "NOT Random Forest ground
    truth" note); refuses to write with zero reviewed rows; `--dry-run`
    writes nothing.
-   `apps/analytics/` (stateless app, no models/migrations): `GET
    /api/v1/analytics/summary/` (reports by status/category, weights
    by provenance `scale_measured`/`user_entered`/`unknown` kept
    separate + by status, classifications by predicted category/
    evidence/unknown/review/corrected, corrections by category,
    optional `date_from`/`date_to` with range validation) and `GET
    /api/v1/analytics/trends/?days=` (zero-filled daily reports +
    classifications series, 1..366 validated); both carry
    `integrity: {source, hardcoded_values: false}` and compute
    everything live from the ORM at request time.
-   Flutter `mobile/lib/features/dashboard/` -- `/dashboard` route
    (home entry point): typed models with NO fallback/default parsing
    (malformed payload -> error state, never a fabricated number),
    repository + Riverpod providers (7/14/30-day window switcher),
    zero-dependency custom bar chart + horizontal breakdown bars,
    weight card keeping measured/self-reported/unknown provenance rows
    separate with the server's provenance note, integrity footer
    rendering `hardcoded_values`, and full loading / empty /
    error+retry states (per-section loading/error for the chart while
    the summary is already visible).

### Verified

-   `python manage.py test` -> **212 tests OK (exit 0)** (173 existing
    + 39 new: model-level immutability refusal, 405 on PUT/PATCH/
    DELETE, original job + decision byte-identical after correction,
    stacked corrections each keeping their own snapshot, role gates
    403/201, user-scoped paginated history + filters + bad-date 400,
    intruder 404, review queue membership/order/filter, export
    refusal/dry-run/determinism/sha256 metadata, and analytics tests
    asserting every API number against hand-computed seeded fixtures
    incl. measured-vs-entered separation and honest zeros).
-   `flutter analyze` -> **No issues found**; `flutter test` ->
    **33 tests OK** (29 existing + 4 new dashboard flows: loading ->
    every figure traced to the API payload, window switch requests the
    exact `days` query, empty DB -> honest empty state with no stat
    widgets, 500 -> error state shown across riverpod auto-retries ->
    Retry recovers with fresh data).
-   Live smoke on 127.0.0.1:8010: review queue `200` (1 job) -> citizen
    queue **403** -> correction POST **201** with
    `original_category: "unknown"` -> PUT **405** -> detail
    `predicted=unknown corrected=plastic_bottle corrections=1` with
    `decision.predicted_category` untouched -> queue **0**;
    `analytics/summary 200` = 1 report / 2.5 kg `user_entered` /
    1 classification / 1 correction / `hardcoded_values: false`;
    `analytics/trends?days=7 200` zero-filled (1 report, 1
    classification today); anonymous **401**; `export_reviewed_dataset`
    exit 0 -> `ml/datasets/reviewed_corrections_20261113T153941795785`
    `.csv` + `.meta.json` (sha256 `bf3f32483761f5e0ed48908e05bef6db
    0720ee565c6e90e71c65ff0194f70673`, git-ignored).
-   Physical-device smoke of the dashboard: **BLOCKED (deferred, not
    PASS)** -- `RZCT402G2WT` dropped off USB and did not re-enumerate
    this session; no emulator substitution was used. Re-run
    `adb reverse tcp:8010 tcp:8010` + install when re-plugged.

### Fixed

-   Dashboard build cascade now checks `hasError` before
    loading/value: riverpod 3.5 auto-retries failed providers (up to
    10 times, 200 ms -> 6.4 s backoff, Exceptions only) while keeping
    `hasError` true, and a finished trends response with a still-
    pending summary previously reached `summary.value!` (null) --
    caught by the new error-state widget test.

## \[2026-11-13\] Phase 6 -- Random Forest recyclability/suitability

### Added

-   `backend/ai/tabular_schema.py`: single source of truth for the
    ground-truth CSV schema (guide section 4 columns + `source_event`
    split key), pure-python validation, deterministic one-hot encoder
    (median impute, sorted vocabularies, unseen -> all-zero),
    `source_event` group split (seeded, whole events only), majority
    baseline and precision/recall/F1/confusion metrics -- imported by
    BOTH `ml/scripts` and the serving adapter so training and serving
    can never drift.
-   `ml/templates/rf_ground_truth_template.csv` (header-only, no
    fabricated example rows) + `ml/templates/README.md` documenting
    every column, the target vocabulary (`accepted` /
    `requires_sorting` / `not_accepted` -- never a vague "recyclability"
    number) and the workflow.
-   `ml/scripts/validate_labels.py`: structural validation with JSON
    report (missing columns/cells, duplicate `sample_id`, bad
    targets/weight_source/weights/ISO dates), class distribution,
    source-event counts and the 50-row data gate; exit 0/1/2.
-   `ml/scripts/train_rf.py` + `ml/configs/rf_baseline.yaml`:
    validation gate first, seeded `source_event` group split with a
    final untouched test side, `RandomForestClassifier` (seeded,
    `n_jobs=1`), majority-baseline comparison, per-class metrics, and
    `run_metadata.json` (training/test rows, split events, CSV sha256,
    library versions, `metrics_scope` explicitly "NOT a claim of
    real-world accuracy"). Exit codes: 0 trained, 1 refused, 2 no CSV,
    3 `insufficient_data` (training side < `min_training_rows`, nothing
    written); `--dry-run` never trains.
-   `ml/scripts/eval_rf.py`: evaluates an artifact directory on a
    labelled CSV; missing artifact -> `status: not_trained` exit 2 with
    zero invented numbers; <10 rows -> `insufficient_data` exit 3.
-   `backend/ai/rf_adapter.py`: status-aware serving adapter --
    `ready` only when artifacts exist AND recorded `training_rows` >=
    50 (hand-placed under-trained artifacts report `insufficient_data`
    and are never served), corrupt artifacts -> `not_configured`,
    otherwise `not_trained` + the provisional **rule-derived**
    assessment (`rf-rules-v1`: non-plastic/high contamination ->
    `not_accepted`, mixed/medium -> `requires_sorting`, missing or
    unrecognised inputs -> `null` label + `needs_human_review`, never a
    silent "accepted"). Model predictions report
    `provenance: model_predicted` with probabilities explicitly
    labelled "uncalibrated model probability".
-   `backend/apps/recyclability/`: stateless app (no models, no
    tables) exposing `GET /api/v1/recyclability/status/` (honest
    status/target/rules versions, no metrics while untrained) and
    `POST /api/v1/recyclability/assess/` (validated feature payload,
    PyroX error contract `details.{field}.{code,message}`, disclaimer
    on every response).
-   Settings: `RF_ARTIFACT_DIR`, `RF_MIN_TRAINING_ROWS`,
    `RF_RULES_VERSION`; `ml/requirements.txt` documents scikit-learn
    (BSD-3-Clause, ~12 MB wheel + joblib, no model downloads);
    `scikit-learn 1.9.1` installed in `.venv` for the pipeline.

### Verified

-   `python manage.py test` -> **173 tests OK (exit 0)** (147 existing
    + 26 new in `test_rf_service.py`/`test_recyclability_api.py`);
    `python -m unittest discover -s ml\tests` -> **72 tests OK** (42
    existing + 30 new in `test_rf_pipeline.py` covering schema
    validation, encoder determinism/one-hot width, group-split leakage,
    hand-checked metrics and all refusal paths).
-   Real refusal runs: `validate_labels` missing file -> **exit 2**
    with template/guide pointer; `train_rf` on the header-only
    template -> **exit 1** "zero data rows" (nothing trained);
    `eval_rf` with no artifact -> **`status: not_trained` exit 2**,
    no metrics printed.
-   Live API smoke on 127.0.0.1:8010: login `200` ->
    `GET /api/v1/recyclability/status/ **200**` = `not_trained` with
    `model_version: null` and no metric fields; `POST
    /api/v1/recyclability/assess/ **200**` = `provenance: rule_derived`
    + `rules_version: rf-rules-v1` + disclaimer + `probability: null`
    (clean PET -> `accepted`); invalid `weight_source` -> **400**
    `details.weight_source.code=invalid_choice`; negative weight ->
    **400** `details.weight_g.code=invalid_value`; unknown polymer ->
    `suitability_label: null` + `needs_human_review: true`; anonymous
    -> **401**.
-   Real RF training/evaluation on PyroX data: **BLOCKED (not PASS)**
    -- no reviewed ground-truth CSV exists yet (template is
    header-only by design); until >= 50 real labelled rows exist the
    API reports `not_trained` and serves only the labelled rule
    assessment. No fabricated labels, predictions or metrics anywhere.

## \[2026-11-13\] Phase 5 -- OCR and hybrid decision engine

### Added

-   `backend/ai/preprocess.py`: Pillow-only OCR preprocessing (clamped
    crop, min/max resize, autocontrast, median denoise) that records
    which steps ran and maps region coordinates back to source pixels
    (provenance).
-   `backend/ai/ocr_adapter.py`: EasyOCR adapter -- lazy import
    (`not_configured` + explicit "OCR absence never blocks
    classification" message when missing), injectable `reader_factory`,
    per-detection region reads, confidence floor, crop references in
    source-image pixels, `OcrObservation`/`OcrResult` typed evidence
    with `to_dict()`.
-   `backend/ai/resin_codes.py`: resin-code normalization from raw OCR
    text -- whole-token letter codes + legible word names
    (POLYPROPYLENE ...), separated `P.P`/`P-P`, `7 OTHER`; bare digits
    1-7 rejected as too weak; raw text never modified; alias and
    digit-vs-letter disagreements recorded as notes; user-declared
    resin normalization.
-   `backend/ai/decision.py`: `HybridDecisionService` implementing the
    MASTER §5.5 structured fields with evidence states
    (`consistent`/`conflicting`/`incomplete`/`no_detection`/
    `manual_review`), manual-confirmation provenance, declared-vs-OCR
    and visual-vs-resin conflict rules, provisional threshold gating
    (`provisional-v1`, settings `CLASSIFICATION_UNKNOWN_THRESHOLD`),
    `rules-v1` + model versions recorded per result,
    `classification_confidence: null` (never without calibration) and
    an explicitly labelled `heuristic score (uncalibrated)` separate
    from raw confidences.
-   `backend/apps/classification/`: `ClassificationJob` model storing
    raw evidence (`yolo_detections`, `ocr_observations`,
    `ocr_preprocessing`) + full decision payload + query columns;
    `run_classification` service (validate -> private store -> detect ->
    OCR -> decide -> persist, orphan cleanup on failure); endpoints
    `POST/GET /api/v1/classifications/`, `GET /api/v1/classifications/
    {id}/` and access-controlled `GET /api/v1/classifications/{id}/
    image/` with IDOR protection (citizens own-only, staff all, 404 on
    invisible detail); admin registration is read-only (Phase 7 adds
    correction events).
-   Settings: `OCR_LANGUAGES`, `CLASSIFICATION_UNKNOWN_THRESHOLD`,
    `CLASSIFICATION_THRESHOLD_VERSION`, `CLASSIFICATION_RULES_VERSION`;
    `ml/requirements.txt` documents EasyOCR (Apache-2.0, ~2 MB + ~80 MB
    first-use model download).

### Verified

-   `python manage.py test` -> **147 tests OK (exit 0)** (86 existing
    + 61 new across `test_decision_engine.py` / `test_ocr_adapter.py`
    / `test_classification_api.py`).
-   Live API smoke on 127.0.0.1:8010: login `200` -> `POST
    /api/v1/classifications/ **201**` persisting an honest result
    (`yolo_status=not_configured`, `ocr_status=not_configured`,
    `evidence_status=incomplete`,
    `unknown_reason=models_unavailable(yolo=not_configured)`,
    `classification_confidence=null`, threshold `0.55`/
    `provisional-v1`); `GET {id}/ **200**` returns the identical
    persisted decision; `GET {id}/image/ **200 image/png**`
    (498-byte round-trip); freshly registered second user -> **404**
    on detail and image; anonymous -> **401**.
-   Real EasyOCR inference: **PASSED (live run)** -- `easyocr 1.7.2`
    (with `torch 2.15.0`, `numpy 2.5.4`) installed into `.venv`;
    first real read downloaded the detection + recognition models into
    the user cache and OCR'd a rendered `PET`/`HDPE` marking end to
    end: two observations (`'PET'` conf 1.0, `'HDPE'` conf 1.0) with
    source-pixel crop refs, both normalized to resin codes
    (`letter` match). The run also exposed and fixed a standalone-
    script robustness bug: lazy settings readers in
    `ai/{ocr_adapter,yolo_adapter,decision}.py` now fall back to
    defaults when Django settings are unconfigured (script/CLI
    context), keeping `py_compile`-level parity between server and
    script use.
-   Real YOLO detector inference: **BLOCKED (not PASS)** --
    `ultralytics` not installed and PyroX YOLO weights require a real
    annotated dataset (Phase 4). No synthetic model output is ever
    produced.

## \[2026-11-13\] Phase 4 -- YOLOv11 dataset and training pipeline

### Added

-   `docs/DATASET_ANNOTATION_GUIDE.md` sections 6-10: fixed 6-class
    **object** taxonomy (IDs 0-5, resin classes forbidden without
    verified ground truth), YOLO normalized label format, dataset
    directory layout, train/val/test split + leakage guidance and
    pre-training validation rules.
-   `ml/scripts/validate_dataset.py`: dataset validator (data.yaml
    parsing, names/splits, label field/class-range/box-bound checks,
    image decodability, per-split + per-class box statistics,
    cross-split leakage detection, zero-box dataset guard) with exit
    codes 0/1/2 and `--json` report output.
-   `ml/scripts/train_yolo.py`: training entry point that refuses to
    start without a validated dataset (exit 2 + guide pointer;
    "Training on synthetic or fabricated annotations is forbidden"),
    lazy-imports ultralytics (honest "not installed" message), seeds
    random/numpy/torch deterministically (seed 42, `deterministic:
    true`), supports `--dry-run` pre-flight, and writes
    `ml/artifacts/<run>/run_metadata.json` (UTC timestamp, config
    sha256, dataset stats, library versions, seed info, sha256 +
    size of `best.pt`/`last.pt`, real results summary).
-   `ml/scripts/eval_yolo.py`: test-split evaluation that reports
    `not_trained` / `insufficient_data` / `not_configured` instead of
    fabricating metrics; real metrics and the evaluated weights' sha256
    are written to `ml/reports/eval_<run>_<timestamp>.json`.
-   `ml/configs/yolo_baseline.yaml` (yolo11n, seed 42, deterministic,
    cpu/workers 0 -- documented starting points, not measured results),
    `ml/requirements.txt` (unpinned ML deps with documented source/
    licence/size; not installed by default), `ml/tests/` (30 stdlib
    unittest cases for the validator and refusal paths), `ml/README.md`
    Phase 4 workflow.
-   `backend/ai/` inference adapter package: `ModelStatus`
    (`not_configured`/`not_trained`/`insufficient_data`/`ready`/
    `error`), frozen `Detection`/`DetectionResult` (provenance is
    `model_predicted` only when the model actually ran, `none`
    otherwise), `YoloDetector` (status policy in order, lazy
    ultralytics import, injectable `predictor_factory` for tests,
    tensor/`.tolist()`-tolerant box mapping, traceable `model_version`
    from `run_metadata.json`, never raises -- failures return an
    explicit status); settings `YOLO_WEIGHTS_PATH` +
    `YOLO_CONFIDENCE_THRESHOLD`.

### Verified

-   `python -m unittest discover -s ml\tests` -> **30 tests OK
    (exit 0)**.
-   `python manage.py test` -> **86 tests OK (exit 0)** (68 existing +
    18 new `backend/tests/test_ai_adapter.py`).
-   Real refusal runs: `validate_dataset.py` -> **exit 2** (no
    dataset); `train_yolo.py --dry-run` -> **exit 2** ("Training on
    synthetic or fabricated annotations is forbidden");
    `eval_yolo.py` -> **exit 2** (`status: not_trained`).
-   Real checkpoint training/evaluation: **BLOCKED (not PASS)** -- no
    annotated dataset exists yet; obtain/annotate per
    `docs/DATASET_ANNOTATION_GUIDE.md`, then install
    `ml/requirements.txt`.

## \[2026-11-13\] Phase 3 -- Waste reporting

### Added

-   `backend/apps/waste/`: WasteCategory/WasteReport/ReportImage/
    BinRecommendationRule models, report lifecycle state machine
    (`submitted -> under_review -> resolved|rejected`), weight
    provenance triple (`weight_value`/`weight_unit`/`weight_source`
    -> computed `weight_kg`), consent-gated location fields, 7 resin
    categories seeded by data migration.
-   Image upload pipeline: 10 MB limit + Pillow content-sniffing
    validation (JPEG/PNG/WebP only; codes `file_too_large`,
    `invalid_image`, `unsupported_format`, `image_too_large`),
    SHA-256 checksums, private storage served only through the
    access-controlled `/waste-reports/{id}/images/{pk}/content/`
    endpoint (no raw paths anywhere).
-   Report APIs under `/api/v1/waste-reports/` with IDOR protection
    (citizens see only their own, staff see all, 404 on invisible
    detail, owner-only edit/delete, admin any), status-transition
    endpoint, filters, pagination.
-   Flutter waste-reporting feature: report form (camera/gallery via
    `image_picker`, GPS consent switch + capture via `geolocator`,
    weight+unit+source, multipart submit), report list and detail
    screens with authenticated image bytes
    (`reportImageBytesProvider`), router routes and home-screen
    entry points.
-   Tests: 39 backend tests (`backend/tests/test_waste_reports.py`)
    and 7 Flutter flow tests (`mobile/test/features/
    reports_flow_test.dart`) -- 68 backend + 29 mobile total, all
    passing.

### Fixed

-   Report form submit button stayed disabled (spinner) forever after
    a server-side validation error; the error path now resets
    `_submitting`.
-   DRF `DecimalField` values serialize as JSON strings (`"2.500"`),
    which crashed `WasteReport.fromJson` on device (`type 'String' is
    not a subtype of type 'num?'`) after a successful `201`; parsing
    now uses a tolerant `_toDouble()` helper for
    `weight_value`/`weight_kg`/`latitude`/`longitude`/
    `location_accuracy_m`, and the test fixture matches the real API
    format.

### Verified

-   Physical-device smoke on Samsung SM-A336E (API 36): report
    created from device (photo + GPS) -> `POST /api/v1/waste-reports/
    201` with the image stored under `backend/media/reports/1/`;
    fresh login, "My reports" list rendered the report with
    `2.5 kg (entered by reporter)`, and the detail screen showed the
    photo through the authenticated image endpoint, weight
    provenance, location (11.26550, 75.78734) and timestamps.

## \[2026-11-12\] Phase 2 -- Flutter foundation

### Added

-   Flutter app under `mobile/` (`flutter create --org com.pyrox`),
    Material 3 theme, Riverpod state management, go_router navigation
    with auth-state redirects (splash -> login -> home).
-   Typed dio API client with centralized `ApiException` handling,
    auth header injection, single-flight JWT refresh + request retry,
    and flutter_secure-storage token persistence (in-memory test
    double).
-   Login and register screens wired to the real
    `/api/v1/auth/register|login|refresh|logout` endpoints; home
    screen renders live `/api/v1/me/` data with loading/empty/error/
    retry state widgets.
-   22 Flutter tests (models, exception mapping, API client
    refresh/retry, end-to-end auth flows against a fake adapter).
-   Debug `AndroidManifest.xml` cleartext allowance for
    `10.0.2.2`/loopback dev API (D-015).

### Verified

-   `flutter analyze` -> No issues found (exit 0); `flutter test` ->
    22/22 passed (exit 0); `dart format --set-exit-if-changed lib
    test` -> exit 0.
-   Physical-device smoke test (Samsung SM-A336E, API 36):
    `adb reverse tcp:8010 tcp:8010` + `flutter run` with
    `API_BASE_URL=http://127.0.0.1:8010`; UI-driven login returned
    `POST /api/v1/auth/login/ 200` and `GET /api/v1/me/ 200`, and the
    home screen showed the real profile.

### Not yet implemented

-   Waste reporting (Phase 3 next).
-   Trained YOLOv11 model.
-   Trained Random Forest model.
-   Production datasets and integrations.

## \[2026-11-12\] Phase 1 -- Backend foundation

### Added

-   Django 5.2 project (`backend/config`) with env-driven settings,
    PostgreSQL default + documented `USE_SQLITE_FALLBACK` switch.
-   Custom email-based user model with roles (citizen, collector,
    plant manager, administrator), JWT auth (register/login/refresh/
    logout with refresh-token blacklist), `/me/` profile endpoint.
-   Role permission classes, mass-assignment protection, consistent
    JSON error responses, pagination, throttling.
-   Health (`/api/v1/system/health/`) and readiness
    (`/api/v1/system/ready/`, real DB probe) endpoints; OpenAPI schema
    and Swagger UI (`/api/v1/schema/`, `/api/v1/docs/`).
-   Project-local development PostgreSQL 18 cluster helpers
    (`infra/scripts/start-pg-dev.ps1`, `stop-pg-dev.ps1`).
-   29 backend tests (all passing against PostgreSQL).

### Fixed

-   JSON 404/405/500 handlers so unknown routes and disallowed
    methods return the API error shape instead of HTML.
