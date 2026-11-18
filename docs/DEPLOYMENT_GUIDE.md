# PyroX Deployment Guide (to be completed during implementation)

## Local development prerequisites

-   Git.
-   Python supported version.
-   Flutter stable and Dart SDK.
-   Android Studio or Android SDK/emulator.
-   SQLite (included with Python); PostgreSQL is optional for deployments
    that explicitly configure it.
-   OpenCode.
-   Optional NVIDIA GPU/CUDA for faster model training/inference.

## Environment

Create `.env` from `.env.example`. Do not commit `.env`.

Expected configuration categories: - Django secret key and debug flag. -
Allowed hosts and CORS origins. - Database connection. - Media
storage. - Token settings. - Optional Redis/Celery. - Optional
maps/routing credentials. - Optional notification credentials.

## Local start (SQLite)

Run from the repository root in PowerShell:

1.  **Environment file:**

    ```powershell
    Copy-Item .env.example .env           # then edit values as needed
    ```

2.  **Backend virtualenv and dependencies:**

    ```powershell
    cd backend
    python -m venv ..\.venv
    ..\.venv\Scripts\Activate.ps1
    pip install -r requirements\requirements.txt
    ```

3.  **Migrate and create an administrator:**

    ```powershell
    python manage.py migrate
    python manage.py createsuperuser       # email + password
    ```

    The command creates a Django superuser with the PyroX administrator
    role. Open `http://127.0.0.1:8010/admin/` directly or use the
    `Django Admin` option in the dashboard. The link is shown only to
    administrator-role staff users; Django Admin itself enforces
    active/staff status and model permissions.

4.  **Run the API** (port 8010; port 8000 is occupied on this
    machine, see `docs/DECISIONS.md` D-015):

    ```powershell
    python manage.py runserver 127.0.0.1:8010
    ```

    Verify: `GET http://127.0.0.1:8010/api/v1/system/health/` ->
    `{"status": "ok"}` and `GET /api/v1/system/ready/` ->
    `{"status": "ready", "database": "ok"}`.
    API docs: `http://127.0.0.1:8010/api/v1/docs/`.

5.  **Run backend tests:**

    ```powershell
    python manage.py test        # creates/drops a "test_pyrox" database
    ```

6.  **Flutter app** (Phase 2+): configure the API base URL
    `http://10.0.2.2:8010` for the Android emulator, then
    `flutter pub get`, `flutter analyze`, `flutter test`,
    `flutter run`.

## PostgreSQL-to-SQLite data transfer

Changing `DATABASE_ENGINE` never copies or deletes records. Keep the
PostgreSQL database intact until the SQLite copy is verified. The
following PowerShell procedure creates a PostgreSQL backup, exports a
Django fixture, imports it into a separate SQLite staging file, and
checks SQLite integrity before cutover. It does not overwrite an
existing `backend/db.sqlite3`.

1. Stop application processes that write to either database. Back up
   PostgreSQL using the matching `pg_dump` version and a destination
   outside the repository. For the project-local cluster, use the
   commands in [Backup and restore](#backup-and-restore).
2. From the repository root, create unique paths for the backup
   fixture and staging database. Export PostgreSQL records. Set
   `DATABASE_ENGINE` only for this process; keep the existing
   `POSTGRES_*` settings available through `.env`.

   ```powershell
   Set-Location backend
   $stamp = Get-Date -Format yyyyMMddHHmmss
   $fixture = Join-Path $env:TEMP "pyrox-postgres-data-$stamp.json"
   $stagingDb = Join-Path $env:TEMP "pyrox-migrated-$stamp.sqlite3"
   $env:DATABASE_ENGINE = "postgresql"
   ..\.venv\Scripts\python.exe manage.py dumpdata `
       --natural-foreign --natural-primary `
       --exclude contenttypes --exclude auth.permission `
       --output $fixture
   Remove-Item Env:DATABASE_ENGINE
   ```

3. Build a fresh staging database and load the fixture. The explicit
   `SQLITE_NAME` prevents an existing SQLite file from being touched.

   ```powershell
   $env:DATABASE_ENGINE = "sqlite"
   $env:SQLITE_NAME = $stagingDb
   ..\.venv\Scripts\python.exe manage.py migrate
   ..\.venv\Scripts\python.exe manage.py loaddata `
       $fixture
   ```

   Compare each model's fixture row count with the staging database:

   ```powershell
   $env:FIXTURE_PATH = $fixture
   ..\.venv\Scripts\python.exe manage.py shell -c 'import json, os; from collections import Counter; from django.apps import apps; rows=json.load(open(os.environ["FIXTURE_PATH"], encoding="utf-8")); expected=Counter(row["model"] for row in rows); actual={label: apps.get_model(label)._base_manager.count() for label in expected}; print("Fixture:", dict(expected)); print("SQLite:", actual); assert dict(expected) == actual, "Imported model counts do not match fixture"'
   ```

   The command must exit successfully and show identical per-model
   counts. Also inspect the imported records in Django Admin or the
   application. `dumpdata` does not include uploaded file contents;
   preserve `backend/media` (or copy it separately without deleting the
   source) so stored report-image paths remain valid. Validate SQLite
   itself:

   ```powershell
   ..\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'$stagingDb'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"
   ```

   The integrity result must be `ok`. Inspect imported records and run
   the backend tests against the staging database before replacing the
   default path. If counts differ, stop; preserve both the PostgreSQL
   source and staging file and investigate.
4. Only after verification, promote the staging file while the app is
   stopped and only if the default path does not already exist:

   ```powershell
   if (Test-Path .\db.sqlite3) {
       throw "backend\db.sqlite3 already exists; preserve it and choose a separate SQLITE_NAME."
   }
   Move-Item $stagingDb .\db.sqlite3
   Remove-Item Env:DATABASE_ENGINE, Env:SQLITE_NAME, Env:FIXTURE_PATH `
       -ErrorAction SilentlyContinue
   ```

   If an SQLite file is already there, preserve it and choose a
   different configured `SQLITE_NAME` rather than overwriting it. Keep
   the PostgreSQL backup and source database until the SQLite
   application has been accepted. Do not delete the source as part of
   this procedure.

For PostgreSQL development or deployment, set
`DATABASE_ENGINE=postgresql` and configure `POSTGRES_*`. Docker Compose
sets the engine explicitly for its PostgreSQL service.

## Docker deployment (PostgreSQL)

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

Environment for `web` is injected by compose (`DATABASE_ENGINE` is
`postgresql`; database host `db`, `POSTGRES_*` names as read by
`backend/config/settings.py`).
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
