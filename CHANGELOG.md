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
