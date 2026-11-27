# PyroX Admin Dashboard: Beginner's Guide

This guide explains the main dashboard sections in everyday language:
what each section is for, what an administrator can do there, what to
check before acting, and what the displayed information does **not**
mean.

The web dashboard is under `/dashboard/`. Sign in with an administrator
account. Dashboard pages use a browser session and are separate from the
JWT-based mobile/API sign-in.

> **Safety and responsibility:** PyroX is a waste-management and
> pyrolysis-management information system. It does not operate a
> pyrolysis plant, certify that material is safe or recyclable, or replace
> qualified operational, environmental, safety or regulatory judgment.

## 1. Before you start

### Administrator versus plant manager

Both administrators and plant managers can access most operational
dashboard sections. Some actions are administrator-only. In particular:

- Administrators manage accounts, approve/reject plant registrations,
  edit plant reference information and accepted-material lists, change
  waste-report statuses, review credit rules and approve them.
- Administrators **and** plant managers can dispatch collection work,
  record plant capacity and actual production, and use the optimization
  and forecast dashboard actions where available.
- The backend checks these permissions even if someone manually types a
  URL or sends a request. A hidden button is not the security boundary.

If an action is missing or returns `403`, check your role; do not try to
bypass the permission.

### Good habits

1. Check whether a row is marked **demo/sample** before acting on it.
2. Read the status and provenance. An estimate is not a measurement.
3. Use a valid transition offered by the page. The backend refuses
   invalid status changes.
4. Enter only information you can support. Never invent location,
   weights, capacity, production, model results or carbon savings.
5. Before approving a plant or a credit rule, check the associated
   material, capacity, formula, scope and evidence.
6. Remember that some dashboard buttons create persistent records. A
   demonstration page is not necessarily read-only.

## 2. Dashboard section map

| Section | Page | Main purpose | Who can use it? |
|---|---|---|---|
| Collection | `/dashboard/collection/` | Review requests, assign collectors and move request statuses | Administrator, plant manager |
| Waste reports | `/dashboard/reports/` | Review reported waste and change report statuses | Administrator can change statuses; plant manager read-only |
| Routes | `/dashboard/routes/` | Plan routes and review/reorder planned stops | Administrator, plant manager |
| Plants | `/dashboard/plants/` | Review plants; manage registrations, approval, capacity and materials | Most views are shared; profile/material edits and approval are administrator-only |
| FAISS Demo | `/dashboard/faiss-demo/` | Explore plant similarity recommendations and their eligibility trace | Administrator, plant manager |
| Optimization | `/dashboard/optimization/` | Cluster collection requests and experiment with route stages | Administrator, plant manager |
| Fuel Yield | `/dashboard/fuel/` | Check XGBoost readiness, recorded metrics and prediction-versus-actual rows | Administrator, plant manager; page is read-only |
| Forecast & Carbon | `/dashboard/forecast/` | Run an available waste forecast and create a potential carbon estimate | Administrator, plant manager |
| Review Queue | `/dashboard/review/` | See classification jobs waiting for a human review | Administrator, plant manager; page is a worklist |
| Accounts | `/dashboard/users/` | Create accounts and inspect roles | Administrator only |
| Credit Rules | `/dashboard/credits/` | Review and approve pending credit-rule versions | Administrator only |

## 3. Collection

**Page:** `/dashboard/collection/`

### What it is

A collection request asks the organization to pick up waste. It is
different from a waste report: the report records information about waste;
the collection request coordinates the pickup.

### What you see

The collection list shows recent requests, requester, current status,
priority, estimated weight, any linked waste report and creation time.
The totals and status counts are database records, not predictions.

Open a request with **Open** to see its pickup details, location consent,
requested time window, current assignment, notes and history.

### What an administrator or plant manager can do

On the request detail page:

1. **Assign a collector.** Choose the collector who will handle the
   request. The system records who assigned it and when.
2. **Apply a status transition.** Choose from the valid next statuses
   offered for that request and add an optional note.
