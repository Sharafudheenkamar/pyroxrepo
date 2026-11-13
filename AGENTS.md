# AGENTS.md -- PyroX project instructions for coding agents

**Project:** PyroX -- An AI-Driven Pyrolysis Management System.
**Primary instructions:** `MASTER_PROMPT.md` (read it in full before
large tasks). This file is the short operational summary.

## 1. What this project is

An integrated waste-reporting, plastic-identification,
recyclability-assessment, collection and pyrolysis-**management**
platform. The app never runs pyrolysis itself; it manages information,
logistics and estimates around a physical operation. Environmental,
safety and regulatory decisions belong to qualified operators and
authorities.

## 2. Stack (do not silently substitute)

-   Backend: Python 3.13, Django 5.2 LTS, Django REST Framework,
    PostgreSQL 17/18 (SQLite only as a documented quick-bootstrap
    fallback, see `docs/DECISIONS.md`).
-   Frontend: Flutter stable (3.47.x), Dart 3.13, Material 3,
    Riverpod state management, Android-first.
-   AI/ML: Ultralytics YOLO11, EasyOCR, scikit-learn RandomForest,
    DBSCAN, optional FAISS/XGBoost/TFT (data-gated), all behind service
    adapters under `backend/ai/`.
-   Tooling: Git, `.env` config, Docker Compose (PostgreSQL/Redis) for
    environments that have Docker, pytest, `flutter analyze`,
    `flutter test`.

If a dependency is incompatible, explain the problem and propose the
smallest safe alternative before changing anything.

## 3. Repository layout

``` text
backend/     Django project: config/ (settings, urls), apps/ (accounts,
             waste, classification, recyclability, collection, plants,
             credits, analytics, notifications, audit), ai/ (service
             adapters), tests/, requirements/
mobile/      Flutter app (lib/app, lib/core, lib/features, test/)
ml/          datasets/, configs/, scripts/, artifacts/, reports/ (large
             binaries and datasets are git-ignored)
infra/       docker/ and scripts/
docs/        all planning documents, decisions, checklists
```

## 4. Commands (run from repo root)

Backend:

```powershell
cd backend
python -m venv ..\.venv; ..\.venv\Scripts\Activate.ps1
pip install -r requirements\requirements.txt
..\infra\scripts\start-pg-dev.ps1   # dev PostgreSQL on 127.0.0.1:5440
python manage.py migrate
python manage.py test            # Django test runner
python manage.py runserver 127.0.0.1:8010   # port 8000 taken on this machine
```

Optional PostgreSQL via Docker Compose (requires Docker):
`docker compose up -d db`.

Flutter:

```powershell
cd mobile
flutter pub get
flutter analyze
flutter test
```

ML scripts live in `ml/scripts/` and are invoked explicitly; never
start training without a valid, documented dataset.

## 5. Coding conventions

-   Django apps are small and single-purpose; business logic lives in
    services, not views or serializers.
-   All AI/ML calls go through typed adapters in `backend/ai/` so a
    model swap never touches view code.
-   API endpoints are versioned under `/api/v1/`; consistent JSON
    error shape `{code, message, details?}`; ISO-8601 UTC timestamps;
    pagination on list endpoints.
-   Backend enforces every permission. Hiding a Flutter button is not
    security. Enforce ownership/assignment checks to prevent IDOR.
-   Flutter: Riverpod for state, typed API models, centralized error
    handling and token refresh; every screen has loading, empty, error
    and retry states.
-   Use deterministic random seeds for anything ML-related.

## 6. Safety and honesty rules (never violate)

1.  **No fake AI output.** Never generate synthetic predictions and
    present them as model output. A model that is not trained reports
    `not_trained` / `insufficient_data` / `not_configured`.
2.  **No hardcoded dashboard data.** Charts and statistics must come
    from real API aggregations over persisted records.
3.  **No fake metrics.** Only record test results that actually ran;
    a command that could not run is `BLOCKED`, not `PASS`.
4.  **No secret leakage.** `.env` is git-ignored; never commit
    credentials, tokens, datasets or large model weights.
5.  **Immutability.** Original classification results are immutable;
    corrections are separate review events.
6.  **Provenance.** Every estimate states whether it is measured,
    user-entered, rule-derived or model-predicted. Combined
    confidences that are not calibrated are labelled "heuristic
    score".
7.  **Phase order.** Do not skip phases or mark a task `DONE` without
    implementation + integration + tests + documentation.
8.  **Update `DEVELOPMENT_PROGRESS.md`** before and after every
    meaningful work session using the required entry format.

## 7. Definition of done (per task)

Implemented, wired into the app, tested (real command output
recorded), documented, progress file updated. Skipped tests never
count as passing.
