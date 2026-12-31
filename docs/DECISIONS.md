# PyroX Architecture Decision Log

Record important decisions here. Do not silently change the selected
stack.

## Initial decisions

### D-001: Backend framework

-   Decision: Django + Django REST Framework.
-   Reason: User-selected; mature ORM, authentication and API ecosystem.

### D-002: Frontend

-   Decision: Flutter, Android-first, portable to iOS.
-   Reason: User-selected cross-platform UI framework.

### D-003: Database

-   Decision: PostgreSQL for production.
-   Reason: Relational integrity and geographic extension options.

### D-004: Recyclability model

-   Decision: Random Forest.
-   Reason: User-selected structured-data ML approach.
-   Constraint: No model score until valid labelled training data is
    available.

### D-005: Visual/OCR hybrid

-   Decision: YOLOv11 + EasyOCR + rule-based evidence reconciliation.
-   Constraint: Bottle/object appearance alone does not establish
    polymer type.

### D-006: Admin experience (superseded 2026-11-14)

-   Decision (original): Django Admin first. A separate web dashboard is
    not assumed until scope is confirmed.
-   Reason (original): The confirmed frontend is Flutter and a separate
    web dashboard was not explicitly selected.
-   Superseded by explicit user request: PyroX-branded web dashboards
    for `administrator` and `plant_manager` now live in
    `backend/apps/web/`, served as plain Django views at `/dashboard/`
    (session auth + CSRF), fully separate from the JWT API under
    `/api/v1/`. A dashboard session grants no API access.
-   Constraints: the same honesty rules apply -- every figure is a live
    ORM aggregation or `analytics.services` call made during the
    request; role checks run on the server for every view (403 for
    citizens/collectors, admin-only pages for Accounts and Credit
    rules); approval reuses `credits.services.approve_rule`. Django's
    built-in `/admin/` is mounted separately and retains its default
    active/staff access checks; the dashboard link appears only for
    administrator-role staff users.

### D-007: Model training data

-   Decision: Investigate licensed public datasets and prepare a custom
    annotation workflow.
-   Constraint: Record source, licence and class mapping; do not claim
    dataset suitability before inspection.

### D-008: Repository structure

-   Decision: Keep the MASTER_PROMPT §6 monorepo layout
    (`backend/`, `mobile/`, `ml/`, `infra/`) with Django apps under
    `backend/apps/` and a shared `config` settings package.
-   Reason: Matches the mandated structure; app-per-domain keeps
    boundaries aligned with `docs/SYSTEM_ARCHITECTURE.md` §3.

### D-009: Local database strategy (superseded 2026-11-17 by D-022)

-   Finding: The dev machine has PostgreSQL 17 and 18 services running
    locally, but `pg_hba.conf` uses `scram-sha-256` and the `postgres`
    password is unknown; Docker is not installed, so
    `docker compose up -d db` cannot run here.
-   Decision: Configure the backend for PostgreSQL by default via
    `POSTGRES_*` env vars, with an explicit `USE_SQLITE_FALLBACK=true`
    switch for local bootstrap/tests when credentials are unavailable.
    The fallback is documented per README and is never the production
    configuration.
-   Constraint: Do not guess or store anyone's real database
    credentials in the repository.

### D-010: State management and API client (Flutter)

-   Decision: Riverpod for state management; a single typed API client
    with centralized error handling and JWT refresh in
    `mobile/lib/core/`.
-   Reason: MASTER_PROMPT §2 requires one consistent choice.

### D-011: Token strategy

-   Decision: JWT (simplejwt) access + refresh tokens; logout
    blacklists the refresh token.
-   Reason: Maintained DRF-compatible package; fits
    `/auth/refresh/` and `/auth/logout/` endpoints in
    `docs/DATABASE_API_PLAN.md`.

### D-012: Background tasks

-   Decision: Classification runs synchronously in the request cycle
    for Phases 3-7 with an explicit job state model, and moves to
    Celery only when latency requires it (`USE_CELERY=false` default).
-   Reason: MASTER_PROMPT allows Celery only when needed; keeps local
    setup straightforward.