3. **Review history.** Status events and assignment history show what
   happened and who performed each action.

### Important checks

- An estimated weight is explicitly user-entered; do not treat it as a
  scale reading.
- Location coordinates are only available when submitted with consent.
- Use the status choices offered by the application. Closed requests
  cannot be assigned, and illegal status changes are refused.
- If all stops on a planned route are collected, the route may be marked
  complete by the application.

## 4. Waste reports

**Page:** `/dashboard/reports/`

### What it is

A waste report records a user's waste description, optional category,
weight and uploaded image. It is not automatically a confirmed
classification or a pickup completion.

### What you see

Reports are shown newest first. The page has counts and filters by
status. A row can show the reporter, declared category, report status,
weight in kilograms, weight source, number of images and creation time.

### Administrator workflow

1. Filter to a status or inspect recent reports.
2. Check the report record and available context.
3. Use the status dropdown only to select a transition presented by the
   page.
4. Apply the status change. The backend enforces the lifecycle and
   records the transition.

The documented lifecycle includes transitions such as submitted ->
under review -> resolved or rejected; the application only permits
transitions allowed from the current status.

**Plant managers can view the page but cannot change report status.**
The API and backend reject attempts even if a request is manually sent.

### What this page does not do

The report list is not the classification-review worklist and does not
itself run YOLO or OCR. The photo-classification API is a separate
workflow; a report should not be described as AI-classified merely
because it has an image or category.

## 5. Routes

**Pages:** `/dashboard/routes/` and `/dashboard/routes/<id>/`

### What it is

A route is an ordered set of collection stops assigned to a collector
for a service date. It helps coordinate pickups; it does not prove a
vehicle actually travelled that road.

### Plan a route

1. Open **Routes**.
2. Choose a collector and service date.
3. Select **Plan route**.
4. Open the created route to inspect its stops, assumptions and any
   recorded violations.

The current dashboard planner takes every eligible, routable request
that is not already on a planned route. Eligibility includes the
application's status/location rules; this form does not provide a
request-by-request selector.

### Review or reorder

The route detail shows stop order, request, estimated weight, distance
from the previous stop, arrival offset, time-window result, feasibility
and constraint violations.

If the route is still **planned**, the administrator or plant manager can
move a stop up or down. The application recomputes all distances and
arrival estimates from the route's saved assumptions and writes an
immutable audit event. Non-planned routes are locked against reordering.

### Interpret route numbers carefully

- Distance and travel estimates are derived from recorded assumptions;
  the baseline uses haversine/straight-line geometry rather than a
  live road-navigation service.
- A `feasible: no` value or listed violation needs human attention.
- An arrival-window estimate is not a confirmed arrival.
- The route page is not a substitute for dispatcher's safety judgment or
  real road conditions.

## 6. Plants

**Pages:** `/dashboard/plants/`, `/dashboard/plants/new/` and the plant
links for dashboard, capacity and materials.

### What plant records mean

A plant record describes a facility's location, status, contact
information, accepted materials, processing limits, collection options
and latest reported availability. These records are inputs to
recommendations; they are not independent verification that a facility
is operating or has space.

### Administrator tasks

- **Register/edit a plant:** enter verified business/profile and
  operating details.
- **Approve/reject a plant:** this is an administrator-only decision.
  Approval matters because only approved plants enter the separate
  FAISS index.
- **Set accepted materials:** accepted and rejected categories are
  explicit decisions. Saving the editor replaces the prior set.
  Categories left unchecked become **unspecified**, not accepted.
- **Review incoming requests:** use the plant dashboard link to inspect
  requests grouped by status. Request accept/reject/schedule/complete
  actions take place on the collection request page.

### Administrator or plant manager tasks

- **Record capacity:** add a dated capacity snapshot and select truthful
  provenance (for example measured, user-entered or rule-derived).
  Availability shown elsewhere uses the latest snapshot; it is not an
  average of all past readings.
