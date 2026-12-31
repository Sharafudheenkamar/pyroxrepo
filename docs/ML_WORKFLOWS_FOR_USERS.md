# PyroX Machine Learning Workflows: A Beginner's Guide

This guide explains what PyroX's machine-learning techniques do, what
information they need, what their results mean, and what each kind of user
does. It describes the current code, not a promise that every model is
available in every installation.

> **Important:** PyroX manages waste reports, collection, plant information
> and estimates. It does not operate a pyrolysis plant, identify a material
> with scientific certainty, certify recyclability, or make safety,
> environmental or regulatory decisions. Qualified people remain
> responsible for those decisions.

## 1. The big picture

Different techniques answer different questions. They are not one
"AI score" and should not be confused with each other.

```text
Citizen submits a waste report and photo
    |
    +-- YOLO looks for broad object types in a photo
    +-- OCR looks for readable text, such as a resin mark
    +-- Rules combine evidence, preserve uncertainty and request review
    |
Reviewed reports and real measurements can become future training data
    |
Collection requests with consented coordinates
    +-- DBSCAN groups nearby pickups
    +-- Graph + experimental GNN estimate connected-trip costs
    +-- PPO proposes a route and is compared with a simple baseline
    |
Plant and batch information
    +-- Eligibility rules filter out incompatible or unavailable plants
    +-- Existing recommender ranks eligible plants; optional FAISS flow
        searches similar feature vectors
    |
Recorded plant input/output and dated waste totals
    +-- XGBoost can estimate fuel yield when a usable model is available
    +-- TFT can forecast future waste when its model and data are usable
    +-- Carbon and credit calculations apply separate, approved rules
```

In short:

| Question | PyroX component |
|---|---|
| "What broad object is in this picture?" | YOLO object detector |
| "Can text or a resin marking be read?" | OCR |
| "Do the pieces of evidence agree, or should a person check?" | Hybrid decision rules |
| "Does this material fit the reviewed suitability labels?" | Random Forest, when a valid trained artifact exists; otherwise clearly labelled provisional rules |
| "Which open pickups are geographically close together?" | DBSCAN |
| "What might it cost to travel between connected pickup points?" | Graph features and experimental GNN |
| "Can a learned policy make a feasible multi-stop route?" | PPO/DRL, compared with nearest-neighbour |
| "Which plant is compatible and available?" | Plant eligibility rules and ranking; optional separate FAISS recommender |
| "How much fuel might a particular process produce?" | XGBoost, only when its model can be loaded |
| "How much waste may arrive in the future?" | TFT forecast, if usable; a separate naive baseline also exists |

## 2. Words used in this guide

- **Input / feature:** a fact given to a model, such as an image, weight,
  contamination description or date.
- **Label / target:** the known answer a model learns from. For example, a
  reviewed image box can be labelled `other_plastic_object`.
- **Training:** showing the model many input-and-known-answer examples so
  it can learn patterns.
- **Inference:** asking a trained model to produce an output for a new
  input.
- **Evaluation:** checking model outputs against examples deliberately
  held aside from training.
- **Artifact:** saved model files and their metadata. Training code without
  a usable artifact is not a serving model.
- **Provenance:** where a value came from: measured, user-entered,
  rule-derived, model-predicted, or human-confirmed.
- **Synthetic data:** generated demonstration data. It can test a pipeline,
  but it is not evidence about real waste or real plant performance.
- **Baseline:** a simpler reference method. An advanced model should be
  compared with it rather than assumed to be better.

### Reading model status

Status is specific to the current installation:

- `ready` means the component has the required files and dependencies for
  the status check. It does not mean the model is accurate for every local
  item.
- `trained` means a training run is recorded. For TFT, check whether the
  artifact can also be loaded for inference.
- `not_trained` means no completed model artifact is available.
- `insufficient_data` means a configured minimum data gate was not met.
- `not_configured` means a required package, setting or artifact cannot be
  loaded.
- `error` means an operation failed; check the returned detail and server
  logs.
- A **rule-derived** result is not an ML prediction. It must not be
  presented as one.

The API's model-status responses are the current source for a running
installation. A model file on disk, an old report, a successful test, or a
model trained on sample data does not by itself mean that production
inference is enabled.

## 3. Who does what?

PyroX has four application roles. An ML/data maintainer is a project
responsibility, not a fifth end-user login role.

### Citizen

