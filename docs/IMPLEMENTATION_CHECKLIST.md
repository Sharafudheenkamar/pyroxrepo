# PyroX Implementation Checklist

Master execution checklist derived from `MASTER_PROMPT.md` §12.
Dependency order is fixed; phases are not reordered or skipped.
Status values: `NOT STARTED` / `IN PROGRESS` / `BLOCKED` / `DONE` /
`DEFERRED`.

Legend for AI honesty gates: **[H]** = honesty gate that must hold
before the phase can be marked DONE.

## Phase 0 -- Discovery and planning

-   [ ] Workspace inspected; all planning docs read and reconciled.
-   [ ] `AGENTS.md`, `.gitignore`, `.env.example`, `docker-compose.yml`,
        root README, `CHANGELOG.md` created/updated.
-   [ ] This checklist created (acceptance criteria + dependency order).
-   [ ] `docs/DECISIONS.md` updated with Phase 0 findings/assumptions.
-   [ ] Repository skeleton (`backend/`, `mobile/`, `ml/`, `infra/`)
        exists with placeholders.
-   [ ] Initial basic checks run and outputs recorded in
        `DEVELOPMENT_PROGRESS.md`.

**Acceptance:** docs exist, skeleton exists, checks executed and
recorded, progress file updated.

## Phase 1 -- Backend foundation

-   [ ] Django project `config` with settings driven by `.env`
        (django-environ or equivalent), DEBUG/ALLOWED_HOSTS/secret from
        env.
-   [ ] PostgreSQL connection configured; documented SQLite fallback
        flag for environments without DB credentials.
-   [ ] DRF installed; `/api/v1/` router; OpenAPI schema endpoint
        (drf-spectacular or equivalent).
-   [ ] Health endpoint `GET /api/v1/system/health/`.
-   [ ] Custom user model (email login) + profile + roles
        (citizen, collector, plant_manager, administrator).
-   [ ] Auth endpoints: register, login (JWT), refresh, logout,
        `GET/PATCH /api/v1/me/`.
-   [ ] Role-based permission classes; admin can manage users via
        Django admin.
-   [ ] Error response format `{code, message, details?}`.
-   [ ] Migrations apply cleanly from empty DB.
-   [ ] Tests: settings, health, auth flow, RBAC, error shape.

**Acceptance:** `python manage.py migrate` and `python manage.py test`
pass; health + auth endpoints verified. **[H]** no test marked passing
unless executed.

## Phase 2 -- Flutter foundation

-   [x] `flutter create` app under `mobile/`, Material 3 theme,
        Riverpod, go_router navigation with role-aware redirects.
-   [x] Typed API client (dio or http + json_serializable) with
        centralized error handling and JWT access/refresh storage.
-   [x] Login/register screens wired to real auth endpoints.
-   [x] Loading/empty/error/retry widgets; splash/onboarding.
-   [x] `flutter analyze` (no issues) and `flutter test` pass.

**Acceptance:** app runs, login against real backend works, analyze+test
pass.

## Phase 3 -- Waste reporting

-   [x] Models: WasteCategory, WasteReport, ReportImage,
        BinRecommendationRule (+ migrations).
-   [x] Private media storage; MIME/size/decode validation; access
        control on image URLs (no raw filesystem paths exposed).
-   [x] Report CRUD APIs with ownership checks (no IDOR).
-   [x] Location collected only with consent flag; weight source
        recorded (user_entered / scale_measured / unknown).
-   [x] Flutter report form: camera/gallery, preview, location consent,
        weight+unit, submit; report list/detail.
-   [x] Tests: upload validation (bad MIME, oversize, corrupt file),
        ownership permissions, report lifecycle.

**Acceptance:** report + image persisted, visible only to authorized
users, tests pass.

## Phase 4 -- YOLOv11 dataset and training pipeline

-   [x] Dataset guide + class taxonomy based on actual dataset support
        (`docs/DATASET_ANNOTATION_GUIDE.md` sections 6-10, fixed
        object-only class map).
-   [x] Dataset validation script (paths, labels, boxes, class map,
        split/leakage checks) -- runnable (`ml/scripts/
        validate_dataset.py`, exit codes 0/1/2, `--json` report).
-   [x] Train/eval scripts with recorded config, seed, package
        versions (`train_yolo.py` seed 42 + `run_metadata.json`;
        `eval_yolo.py` writes real metrics + weights sha256).