- **Record actual production:** enter actual output with correct units
  and provenance using the production workflow.

### Capacity terms

- **Nameplate/daily capacity:** reference maximum per day; it is not the
  amount available now.
- **Batch capacity:** maximum quantity for one batch where recorded.
- **Available capacity:** the latest submitted snapshot of available
  quantity.
- **Minimum quantity:** a lower batch-size constraint where configured.
- **Maximum contamination:** plant-configured intake constraint; do not
  infer it if absent.
- **Collection radius:** configured distance limit when the plant
  offers collection service.

Recommendations may exclude a plant when an important value is unknown.
That is intentional: missing plant data must not be silently treated as
approval or compatibility.

## 7. FAISS Demo

**Page:** `/dashboard/faiss-demo/`

### What FAISS is, in simple terms

FAISS is software for finding feature vectors that are numerically
similar. PyroX represents a waste batch and an approved plant profile as
matching numeric feature vectors, searches the index, then ranks only
plants that pass the hard eligibility rules.

FAISS similarity alone does **not** make a plant suitable.

### How to explore it

1. Check the index status and how many plants are registered, approved
   and indexed.
2. Choose a stored submission for a reproducible example, or use manual
   entry to enter material quantities and contamination.
3. If collection is required, provide both latitude and longitude;
   coordinates should be accurate and authorized for this purpose.
4. Select **Run FAISS recommendation**.
5. Read the trace in order: waste input, feature vector, index,
   eligibility filtering, similarity search and final ranking.
6. Check each excluded plant's reasons and each recommended plant's
   explanation before considering any follow-up.

### Important safety and data notes

- Only administrator-approved plants are indexed.
- Compatibility, current capacity, contamination, operating state and
  collection-radius rules are checked before a plant can be recommended.
- Raw FAISS L2 distance is a distance measure, **not** an accuracy
  percentage or probability.
- The weighted rank is not a guarantee or commitment from a plant.
- Seeded plants and submissions may be fictional demonstrations. Check
  the `demo` label.
- The page can create a **real collection request** for a selected
  recommendation. Do not press that action as a harmless experiment
  when using real data. A manual entry may first be saved as a waste
  submission.
- The ordinary `/api/v1/plants/recommend/` path is a separate
  rules-based recommender and reports `faiss: used=false`; the FAISS
  demonstration is a separate feature.

## 8. Optimization

**Page:** `/dashboard/optimization/`

### What it is

This page runs a staged experiment over collection-request locations:

1. DBSCAN groups nearby points.
2. A distance-threshold graph connects nearby locations.
3. A GNN estimates costs for connected pairs.
4. PPO/Deep Reinforcement Learning proposes trips, compared with a
   nearest-neighbour baseline.
5. A separate button can check the aggregate batch against plant
   eligibility/recommendation.

It is a collection-planning aid, not an automatic dispatch or road
navigation system.

### Beginner workflow

1. **Choose the data source.** Use `sample` first to explore. Sample/demo
   and real requests are kept separate unless you explicitly choose
   `all`.
2. **Run DBSCAN.** Set `eps` (neighbourhood distance in km) and
   `min_samples` (neighbours needed to establish a dense group). Inspect
   cluster sizes and the `-1` noise group.
3. **Build a graph.** Select a cluster or all locations and choose a
   distance threshold. The graph uses great-circle distance, not roads.
4. **Train/run GNN.** A graph must exist first. Review the label source
   and recorded metrics before interpreting any edge prediction.
5. **Train PPO.** Choose the cluster, vehicle capacity, episodes and
   seed. This can take time and creates a training run.
6. **Run DRL optimization.** Review the DRL and nearest-neighbour plans
   side by side. Confirm they serve the same amount of waste before
   comparing distance.
7. **Inspect the map and plant check.** Check actual stops, route lines,
   labels, capacity and any demo notice. Do not interpret the plant
   check as a confirmed booking.

### Critical limitations

