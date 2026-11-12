# PyroX ML workspace

Status: **skeleton -- phases 4, 6 and 10 populate this.**

``` text
ml/
  datasets/    raw/annotated datasets (git-ignored; record source,
               licence, class mapping per docs/DATASET_ANNOTATION_GUIDE.md)
  configs/     training configurations (seeds, hyperparameters)
  scripts/     dataset validation, training, evaluation, export
  artifacts/   trained model files + metadata (git-ignored)
  reports/     evaluation reports, confusion matrices (git-ignored)
```

Rules:

-   Never start training without a valid, documented dataset.
-   Never present a model as trained/evaluated without recorded
    metrics and artifact hashes.
-   If labels are absent, keep model status `not_trained` /
    `insufficient_data` and ship only the pipeline + CSV template.