-   [x] Inference adapter (`backend/ai/yolo_adapter.py`) with CPU
        fallback (`device: cpu` config), no-artifact behavior
        returning `not_configured`/`not_trained`.
-   [ ] Checkpoint/version metadata persisted -- writer implemented
        (`run_metadata.json` + adapter `model_version`); persists on
        the first real training run -- **BLOCKED: no dataset yet**.
-   [x] **[H]** Training only runs when a valid dataset exists; without
        one, pipeline is implemented and documented, model status stays
        `not_trained` (verified by real exit-2 refusal runs).

**Acceptance:** scripts run (dataset validation at minimum), adapter
tested with mocked artifact + real artifact if present -- **MET**:
30 ML tests + 18 adapter tests pass; real validator/train/eval refusal
runs recorded; real training BLOCKED on dataset acquisition.

## Phase 5 -- OCR and hybrid decision engine

-   [x] EasyOCR adapter + preprocessing (crop, resize, contrast,
        denoise) -- `backend/ai/ocr_adapter.py` (lazy import,
        `not_configured` without easyocr, injectable reader, crop refs
        mapped to source pixels) + `backend/ai/preprocess.py`
        (Pillow-only pipeline recording the steps applied).
-   [x] Resin-code normalization (PET/PETE, HDPE, PVC, LDPE, PP, PS,
        1-7) preserving raw text/confidence -- `backend/ai/
        resin_codes.py` (whole-token + word matches, separated P.P,
        `7 OTHER`, bare digits rejected, alias/disagreement notes).
-   [x] `HybridDecisionService` returning the structured fields from
        MASTER_PROMPT §5.5 with evidence states -- `backend/ai/
        decision.py` (consistent/conflicting/incomplete/no_detection/
        manual_review; `classification_confidence` stays null without
        calibration).
-   [x] Provisional configurable threshold; threshold+model version
        recorded per result. **[H]** heuristic scores labelled as such
        (`provisional-v1` settings-driven, `heuristic score
        (uncalibrated)` label, raw confidences kept separate).
-   [x] Conflict -> manual review flow; OCR absence never treated as
        negative evidence (declared-vs-OCR and visual-vs-resin
        conflicts -> review; visual-only detail states OCR absence is
        not evidence).
-   [x] API integration for job -> evidence -> decision --
        `POST/GET /api/v1/classifications/` (+ access-controlled
        image endpoint) persisting `ClassificationJob` with raw
        evidence arrays and the full decision payload.
-   [x] Tests: consistent/conflicting/no-detection/OCR-only/unknown
        cases with mocked adapters (61 new tests in
        `test_decision_engine.py`, `test_ocr_adapter.py`,
        `test_classification_api.py`).

-   [x] Real EasyOCR inference verified live -- `easyocr 1.7.2`
        installed in `.venv`; rendered `PET`/`HDPE` marking OCR'd
        end-to-end (2 observations, conf 1.0, both normalized to
        resin codes); lazy settings readers made standalone-safe for
        script/CLI use.

**Acceptance:** rule engine unit tests pass; API returns real
persisted evidence -- **MET**: 147 backend tests OK; live smoke: POST
`201` with honest `not_configured` statuses, GET detail returns the
same persisted decision, image bytes round-trip `200`, other user
`404`, anonymous `401`. Real EasyOCR inference **PASSED** on a
rendered marking (models downloaded to user cache, never faked).
Real YOLO detector inference remains **BLOCKED** on `ultralytics` +
a trained dataset (recorded honestly, never faked).

## Phase 6 -- Random Forest recyclability

-   [x] Feature schema + CSV template + annotation guide linkage --
        `backend/ai/tabular_schema.py` (single source of truth shared
        by ML scripts and the serving adapter), header-only
        `ml/templates/rf_ground_truth_template.csv` + template README,
        guide section 4 updated (source_event split key, weight_source
        vocabulary, validator pointer).
-   [x] Data validation (missing columns/cells, duplicate sample_id,
        bad targets/weight_source/weights/dates) --
        `ml/scripts/validate_labels.py` (exit 0/1/2, JSON report,
        class distribution + 50-row gate summary).
-   [x] Training/evaluation script (majority baseline vs RF, group
        split by `source_event`, per-class precision/recall/F1 +
        confusion matrix) -- `ml/scripts/train_rf.py` (exits 0/1/2/3;
        exit 3 = `insufficient_data`, nothing written) +
        `ml/scripts/eval_rf.py` (exit 2 = `not_trained`, never
        invents numbers) + `ml/configs/rf_baseline.yaml` (seeded).
        **Calibration check:** no calibration is claimed instead --
        model probabilities are explicitly labelled "uncalibrated model
        probability". **[H]**