- GNN training labels are explicitly **simulated** costs derived from
  straight-line distance and a seeded multiplier. They are not measured
  road travel times.
- A learned policy is not automatically better. The dashboard reports
  the baseline as winner when it covers the same waste with less
  distance.
- Capacity is enforced in the training environment, but that does not
  validate every real-world constraint.
- Routes use straight-line/haversine proxies, not traffic, road access,
  weather or turn restrictions.
- Running stages stores results. Use the sample scope for learning and
  follow organization approval procedures for real operational data.

## 9. Fuel Yield

**Page:** `/dashboard/fuel/`

### What it shows

This page is a **read-only status and results page**. It shows:

- Whether the XGBoost fuel-yield model is ready.
- Model version, training date, number of rows and data source when
  recorded.
- Recorded validation and held-out test metrics and their scope.
- Stored fuel predictions and linked actual-production comparisons.

### What an administrator should do

1. Read the status and detail first.
2. If the page says `not_trained`, `insufficient_data` or
   `not_configured`, do not expect or invent a prediction.
3. Check whether displayed training data is labelled synthetic.
   Synthetic demonstration metrics are not evidence of real-plant
   accuracy.
4. When predictions exist, compare them with actual production records
   that are correctly linked and retain their own provenance.
5. Treat predicted yield as a model estimate, not a weighbridge or
   production measurement.

This web page has no prediction form. Fuel prediction is a separate
backend API action, restricted to an administrator or plant manager,
and is refused when the model is unavailable. The adapter has no
rule-based fuel-yield fallback.

## 10. Forecast and Carbon

**Page:** `/dashboard/forecast/`

### Forecast part

The TFT section reports model status, recorded validation metrics and
the latest saved forecast. If a usable trained artifact and inputs are
available, an administrator or plant manager can choose **Run forecast
& persist run**. The forecast stores rows by location and horizon (7,
30 or 90 days).

If the artifact or required input is unavailable, the action reports
the reason and saves no fake forecast. Read the dataset source: the
local recorded TFT demonstration is trained on synthetic data. A
`trained` label does not prove real-world accuracy.

### Carbon part

The page separates two different kinds of information:

- **Potential:** a forecast-derived estimate using the configured
  recovery assumption and an approved methodology. It remains
  unverified.
- **Verified:** calculated from administrator-verified actual
  production under the approved methodology.

An administrator or plant manager can request a potential estimate for
7, 30 or 90 days, but only if a forecast run and approved carbon
methodology exist. Without either, the action is refused and no estimate
is saved.

### Administrator checks

1. Check that the selected horizon matches the planning question.
2. Check model version, data source, validation metrics and uncertainty.
3. Keep potential and verified values separate in reports or
   presentations.
4. Confirm carbon methodology, baseline, emission factor, units,
   geography and approval with qualified stakeholders.
5. Verify production records through the administrator verification
   workflow before describing carbon values as verified.

The dashboard page shows methodology status and uses approved
methodology data; it does not provide a methodology-creation form.
Carbon methodology configuration is a separate administrator API
workflow. Do not substitute an illustrative recovery rate or a research
example for an approved factor.

## 11. Review Queue

**Page:** `/dashboard/review/`

### What it is

The queue lists classification jobs flagged for human attention,
oldest first. It shows the job ID, submitting user, predicted category,
evidence status, classifier version and flag time. A job may be marked
`unknown` or have incomplete/conflicting evidence.

### What an administrator should do

1. Use the queue count to see whether review is pending.
2. Treat the automated result as evidence, not ground truth.
3. Check the original image, YOLO detections, raw OCR observations and
   context through the authorized classification-detail/review
   workflow.
4. When qualified to decide, record a correction with a reason through
   the supported correction workflow.
5. Preserve the original prediction and version for audit; a correction
   is an additional review event, not an edit that erases history.
6. Send only reviewed, appropriately governed data to a later training
   dataset. Corrections do not automatically retrain a model.

