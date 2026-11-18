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
| AI/ML | Ultralytics YOLO11, EasyOCR, scikit-learn RandomForest, DBSCAN; XGBoost/TFT/FAISS/GNN are data-gated optional components |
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