-   [x] Inference service with explicit `not_trained` /
        `insufficient_data` states -- `backend/ai/rf_adapter.py`
        (`not_trained` / `insufficient_data` when run_metadata rows <
        50 / `not_configured` on corrupt artifacts) wired to
        `GET /api/v1/recyclability/status/` and stateless
        `POST /api/v1/recyclability/assess/` (app has no models/tables).
-   [x] Provisional rule-based assessment clearly labelled --
        `rf-rules-v1` rules return `provenance: rule_derived` with
        `rules_version`, `probability: null`, disclaimer, and `null`
        label + `needs_human_review` on missing/unrecognised inputs
        (never silently "accepted").
-   [x] **[H]** No RF score shown unless a model was genuinely trained
        and evaluated; artifact + metrics recorded --
        `run_metadata.json` records `training_rows`, split events,
        CSV sha256, versions and `metrics_scope` ("held-out split ...
        NOT a claim of real-world accuracy"); status/assess endpoints
        return no metrics at all while `not_trained`.

**Acceptance:** pipeline runs on template/validation data; API reports
honest model status -- **MET**: 173 backend tests OK (26 new) + 72 ML
tests OK; real refusals verified (missing CSV exit 2, header-only
template refused exit 1, `eval_rf` `status: not_trained` exit 2); live
smoke: `GET status 200` = honest `not_trained` with no metrics,
`POST assess 200` = `rule_derived` + disclaimer, invalid fields `400`
with `details.{field}.{code,message}`, anonymous `401`, unknown polymer
-> `null` label + human review.

## Phase 7 -- History, corrections and dashboard

-   [x] Classification history persistence + API (user-scoped) --
        `GET /api/v1/classifications/` (paginated, compact rows) with
        `date_from`/`date_to`/`predicted_category`/`evidence_status`/
        `needs_human_review` filters; owner-scoped visibility unchanged
        (intruder -> 404, staff see all).
-   [x] Immutable ManualCorrection/ReviewEvent; original result never
        overwritten -- `ClassificationCorrection` (migration
        `0002`; `save()` raises on update, API exposes only POST ->
        PUT/PATCH/DELETE = **405**; `original_category` snapshotted at
        review time; job row + `decision` JSON byte-identical before
        and after -- asserted in `test_corrections.py` three ways:
        model-level, method-level, field-level). Corrections surface as
        DERIVED `corrected_category`/`correction_count` only.
-   [x] Reviewed-dataset export (versioned) admin workflow --
        `manage.py export_reviewed_dataset` (timestamped CSV +
        `.meta.json` with sha256/row-id ranges/source table;
        refuses with **0 rows** reviewed; `--dry-run` writes nothing;
        documented as object-class labels, NOT RF polymer ground
        truth).
-   [x] Review queue API for admins -- `GET
        /api/v1/classifications/review-queue/` (`needs_human_review`
        AND unreviewed, oldest first; reviewer roles =
        administrator + plant_manager, others **403**; correction POST
        same role gate).
-   [x] Dashboard summary/trends endpoints aggregating real DB data
        with measured vs estimated weight separated --
        `apps/analytics` (stateless, no models): `GET
        /api/v1/analytics/summary/` (counts by status/category/
        evidence/unknown/corrections + weights split by
        `scale_measured`/`user_entered`/`unknown` with provenance note,
        optional ISO date range) and `GET /analytics/trends/?days=`
        (zero-filled daily series, 1..366 validated).
-   [x] Flutter dashboard charts consume those endpoints with
        loading/empty/error states -- `mobile/lib/features/dashboard/`
        (`/dashboard` route from home): summary + trends with full
        loading / empty / error+retry states plus per-section loading/
        error for the chart window, zero-dependency bar chart and
        horizontal breakdown bars, 7/14/30-day switcher that requests
        the exact window, weight provenance rows kept separate.
-   [x] **[H]** zero hardcoded chart data -- every figure is parsed
        from the API response with NO fallback/default values (missing
        fields throw -> error state), the integrity footer renders the
        server's `integrity.hardcoded_values: false` flag, and widget
        tests assert that every rendered number equals what the fake
        backend served.

**Acceptance:** corrections immutability test passes; dashboard shows
numbers matching seeded DB fixtures -- **MET**: 212 backend tests OK
(39 new in `test_corrections.py`/`test_analytics_api.py` incl. model
refusal + 405s + field-identical original + hand-computed fixture
aggregations) + 33 Flutter tests OK (4 new dashboard flows: loading ->
API numbers, window switching, empty state, error + retry);
`flutter analyze` clean. Live smoke: queue 1 -> correction **201**
(`original_category` snapshot) -> detail `predicted=unknown
corrected=plastic_bottle corrections=1` with `decision` untouched ->
queue 0; PUT **405**; citizen queue **403**; `analytics/summary 200`
with hand-checked numbers (1 report, 2.5 kg `user_entered`,
1 classification, 1 correction, `hardcoded_values: false`);
`trends?days=7` zero-filled; anon **401**; export exit 0 ->
`reviewed_corrections_20261113T153941795785.{csv,meta.json}` (sha256
`bf3f3248...f70673`, git-ignored). Physical-device smoke: **BLOCKED
(deferred)** -- `RZCT402G2WT` not on USB this session (no emulator
substitution); re-run `adb reverse tcp:8010 tcp:8010` when re-plugged.

## Phase 8 -- Collection and route planning

-   [x] CollectionRequest/Assignment/Vehicle/Route/StatusEvent/Batch
        models + state machine with tests -- `apps/collection/`
        (migration `0001_initial`): consent-gated
        `CollectionRequest` (`location_consent` required before any
        coordinates persist; `estimated_weight_provenance`), immutable
        `StatusEvent` timeline, append-only `Assignment` (partial
        unique one-active-per-request), `Vehicle`, `ClusteringRun` +
        `Batch`, `Route` + `RouteStop` (unique sequence per route) +
        immutable `RouteAuditEvent`; owner-only transitions via
        `COLLECTOR_TRANSITIONS` (assigned -> in_progress -> completed
        for the actively-assigned collector) and dispatcher
        transitions (administrator/plant_manager) for
        scheduling/assignment; non-owner detail = **404** (no leak).
-   [x] DBSCAN clustering with haversine/geodesic distance (not raw
        lat/lon Euclidean) -- `apps/collection/clustering.py`: sklearn
        DBSCAN with `metric='haversine'`, `algorithm='ball_tree'`,
        `eps` converted from metres to radians (EPSG:6371008.8 m mean
        earth radius); excluded/no-location rows counted honestly,
        noise kept separate; algorithm recorded as
        `dbscan-haversine-v1`.
-   [x] Conventional route baseline (nearest-neighbour / documented
        heuristic; OSRM if configured) with capacity/time-window
        constraints -- `apps/collection/routing.py`:
        `nearest-neighbour-haversine-v1` over great-circle distances,
        rule-derived travel/service/arrival times from the recorded
        assumptions (speed, service seconds, start hour), capacity
        check against vehicle kg limits using **user-entered
        estimates** (labelled as such, never a measurement), time
        window `window_ok` per stop, `violations[]` + `feasible`
        computed server-side; assumptions payload served with every
        route (origin source, metric, solver label).
-   [x] Collector assignment APIs + Flutter task list/detail/route map
        -- API: `POST /collection-requests/{id}/assign/` (dispatcher
        only, sets active collector + `assigned` state), `GET
        /collectors/`; collection list/detail/transition/events
        endpoints with owner+role enforcement. Flutter:
        `mobile/lib/features/collection/` -- request list (own rows
        only via API scope), create form (consent toggle + GPS capture
        only sent when consented), request detail (immutable status
        timeline, role-gated transition buttons), route list (dispatcher
        plan action), route detail with zero-dependency `CustomPaint`
        schematic of the stop order; routes `/collection`,
        `/collection/new`, `/collection/:id`, `/routes`, `/routes/:id`
        registered + home entry points.
-   [x] Manual override + route audit records -- `POST
        /routes/{id}/override/` (dispatcher only): reorders
        `stop_request_ids` via a two-phase sequence update (temp range
        1_000_000+ avoids `unique_sequence_per_route` IntegrityError),
        recomputes geometry/feasibility, appends immutable
        `RouteAuditEvent` (`manual_reorder` with before/after orders);
        route detail serves `audit_events`.
-   [x] **[H]** GNN/DRL only labelled experimental if ever added;
        baseline never described as GNN/DRL -- the solver label served
        in `assumptions.label` reads "Conventional nearest-neighbour
        heuristic over haversine distances (baseline -- NOT GNN/DRL
        optimisation)"; no GNN/DRL code exists and none is claimed.

**Acceptance:** assignment/status workflow tests pass; a route is
generated from real persisted requests -- **MET**: 70 new tests in
`backend/tests/test_collection.py` (282 backend total OK, 72 ML OK);
42 Flutter tests OK + `flutter analyze` clean (9 new collection
flows). Live smoke on 127.0.0.1:8010: **44/44 checks PASS** --
consent-gated creates (400 `consent_required` without consent), citizen
scoping, dispatcher scheduling, owner cancel rules (403 after
scheduled), immutable events timeline, clustering run
(`eligible=2`, `batches=1`, `dbscan-haversine-v1`, citizen **403**),
route plan **201** (`nearest-neighbour-haversine-v1`, label contains
"NOT GNN/DRL", 2 ordered stops, feasibility + assumptions served),
collector route scoping + plan **403**, override **200** with
`manual_reorder` audit, assignment + collector progression
(A: assigned -> in_progress -> completed), route **auto-completed**
derived from request states, citizen route detail **404**.
Physical-device smoke: **BLOCKED (deferred)** -- `RZCT402G2WT` not on
USB this session (no emulator substitution); re-run
`adb reverse tcp:8010 tcp:8010` when re-plugged.

## Phase 9 -- Plant management and recommendations

-   [x] Plant profile, accepted materials, capacity snapshots,
        availability, operating status -- `apps/plants/` (migration
        `0001_initial`): `Plant` (name, decimal lat/lng with range
        validators, contact, `operating_status`, nameplate
        `daily_capacity_kg` explicitly documented as a reference
        figure, free-text `receiving_constraints`),
        `PlantAcceptedMaterial` (explicit accept/reject rows,
        `unique_material_per_plant`; **no row = unspecified = never
        assumed**), `CapacitySnapshot` (`save()` runs `full_clean()` so
        `available_kg > total_kg` raises `exceeds_total`; provenance
        `measured`/`user_entered`/`rule_derived` + `recorded_by`
        attribution). Availability is **rule-derived from the latest
        snapshot** -- no snapshot serves `capacity_unknown`, never a
        guessed number.
-   [x] Recommendation service: filter by material compatibility and
        availability first, then rank distance; returns explanation
        strings -- `apps/plants/services.py` method
        `rules-filter-ranker-v1`: stage 1 `operating_status == active`,
        stage 2 explicit material row (absent = `material_unspecified`,
        `is_accepted=False` = `material_rejected`), stage 3 latest
        snapshot exists + `available_kg > 0` + covers the requested
        weight (`capacity_unknown`/`capacity_full`/
        `insufficient_capacity`), stage 4 haversine distance over
        survivors **only when an origin was supplied** (otherwise
        `distance_km: null`, ordering by name and a `ranking` string
        that says "not distance-ranked"); every result/exclusion carries
        machine-readable `{code, message}` reasons.
-   [x] Plant CRUD + recommendation API; Flutter plant screens for
        permitted roles -- API: `GET/POST /plants/` (+`operating_status`
        /`material` filters), `GET/PATCH/PUT/DELETE /plants/{id}/`
        (**admin only** for writes, 403 otherwise),
        `GET/PUT /plants/{id}/materials/` (replace-all, duplicate
        category 400 `duplicate_category`),
        `GET/POST /plants/{id}/capacity-snapshots/` (write =
        administrator|plant_manager), `GET /plants/recommend/`
        (400 contract: `material.required`/`material.unknown`/
        `origin_pair_required`/`invalid`). Flutter:
        `mobile/lib/features/plants/` -- list (honest availability
        labels), detail (explicit material rows, capacity with
        provenance + snapshot history, record-capacity dialog),
        create/edit form with **tri-state** material editor
        (Accept/Reject/Unset where Unset omits the row), explainable
        recommend screen (renders served reasons, exclusions, method +
        FAISS note); routes `/plants`, `/plants/recommend`,
        `/plants/new`, `/plants/:id`, `/plants/:id/edit` + home entry.
-   [x] FAISS only if a justified embedding exists (default: rules-based
        filter/ranker, documented in DECISIONS) -- **not used**: every
        recommendation response serves
        `faiss: {used: false, reason: ...}` naming decision **D-018**
        (no embedding corpus or vector index exists for plant/material
        profiles; a transparent filter + haversine rank answers this
        lookup directly).

**Acceptance:** incompatible plant is excluded regardless of distance;
recommendation reasons visible -- **MET**: 47 new tests in
`backend/tests/test_plants.py` (329 backend total OK, 72 ML OK);
49 Flutter tests OK + `flutter analyze` clean (7 new plant flows).
Live smoke on 127.0.0.1:8010: **59/59 checks PASS** -- 3 logins
(citizen/plant_manager/administrator; dev admin
`admin.smoke@example.com` created for the smoke), citizen+manager
plant create **403**, admin create/patch **201/200**, replace-all
materials with accept+reject rows, duplicate category **400**
`duplicate_category`, citizen materials PUT **403**, snapshot
manager **201** (provenance `measured`, recorder attributed) +
citizen **403** + `available>total` **400** `exceeds_total`,
recommend validation **400s** (`required`/`unknown`/
`origin_pair_required`/`invalid`), pet plant recommended with
distance + `material_accepted`/`capacity_available` reasons, hdpe
rejection excluded (`material_rejected`), no-snapshot plant excluded
(`capacity_unknown`), closed plant excluded (`operating_status`)
despite accepting pet, FAISS `used:false` + reason naming D-018, no
origin -> `distance_km` null + "not distance-ranked", list filters,
citizen delete **403** / admin delete **204** / deleted detail
**404**. Physical-device smoke: **BLOCKED (deferred)** --
`RZCT402G2WT` not on USB this session (no emulator substitution);
re-run `adb reverse tcp:8010 tcp:8010` when re-plugged.

## Phase 10 -- Fuel, EcoCredits and forecasting

-   [x] EcoCredit rule (versioned, admin-approved formula) + account +
        idempotent ledger transactions with tests -- `apps/credits/`
        (migrations `0001_initial` + applied): `EcoCreditRule`
        (name+version unique; **only executable formula
        `factor_x_quantity_v1` = `credits = factor * quantity_kg`**;
        starts `is_active=False`, admin `approve/` stamps
        `approved_by`/`approved_at` and supersedes other versions of
        the same name; `save()` runs `full_clean()` so factor<=0 and
        unsupported formulas raise), `EcoCreditAccount` (one per user,
        balance derived from the ledger), `EcoCreditTransaction`
        (**immutable** -- `save()`/`delete()` raise; unique
        `idempotency_key`; signed amounts with per-type sign rules;
        `balance_after` audit column; provenance `rule_derived` vs
        `manual_admin`; negative-balance refusal `negative_balance`).
        Endpoints: `GET /credits/account/` (own, lazily created),
        `GET /credits/transactions/` (own ledger), `GET/POST
        /credits/rules/` (POST admin only, next version served),
        `POST /credits/rules/{id}/approve/` (admin),
        `POST /credits/transactions/create/` (admin; `rule_id` +
        `quantity_kg` -> amount computed SERVER-SIDE -- a client
        `amount` is ignored -- or explicit `amount` manual posting;
        retry with the same key returns the original row 200).
-   [x] XGBoost fuel pipeline gated on labelled historical data; honest
        `insufficient_data` otherwise -- `ai/xgb_adapter.py`
        `XGBFuelAdapter`: status-only gate `ready`/`not_trained`/
        `insufficient_data` (artifact rows < `XGB_MIN_TRAINING_ROWS`
        =100)/`not_configured`; **no rule fallback for fuel** (a
        rule-derived fuel number would need its own reviewed formula,
        so `predict()` returns `value: None` with status until a
        trained model exists); units/assumptions/data requirements
        served with every status.
-   [x] Forecast: assess series sufficiency; baseline forecast when
        insufficient; TFT only when data supports it; Forecast records
        store methodology/version -- `ai/forecasting.py`
        (`assess_series` counts observations/gaps vs
        `FORECAST_MIN_DAYS`=14; `baseline_forecast` last-value naive
        `baseline-naive-v1`, labelled `provenance=rule_derived` with
        assumptions "NOT an ML model"; refuses with `values=[]` when
        insufficient; `tft_status()` always `not_trained`) +
        `apps/predictions/` `Forecast` model (stores methodology,
        methodology_version, provenance, full series assessment, TFT
        status; `clean()` forbids values on `insufficient_data` rows
        and requires them on `baseline` rows). Series comes from REAL
        persisted `WasteReport` counts (`daily_report_series`
        zero-fills calendar days -- missing days are real zeros).
        Endpoints: `GET /predictions/` (readiness, any
        authenticated), `GET /system/model-status/` (yolo/rf/xgb/tft
        real adapter states), `GET/POST /predictions/forecasts/`
        (POST = administrator|plant_manager; `unsupported_target`
        400).
-   [x] Carbon savings methodology documented (baseline, emission
        factors, source/version) before any number is displayed --
        `CarbonMethodology` model requires baseline, boundaries,
        emission factor (>=0), `factor_source`, geography; starts
        inactive; admin `approve/` activates (exactly one active at a
        time); `POST /carbon/estimates/` computes
        `kg_co2e = weight_kg * factor` ONLY against the active
        methodology and otherwise refuses with
        `methodology_not_configured` -- the full provenance chain
        (baseline, factor, source, geography, approver) is returned
        with the number.
-   [x] **[H]** every estimate labelled measured / rule-derived /
        model-predicted -- rule-derived ledger postings serve
        `provenance: rule_derived`, manual admin postings
        `manual_admin`; forecast values are `rule_derived` with the
        `baseline-naive-v1` label and a "NOT an ML model" assumption;
        carbon estimates `rule_derived` + full methodology; fuel
        predictions only ever `model_predicted` when a trained model
        is genuinely ready, otherwise no value and no provenance.
        Flutter `/credits` screen renders served balance, ledger rows
        with provenance labels and the explicit formula -- nothing is
        computed client-side.

**Acceptance:** credit ledger tests pass; prediction endpoints return
documented status, never invented numbers -- **MET**: 51 new tests in
`backend/tests/test_credits.py` (26) + `tests/test_predictions.py`
(25) -- **380 backend tests OK**; 72 ML OK; `flutter analyze` clean +
**53 Flutter tests OK** (49 existing + 4 new credit flows: served
balance/ledger provenance/formula, honest empty state, error + Retry
recovery, home entry navigation). Live smoke on 127.0.0.1:8010:
**68/68 checks PASS** (`phase10_smoke.ps1`): 3 logins, citizen
account/ledger scoping, citizen rule create/post **403**, admin rule
201 (inactive, v1/v2, explicit formula) + approve 200 with
`approved_by` stamp, rule-derived post **201 amount 30.0000 computed
server-side (client `amount: 999` ignored)** + idempotent retry **200
same row, no double credit** + inactive rule **400
`rule_not_active`** + over-revoke **400 `negative_balance`**,
predictions honest (`fuel not_trained` no provenance/units, carbon
`methodology_not_configured`), model-status all four models
(xgb/tft `not_trained`), forecast gates (citizen **403**,
`unsupported_target` **400**), 7-day window stored
`insufficient_data` with **zero values**, 30-day window stored
`baseline-naive-v1` `rule_derived` with 7 points + TFT
`not_trained` + "NOT an ML model" assumptions, carbon lifecycle
(citizen create/approve **403**, estimate refused before approval
**400 `methodology_not_configured`**, approved -> 10kg => **15.0000
kg CO2e** with factor/source/geography/baseline/approver, negative
weight **400**), anonymous **401** on predictions/account/forecasts.
Physical-device smoke: **BLOCKED (deferred)** -- `RZCT402G2WT` not on
USB this session (no emulator substitution); re-run `adb reverse
tcp:8010 tcp:8010` when re-plugged.

## Phase 11 -- Hardening and deployment

-   [x] End-to-end API tests for critical flows --
        `backend/tests/test_e2e_flows.py` (6 journeys): citizen
        reporting (register role forced -> login -> report upload ->
        history -> **honest classification status, empty detections
        when not ready**), collection lifecycle (create consented ->
        detail -> cancel -> events timeline), plant recommendation
        (admin plant + explicit materials + snapshot -> citizen
        recommend with reason codes + `faiss used=false` + excluded
        plants), EcoCredit rule -> approve -> server-computed amount ->
        citizen balance/ledger with provenance, forecast (baseline over
        real series) + carbon methodology approval -> sourced estimate
        **20 kg x 1.2 = 24.0000**, anonymous denial over 14 GET + 6
        POST endpoints.
-   [x] Security review: IDOR, mass assignment, upload abuse, rate
        limiting, CORS/hosts, secret handling, log hygiene --
        `docs/HARDENING.md` (full findings write-up) +
        `backend/tests/test_security.py` (10 regression guards):
        `IdorTests` (cross-user report/collection **404**, no leaked
        ids in lists, credit ledger/account scoped to requester),
        `MassAssignmentTests` (register ignores `role`/`is_superuser`,
        `PATCH /me/` cannot change role), `UploadAbuseTests` (oversized
        PNG and non-image both **400 `validation_error`**, size gate
        before decode), `HostHeaderTests` (DEBUG=False: bad host
        **400**, configured host 200), `RateLimitTests` (2/min anon
        throttle -> third login **429 `code: throttled`**, cache
        cleared around the test).
-   [x] Performance review of hot endpoints + indexes -- 3 new
        composite/descending indexes in migrations `waste/0003`
        (`-created_at` list + analytics date scans),
        `predictions/0003` (`-generated_at` forecast list),
        `credits/0002` (`account, -created_at` ledger); existing
        indexes on classification jobs, collection status, user email
        and FKs verified; no N+1 found (list views `select_related`);
        scaling beyond this deliberately deferred until real traffic
        (documented in `docs/HARDENING.md` section 8).
-   [x] Docker/deployment configuration; backup/restore instructions --
        `backend/Dockerfile` (python:3.13-slim, gunicorn **27.0.1**
        added to requirements -- runserver is dev-only) +
        `docker-compose.yml` `web` service (env names verified against
        `config/settings.py`: `POSTGRES_*`, `DJANGO_*`; refuses to
        start without `DJANGO_SECRET_KEY`; `depends_on` db healthy) +
        `.env.example` throttle vars; `docs/DEPLOYMENT_GUIDE.md`
        gained Docker, backup/restore and monitoring sections.
        **Backup/restore drill actually run (2026-11-14):** `pg_dump
        -Fc` exit 0 (146,068 B) -> `createdb pyrox_restore_test` ->
        `pg_restore` exit 0 -> row counts matched source (7 users, 1
        report, 1 credit tx, 2 forecasts) -> `dropdb` exit 0; live DB
        untouched. **Docker build/run BLOCKED (no Docker on this
        machine)** -- config written, verification recorded as BLOCKED
        not PASS.
-   [x] Monitoring/logging notes; demo script with real data seed --
        `docs/DEPLOYMENT_GUIDE.md` "Monitoring and logging" (health/
        readiness endpoints for probes, console-only logs, what to
        alert on, provenance columns for incident review, env-tunable
        throttle rates) + `manage.py seed_demo` (idempotent: 4 demo
        users, 3 reports, 1 request, 1 plant with materials/snapshot,
        approved rule + rule-derived 12.5000 posting, baseline
        forecast, approved demo carbon methodology; **creates no
        synthetic predictions**; run 3x proving idempotency -- run 3
        all zeros, balance exactly `12.5000`, tx_count 1) +
        `docs/DEMO_GUIDE.md` (seed, API tour, physical-device tour,
        honesty talking points, reset).
-   [x] Full test suite green; `DEVELOPMENT_PROGRESS.md` and
        `CHANGELOG.md` finalized -- **396 backend tests OK** (380
        existing + 16 new), `manage.py check` OK, `migrate` OK (added
        3 index migrations), **72 ML OK**, `flutter analyze` clean +
        **53 Flutter tests OK**; live check on 127.0.0.1:8010 with
        seeded data: health ok, demo login, account `12.5000`,
        predictions honest (`fuel not_trained` /
        `baseline_available` / carbon `configured`), 3 plants served.

**Acceptance:** all critical tests pass, security checklist documented,
deployment guide complete and commands tested where environment allows
-- **MET**: 16 new tests (396 total) green; security review written
with a per-finding regression test; deployment guide extended with a
**run** backup/restore drill and monitoring notes; seed command and
demo guide verified against the live server. Physical-device smoke:
**BLOCKED** (no adb device attached this session -- no emulator
substitution); Docker build: **BLOCKED** (Docker absent), both
recorded as BLOCKED, never PASS.

## Dependency order

``` text
0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9 -> 10 -> 11
```

-   Phase 4-6 depend on Phase 3 models (reports/jobs) and Phase 1 auth.
-   Phase 7 depends on 4-6 outputs being persisted (5 at minimum).
-   Phase 8 depends on 3 (reports) and 1 (roles).
-   Phase 9 depends on 1; uses categories from 3.
-   Phase 10 depends on 7 (transaction/history data) and 8 (batches).
-   Phase 11 depends on all of the above.
