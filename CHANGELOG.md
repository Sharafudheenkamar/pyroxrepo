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
