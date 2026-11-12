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

Create a CSV with: - sample_id - polymer_type_confirmed - weight_g -
weight_source - colour - contamination_level - condition - resin_code -
resin_code_evidence - mixed_material - local_collection_acceptance -
plant_id (if plant-specific) - suitability_label -
label_definition_version - reviewer - review_date

Do not use predicted YOLO labels as ground truth without human
verification. Do not invent target values to make a model train.

## 5. Dataset governance

For every dataset record: - source and download date; - licence and
attribution; - permitted usage; - class mapping; - train/validation/test
split method; - known limitations; - version and checksum where
practical.