1. Sign in to the mobile app and submit a waste report.
2. Provide an image and the details requested by the form. Enter weight
   only when known, and select the truthful source (for example,
   user-entered versus scale-measured).
3. Give location consent only if comfortable sharing pickup coordinates.
   The system must not invent a location when consent is absent.
4. Request collection and check the report and collection history.
5. If asked to help improve future models, provide accurate information
   and only submit a correction through an authorized review process.

**Current integration note:** the report form now sends the chosen photo
to `POST /api/v1/classifications/` and shows the backend result on the
form. When the decision is not unknown and the evidence is consistent or
incomplete, the matching category is pre-selected (for example, a
confident `1-PET` detection selects PET). Low-confidence, conflicting or
unavailable results are shown as an explicit message, and the user can
still choose the category manually. The analysis is a model prediction,
not a laboratory identification, and a failed analysis never blocks the
report.

### Collector

1. View assigned pickups and their route.
2. Update the pickup status and record actual collected weight or an
   exception when the workflow asks for it.
3. Use measured values where possible and do not silently replace an
   estimate with a measurement.
4. Review operational pickup information; collectors do not train or
   publish AI models.

Reliable collected weights and locations improve operational records.
They do **not** automatically become training labels or retrain a model.

### Plant manager

1. Keep capacity and actual production/output records current.
2. Record capacity snapshots and actual production/output when available,
   with the correct units and provenance.
3. Review uncertain material results and provide a correction only through
   the review permissions.
4. Run or review the plant/forecast/optimization actions permitted by the
   dashboard or API.
5. Treat predicted fuel and waste as estimates, not readings from the
   plant.

**Permission note:** in the current API, administrators manage plant
profiles, operating status, material acceptance and approval.
Administrators or plant managers can record capacity snapshots and
actual production. The guide does not imply that a plant manager can
edit administrator-only fields.

### Administrator

1. Manage accounts, permissions, categories, plant approval and
   administrator-controlled policies.
2. Review uncertain/conflicting classifications. A correction is a new,
   auditable review event; it does not erase the original result.
3. Verify actual-production records. Verification is separate from
   recording and is required before certain carbon/credit workflows.
4. Approve carbon methodology and credit rules where applicable.
5. Check model statuses, dataset/model versions, evaluation evidence and
   provenance before allowing a model or estimate to be used operationally.

### ML/data maintainer (project or deployment team)

This person works with reviewed datasets, training scripts, evaluation
reports and model artifacts. The maintainer:

1. Collects data with permission and records its source and licence.
2. Gets qualified reviewers to define labels and review examples.
3. Validates data and prevents the same item/batch leaking across training
   and test splits.
4. Trains only after the data gate passes, then evaluates on held-out data.
5. Publishes model files and metadata together, configures the correct
   artifact path and dependencies, and checks runtime status.
6. Monitors errors and drift, and retrains only through a deliberate
   reviewed release. User corrections are not automatically fed back into a
   live model.

Training scripts are not normal citizen actions. GNN/PPO stages are the
exception in this repository: the optimization dashboard/API exposes
dispatcher actions for running those research workflows.

## 4. Photo identification: YOLO + OCR + decision rules

These are three connected but distinct steps.

### 4.1 YOLO object detection

**Beginner explanation:** YOLO looks at an image and draws boxes around
things it recognizes. Each box has a class name and a raw model confidence.
The shipped PyroX weights classify boxes into polymer groups
(`1-PET` ... `7-OTHER`); an object-level-only detector would instead
answer "what broad object appears here?" and would not justify a polymer
claim. Either way, the box class is a model prediction, not a
laboratory identification.

**Inputs:** a validated photo. In training, the maintainer also needs
human-drawn bounding boxes and a class label for every training object.

**Output:** zero or more detections, each with a class, confidence and
bounding-box coordinates. No detections is a valid outcome.

**Important distinction:** a bottle-shaped object is not automatically
PET. The checked-in converted TrashNet++ dataset has only two classes
(`other_plastic_object` and `non_plastic_unknown`), but the weights
shipped in `ml/artifacts/yolo11n_baseline/weights/best.pt` are a
different, seven-class polymer detector (`1-PET` ... `7-OTHER`). The
backend normalizes those numbered labels to resin codes, and the report
form uses them to suggest a category. The weights cannot be reproduced
from the two-class dataset as-is, and `run_metadata.json` still
describes the earlier two-class run; see
`ml/artifacts/yolo11n_baseline/ARTIFACT_NOTES.md`.

