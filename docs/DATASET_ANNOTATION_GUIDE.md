# PyroX Dataset and Annotation Guide

## 1. Separate tasks and labels

Do not combine these distinct labels: - Object class: bottle, bag,
container, film, cup, tray, etc. - Polymer/resin type: PET, HDPE, PVC,
LDPE, PP, PS, OTHER. - Condition: clean, dirty, damaged, unknown. -
Contamination: defined annotation scale. - Suitability/acceptance:
defined by a documented local or plant-specific rubric.

An object detector can learn only the labels represented in its
annotations.

## 2. Image collection

Capture diverse examples: - Multiple objects and backgrounds. -
Indoor/outdoor lighting. - Different camera distances and angles. -
Clean and contaminated examples. - Transparent, coloured and opaque
plastics. - Crushed, damaged and intact items. - Labels, caps and
mixed-material packaging.

Avoid collecting personal information in the frame. Obtain consent where
needed.

## 3. Annotation

-   Use a consistent annotation tool and YOLO bounding-box format.
-   Provide class definitions and examples.
-   Review a sample of annotations independently.
-   Record annotator, date and dataset version.
-   Split by physical item/source where possible, not merely random
    adjacent images.

## 4. Ground truth for Random Forest

Create a CSV from
`ml/templates/rf_ground_truth_template.csv` (header-only; never
fabricate rows) with: - sample_id - source_event (group key for the
train/test split: all rows from one physical item or collection event
share the same value; never duplicate an event across splits) -
polymer_type_confirmed - weight_g - weight_source (user_entered /
scale_measured / unknown) - colour - contamination_level - condition -
resin_code - resin_code_evidence - mixed_material -
local_collection_acceptance - plant_id (if plant-specific) -
suitability_label (accepted / requires_sorting / not_accepted) -
label_definition_version - reviewer - review_date

Validate with `ml/scripts/validate_labels.py` before any training; the
machine-readable rules live in `backend/ai/tabular_schema.py`.

Do not use predicted YOLO labels as ground truth without human
verification. Do not invent target values to make a model train.

## 5. Dataset governance

For every dataset record: - source and download date; - licence and
attribution; - permitted usage; - class mapping; - train/validation/test
split method; - known limitations; - version and checksum where
practical.

## 6. PyroX YOLO class map (object detection)

Fixed class IDs for the Phase 4 detector. These are **object**
classes only -- never resin/polymer types (see section 1).

| ID | Class name           | Definition                                          |
|----|----------------------|-----------------------------------------------------|
| 0  | plastic_bottle       | Bottles (drink, household), with or without cap    |
| 1  | plastic_container   | Rigid tubs, jars, trays, boxes, crates, drums      |
| 2  | plastic_bag_film    | Bags, wrappers, film, shrink wrap, sacks           |
| 3  | plastic_cup_tray    | Cups, lids, disposable food trays                  |
| 4  | other_plastic_object| Plastic items not covered above (toys, tools, etc.)|
| 5  | non_plastic_unknown | Clearly non-plastic or unidentifiable object       |

Rules:

-   The class map is versioned with the dataset card; never renumber
    IDs inside an existing dataset version -- create a new version and
    record the mapping.
-   Do not add resin classes (PET, HDPE, ...) unless the dataset
    provides verified polymer ground truth for those labels.
-   If the detector is later trained on a subset of these classes,
    `data.yaml` `names` must list exactly the classes present, in ID
    order; a class with no training boxes is reported by
    `ml/scripts/validate_dataset.py` as a warning.

## 7. YOLO annotation format

One label file per image, `labels/<split>/<image-stem>.txt`, UTF-8,
one object per line:

``` text
<class_id> <x_center> <y_center> <width> <height>
```

-   Coordinates are floats normalized to 0..1 relative to the image
    width/height.
-   `0 < width <= 1`, `0 < height <= 1`; the box must stay inside the
    image (allowing only float rounding at the edges).
-   An empty file means "image contains no target objects"
    (background). A missing file is tolerated by training but is
    reported as a warning by the validator -- prefer explicit empty
    files.
-   Image formats: JPEG, PNG, WebP, BMP, TIFF (anything Pillow can
    decode; the validator checks decodability).

## 8. Dataset directory layout

``` text
ml/datasets/<dataset_name>/
  data.yaml            # names, train/val/test paths (relative to this file)
  images/train/        # training images
  images/val/          # validation images
  images/test/         # test images (optional but recommended)
  labels/train/        # YOLO label files, same stem as the image
  labels/val/
  labels/test/
```

Example `data.yaml`:

``` yaml
names:
  0: plastic_bottle
  1: plastic_container
  2: plastic_bag_film
  3: plastic_cup_tray
  4: other_plastic_object
  5: non_plastic_unknown
train: images/train
val: images/val
test: images/test
```

Datasets are git-ignored (see root `.gitignore`); only the guide,
class map and validation tooling live in Git.

## 9. Train/validation/test split guidance

-   Split by physical item, batch or source -- never by adjacent
    frames of the same item (near-duplicate leakage).
-   Suggested starting ratios: 70/20/10 (train/val/test). The test
    split is touched only by `ml/scripts/eval_yolo.py`.
-   The validator reports duplicate file names across splits (error)
    and byte-identical images across splits (warning) as leakage
    signals.
-   Record the split method in the dataset card (section 5).

## 10. Validation before training

`ml/scripts/validate_dataset.py <dataset_root>` must pass (exit 0)
before `ml/scripts/train_yolo.py` will start. It checks:

-   `data.yaml` present, parseable, with `names` and `train`/`val`;
-   image directories exist and contain decodable images;
-   label files match image stems, have 5 numeric fields, class IDs
    inside `names`, normalized in-bounds coordinates;
-   per-split counts, boxes per class, empty/background images;
-   cross-split leakage (duplicate stems, identical bytes);
-   classes with zero boxes (warning).

Exit codes: `0` valid, `1` validation errors, `2` no dataset found.
The validator only reads what is on disk -- it never generates or
imputes annotations.
