# PyroX Deployment Guide (to be completed during implementation)

## Local development prerequisites

-   Git.
-   Python supported version.
-   Flutter stable and Dart SDK.
-   Android Studio or Android SDK/emulator.
-   PostgreSQL (or Docker).
-   OpenCode.
-   Optional NVIDIA GPU/CUDA for faster model training/inference.

## Environment

Create `.env` from `.env.example`. Do not commit `.env`.

Expected configuration categories: - Django secret key and debug flag. -
Allowed hosts and CORS origins. - Database connection. - Media
storage. - Token settings. - Optional Redis/Celery. - Optional
maps/routing credentials. - Optional notification credentials.

## Local start (verified during Phase 1, 2026-11-12)

Run from the repository root in PowerShell:

1.  **Start the development PostgreSQL cluster** (no Docker needed):

    ```powershell
    .\infra\scripts\start-pg-dev.ps1      # cluster on 127.0.0.1:5440, db "pyrox"
    ```

    Alternative with Docker: `docker compose up -d db` and set
    `POSTGRES_PORT=5432` in `.env`.

2.  **Environment file:**

    ```powershell
    Copy-Item .env.example .env           # then edit values as needed
    ```

    The `.env` on this machine targets the dev cluster
    (`POSTGRES_PORT=5440`, trust auth, localhost only).

3.  **Backend virtualenv and dependencies:**

    ```powershell
    cd backend
    python -m venv ..\.venv
    ..\.venv\Scripts\Activate.ps1
    pip install -r requirements\requirements.txt
    ```

4.  **Migrate and create an administrator:**

    ```powershell
    python manage.py migrate
    python manage.py createsuperuser       # email + password
    ```

5.  **Run the API** (port 8010; port 8000 is occupied on this
    machine, see `docs/DECISIONS.md` D-015):

    ```powershell
    python manage.py runserver 127.0.0.1:8010
    ```

    Verify: `GET http://127.0.0.1:8010/api/v1/system/health/` ->
    `{"status": "ok"}` and `GET /api/v1/system/ready/` ->
    `{"status": "ready", "database": "ok"}`.
    API docs: `http://127.0.0.1:8010/api/v1/docs/`.

6.  **Run backend tests:**

    ```powershell
    python manage.py test        # creates/drops a "test_pyrox" database
    ```

7.  **Flutter app** (Phase 2+): configure the API base URL
    `http://10.0.2.2:8010` for the Android emulator, then
    `flutter pub get`, `flutter analyze`, `flutter test`,
    `flutter run`.

8.  **Stop the dev database** when finished:

    ```powershell
    ..\infra\scripts\stop-pg-dev.ps1
    ```

## Docker deployment (Phase 11 configuration)

The repository root `docker-compose.yml` defines three services:

-   `db` -- PostgreSQL 17 with a persistent volume (`pyrox_pgdata`).
-   `redis` -- optional (profile `tasks`), for background workers.
-   `web` -- the backend image built from `backend/Dockerfile`
    (Python 3.13 slim, `pip install -r requirements`, migrations on
    start, served by **gunicorn** -- never `runserver` in production).

```powershell
Copy-Item .env.example .env        # set DJANGO_SECRET_KEY at minimum
docker compose up -d db web
docker compose ps                  # db healthy, web running
curl http://127.0.0.1:8000/api/v1/system/health/
```

Environment for `web` is injected by compose (database host `db`,
`POSTGRES_*` names as read by `backend/config/settings.py`).
**Verification status: BLOCKED** -- Docker is not installed on the
development machine, so `docker build` / `docker compose up` was not
run; the configuration follows the stack conventions but is not
claimed as tested.

Production hardening beyond compose:

-   Put a reverse proxy (nginx/Caddy) in front for TLS; set
    `DJANGO_DEBUG=false`, an explicit `DJANGO_ALLOWED_HOSTS` and
    `DJANGO_CSRF_TRUSTED_ORIGINS`.
-   Serve media from the proxy or object storage, not gunicorn.
-   Run migrations as a separate one-off job for zero-downtime
    deploys (`docker compose run --rm web python manage.py migrate`).