**Where the backend loads it:** the deployed serving weights live in
`backend/ml/artefacts/models/best.pt`. `YOLO_WEIGHTS_PATH` is resolved
against the backend root (`BASE_DIR`), not the shell's current directory,
so the default works from `runserver`, a service process or a test run.
`last.pt` is a fallback used only when `best.pt` is missing. Run the
diagnostic after replacing weights or dependencies:

``` powershell
cd backend
python manage.py check_yolo
python manage.py check_yolo --image path\to\photo.jpg --json
```

**What the user does:** the citizen supplies a clear, permitted photo.
The reviewer checks low-confidence or unsuitable results. A data
annotator labels boxes for a future model; an administrator/maintainer
checks the dataset and model release.

**Limitations:** glare, dirt, occlusion, unusual backgrounds and unfamiliar
objects can change results. Raw confidence is not a guarantee of
correctness.

**Current environment snapshot (2026-11-30):** the local backend reports
YOLO `ready` with the deployed seven-class polymer weights
(`best.pt@42425d04ea02` from `backend/ml/artefacts/models/best.pt`); real
HTTP inference on a restarted backend returned `5-PP` at `0.656403`.
Ultralytics, torchvision and EasyOCR are installed in the local Python
environment and pinned in `backend/requirements/requirements.txt`. OCR
is optional and independent: `OCR_ENABLED=false` or a missing easyocr
package reports OCR `not_configured` while detection continues. The
saved checkpoint, training record and runtime dependency are separate
things: the metadata file is stale, so trust the live model-status
endpoint and the actual weights hash, not `run_metadata.json`.

### 4.2 OCR (reading visible text)

**Beginner explanation:** OCR is software that attempts to read characters
from an image. PyroX uses EasyOCR as a separate source of evidence for
visible resin codes or text.

**Inputs:** the image, or crops around detected objects; preprocessing may
resize/enhance those regions before reading.

**Output:** raw text, OCR confidence, a crop reference and (when a
supported pattern is recognized) a normalized resin code.

**What the user does:** take a close, well-lit photo of a readable mark
when possible. A reviewer checks the crop and raw text if the result is
unclear.

**Limitations:** OCR may confuse characters or miss faded/curved text.
No OCR text does **not** mean the item is not that polymer. The raw OCR
text and its confidence are kept separate from visual detections.

### 4.3 Hybrid evidence and human review

**Beginner explanation:** this is a rule-based referee, not another
trained model. It compares available visual evidence, OCR, a declared
resin code and any manual confirmation.

It can mark evidence as consistent, conflicting, incomplete, no detection
or manual review. A conflict or weak evidence may produce `unknown` and
request a human check. Manual confirmation is recorded as
human-confirmed evidence; the old machine result is preserved.

**Important:** PyroX does not claim a calibrated overall
`classification_confidence`. Where the service includes a combined
heuristic score, it is explicitly labelled uncalibrated. A provisional
threshold is not a scientifically validated probability.

**What the user does:** citizens provide truthful details; reviewers
(administrator or plant manager under the API role gate) inspect the
review queue and add a correction with a reason. The correction creates
history; it does not overwrite the original result. A maintainer can
export approved/reviewed examples for a later dataset version.

### Photo-classification flow at a glance

1. An authenticated client uploads a supported image; the backend
   validates and privately stores it.
2. YOLO runs if configured and ready.
3. OCR runs independently. If detections exist, their regions can guide
   OCR; otherwise OCR may inspect the image.
4. The rule engine reconciles evidence and records statuses, provenance,
   model/rule versions and review need.
5. The backend saves a classification job even when one model is
   unavailable; unavailable models contribute no made-up evidence.
6. An authorized reviewer may add an immutable correction.
7. Approved reviewed data may be exported and considered for a future
   training run. Export is not automatic retraining.

## 5. Structured suitability: Random Forest

**Beginner explanation:** a Random Forest asks many decision trees to
vote on a structured-data category. PyroX's target labels are
`accepted`, `requires_sorting` and `not_accepted`. This is a local
processing-suitability assessment under a defined label policy—not a
universal scientific statement that a plastic is or is not recyclable.

**Possible inputs:** reviewed polymer, weight and its source, colour,
contamination, condition, resin-code evidence, mixed-material status,
local acceptance and (if the label is plant-specific) plant ID.

