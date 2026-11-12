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

## Local start

Exact commands must be generated and tested by the implementation.
Document: 1. Start PostgreSQL. 2. Create Python virtual environment. 3.
Install backend requirements. 4. Apply migrations. 5. Create admin user.
6. Run Django API. 7. Configure Flutter API base URL for
emulator/device. 8. Run Flutter app. 9. Run backend and Flutter tests.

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
