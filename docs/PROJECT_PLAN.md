# PyroX Project Plan

## 1. Project identity

**Name:** PyroX -- An AI-Driven Pyrolysis Management System

**Goal:** Build a digital platform that connects waste reporting,
AI-assisted plastic identification, recycling suitability assessment,
collection logistics and pyrolysis plant management.

The project Phase I abstract describes YOLOv11 waste detection, DBSCAN
request clustering, GNN/DRL route optimization, FAISS plant
recommendation, XGBoost fuel/EcoCredit prediction and TFT forecasting.
This plan preserves those proposed components while separating
implemented features from future research modules.

## 2. Scope

### Core deliverable

-   Django REST backend.
-   Flutter Android application.
-   PostgreSQL database.
-   User, collector, plant manager and administrator roles.
-   Waste report and image upload.
-   YOLOv11 + OCR + rule-based hybrid classification.
-   Unknown Waste handling.
-   Random Forest recyclability/suitability model.
-   Bin recommendation.
-   Classification history and manual correction.
-   Waste statistics dashboard.
-   Collection assignment and status tracking.
-   Plant profiles and explainable recommendations.

### Advanced deliverable

-   DBSCAN collection clustering.
-   Route optimization baseline, then GNN/DRL experiments.
-   FAISS plant/profile similarity search where justified.
-   XGBoost fuel and EcoCredit estimation.
-   TFT waste/carbon forecasting when time-series data supports it.

## 3. User roles

  -----------------------------------------------------------------------
  Role                                Main capabilities
  ----------------------------------- -----------------------------------
  Citizen                             Report waste, view results, request
                                      pickup, history, credits

  Collector                           View assigned pickups, update
                                      statuses, route

  Plant manager                       Maintain plant profile, accepted
                                      materials, capacity and received
                                      batches

  Administrator                       Manage users, categories, rules,
                                      models, reports and audit records
  -----------------------------------------------------------------------

## 4. Main user journeys

### Citizen

1.  Register and sign in.
2.  Submit plastic photo and report details.
3.  Receive processing status.
4.  View AI evidence, uncertainty and recommendations.
5.  Request collection.
6.  Track collection and view history/credits.
7.  Submit correction or feedback.

### Collector

1.  Sign in.
2.  View assigned requests.
3.  Review route and pickup details.
4.  Update status.
5.  Record collected weight and exceptions.

### Plant manager

1.  Maintain accepted material list and capacity.
2.  Review compatible incoming batches.
3.  Update receipt/processing status.

### Administrator

1.  Manage accounts and roles.
2.  Configure categories, bin mapping and confidence policies.
3.  Review unknown/conflicting classifications and manual corrections.
4.  Manage plant data and collection operations.
5.  Review dashboard, model versions and evaluation reports.

## 5. Milestones and acceptance criteria

  ------------------------------------------------------------------------
  Phase                   Milestone               Acceptance
  ----------------------- ----------------------- ------------------------
  0                       Planning and skeleton   Docs, decisions,
                                                  progress file and repo
                                                  structure exist

  1                       Backend foundation      Django starts, DB
                                                  migrates, auth and
                                                  health API pass tests

  2                       Flutter foundation      App runs,
                                                  routing/theme/API/auth
                                                  foundations tested

  3                       Waste reporting         Image/report persisted
                                                  and visible to
                                                  authorized user

  4                       YOLO pipeline           Dataset validation,
                                                  training and inference
                                                  scripts reproducible

  5                       OCR + hybrid            Resin evidence,
                                                  conflicts and Unknown
                                                  flow tested

  6                       Random Forest           Label schema and
                                                  training pipeline; no
                                                  fake score without
                                                  trained model

  7                       History and dashboard   Results/corrections
                                                  persist; charts use real
                                                  API data

  8                       Collection              Requests assigned and
                                                  status/route baseline
                                                  works

  9                       Plants                  Material-compatible
                                                  plant recommendations
                                                  explainable

  10                      Forecasting             Data-backed model or
                                                  explicitly unavailable
                                                  status

  11                      Release                 Critical tests, security
                                                  review and deployment
                                                  docs complete
  ------------------------------------------------------------------------

## 6. Constraints and non-goals

-   The app does not control or certify a physical pyrolysis process.
-   An RGB image cannot reliably identify every polymer.
-   A bottle shape is not proof of PET.
-   OCR only contributes evidence when markings are visible/readable.
-   A recyclability score is context-dependent and needs labelled ground
    truth.
-   Local bin colour conventions vary; mapping must be configurable.
-   Environmental impact and EcoCredit estimates require documented
    methodology and data.
-   GNN/DRL/TFT are not considered operational simply because a library
    is installed.

## 7. Project risks

  -----------------------------------------------------------------------
  Risk                                Mitigation
  ----------------------------------- -----------------------------------
  No labelled images                  Find licensed public data, document
                                      class mapping, collect and annotate
                                      local examples

  Class imbalance                     Report distribution, use
                                      appropriate sampling/weights and
                                      class metrics

  Visual/OCR disagreement             Human review and explicit evidence
                                      status

  No recyclability labels             Keep Random Forest untrained;
                                      provide data template and
                                      provisional rules

  Sparse route data                   Begin with transparent routing
                                      baseline

  Sparse plant/process data           Keep prediction unavailable rather
                                      than fabricate

  Data privacy                        Consent, role checks, private media
                                      and retention controls

  Overly broad scope                  Build and test in phases
  -----------------------------------------------------------------------

## 8. Definition of project success

The application supports an end-to-end demonstration using real
persisted records. AI capability and limitations are visible. All
estimates identify their source (measured, user-entered, rule-derived or
model-predicted). Critical flows have tests and reproducible setup
instructions.