**Training labels:** a qualified reviewer must apply a documented label
definition. The CSV records `sample_id`, `source_event`, reviewer,
review date and label-definition version. The training split keeps
records from the same source event together. The minimum configured
training-row gate is 50; an artifact below the configured gate is not
served.

**What users do:**

- Citizen/collector: report correct observations and weight provenance;
  they do not choose the target label just to get a desired answer.
- Plant manager/qualified reviewer: apply the documented acceptance
  rubric and resolve uncertain records.
- ML maintainer: validate the labelled CSV, train, compare with the
  majority-class baseline, inspect per-class precision/recall/F1 and the
  confusion matrix, then stage a reviewed artifact.
- Administrator: ensure any displayed assessment is clearly marked with
  its source and does not replace actual plant acceptance.

**If no valid model is ready:** the adapter uses the named provisional
`rf-rules-v1` rule assessment. Its provenance is `rule_derived`; it is
not an RF prediction and has no probability. Unknown inputs can remain
unassessed and request human review.

**Current environment snapshot:** the adapter reports `not_trained` in
this checkout. The pipeline exists, but no trained RF artifact is being
served; a rule-derived assessment must not be described as a trained
Random Forest score.

## 6. Collection logistics: DBSCAN, graphs, GNN and PPO

This workflow uses collection requests, not image labels.

### 6.1 DBSCAN geographic clusters

**Beginner explanation:** DBSCAN groups points that have enough nearby
neighbours. It does not need the operator to decide the number of
clusters in advance. It can label isolated points as noise (`-1`).

**Inputs:** open/routable requests with consented latitude and longitude,
plus `eps` (neighbour distance) and `min_samples` (neighbours needed to
form a dense group). The implementation converts coordinates to radians
and uses haversine distance rather than treating latitude/longitude as
ordinary flat x/y values.

**Outputs:** a persisted clustering run, cluster assignments, noise and
counts for locations excluded because coordinates are missing.
Sample/demo and real requests can be run in separate scopes.

**What the user does:** citizen gives coordinates only with consent.
Collectors update operational request information. A dispatcher
(administrator or plant manager in the optimization API) runs clustering
and reviews clusters before planning. A collector views assigned work;
they do not train DBSCAN.

**Limitations:** a cluster is a geographic batch suggestion, not a
vehicle route. Changing `eps` or `min_samples` can change results.
Missing or inaccurate coordinates affect groupings. Noise is not an
error and should not be forced into a cluster.

### 6.2 Graph and GNN edge-cost estimate

**Beginner explanation:** a graph represents pickup locations as dots
(nodes) and nearby pairs as links (edges). A Graph Neural Network passes
information between linked nodes, then the PyroX GNN estimates an edge
travel-cost value for a pair.

**Inputs:** graph nodes/features, haversine-based links, edge features and
training examples. In this implementation, training targets are
**simulated** costs derived from straight-line distance, a configured
speed and a deterministic multiplier. They are not GPS-measured road
times.

**Output:** an experimental predicted cost (minutes) for connected pairs
and training/validation metrics. Where used in optimization, missing edge
predictions fall back to haversine-based cost proxies.

**What the user does:** dispatcher first builds a graph, then may run the
GNN training/prediction stage and inspect its run information. The
maintainer should replace simulated labels with appropriately collected,
permissioned travel observations before making real-world travel claims.
Collectors follow assigned routes and record actual exceptions/measurements
through the operational workflow.

**Limitations:** straight-line links do not know roads, barriers, traffic
or local access rules. Training on simulated targets teaches the model to
reproduce those simulations; it does not validate real travel time.
Training loss is not evidence of real-world route accuracy.

### 6.3 PPO / Deep Reinforcement Learning and its baseline

**Beginner explanation:** reinforcement learning lets an agent practise
actions in an environment. Here it chooses which stop to visit or when
to return to the depot. It receives rewards for completing pickups and
penalties for travel, invalid actions and unfinished work.

**Inputs:** selected stops, depot, vehicle capacity, cost matrix and a
Gymnasium simulation environment. Capacity is enforced in that
environment; an over-capacity pickup is refused, not merely discouraged.
The PPO policy is trained with a fixed seed and recorded episode count.

**Output:** a proposed set of feasible trips and recorded reward/route
metrics. PyroX compares it with a deterministic nearest-neighbour plan
using the same stops, depot, capacity and cost matrix. The dashboard must
report whichever plan actually performs better; it must not assume PPO
wins.

