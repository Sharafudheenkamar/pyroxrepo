# PyroX Development Progress

**Project:** PyroX -- An AI-Driven Pyrolysis Management System\
**Repository status:** Phases 0-1 complete (backend foundation live on
PostgreSQL); Phase 2 (Flutter foundation) next.\
**Last updated:** 2026-11-12\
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
-   [ ] Phase 2 Flutter foundation.
-   [ ] Phase 3 waste reporting.
-   [ ] Phase 4 YOLOv11 dataset/training/inference pipeline.
-   [ ] Phase 5 OCR and hybrid decision engine.
-   [ ] Phase 6 Random Forest recyclability pipeline.
-   [ ] Phase 7 history, corrections and dashboard.
-   [ ] Phase 8 collection and route management.
-   [ ] Phase 9 plant management and recommendations.
-   [ ] Phase 10 XGBoost, EcoCredits and TFT forecasting.
-   [ ] Phase 11 hardening and deployment.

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

**Status:** NOT STARTED - \[ \] Flutter project. - \[ \]
Theme/navigation/state management. - \[ \] API client. - \[ \]
Authentication screens. - \[ \] Tests and static analysis.

### Phase 3 -- Waste reporting

**Status:** NOT STARTED - \[ \] Report/image models. - \[ \] Secure
upload. - \[ \] Report APIs. - \[ \] Flutter report flow. - \[ \]
Integration tests.

### Phase 4 -- YOLOv11

**Status:** NOT STARTED - \[ \] Dataset source/licence review. - \[ \]
Class taxonomy. - \[ \] Annotation conversion/validation. - \[ \]
Training script. - \[ \] Evaluation report. - \[ \] Inference adapter. -
\[ \] Real checkpoint training and verification.

### Phase 5 -- OCR and hybrid

**Status:** NOT STARTED - \[ \] EasyOCR integration. - \[ \] Resin-code
normalization. - \[ \] Rule engine. - \[ \] Confidence/unknown policy. -
\[ \] Conflict/manual review flow.

### Phase 6 -- Random Forest

**Status:** NOT STARTED - \[ \] Feature schema. - \[ \] Ground-truth
label definition. - \[ \] CSV template. - \[ \] Data validation. - \[ \]
Baseline and Random Forest training. - \[ \] Evaluation/calibration. -
\[ \] Inference integration.

### Phase 7 -- History and analytics

**Status:** NOT STARTED - \[ \] Classification history. - \[ \]
Immutable correction events. - \[ \] Reviewed dataset export. - \[ \]
Real statistics APIs. - \[ \] Flutter dashboard.

### Phase 8 -- Collection and routes

**Status:** NOT STARTED - \[ \] Collection requests. - \[ \]
Collector/vehicle assignment. - \[ \] DBSCAN clustering. - \[ \] Route
baseline and map. - \[ \] Status tracking and tests.

### Phase 9 -- Plants

**Status:** NOT STARTED - \[ \] Plant profiles. - \[ \] Accepted
material rules. - \[ \] Capacity/availability. - \[ \] Explainable
recommendation. - \[ \] FAISS assessment/integration if justified.

### Phase 10 -- Predictions

**Status:** NOT STARTED - \[ \] Fuel target/data requirements. - \[ \]
EcoCredit formula approval. - \[ \] XGBoost pipeline. - \[ \]
Time-series data assessment. - \[ \] TFT or documented baseline. - \[ \]
Carbon methodology documentation.

### Phase 11 -- Release

**Status:** NOT STARTED - \[ \] End-to-end tests. - \[ \] Security
review. - \[ \] Performance review. - \[ \] Deployment configuration. -
\[ \] Backup/restore guide. - \[ \] Demo guide.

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

## Required update format for future sessions

Append a dated entry containing: - Phase/task and status. - Files
created/changed. - What is implemented. - Commands/tests run and actual
results. - Blockers/assumptions. - Exact next task.