### D-013: Profile data model

-   Decision: Store profile fields (`phone`, `privacy_consent`,
    `privacy_consent_at`) directly on the `User` model instead of a
    separate `UserProfile` table.
-   Reason: One-to-one profile tables add joins without a second
    consumer in scope; role lives on `User` for permission checks.
-   Constraint: Revisit only if profile history or multiple profiles
    per user becomes a requirement.

### D-014: Dedicated development PostgreSQL cluster

-   Decision: Run a project-local PostgreSQL 18 cluster from
    `infra/pgdata` on port **5440** with `trust` authentication bound
    to localhost only, instead of the machine's existing services
    (ports 5432/5433 are occupied by other projects; Docker is not
    installed).
-   Tooling: `infra/scripts/start-pg-dev.ps1` / `stop-pg-dev.ps1`.
    The start script spawns the postmaster via WMI
    (`Win32_Process.Create`) because process trees launched from the
    agent shell inherit a Windows job object that breaks backend
    process creation (`0xC0000142`).
-   Constraint: Local development only. Production must use a real
    PostgreSQL with password/SSL authentication and a non-superuser
    role. The cluster and its data directory are git-ignored.

### D-015: Local API port

-   Decision: PyroX dev server runs on **127.0.0.1:8010**.
-   Reason: Port 8000 on this machine is already used by an unrelated
    project (`php -S 127.0.0.1:8000`); binding both caused request
    routing ambiguity on Windows.

### D-016: Image upload validation and private media

-   Decision: Enforce `MAX_UPLOAD_SIZE` (default 10 MB) plus Pillow
    content-sniffing/decode validation on every uploaded report image.
    Accepted formats: JPEG, PNG, WebP only. Error codes:
    `file_too_large`, `invalid_image`, `unsupported_format`,
    `image_too_large`.
-   Storage: files go under `MEDIA_ROOT/reports/` via a fresh
    `FileSystemStorage()` per operation (Django's `default_storage`
    caches `MEDIA_ROOT` at import time, so tests could not otherwise
    override it). Images are never exposed as raw paths; clients fetch
    them only through the access-controlled endpoint
    `/api/v1/waste-reports/{id}/images/{image_pk}/content/`
    (namespace `waste:`), which enforces the same ownership rules as
    the report itself.
-   Constraint: Revisit if direct-to-object-storage uploads are
    needed; then keep the same validation in a pre-sign pipeline.

### D-017: Decimal lat/lng instead of PostGIS

-   Decision: Store report coordinates as `DecimalField` lat/lng
    (plus optional accuracy) instead of a PostGIS `PointField`.
-   Reason: PostGIS is not available in the dev environment (no
    Docker; project-local cluster without PostGIS extension), and
    Phase 3 needs only persistence + ownership checks, not spatial
    queries. Decimal avoids float drift while remaining portable.
-   Constraint: If Phase 8/9 needs radius queries or route geometry,
    add PostGIS then (documented as a migration decision) or use
    haversine in Python for small data volumes.

### D-018: Rules-based plant recommender first, FAISS deferred

-   Decision: Implement plant/material recommendation as a
    transparent rules-based filter/ranker
    (`rules-filter-ranker-v1`) and do NOT use FAISS in Phase 9.
-   Reason: There is no embedding corpus or vector index behind plant
    or material profiles -- the lookup is an exact compatibility +
    availability filter followed by a haversine distance rank, which
    answers directly in Python. Claiming FAISS is necessary for this
    kind of nearest-neighbour lookup would be dishonest complexity
    (MASTER section 5.12 explicitly warns against it).
-   Constraint: Every recommendation response serves an honest
    assessment (`faiss: {used: false, reason}` naming this decision).
    Revisit FAISS only when a justified, documented embedding exists
    (e.g. a profile-similarity use case with trained or reviewed
    vectors) -- never as a wrapper around exact lookups.

### D-019: EcoCredit formula and carbon methodology are explicit and admin-approved