**What the user does:** dispatcher builds prerequisites, trains PPO, runs
route optimization and reviews the map/metrics. A human dispatcher
approves and assigns the route. Collector follows their assigned route
and reports real-world deviations.

**Limitations:** simulated travel costs and a simplified environment do
not capture every real operational constraint. Reward is a training
signal, not a route-quality score. An experimental plan does not
supersede a safe human decision.

## 7. Plant matching: transparent rules and optional FAISS

These are two separate recommendation paths.

### Standard plant recommender

The normal rules-based endpoint first filters for an active plant,
explicit acceptance of the material, known capacity/availability that
covers the request, and then ranks survivors by haversine distance when
coordinates are supplied. A missing acceptance row means "unspecified,"
not "accepted." Excluded plants include reasons.

**What users do:** administrators keep material acceptance and plant
approval records truthful. Administrators or plant managers keep
capacity and production records current. Users review the returned
reasons; they do not treat a nearest plant as automatically eligible.

This normal recommender explicitly returns `faiss: used=false`. A
straightforward eligibility filter and geographic ranking do not need a
vector database.

### Separate FAISS plant recommender

FAISS is a fast library for nearest-vector search. In this separate
feature, PyroX creates matching 13-number feature vectors from waste and
approved plant profiles, searches an `IndexFlatL2`, intersects results
with the hard-eligible plant list, then applies a documented weighted
ranking. Material, operating status, batch/available capacity,
contamination and collection-radius rules are checked before a plant can
be recommended.

**Output:** an explainable top list, raw L2 distance and eligibility /
ranking reasons. Raw L2 distance is not a percentage or accuracy.
The weighted rank is not a calibrated probability.

**What users do:** a user or authorized client submits material
composition and batch details. Administrators maintain plant profiles,
material acceptance and approval; plant managers can maintain capacity
and production records. Only approved plants enter the FAISS index. The
system can rebuild the index when its source records change.

The separate API is `POST /api/v1/plants/faiss-recommend/`; the usual
`GET /api/v1/plants/recommend/` is still the rules-based recommender.
The academic/demo page and seeded fictional plants must be recognized as
demonstration material, not real collection commitments.

## 8. Process and time-series models: XGBoost and TFT

### 8.1 XGBoost fuel-yield regression

**Beginner explanation:** XGBoost combines many small decision trees to
estimate a numeric result. This model's target is fuel output in kg for
a particular feedstock and process context.

**Inputs:** polymer composition, total feedstock, moisture and
contamination, mixed-plastic indicator, reactor type, plant, temperature,
processing duration and heating rate. A waste weight alone is not enough
to describe a process.

**Output:** a model-predicted fuel estimate with units, assumptions,
model version and data-source scope, only if the artifact and required
library load and the training-row gate passes.

**What users do:** plant manager records accurate inputs and later
records actual output. The ML maintainer curates labelled
input/output runs, uses batch-aware train/test separation, tunes only on
validation data and evaluates held-out batches. The administrator checks
the release and process assumptions.

**Current evidence and limitation:** the repository records an
XGBoost demonstration trained on synthetic data. Its metrics are not
real-plant accuracy. In the current local Python environment the serving
adapter cannot load the artifact because the XGBoost package is missing
(`not_configured`). No number should be served in that environment. The
adapter has no rule-based fuel-yield fallback.

### 8.2 TFT waste-availability forecast

**Beginner explanation:** a Temporal Fusion Transformer (TFT) is a
time-series model. It uses a window of past dated observations and
calendar/context information to estimate future values. It answers
"how much waste may arrive over a future period?", not "how much fuel
will a plant make?"

**Inputs:** a sufficiently long, regular and validated time series with
defined target fields. Training uses chronological train, validation and
test spans: the past trains the model, validation helps select/stop
training, and future test observations are held back for evaluation.
The current training example uses an encoder/decoder and quantile
outputs; its demonstration dataset is synthetic.

**Output:** persisted forecast rows and horizon totals with provenance
and quantile notes. Forecasts are not measured waste or production.

**What users do:** administrator or plant manager runs an allowed
forecast action and reviews status, horizon and source. They should
continue recording actual daily data; an ML maintainer checks time
coverage, chronology, validation/test errors and whether quantile bands
are calibrated.

**Current evidence and limitation:** the local status metadata reports
a trained TFT artifact and marks its data synthetic. The recorded
held-out test coverage is below the nominal 90% quantile coverage, so
uncertainty is material. A trained artifact is not proof of a useful
real-world forecast; future decisions need reviewed real observations
and new evaluation.

