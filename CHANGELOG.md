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

### Not yet implemented

-   Flutter application (Phase 2 next).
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
