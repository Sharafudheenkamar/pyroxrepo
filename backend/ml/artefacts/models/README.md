# Backend YOLO model directory

Place the trained Ultralytics YOLO detector weights here.

| File | Purpose |
| ---- | ------- |
| `best.pt` | Primary inference model. Loaded by default. |
| `last.pt` | Last training checkpoint. Kept as a fallback; never selected while `best.pt` exists. |

The backend resolves the default path from the **backend root**
(`backend/`), not from the process working directory:

``` text
backend/ml/artefacts/models/best.pt
```

This is configurable through the backend settings / environment:

``` text
YOLO_WEIGHTS_PATH=ml/artefacts/models/best.pt
YOLO_FALLBACK_WEIGHTS_PATH=ml/artefacts/models/last.pt
YOLO_CONFIDENCE_THRESHOLD=0.25
```

Relative paths are resolved against `backend/`. An absolute path is used
as-is. When `best.pt` is missing but `last.pt` exists, the backend logs a
warning and uses `last.pt`; `best.pt` remains the primary choice whenever
it is present.

The `.pt` files are intentionally git-ignored: model weights are local
deployment artifacts and must not be committed to the repository.