### 8.3 Carbon and EcoCredits are not ML

Carbon savings and credits may be presented near model outputs, but
their conversion steps are formula/rule workflows:

- **Potential carbon savings** can use a forecast, explicit recovery
  assumptions and an approved factor. It remains labelled
  `potential_not_verified`.
- **Verified carbon savings** depend on actual production records and
  administrator verification under the configured methodology.
- **EcoCredit estimates** follow the active credit rule. A predicted
  quantity remains estimated and cannot be issued. Verified quantities
  are required before the administrator can issue credits; issuance is
  designed to happen only once.

Plant managers record the operational facts. Administrators approve the
methodology/rule and verify production where the workflow requires it.
A forecast alone must never be treated as measured carbon savings or
credits.

## 9. ML maintainer workflow: from records to a model release

Use the model-specific data guide and scripts; do not jump directly to
training.

### Step 1: Decide what the model should answer

Write down one target, its unit or class definitions, intended user and
cost of a wrong answer. Keep object type, polymer, condition, local
acceptance, fuel output and pickup route as separate targets.

### Step 2: Collect permissioned source data

Record source, date, consent/legal basis, licence, units, device/plant
context and limitations. Do not commit credentials, private images,
large datasets or model weights. Keep identifiers/provenance needed for
leakage checks without exposing unnecessary personal information.

### Step 3: Obtain reviewed ground truth

- YOLO: a trained annotator draws a box and assigns a supported object
  class.
- RF: a qualified reviewer applies the versioned suitability rubric to
  a complete labelled row.
- XGBoost: record both process inputs and the measured output for the
  same batch, including units.
- TFT: record dated observations at a defined frequency, targets and
  covariates, with enough history for the selected horizon.
- GNN travel model: collect genuine route/travel observations if
  real-world travel predictions are intended. The current generated
  labels are simulated.

Never use an unreviewed model prediction as ground truth for training
that same target.

### Step 4: Validate and split before training

Validate annotations/columns/ranges, missingness, class counts, duplicate
items and dates. Split by physical item, source event or batch for
tabular data; use chronological splits for time series. Do not let
near-duplicate photos, the same batch, or future observations leak into
both training and test.

### Step 5: Train, then evaluate on untouched data

Use a reproducible seed and record configuration, code/data version,
artifact hash and assumptions. Compare against a simple baseline.
Choose metrics that match the target:

| Metric | Plain meaning |
|---|---|
| Precision | Of the items the model said were positive, how many were correct? |
| Recall | Of the truly positive items, how many did the model find? |
| F1 | A summary balancing precision and recall; inspect each class too. |
| Confusion matrix | Shows which classes are mistaken for which others. |
| mAP / mAP50 | Object-detection summary of box/class quality at stated overlap thresholds. |
| MAE | Average absolute prediction error in the target's units. |
| RMSE | Error measure that penalizes large misses more strongly than MAE. |
| R-squared | How much variation the model explains relative to a simple mean baseline; it is not an accuracy percentage. |
| Quantile coverage | How often actual values fall inside the model's stated interval; compare observed coverage with the intended level. |

Do not select a model by a single attractive metric. Report sample size,
class-wise or horizon-wise errors, test scope and data source.

### Step 6: Publish and monitor

Deploy model files together with their metadata and required libraries.
Configure the backend to the intended artifact, then check
`GET /api/v1/system/model-status/` (and the TFT status endpoint where
relevant). Run a small inference/integration test. Monitor `unknown`,
review, failure and prediction-versus-actual rates; collect corrections
for review; retrain only with a newly versioned and evaluated dataset.

## 10. Repository commands and safe starting points

Run commands from the repository root unless a comment changes directory.
Use the Python environment configured for this project and install only
the dependencies listed by the applicable project files.

### YOLO image detector

```bash
python ml/scripts/validate_dataset.py <dataset_root>
python ml/scripts/train_yolo.py --dataset <dataset_root> --dry-run
python ml/scripts/train_yolo.py --dataset <dataset_root>
python ml/scripts/eval_yolo.py --run ml/artifacts/yolo11n_baseline \
  --dataset <dataset_root> --split test
```

The dataset validator must pass before training. The test split should
remain untouched until final evaluation. See
[the dataset and annotation guide](./DATASET_ANNOTATION_GUIDE.md) and
[the TrashNet++ dataset card](./DATASET_CARD_TRASHNETPP.md) for class
definitions, attribution and known limitations.