-   Decision: The ONLY executable EcoCredit formula is
    `credits = factor * quantity_kg` (`factor_x_quantity_v1`), stored
    on a versioned `EcoCreditRule` that is inactive until an
    administrator approves it (approval stamps who/when and
    supersedes other active versions of the same name); carbon
    savings are computed only against an active, administrator-
    approved `CarbonMethodology` that records baseline, boundaries,
    emission factor, factor source/version and geography -- without
    one, estimates are REFUSED (`methodology_not_configured`), never
    guessed.
-   Reason: MASTER_PROMPT section 5.13 forbids inventing a universal
    credit value or displaying unsupported environmental claims. A
    single explicit, configurable formula with a per-version approval
    trail keeps every ledger amount auditable (provenance
    `rule_derived` vs `manual_admin`, signed immutable rows,
    idempotency keys), and refusing carbon numbers without their
    baseline/factor/source guarantees no unsourced figure reaches a
    user. Fuel-yield prediction deliberately has NO rule fallback for
    the same reason: a rule-derived fuel number would need its own
    reviewed formula.
-   Constraint: Any new formula or emission factor must be added as a
    new rule/methodology version and go through administrator
    approval -- never by editing an approved version or hard-coding a
    factor in code. Forecast baselines stay labelled
    `baseline-naive-v1` / `rule_derived` ("NOT an ML model") and TFT
    remains `not_trained` until a reviewed dataset exists.

### D-020: Deployment ships as Docker config + gunicorn, verified-by-drill backup/restore

-   Decision: Production serving uses **gunicorn** (pinned 27.0.1)
    behind a reverse proxy, packaged in `backend/Dockerfile`
    (python:3.13-slim, migrations on start) and a root
    `docker-compose.yml` `web` service that injects settings through
    the SAME env names `config/settings.py` reads (`POSTGRES_*`,
    `DJANGO_*`) and refuses to start without `DJANGO_SECRET_KEY`;
    database backup/restore is documented with **pg_dump/pg_restore
    custom-format commands that were actually drilled against the dev
    cluster** (dump -> restore into a scratch database -> count
    verification -> drop), and monitoring is defined around the
    existing `/system/health/` + `/system/ready/` endpoints with
    console-only logs.
-   Reason: MASTER_PROMPT Phase 11 requires deployment, backup and
    monitoring instructions with commands "tested where environment
    allows". Docker is not installed on this machine, so the config
    is written to the stack's documented conventions and recorded as
    BLOCKED-verify -- never as PASS -- while the backup path, which
    CAN run here, was run end to end. `runserver` is explicitly
    dev-only; a production WSGI server was missing from requirements
    and had to be added rather than silently using the dev server.
-   Constraint: Before any real deployment, run the Docker build on a
    Docker-capable machine, complete the production checklist in
    `docs/DEPLOYMENT_GUIDE.md` (TLS, DEBUG=false, restricted hosts/
    CORS, private media), and re-run the backup/restore drill against
    the production database. Rate limits use the local cache backend;
    multi-host deployments must point throttling at Redis first.

### D-021: First training dataset (TrashNet++) and its honest class mapping

-   Decision: The YOLO baseline trains on **TrashNet++** (CC BY 4.0;
    Mendeley DOI 10.17632/mr67c82zw7.2, GitHub
    `AbdullahAlNoman20/TrashNet` commit `d77c18c0`), converted by the
    deterministic, tested `ml/scripts/convert_trashnetpp.py` into
    `ml/datasets/trashnetpp_pyrox` (2,600 images / 6,585 boxes;
    train 1,825 / val 515 / test 260 inherited from the source).
    Because the source's single `Plastics` class mixes bottles,
    baskets, plates and basins with no sub-labels, the dataset uses a
    **2-class subset** of the fixed map -- `0 other_plastic_object`,
    `1 non_plastic_unknown` (guide section 6 subset rule) -- with the
    six non-plastic source classes collapsing into
    `non_plastic_unknown`. Full record: `docs/DATASET_CARD_TRASHNETPP.md`.
