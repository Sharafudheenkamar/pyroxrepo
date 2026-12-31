# Shipped YOLO weights: actual contents vs. `run_metadata.json`

Checked on 2026-11-27 against the files on disk.

## Actual weights in `weights/`

Both files are a **7-class polymer detector**, not the 2-class
object/non-plastic baseline recorded in `run_metadata.json`:

| class id | label |
| -------- | ----- |
| 0 | `1-PET` |
| 1 | `2-HDPE` |
| 2 | `3-PVC` |
| 3 | `4-LDPE` |
| 4 | `5-PP` |
| 5 | `6-PS` |
| 6 | `7-OTHER` |

Observed facts (computed from the files, not copied from metadata):

- `weights/best.pt`
  - SHA-256: `42425d04ea0203c4df8cd6a64e47aea96d8d46d9fbb2a6c715577d2e140bb936`
  - size: 5,516,570 bytes
- `weights/last.pt`
  - SHA-256: `0321967685cf28ee9b6072b88f31c5df84a629a8264e4f4bcb1e88cb8a6e9a8a`
  - size: 5,516,570 bytes

## Why `run_metadata.json` is stale

`run_metadata.json` describes an earlier 2-class TrashNet++ training
run (`other_plastic_object`, `non_plastic_unknown`) and records a
different `best.pt` hash (`a8fc8c25d856...`, 5,503,706 bytes). The
weights currently in `weights/` were replaced after that run, so the
metadata no longer describes them.

Consequences:

- Do **not** use `run_metadata.json` to determine the detector's class
  map or model version. `backend/ai/yolo_adapter.py` computes the
  model version from the actual weights file SHA-256 for this reason.
- The checked-in dataset (`ml/datasets/trashnetpp_pyrox/data.yaml`) is
  still 2-class. The shipped 7-class weights cannot be reproduced from
  that dataset/config as-is; reproducing them needs a reviewed
  7-class polymer dataset and a new training run.
- The backend normalizes numbered labels (`1-PET` -> `PET`,
  `7-OTHER` -> `OTHER`) in `backend/ai/decision.py` and never infers a
  polymer from an object-level label such as `plastic_bottle`.

If the weights are retrained, regenerate `run_metadata.json` from that
run and delete/replace this note only after verifying the new class map
and hashes.
