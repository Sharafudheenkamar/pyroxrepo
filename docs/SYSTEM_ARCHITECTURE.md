# PyroX System Architecture

## 1. High-level architecture

``` text
Flutter Android Client
  | HTTPS / JSON REST
  v
Django REST Framework
  |-- Accounts and permissions
  |-- Waste reporting
  |-- Classification orchestration
  |-- Collection management
  |-- Plant management
  |-- Credits and analytics
  |
  +--> PostgreSQL
  +--> Private image/object storage
  +--> Background task queue (optional Celery + Redis)
  +--> AI service layer
         |-- YOLOv11 detector
         |-- EasyOCR reader
         |-- Hybrid evidence/rule engine
         |-- Random Forest suitability model
         |-- DBSCAN/routing services
         |-- Plant recommendation/FAISS
         |-- XGBoost/TFT forecasting
```

## 2. Architectural principles

-   Django is the source of truth for permissions, business rules and
    persisted records.
-   Flutter is a client; it must not contain secrets or make trusted
    decisions.
-   AI models are called through service interfaces, not directly from
    view functions.
-   Long-running inference/training is moved to background workers when
    needed.
-   Every AI result stores model version and relevant configuration.
-   Original model output is immutable; corrections are separate review
    events.
-   Model readiness is explicit: not configured, not trained, trained,
    evaluated, deployed.
-   Use private media storage and authenticated access.

## 3. Backend app boundaries

-   `accounts`: user, profile, role and authentication.
-   `waste`: categories, reports, images and collection request linkage.
-   `classification`: jobs, detection, OCR, hybrid decisions,
    assessments and corrections.
-   `collection`: assignments, vehicles, routes and status events.
-   `plants`: plant profiles, accepted materials, capacity and
    recommendations.
-   `credits`: credit rules, accounts and ledger transactions.
-   `analytics`: dashboard aggregations and reports.
-   `notifications`: notification records and delivery integration.
-   `audit`: security-sensitive and administrative events.

## 4. AI service boundaries

Each service exposes typed input/output objects and has unit tests.

-   `DetectionService`: image -\> detections.
-   `OCRService`: image/crops -\> text observations.
-   `HybridDecisionService`: evidence -\> category/uncertainty/review
    decision.
-   `RecyclabilityService`: structured features -\> trained prediction
    or explicit not-trained state.
-   `ClusteringService`: coordinates -\> request clusters.
-   `RouteService`: requests/vehicle constraints -\> route proposal.
-   `PlantRecommendationService`: material compatibility + capacity +
    location -\> ranked plants.
-   `FuelYieldService`: process inputs -\> estimate only when a
    validated model is available.
-   `ForecastService`: historical series -\> forecast only when
    validated.

## 5. Classification sequence

1.  API validates user, image and report fields.
2.  Report and classification job are persisted.
3.  Detector returns objects, labels and raw confidence.
4.  OCR reads visible text from image and/or object crops.
5.  Evidence reconciliation checks class/code agreement and policy.
6.  Unknown/conflicting cases are sent for review.
7.  If required features and a trained Random Forest model exist,
    suitability is predicted.
8.  Otherwise, system returns a clearly labelled provisional rules
    assessment or unavailable status.
9.  Bin recommendation is derived from configurable mapping.
10. Result, evidence, model versions and thresholds are persisted.
11. Flutter fetches result/status and displays provenance and caveats.

## 6. Deployment topology

Local development: - Django development server. - PostgreSQL via Docker
Compose. - Flutter emulator/device. - Local model artifacts excluded
from Git.

Production: - HTTPS reverse proxy. - Django application server. -
PostgreSQL managed or backed up. - Private object storage. - Background
worker and Redis only if required. - Monitoring, error reporting and
scheduled backups.

## 7. Resilience

-   API timeouts and retry policy.
-   Idempotent classification job handling.
-   Retryable background jobs.
-   Safe state transitions.
-   Graceful model-unavailable responses.
-   No silent fallback that changes a model prediction into a false
    success.