## Backup and restore (drill run and verified 2026-11-14)

The dev cluster (`infra/scripts/start-pg-dev.ps1`, port **5440**,
trust auth, local only) is backed up with PostgreSQL 18's `pg_dump`
(`C:\Program Files\PostgreSQL\18\bin\`).

**Backup (custom format, compressed):**

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" `
    -h 127.0.0.1 -p 5440 -U postgres -Fc `
    -f "$env:TEMP\pyrox_backup_$(Get-Date -Format yyyyMMdd).dump" pyrox
```

**Restore into a scratch database (drill, does not touch live data):**

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -h 127.0.0.1 -p 5440 -U postgres pyrox_restore_test
& "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" `
    -h 127.0.0.1 -p 5440 -U postgres -d pyrox_restore_test `
    "$env:TEMP\pyrox_backup_20261114.dump"
# verify row counts, then:
& "C:\Program Files\PostgreSQL\18\bin\dropdb.exe" -h 127.0.0.1 -p 5440 -U postgres pyrox_restore_test
```

**Restore over the live database (disaster recovery):**

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_restore.exe" `
    -h 127.0.0.1 -p 5440 -U postgres --clean --if-exists -d pyrox `
    "$env:TEMP\pyrox_backup_20261114.dump"
```

For Docker deployments use the containerized tools instead:
`docker compose exec db pg_dump -U pyrox -Fc -f /tmp/pyrox.dump` and
`docker compose exec -T db pg_restore -U pyrox -d pyrox --clean --if-exists < /tmp/pyrox.dump`.

Schedule: take a backup before every deploy/migration and on a daily
cadence; keep dumps outside the repository (`.gitignore` already
excludes data directories). **A restore drill is part of the
production checklist -- an untested backup is not a backup.**

**Drill result (2026-11-14, dev cluster port 5440):** `pg_dump -Fc`
exit 0 (146,068-byte dump) -> `createdb pyrox_restore_test` ->
`pg_restore` exit 0 -> row counts matched the source (7 users, 1
waste report, 1 credit transaction, 2 forecasts) -> `dropdb` exit 0.
The live database was not modified.

## Monitoring and logging (Phase 11)

-   **Health endpoints:** `GET /api/v1/system/health/` (liveness,
    `{"status": "ok"}`) and `GET /api/v1/system/ready/` (readiness,
    checks the database). Point container/orchestrator probes at
    `/ready/` so a DB outage takes the instance out of rotation.
-   **Log pipeline:** Django `LOGGING` writes to the console handler
    only (`DJANGO_LOG_LEVEL`, default `INFO`) -- `docker logs` or the
    host journald picks it up; no files to rotate inside the image.
    Logs contain request paths, status codes and levels only:
    passwords, tokens, authorization headers and request bodies are
    never logged (see `config/settings.py` LOGGING and the security
    review in `docs/HARDENING.md`).
-   **What to alert on:** repeated `5xx` responses (server_error
    code), `429` spikes (throttling engaged = abuse or a runaway
    client), `/ready/` failures (database down), migration failures
    at deploy time, and disk usage on the PostgreSQL volume.
-   **Audit trail:** classification corrections, route overrides,
    credit postings and carbon methodology approvals carry their own
    provenance columns (`approved_by`, `posted_by`, `actor`) -- use
    them for incident review rather than trusting log lines.
-   **Rate limits:** `THROTTLE_ANON_RATE` / `THROTTLE_USER_RATE`
    (requests/minute) are env-tunable; raise them deliberately, not
    silently.

## Model assets

-   Keep large weights outside Git unless project policy explicitly
    allows them.
-   Document artifact path, hash, version, training dataset and metrics.
-   Application must work safely when model files are absent by
    reporting model unavailable.

## Production checklist

-   HTTPS.
-   Secure secrets.
-   DEBUG disabled.
-   Restricted CORS/hosts.
-   Database backups and restore test.
-   Private media storage.
-   Monitoring and logs.
-   Background worker supervision if enabled.
-   Migration and rollback plan.
-   Model artifact deployment and rollback plan.
-   Privacy notice and data-retention configuration.
