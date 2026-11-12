# PyroX Database and API Plan

This is a starting design. Confirm the final schema through Django model
design and migrations.

## 1. Core entities

### Accounts

-   User: email/username, password hash, active state, role.
-   UserProfile: display name, phone (if required), preferences and
    consent fields.

### Waste

-   WasteCategory: name, description, supported status.
-   WasteReport: owner, description, location, weight/value/unit/source,
    colour, condition, contamination, status, timestamps.
-   ReportImage: report, private storage key, MIME, size, checksum.
-   BinRecommendationRule: category, region, bin/handling guidance,
    active/version.

### Classification

-   ClassificationJob: report, state, requested time, started/completed
    time, error code.
-   ModelVersion: model family, version, artifact reference/hash,
    status, metrics and configuration.
-   Detection: job, class, confidence, bounding box.
-   OCRObservation: job/detection, raw text, normalized code,
    confidence, crop reference.
-   ClassificationResult: category, evidence state, raw confidences,
    unknown flag/reason, threshold/model references, review flag.
-   RecyclabilityAssessment: feature snapshot, model version,
    score/value, status, explanation and provenance.
-   ManualCorrection: original result, corrected category, reviewer,
    reason, timestamp.

### Collection

-   CollectionRequest: report, requester, preferred window, status.
-   Vehicle: capacity, type, active status.
-   CollectionAssignment: request, collector, vehicle, assignment time.
-   RoutePlan and RouteStop.
-   CollectionStatusEvent: previous/new status, actor, timestamp, notes.
-   CollectedBatch: measured weight, unit, source, plant destination.

### Plants and credits

-   PyrolysisPlant: profile, coordinates, capacity, availability,
    contact.
-   PlantAcceptedMaterial: plant, category/polymer, constraints.
-   PlantCapacitySnapshot: capacity/availability at timestamp.
-   PlantRecommendation: report/batch, ranked plant, reason and scoring
    version.
-   EcoCreditRule: versioned formula and factors.
-   EcoCreditAccount and EcoCreditTransaction: immutable ledger.

### Analytics and audit

-   Forecast: model/version, target, horizon, values, uncertainty and
    methodology.
-   Notification.
-   AuditLog.

## 2. API conventions

Base path: `/api/v1/`

-   JSON request/response.
-   ISO-8601 timestamps in UTC.
-   Pagination for list endpoints.
-   Filtering and ordering documented.
-   Consistent error structure with machine-readable code and
    human-readable message.
-   Validate all input server-side.
-   Use role/ownership/assignment checks.
-   Do not expose private storage paths.

## 3. Initial endpoint inventory

  ---------------------------------------------------------------------------------------------
  Method                  Endpoint                                      Purpose
  ----------------------- --------------------------------------------- -----------------------
  POST                    `/auth/register/`                             Create account

  POST                    `/auth/login/`                                Login

  POST                    `/auth/refresh/`                              Refresh token

  POST                    `/auth/logout/`                               Logout/revoke

  GET/PATCH               `/me/`                                        Current profile

  POST                    `/waste-reports/`                             Submit report/image

  GET                     `/waste-reports/`                             List permitted reports

  GET                     `/waste-reports/{id}/`                        Report detail

  POST                    `/waste-reports/{id}/classify/`               Start classification

  GET                     `/classification-jobs/{id}/`                  Job status

  GET                     `/classification-results/{id}/`               Result and evidence

  GET                     `/classification-history/`                    User history

  POST                    `/classification-results/{id}/corrections/`   Submit correction

  GET                     `/review-queue/`                              Admin review queue

  GET                     `/dashboard/summary/`                         Real aggregated
                                                                        statistics

  GET                     `/dashboard/trends/`                          Time-series chart data

  POST                    `/collection-requests/`                       Request pickup

  GET                     `/collector/assignments/`                     Collector assignments

  POST                    `/assignments/{id}/events/`                   Update status

  GET                     `/routes/{id}/`                               Route plan

  GET/POST/PATCH          `/plants/`                                    Plant management

  GET                     `/plants/recommendations/`                    Compatible plant
                                                                        recommendations

  GET                     `/credits/account/`                           Credit balance

  GET                     `/credits/transactions/`                      Credit ledger

  GET                     `/predictions/`                               Available predictions

  GET                     `/system/model-status/`                       Model readiness
  ---------------------------------------------------------------------------------------------

## 4. Important invariants

-   Original classification result is immutable after creation.
-   Manual corrections are separate review records.
-   Credit transactions use database transactions and cannot be
    duplicated by retries.
-   Collected weight records include measurement source and unit.
-   Every model result references the model/configuration version.
-   Every estimate identifies measured, user-entered, rule-derived or
    model-predicted provenance.
-   Only authorized users can access private report images and personal
    location data.