### Random Forest suitability

```bash
python ml/scripts/validate_labels.py <reviewed_ground_truth.csv>
python ml/scripts/train_rf.py --csv <reviewed_ground_truth.csv> --dry-run
python ml/scripts/train_rf.py --csv <reviewed_ground_truth.csv>
python ml/scripts/eval_rf.py --csv <independent_held_out_labels.csv> \
  --model ml/artifacts/rf
```

The current script gate is at least 50 training rows after a source-event
split; passing a row count alone does not make labels good enough. Follow
the exact CSV schema and label definitions in
[the dataset guide](./DATASET_ANNOTATION_GUIDE.md). Evaluation must use
independent held-out rows not used to fit the saved artifact; do not pass
the training rows and call the result a test score.

### XGBoost demonstration pipeline

```bash
python ml/scripts/generate_xgboost_dataset.py
python ml/scripts/train_xgboost.py --dry-run
python ml/scripts/train_xgboost.py
python ml/scripts/evaluate_xgboost.py
```

The generator creates explicitly synthetic demonstration data. Do not
use its metrics as real plant evidence. For deployment, replace the
training data with reviewed, measured process batches and re-evaluate.

### TFT demonstration pipeline

```bash
python ml/scripts/generate_tft_dataset.py
python ml/scripts/train_tft.py --dry-run
python ml/scripts/train_tft.py
python ml/scripts/evaluate_tft.py
```

The generated time series is synthetic. Preserve chronological splits;
never shuffle future test rows into training.

### Collection optimization in the dashboard

An administrator or plant manager can use the authorized optimization
dashboard to select sample versus real requests, run DBSCAN, build a
graph, train/predict with the experimental GNN, train PPO, run the route
comparison and inspect the map. Start with a clearly labelled sample
scope to learn the stages. For real operations, review coordinate
consent, pickup status, capacity and route assumptions. The comparison
must use the same stops/cost matrix for the learned PPO plan and
nearest-neighbour baseline.

## 11. What the current application does—and does not—do

- The mobile app supports waste reporting and collection workflows. The
  report form now calls `POST /api/v1/classifications/` after a photo is
  taken or selected, shows the detector/OCR evidence and pre-selects the
  matching category only when the backend decision is not unknown.
  Failures are shown with a retry action and never block manual reporting.
- YOLO, OCR, RF, XGBoost and TFT readiness depends on installed packages,
  settings, input quality and model artifacts. Check the running API,
  not this document, for live status.
- RF currently has a documented provisional rule fallback when no model
  is trained. That fallback must be labelled rule-derived.
- XGBoost fuel prediction has no rule fallback; an unavailable model
  returns status instead of a fuel number.
- The recorded XGBoost and TFT demonstration data is synthetic.
- The GNN training labels are simulated travel costs, not measured road
  times. Real road networks are not inferred from straight-line
  coordinates.
- The normal plant endpoint is a rules filter/ranker and reports FAISS
  unused. A separate FAISS API exists for the feature-vector demo.
- Forecast, carbon, credit, route, plant and classification results have
  different meanings and provenance. Do not combine them into one
  unqualified "AI score."
- No output from any model runs a physical process or replaces qualified
  human judgment.

## 12. Quick glossary

- **Classifier:** chooses among named categories.
- **Object detector:** chooses categories and locates objects with boxes.
- **OCR:** reads visible characters from an image.
- **Regression:** estimates a number, such as kilograms of output.
- **Clustering:** groups similar/nearby records without a known label.
- **Graph:** a set of items and relationships between them.
- **Reinforcement learning:** learns actions by trying them in a simulated
  environment and receiving rewards/penalties.
- **Vector search:** finds feature vectors that are numerically similar;
  similarity is not proof of suitability.
- **Forecast:** estimates future observations from past time-series data.
- **Human review:** a qualified person checks evidence and records a
  traceable decision.

## Further reading

- [Dataset and annotation guide](./DATASET_ANNOTATION_GUIDE.md)
- [AI/ML implementation plan](./AI_ML_IMPLEMENTATION_PLAN.md)
- [Project plan and user journeys](./PROJECT_PLAN.md)
- [Root README and model-specific implementation notes](../README.md)
- [Development progress and recorded test/model runs](../DEVELOPMENT_PROGRESS.md)