-   Reason: No public dataset offers verified per-box PyroX 6-class or
    resin ground truth; inventing sub-labels would violate the
    no-fake-data rule (guide section 1). Visual sampling of annotated
    crops (saved under `%TEMP%\opencode\trashnetpp_samples\`) is the
    evidence behind the mapping. `validate_dataset.py` passes with
    exit 0 (0 errors, 0 warnings) and `train_yolo.py --dry-run`
    passes pre-flight; the converter's own 13 unit tests plus the
    existing 72 ML tests pass (85 total, exit 0).
-   Constraint: The trained detector can only separate
    "plastic object" from "non-plastic/unknown" -- every plastic
    prediction arrives as `other_plastic_object`, so the 6-class map
    needs PyroX-annotated data (review corrections) before it can be
    claimed. `decision.py`'s non-plastic check matches on **label**
    (OR with `NON_PLASTIC_CLASS_IDS={5}`), so the renumbered ID 1 in
    this dataset is handled by the label branch -- verified, not
    assumed. Metrics measured on this dataset must never be presented
    as performance on PyroX users' own photos (domain shift, card
    section 6). CC BY 4.0 attribution is recorded in the card;
    Ultralytics remains AGPL-3.0.

### D-022: SQLite is the default local database; PostgreSQL remains opt-in

-   Decision: Use SQLite at `backend/db.sqlite3` by default for local
    development. PostgreSQL remains supported when
    `DATABASE_ENGINE=postgresql` is explicitly set; Docker Compose
    selects it explicitly.
-   Reason: The user requested SQLite. Django migrations and ORM usage
    remain portable, while SQLite removes the requirement to run a
    database service for local setup.
-   Data-safety constraint: Changing engines does not copy records.
    Existing PostgreSQL data must be backed up and exported/imported
    using the procedure in `docs/DEPLOYMENT_GUIDE.md`; retain the
    PostgreSQL database and backup until row counts and application
    behaviour are verified on SQLite. No automated destructive cutover
    is performed. The former `USE_SQLITE_FALLBACK` switch is no longer
    consulted.

### D-023: Over-precise numeric input is rounded at the API boundary

-   Decision: All user-facing decimal inputs whose precision exceeds the
    column precision (GPS coordinates, location accuracy, weight and
    capacity values) are ROUNDED (half-up to the declared
    `decimal_places`) by a shared `RoundedDecimalField`
    (`backend/apps/core/fields.py`) BEFORE DRF precision validation.
    Applied to waste reports (create/update), collection requests
    (create), plant writes and capacity snapshots.
-   Reason: Real device GPS fixes and keyboards deliver far more
    decimals than the columns store (e.g. `17.441067481999999`). Plain
    DRF fields rejected these with HTTP 400
    "Ensure that there are no more than 6 decimal places.", which broke
    citizen collection-request uploads for values that were valid.
-   Constraint: Rounding must never mask invalid data. Range checks
    (`min_value`/`max_value`, re-declared wherever fields are made
    explicit), `max_digits` and the model's `full_clean()` rules are
    unchanged and still reject out-of-range input with 400. Regression
    tests: `backend/tests/test_numeric_rounding.py`.

### D-024: YOLO weights are located by `YOLO_WEIGHTS_PATH` (repo-relative default)

-   Decision: The backend locates trained YOLO weights via the
    `YOLO_WEIGHTS_PATH` environment variable, defaulting to
    `ml/artifacts/yolo11n_baseline/weights/best.pt` (the actual output
    of `ml/scripts/train_yolo.py`) resolved against the repository root.
    Relative paths never depend on the server's working directory.
    *Correction 2026-11-20:* the default previously read
    `ml/artifacts/yolo11n_baseline/best.pt`, missing the `weights/`
    subdirectory ultralytics creates. First real training completed
    successfully but the backend still reported `not_trained` because of
    it. Three places were wrong in the same way and are now fixed:
    `train_yolo.py`'s artifact check (it printed "produced no weight
    files" for a run that had just written them, exiting 1),
    `eval_yolo.py`'s `find_weights()` (it reported `not_trained` and
    could not evaluate), and this default + `.env.example`. The adapter's
    metadata lookup now also checks one level above the weights file so
    `run_metadata.json` still resolves -- provenance stays
    `best.pt@<sha256>` instead of degrading to the bare file name.
-   Reason: `.env`/`.env.example` previously documented a
    `YOLO_MODEL_PATH` key that no code read, so the adapter always saw
    an empty path (`not_configured`) even after training produced
    weights. `train_yolo.py` now also resolves a relative `project`
    from the config against the repo root (ultralytics would otherwise
    nest it under its own runs directory and the script reported "no
    weight files" after a successful run).
-   Status semantics (unchanged, honest): empty path →
    `not_configured`; path set but file missing → `not_trained`; file
    present + ultralytics importable → `ready`. While training runs the
    backend reports `not_trained` and decisions degrade to
    `incomplete`/`manual_intake`, never a synthetic prediction.
-   Dead keys removed from `.env.example`:
    `YOLO_MODEL_PATH`, `CLASSIFICATION_MIN_YOLO_CONFIDENCE`,
    `CLASSIFICATION_MIN_OCR_CONFIDENCE`,
    `CLASSIFICATION_PROVISIONAL_THRESHOLD`, `OCR_ENABLED`,
    `RECYCLABILITY_MODEL_PATH` (never read). Real knobs:
    `CLASSIFICATION_UNKNOWN_THRESHOLD`, `CLASSIFICATION_THRESHOLD_VERSION`,
    `CLASSIFICATION_RULES_VERSION`, `YOLO_CONFIDENCE_THRESHOLD`,
    `OCR_LANGUAGES`.

### D-025: The mobile app is citizen + collector; operations and management live in the web dashboard

-   Decision: The Flutter app is scoped to **citizen** and
    **collector** only. Every dispatcher / manager / administrator
    operation moves to the server-rendered dashboard
    (`/dashboard/`, D-006 superseded):

    -   **citizen:** report waste, my reports, my collection
        requests (+ create), EcoCredits, statistics, read-only plants;
        no routes.
    -   **collector:** assigned collection work (`mine=1`), own
        routes, read-only plants, and waste-report status management;
        no report creation, no statistics, no EcoCredits, no
        dispatcher UI.
    -   **plant_manager / administrator:** the web dashboard only --
        overview, collection (incl. detail with assign + status
        transitions), waste reports (admin status actions, manager
        read-only), routes (list + plan + stop reorder), plants
        (create/edit = admin; capacity snapshots = admin/manager;
        accepted-materials editor = admin), review queue, accounts
        (admin), credit rules (admin).

    Dashboard pages added for this: `/dashboard/reports/`,
    `/dashboard/collection/<id>/`, `/dashboard/routes/`,
    `/dashboard/routes/<id>/`, `/dashboard/plants/new|<id>/edit|
    <id>/capacity|<id>/materials/`.
-   Reason: one app serving four roles had grown role branches in
    every screen; the operations (assignment, route planning, plant
    CRUD) are desk work that belongs in the dashboard the managers
    already use, while the app's field/citizen flows stay simple.
-   Security boundary unchanged: this is a **UI split, not a
    permission change**. Backend permissions are untouched -- e.g.
    `POST /waste-reports/` and `POST /collection-requests/` still
    accept any authenticated role (hiding the button in the app is
    not security), report status still requires collector/admin, and
    every `/dashboard/` view keeps its own `dashboard_required` /
    `admin_required` gate with 403 enforced server-side. Public
    self-registration still forces `citizen`; the dashboard
    Add-account form (see the 2026-11-18 session entry) remains the
    only in-app role assignment.
-   Status: Phase A (dashboard operations) implemented in this
    session (commit `1c4bd79`); Phase B (app role scope + login
    refusal for manager/admin + collector report review screen)
    implemented in the same session; Phase C
    (drawer/profile/change-password) and Phase D (password reset)
    follow as separate commits.

### D-026: Shipped YOLO weights are a 7-class polymer detector; metadata is stale

-   Decision: Treat `ml/artifacts/yolo11n_baseline/weights/best.pt`
    as the detector actually on disk: a 7-class polymer model
    (`1-PET`, `2-HDPE`, `3-PVC`, `4-LDPE`, `5-PP`, `6-PS`,
    `7-OTHER`). Normalize those numbered labels to resin codes in the
    decision engine (`backend/ai/decision.py`) and never infer a
    polymer from an object-level label.
-   Context: `run_metadata.json` still describes an earlier 2-class
    TrashNet++ run and a different weights hash, while the checked-in
    weights were replaced afterwards. The checked-in dataset remains
    2-class, so the shipped 7-class weights cannot be reproduced from
    it as-is. See
    `ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md`.
-   Versioning: the adapter hashes the actual weights file
    (`best.pt@42425d04ea02`) instead of trusting
    `run_metadata.json`, so a replaced file cannot inherit a stale
    version.
-   Status: implemented 2026-11-27; real inference verified on
    dataset photos, and the Flutter report form auto-selects the
    matching seeded category only when the backend decision is not
    unknown. Reproducing the weights still requires a reviewed
    7-class dataset.

### D-027: Backend-served YOLO weights, one cached model, OCR independent

-   Decision: The backend serves the trained detector from its own
    model directory:
    `YOLO_WEIGHTS_PATH=ml/artefacts/models/best.pt` (resolved against
    `BASE_DIR`, i.e. `backend/`, never the process working directory).
    `last.pt` is kept only as a fallback
    (`YOLO_FALLBACK_WEIGHTS_PATH`) and is selected only when the
    primary file is missing. The classification service caches one
    `YoloDetector` per process and the adapter loads the Ultralytics
    model lazily, once, behind a lock; model load and inference errors
    are logged with the real exception and reported as `error` with
    that detail.
-   OCR is a separate optional evidence source. `OCR_ENABLED=false` or
    a missing `easyocr` package reports `not_configured` for OCR only;
    YOLO detection continues. OCR absence is never treated as negative
    polymer evidence and never produces fabricated text.
-   Context: the user deployed `best.pt`/`last.pt` under
    `backend/ml/artefacts/models/`, but the backend still defaulted to
    the repo-level training artifact, constructed a new detector for
    every upload, and the Flutter status message conflated detector and
    OCR availability ("plastic detector and OCR are not available").
-   API compatibility: no schema change. Adapter details are stored in
    the existing `decision` JSON (`yolo_status`, `yolo_detail`,
    `yolo_model`, `yolo_model_name`, `ocr_status`, `ocr_detail`,
    `ocr_model`, `detection_available`, `ocr_available`), and the
    serializer exposes derived read-only fields with fallbacks for old
    rows: `detection_available`, `ocr_available`, `detection_model`,
    `detection_confidence`, `yolo_detail`, `ocr_detail`.
-   Diagnostics: `python manage.py check_yolo [--image photo.jpg]
    [--json]` checks the resolved path, file readability, dependencies,
    class map and optional real inference; it exits non-zero when the
    detector is unusable. `/api/v1/system/model-status/` reports YOLO
    with its real weights name/version and OCR as a separate optional
    row.
-   Status: implemented 2026-11-30. Real HTTP upload on a restarted
    backend returned `detection_available=true`,
    `detection_model=best.pt`, `5-PP` at `0.656403`; with
    `OCR_ENABLED=false` the same photo still returned PP while OCR was
    `not_configured`. Missing and corrupt weights files produced
    `not_trained`/`error` with actionable details and exit code 1.

## Pending decisions

-   Hosting provider and production environment.
-   Map/routing provider and API keys.
-   Notification provider.
-   Local bin colour rules and target region.
-   ~~Dataset sources and final class taxonomy.~~ -- resolved by
    D-021 (TrashNet++, 2-class subset of the fixed 6-class map; full
    6-class taxonomy still needs PyroX-annotated data).
-   ~~Whether a separate web-based admin dashboard is required.~~ --
    resolved by D-006 (superseded 2026-11-14) and D-025 (2026-11-19):
    the dashboard exists and now owns all manager/admin operations.
