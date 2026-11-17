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
    rules); approval reuses `credits.services.approve_rule`. Django
    `/admin/` is still unmounted and has no superuser.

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

### D-009: Local database strategy (Phase 0 environment finding)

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

## Pending decisions

-   Hosting provider and production environment.
-   Map/routing provider and API keys.
-   Notification provider.
-   Local bin colour rules and target region.
-   ~~Dataset sources and final class taxonomy.~~ -- resolved by
    D-021 (TrashNet++, 2-class subset of the fixed 6-class map; full
    6-class taxonomy still needs PyroX-annotated data).
-   Whether a separate web-based admin dashboard is required.
