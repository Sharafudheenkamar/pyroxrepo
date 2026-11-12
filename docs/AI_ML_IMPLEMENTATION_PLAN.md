# PyroX AI/ML Implementation Plan

## 1. Model inventory and readiness policy

  -------------------------------------------------------------------------------------------
  Component         Purpose                     Data required         Initial status
  ----------------- --------------------------- --------------------- -----------------------
  YOLOv11           Detect plastic              Annotated images and  Train from suitable
                    objects/classes             boxes                 dataset

  EasyOCR           Read visible resin labels   Images with readable  Pretrained OCR,
                                                markings              evaluate locally

  Rule engine       Reconcile evidence and      Versioned rules       Implement/test
                    decide review                                     

  Random Forest     Suitability/recyclability   Labelled structured   Train only when labels
                    assessment                  records               exist

  DBSCAN            Cluster nearby reports      Coordinates and       Implement baseline
                                                distance strategy     

  GNN + DRL         Advanced route optimization Graph, constraints,   Research/experimental
                                                simulator/outcomes    

  FAISS             Similarity retrieval for    Meaningful            Optional after baseline
                    plant profiles              embeddings/profiles   

  XGBoost           Fuel and EcoCredit          Historical labelled   Data-dependent
                    prediction                  process data          

  TFT               Waste/carbon time-series    Sufficient regular    Data-dependent
                    forecasts                   time series           
  -------------------------------------------------------------------------------------------

## 2. YOLO dataset strategy

1.  Define target classes before downloading data.
2.  Search for publicly available plastic/waste datasets.
3.  Record dataset title, source, licence, download date, class
    definitions and citation.
4.  Confirm commercial/academic use rights before redistribution or
    deployment.
5.  Map source classes carefully to PyroX classes; do not map visually
    similar classes without evidence.
6.  Convert annotations to YOLO format.
7.  Create train/validation/test split by physical item/source when
    possible, avoiding near-duplicate leakage.
8.  Inspect class balance and annotation quality.
9.  Train a baseline, save config and logs.
10. Evaluate per-class precision, recall, F1, mAP50 and mAP50-95 as
    appropriate.
11. Inspect confusion matrix and false positives.
12. Test real local phone images with varied lighting, background,
    damage and contamination.

Do not claim resin-level polymer recognition if labels only represent
object types such as bottle, bag or container.

## 3. Suggested initial class policy

The final classes must be based on actual dataset support. Candidate
classes to investigate: - plastic bottle - plastic container - plastic
bag/film - plastic cup/tray - other plastic object - non-plastic/unknown

Polymer labels (PET, HDPE, PVC, LDPE, PP, PS, OTHER) should be used only
if the dataset provides reliable polymer ground truth or they are
separately confirmed through readable resin code/manual verification.

## 4. OCR pipeline

-   Detect objects first where possible.
-   Crop each relevant detection.
-   Resize and enhance contrast.
-   Run EasyOCR with suitable language configuration.
-   Normalize common OCR confusions carefully (e.g. O/0, I/1) but
    preserve raw text.
-   Match only supported resin-code patterns.
-   Save OCR confidence and matched evidence.
-   Require manual review for weak/conflicting OCR.
-   Do not infer resin code from package shape.

## 5. Hybrid decision rules

Suggested evidence states: - `CONSISTENT`: reliable visual and OCR
evidence agree. - `VISUAL_ONLY`: no readable marking; visual result may
remain a broad object category. - `OCR_ONLY`: code readable but object
detector uncertain; request review if required. - `CONFLICT`: evidence
disagrees. - `UNKNOWN`: insufficient or unsupported evidence. -
`MANUAL_CONFIRMED`: reviewer verified category.

Keep YOLO confidence and OCR confidence separate. Any combined score
must be labelled heuristic unless calibrated against held-out labelled
data.

## 6. Unknown threshold selection

-   Use a provisional configurable threshold only for early testing.
-   Select a production threshold from validation results and error
    costs.
-   Consider per-class thresholds only when validation samples are
    sufficient.
-   Track threshold version with each classification.
-   Test false acceptance, false rejection and manual-review rates.
-   A threshold from a hyperspectral paper must not be copied directly
    to RGB YOLO/OCR.

## 7. Random Forest target and feature plan

Potential features: - polymer type (confirmed or reviewed, not
guessed); - weight in normalized units and weight source; - colour; -
contamination level; - condition; - visible resin code and evidence
quality; - mixed-material/label/cap status; - local plant acceptance, if
the target is plant-specific.

First define the target: - Classification: accepted / requires sorting /
not accepted. - Regression: documented numeric suitability label.

Avoid a vague target called "recyclability" without annotation guidance.
Define who labels it, using what criteria, and whether it means
technical recyclability, local collection acceptance, or suitability for
a specific plant.

If no ground-truth labels exist, do not train on fabricated labels.
Implement the pipeline, CSV template, data validation and provisional
rule assessment.

## 8. Random Forest evaluation

-   Split by source/item/collection event.
-   Keep a final untouched test set.
-   Compare a simple baseline.
-   Report precision, recall, F1 and confusion matrix for
    classification.
-   Report MAE, RMSE and R² for regression.
-   Report class-wise metrics and sample counts.
-   Check calibration before displaying probability as confidence.
-   Record feature schema, data version, code version and model artifact
    hash.

## 9. Route optimization

-   DBSCAN is a clustering method, not a complete route optimizer.
-   Use haversine/geodesic or projected coordinates for geographic
    distance.
-   Baseline: nearest-neighbour or OR-Tools vehicle-routing formulation
    with capacity/time constraints.
-   Compare route distance, duration, missed windows and capacity
    violations.
-   GNN/DRL requires graph representation, environment, reward design,
    baseline comparison and reproducible evaluation.
-   Clearly label advanced model as experimental until validated.

## 10. Fuel, EcoCredit and TFT

-   Define fuel output and units, input material composition,
    moisture/contamination, process conditions and plant context.
-   Do not predict plant outcomes from waste weight alone unless target
    evidence supports it.
-   Define EcoCredit calculation formula and administrator-approved
    conversion factors.
-   Define carbon accounting baseline, boundaries, emission factors and
    source/version.
-   TFT requires enough chronological observations and a defensible
    forecast horizon.
-   If insufficient data, provide a simple baseline or unavailable
    state; do not fabricate ML outputs.

## 11. Research-paper note

The supplied IEEE paper, *Hyperspectral Data Driven Solid Waste
Classification* (DOI: 10.1109/ACCESS.2025.3551097), investigates
hyperspectral data in the 900--1800 nm range, with 18 waste classes and
preprocessing/calibration experiments. It reports an approximately 71%
F1-score on a moving conveyor-belt setting. Its sensor modality and
dataset differ from ordinary RGB phone photos, so its model settings,
metrics and confidence level must not be represented as expected PyroX
RGB performance.

The paper discusses overlap among plastic-film and PET-related classes,
and the importance of dataset size, calibration and confidence
selection. Use these as research considerations, not as proof that the
same performance transfers to PyroX.
