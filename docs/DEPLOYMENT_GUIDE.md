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
