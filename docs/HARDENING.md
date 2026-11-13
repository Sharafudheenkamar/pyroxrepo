# PyroX Hardening Review (Phase 11)

Security, performance and operations review of the finished backend.
Every claim below is backed by a regression test in
`backend/tests/test_security.py` or `backend/tests/test_e2e_flows.py`
(run: `python manage.py test tests.test_security tests.test_e2e_flows`),
so the review cannot silently rot as the code changes.

## 1. Authorization and IDOR

Finding: object endpoints must never reveal or mutate another user's
records by guessing an id.

-   Owner-scoped reads return **404** (not 403) for foreign ids on
    `/waste-reports/{id}/` and `/collection-requests/{id}/`, so
    existence is not leaked beyond ownership. Lists are filtered to
    the requester server-side.
-   `/credits/transactions/` and `/credits/account/` are always the
    **requester's own** ledger/account; another user's rows are never
    present and balances start at `0.0000`.
-   Role checks (admin-only rule posting/approval, plant CRUD,
    methodology approval, forecast runs) are enforced in
    `permission_classes` on the server. Hiding a Flutter button is
    cosmetic; the backend is the only enforcement layer.
-   Registered by: `IdorTests`, `AnonymousDenialTests` (14 GET + 6
    POST endpoints refused with 401 when anonymous).

## 2. Mass assignment

Finding: client-supplied privilege fields must never reach the
database.

-   `RegisterSerializer` marks `role` read-only and forces
    `citizen` in `create()`; `is_superuser`/`is_staff` are not in
    `fields` at all.
-   `UserSerializer` (`PATCH /me/`) marks `role`, `email`,
    `date_joined` read-only -- a profile update cannot escalate.
-   Registered by: `MassAssignmentTests`.

## 3. Upload abuse

Finding: image uploads are an untrusted binary surface.

-   `apps/waste/services.validate_image_upload` enforces, in order:
    **size gate first** (`MAX_UPLOAD_SIZE`, default 10 MB -- a
    multi-megabyte file is rejected before any further processing),
    SHA-256 hashing, Pillow magic-byte format sniff, then a real
    decode with pixel/dimension limits. A `.png` that is not a PNG
    (or is truncated) is refused.
-   Failures surface as the `{code: "validation_error"}` contract,
    never a500 and never a stored corrupt file.
-   Registered by: `UploadAbuseTests` (oversized valid PNG, non-image
    payload).

## 4. Rate limiting

Finding: credential endpoints need a brute-force guard.

-   DRF throttling is configured globally: `anon` 60/min,
    `user` 300/min (env-tunable via `THROTTLE_ANON_RATE` /
    `THROTTLE_USER_RATE`); `/auth/login/` and `/auth/register/`
    additionally declare `throttle_scope = "anon"`.
-   Throttled responses use the normal error contract with
    `code: "throttled"` and HTTP 429.
-   The Django test runner clears the default throttle classes so
    rate limits never mask other test results (documented in
    `config/settings.py`); `RateLimitTests` re-attaches a
    2/min `AnonRateThrottle` to the real `LoginView` to prove the
    wiring end to end.
-   Registered by: `RateLimitTests`.

## 5. Host header and origins

Finding: with `DEBUG=false`, a request for an unknown `Host` must be
rejected before reaching any view (password-reset poisoning, cache
poisoning).

-   `ALLOWED_HOSTS` comes from `DJANGO_ALLOWED_HOSTS` (default
    `localhost,127.0.0.1`); `CSRF_TRUSTED_ORIGINS` and
    `CORS_ALLOWED_ORIGINS` are explicit env lists, never `*`.
-   Registered by: `HostHeaderTests` (DEBUG=False: bad host -> 400,
    configured host -> 200).

## 6. Secret handling and log hygiene

-   `.env` is git-ignored; `.env.example` carries placeholders only.
    `SECRET_KEY` has a dev-only default that must be replaced for
    any shared environment (compose refuses to start `web` without
    `DJANGO_SECRET_KEY`).
-   `config/settings.py` LOGGING writes request paths/status/level
    to the console only. The custom exception handler
    (`config/api.py`) returns `{code, message, details?}` and never
    exposes internal paths, tokens or stack traces; Django's default
    500 page is replaced with a JSON body.
-   JWT lifetimes are env-configurable (30 min access / 14 days
    refresh by default); logout blacklists the refresh token.

## 7. Data integrity invariants (defense in depth)

-   `EcoCreditTransaction` is immutable at the model layer
    (`save()`/`delete()` raise) with a unique `idempotency_key` --
    replays can never double-credit and amounts are computed
    server-side from an administrator-approved rule.
-   Original classification results are immutable; corrections are
    separate review events (Phase 4/5 rules, unchanged here).
-   Carbon estimates are refused without an approved methodology
    (`methodology_not_configured`); predictions report honest
    statuses instead of invented numbers.

## 8. Performance review (Phase 11)

Hot list/sort paths gained composite/descending indexes
(migrations `waste/0003`, `predictions/0003`, `credits/0002`):

| Query path | Index |
| --- | --- |
| `WasteReport` list + analytics date scans (`ORDER BY -created_at`) | `waste_wastereport(-created_at)` |
| Forecast list (`ORDER BY -generated_at`) | `predictions_forecast(-generated_at)` |
| Credit ledger (`account` + newest first) | `credits_ecocredittransaction(account, -created_at)` |

Pre-existing indexes kept: `ClassificationJob(user, -created_at)` +
`(evidence_status)`, `CollectionRequest(status, -created_at)`,
`User.email` (unique), FK columns (Django default), `status` on
`WasteReport`. Aggregations in `apps/analytics/services.py` run over
these indexes; no N+1 patterns were found (list views use
`select_related`). Further scaling (read replicas, materialized
rollups) is deliberately out of scope until real traffic data
exists -- no capacity claims are made without measurements.

## 9. Deployment posture

See `docs/DEPLOYMENT_GUIDE.md`: gunicorn behind a reverse proxy,
DEBUG off, explicit hosts/CSRF/CORS, health/readiness probes, console
logs, backup/restore drill (run 2026-11-14). Docker configuration is
written but **not verified** (no Docker on the dev machine -- recorded
as BLOCKED, never as PASS).

## Known limitations (honest list)

-   Rate limiting uses the local cache backend; multi-worker/multi-
    host deployments need a shared cache (Redis) for global limits.
-   No WAF/TLS termination configured here -- belongs to the reverse
    proxy layer.
-   No automated dependency-vulnerability scanning in CI yet.
-   Docker image build/run unverified (BLOCKED above).