**Current UI limitation:** the web page is a summary worklist. It does
not show a correction button or correction form. The correction API is
separate; the administrator should use the supported review/API workflow
or an application screen that is explicitly wired to it.

## 12. Accounts

**Page:** `/dashboard/users/` (administrator only)

### What it is

The page counts accounts by role, provides a form to create an account
and lists existing accounts, roles, active state and join date.

### Create an account

1. Enter a unique email address.
2. Add the person's name if known.
3. Assign only the role required for their work.
4. Set an initial password that meets the application's strength
   rules.
5. Give the login details to the person through an approved secure
   channel.

Public self-registration always creates a citizen. Administrators
assign collector, plant-manager and administrator roles through this
restricted page.

### Least privilege

Do not grant administrator access just for convenience. Plant managers
can access operational pages without account-management rights. This
page creates accounts; it does not offer a role-edit or deactivate
control for existing accounts. Use approved account-support procedures
for changes not available in the screen.

## 13. Credit Rules

**Page:** `/dashboard/credits/` (administrator only)

### What it is

A credit rule specifies the formula/factor and scope used to calculate
EcoCredits. The page lists rule name, version, factor, formula,
category scope and approval state.

### Review and approve

Only an approved, active rule may compute credits. For a pending
version:

1. Read the rule name, description, version, factor, units, formula
   and scope.
2. Confirm the formula and factor have been approved by the
   organization and are appropriate for the stated scope.
3. Select **Approve** only when authorized.
4. Confirm the page now shows the approver and approval time.

Approval activates that version and deactivates older versions with the
same rule name. Approval is auditable and is not just a visual toggle.

**Important:** this page approves existing rules; it does not create
or edit rules. Do not approve a factor just because it produces an
attractive credit balance. Predicted quantities remain estimates and
cannot by themselves issue credits. Issuing credits is a separate
administrator-controlled workflow.

## 14. Common words on the dashboard

| Word | Beginner meaning |
|---|---|
| Provenance | Where a value came from: measured, user-entered, rule-derived or model-predicted |
| Estimated weight | A supplied estimate; not a measured weight |
| Snapshot | A dated record of a changing value, such as available plant capacity |
| Status transition | A permitted move from one workflow state to another |
| Immutable audit event | A history record that is retained rather than silently overwritten |
| Demo/sample | Example data; it may be fictional and must not be treated as a real request or facility |
| `not_trained` | No usable trained model artifact is available |
| `not_configured` | A setting, dependency or artifact is unavailable |
| Baseline | A simpler reference method used to compare an advanced method |
| Potential carbon | Forecast-derived, unverified estimate |
| Verified carbon | Value based on qualifying actual production and approved verification |
| FAISS distance | Numeric feature-space distance; not accuracy, probability or eligibility |

## 15. When something does not work

- **A page shows no data:** check the selected filters, whether relevant
  records exist and whether they are in the selected sample/real scope.
- **An action is refused:** read the page message. Common reasons are an
  invalid transition, missing required data, unavailable model or
  missing approval.
- **A model says unavailable:** do not make up a result. Check the
  model-status endpoint, server configuration, required Python
  dependency and artifact metadata.
- **A plant is excluded:** read each eligibility reason and ask the
  responsible plant contact to update missing/incorrect records.
- **A map shows route lines but no background tiles:** inspect browser
  network access to the configured tile provider; route overlays and
  tile backgrounds are separate services.
- **You cannot access an action:** confirm your role with the system
  administrator. Do not bypass server-side access control.

## Further reading

- [Beginner guide to machine-learning techniques and user workflows](./ML_WORKFLOWS_FOR_USERS.md)
- [Project user roles and journeys](./PROJECT_PLAN.md)
- [Machine-learning data, training and evaluation plan](./AI_ML_IMPLEMENTATION_PLAN.md)
- [Dataset and annotation guide](./DATASET_ANNOTATION_GUIDE.md)
- [Main project README](../README.md)
