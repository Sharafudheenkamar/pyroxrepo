#!/usr/bin/env python3
"""Train the PyroX YOLO11 baseline detector (Phase 4).

Safety rules enforced by this script (MASTER_PROMPT phase 4):

  * Training refuses to start unless ``validate_dataset.py`` passes
    on the target dataset (exit 2 = no dataset, exit 1 = invalid).
  * ``ultralytics``/``torch`` are imported lazily -- a missing
    install is reported honestly, never faked.
  * Deterministic seeds (config ``seed``, default 42) plus
    ``deterministic: true`` for torch/ultralytics.
  * After a run, ``ml/artifacts/<run_name>/run_metadata.json`` records
    timestamp, config sha256, dataset stats, library versions, seed
    and sha256 of best.pt/last.pt so every artifact is traceable.

Usage:
    python ml/scripts/train_yolo.py --config ml/configs/yolo_baseline.yaml \
        --dataset ml/datasets/myset [--dry-run]

Exit codes:
    0  training completed (or dry-run passed all pre-flight checks)
    1  validation/config error -- training must not start
    2  no dataset found / dependencies missing for the requested mode
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml ships with the backend
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_dataset import EXIT_NO_DATASET, validate_dataset  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_config(config_path: Path) -> dict:
    if yaml is None:
        raise RuntimeError("pyyaml is not installed; cannot read the config")
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("config must contain a YAML mapping")
    return raw


def set_seeds(seed: int) -> dict:
    """Seed every RNG we can reach; report what was actually seeded."""
    seeded = ["random"]
    random.seed(seed)
    try:
        import numpy as np  # type: ignore

        np.random.seed(seed)
        seeded.append("numpy")
    except ImportError:
        pass
    try:
        import torch  # type: ignore

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        seeded.append("torch")
    except ImportError:
        pass
    return {"seed": seed, "seeded_modules": seeded}


def dry_run(config: dict, dataset: Path, dataset_stats: dict | None) -> int:
    """Verify everything except the actual training loop."""
    print("--- dry run: no training will start ---")
    print(f"config keys: {sorted(config)}")
    print(f"dataset: {dataset}")
    if dataset_stats:
        print(f"dataset stats: {json.dumps(dataset_stats, indent=2)}")
    try:
        from ultralytics import YOLO  # noqa: F401
    except ImportError:
        print(
            "ultralytics: NOT INSTALLED (would be required for a real "
            "run; install from source documented in ml/README.md)"
        )
    else:
        print("ultralytics: importable")
    print("RESULT: dry run OK (pre-flight passed, training not started)")
    return EXIT_OK


def resolve_project(config: dict) -> str:
    """Return the absolute run-output directory for a training config.

    Ultralytics treats a relative ``project`` as relative to *its own*
    runs directory (producing ``<site-packages>/runs/detect/<project>``),
    which would silently desync from this script's ``run_dir`` (and the
    backend's ``YOLO_WEIGHTS_PATH``). Relative values from the config are
    therefore resolved against the repository root.
    """
    project = str(config.get("project", (REPO_ROOT / "ml" / "artifacts").as_posix()))
    path = Path(project)
    if not path.is_absolute():
        path = REPO_ROOT / project
    return str(path.resolve())


def train(config: dict, dataset: Path, dataset_stats: dict | None) -> int:
    try:
        from ultralytics import YOLO
    except ImportError:
        print(
            "ERROR: ultralytics is not installed -- cannot train.\n"
            "Install instructions (source/licence/size): ml/README.md.\n"
            "No results were produced; nothing is reported as trained."
        )
        return EXIT_NO_DATASET

    seed = int(config.get("seed", 42))
    seed_info = set_seeds(seed)

    model_name = str(config.get("model", "yolo11n.pt"))
    pretrained = bool(config.get("pretrained", True))
    if not pretrained:
        model_name = model_name.replace(".pt", "")

    data_yaml = (dataset / "data.yaml").as_posix()
    run_name = str(config.get("name", "yolo11n_baseline"))
    # NOTE: ultralytics resolves a *relative* ``project`` against its own
    # runs directory (``<ultralytics>/runs/detect/<project>``), not the
    # repo, while this script looks for weights at ``project/name``. Always
    # hand it an absolute path so weights land where the metadata writer
    # (and the backend's YOLO_WEIGHTS_PATH) expect them.
    project = resolve_project(config)

    print(f"model: {model_name} (pretrained={pretrained})")
    print(f"data: {data_yaml}")
    print(f"run: {project}/{run_name}")

    model = YOLO(model_name)
    results = model.train(
        data=data_yaml,
        epochs=int(config.get("epochs", 100)),
        imgsz=int(config.get("imgsz", 640)),
        batch=int(config.get("batch", 16)),
        device=str(config.get("device", "cpu")),
        workers=int(config.get("workers", 0)),
        seed=seed,
        deterministic=bool(config.get("deterministic", True)),
        project=project,
        name=run_name,
        exist_ok=True,
    )

    run_dir = Path(project) / run_name
    metadata = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "status": "completed",
        "model": model_name,
        "pretrained": pretrained,
        "config_file": str(config.get("_config_path", "")),
        "config_sha256": config.get("_config_sha256", ""),
        "dataset": str(dataset),
        "dataset_stats": dataset_stats,
        "seed": seed_info,
        "hyperparameters": {
            key: config.get(key)
            for key in ("epochs", "imgsz", "batch", "device", "workers")
        },
        "versions": {},
        "artifacts": {},
        "results_summary": None,
    }

    for module in ("python", "ultralytics", "torch"):
        try:
            if module == "python":
                metadata["versions"]["python"] = sys.version.split()[0]
            else:
                mod = __import__(module)
                metadata["versions"][module] = getattr(mod, "__version__", "unknown")
        except ImportError:
            metadata["versions"][module] = "not_installed"

    for weight in ("best.pt", "last.pt"):
        # Ultralytics writes weights into ``<run_dir>/weights/``, not the
        # run directory itself. Checking the run directory directly made
        # every successful run exit with "produced no weight files" and
        # left ``artifacts`` empty even though best.pt/last.pt existed.
        path = run_dir / "weights" / weight
        if path.is_file():
            metadata["artifacts"][weight] = {
                "path": str(path),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }

    try:
        metrics = getattr(results, "results_dict", None)
        if metrics:
            metadata["results_summary"] = {
                str(key): float(value) for key, value in metrics.items()
            }
    except (TypeError, ValueError):  # pragma: no cover - defensive
        metadata["results_summary"] = None

    run_metadata = run_dir / "run_metadata.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    run_metadata.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"run metadata written to {run_metadata}")

    if not metadata["artifacts"]:
        print("ERROR: training finished but produced no weight files")
        return EXIT_ERROR
    print("RESULT: training completed")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--config",
        default=str(REPO_ROOT / "ml" / "configs" / "yolo_baseline.yaml"),
        help="training config YAML",
    )
    parser.add_argument(
        "--dataset",
        default=str(REPO_ROOT / "ml" / "datasets" / "default"),
        help="dataset root containing data.yaml",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run pre-flight checks only; never starts training",
    )
    args = parser.parse_args(argv)

    config_path = Path(args.config)
    dataset = Path(args.dataset)

    if not config_path.is_file():
        print(f"ERROR: config not found: {config_path}")
        return EXIT_ERROR
    try:
        config = load_config(config_path)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: cannot read config: {exc}")
        return EXIT_ERROR
    config["_config_path"] = str(config_path)
    config["_config_sha256"] = sha256_file(config_path)

    if not dataset.exists():
        print(f"ERROR: no dataset found at {dataset}")
        print(
            "Obtain or annotate a dataset first -- see "
            "docs/DATASET_ANNOTATION_GUIDE.md sections 6-9.\n"
            "Training on synthetic or fabricated annotations is forbidden."
        )
        return EXIT_NO_DATASET

    report = validate_dataset(dataset)
    stats = report.stats or None
    for warning in report.warnings:
        print(f"WARNING: {warning}")
    if not report.ok:
        for error in report.errors:
            print(f"ERROR: {error}")
        print(
            "RESULT: dataset validation FAILED -- training refused. "
            "Fix the errors above (docs/DATASET_ANNOTATION_GUIDE.md section 10)."
        )
        return EXIT_ERROR
    print("dataset validation: PASSED")

    if args.dry_run:
        return dry_run(config, dataset, stats)
    return train(config, dataset, stats)


if __name__ == "__main__":
    sys.exit(main())
