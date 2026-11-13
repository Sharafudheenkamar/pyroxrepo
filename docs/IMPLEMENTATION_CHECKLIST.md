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

-   [ ] Feature schema + CSV template + annotation guide linkage.
-   [ ] Data validation (missing values, unknown categories,
        out-of-range).
-   [ ] Training/evaluation script (baseline vs RF, split by item/
        source, class metrics, calibration check).
-   [ ] Inference service with explicit `not_trained` /
        `insufficient_data` states.
-   [ ] Provisional rule-based assessment clearly labelled.
-   [ ] **[H]** No RF score shown unless a model was genuinely trained
        and evaluated; artifact + metrics recorded.

**Acceptance:** pipeline runs on template/validation data; API reports
honest model status.

## Phase 7 -- History, corrections and dashboard

-   [ ] Classification history persistence + API (user-scoped).
-   [ ] Immutable ManualCorrection/ReviewEvent; original result never
        overwritten (test proves immutability).
-   [ ] Reviewed-dataset export (versioned) admin workflow.
-   [ ] Review queue API for admins.
-   [ ] Dashboard summary/trends endpoints aggregating real DB data with
        measured vs estimated weight separated.
-   [ ] Flutter dashboard charts consume those endpoints with
        loading/empty/error states.
-   [ ] **[H]** zero hardcoded chart data.

**Acceptance:** corrections immutability test passes; dashboard shows
numbers matching seeded DB fixtures.

## Phase 8 -- Collection and route planning

-   [ ] CollectionRequest/Assignment/Vehicle/Route/StatusEvent/Batch
        models + state machine with tests.
-   [ ] DBSCAN clustering with haversine/geodesic distance (not raw
        lat/lon Euclidean).
-   [ ] Conventional route baseline (nearest-neighbour / documented
        heuristic; OSRM if configured) with capacity/time-window
        constraints.
-   [ ] Collector assignment APIs + Flutter task list/detail/route map.
-   [ ] Manual override + route audit records.
-   [ ] **[H]** GNN/DRL only labelled experimental if ever added;
        baseline never described as GNN/DRL.

**Acceptance:** assignment/status workflow tests pass; a route is
generated from real persisted requests.

## Phase 9 -- Plant management and recommendations

-   [ ] Plant profile, accepted materials, capacity snapshots,
        availability, operating status.
-   [ ] Recommendation service: filter by material compatibility and
        availability first, then rank distance; returns explanation
        strings.
-   [ ] Plant CRUD + recommendation API; Flutter plant screens for
        permitted roles.
-   [ ] FAISS only if a justified embedding exists (default: rules-based
        filter/ranker, documented in DECISIONS).

**Acceptance:** incompatible plant is excluded regardless of distance;
recommendation reasons visible.

## Phase 10 -- Fuel, EcoCredits and forecasting

-   [ ] EcoCredit rule (versioned, admin-approved formula) + account +
        idempotent ledger transactions with tests.
-   [ ] XGBoost fuel pipeline gated on labelled historical data; honest
        `insufficient_data` otherwise.
-   [ ] Forecast: assess series sufficiency; baseline forecast when
        insufficient; TFT only when data supports it; Forecast records
        store methodology/version.
-   [ ] Carbon savings methodology documented (baseline, emission
        factors, source/version) before any number is displayed.
-   [ ] **[H]** every estimate labelled measured / rule-derived /
        model-predicted.

**Acceptance:** credit ledger tests pass; prediction endpoints return
documented status, never invented numbers.

## Phase 11 -- Hardening and deployment

-   [ ] End-to-end API tests for critical flows.
-   [ ] Security review: IDOR, mass assignment, upload abuse, rate
        limiting, CORS/hosts, secret handling, log hygiene.
-   [ ] Performance review of hot endpoints + indexes.
-   [ ] Docker/deployment configuration; backup/restore instructions.
-   [ ] Monitoring/logging notes; demo script with real data seed.
-   [ ] Full test suite green; `DEVELOPMENT_PROGRESS.md` and
        `CHANGELOG.md` finalized.

**Acceptance:** all critical tests pass, security checklist documented,
deployment guide complete and commands tested where environment allows.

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
