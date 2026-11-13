"""Export reviewed classification corrections as a versioned dataset.

Admin/ML workflow (MASTER_PROMPT section 5.9): corrections are
immutable review events; this command exports them -- one row per
correction -- for retraining/review workflows. It NEVER modifies the
database, never exports unreviewed predictions as ground truth, and
refuses to write anything when there are no reviewed rows.

Usage:
    python manage.py export_reviewed_dataset
        [--out-dir ml/datasets] [--dry-run]

Outputs (git-ignored location, see root .gitignore):
    <out-dir>/reviewed_corrections_<timestamp>.csv
    <out-dir>/reviewed_corrections_<timestamp>.meta.json
        (row count, sha256, id ranges, source tables)

NOTE (documented honestly): these are OBJECT-CLASS corrections for the
YOLO side. Random Forest polymer ground truth is annotated separately
via ml/templates/rf_ground_truth_template.csv -- this export does not
pretend to be that CSV.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Prefetch

from apps.classification.models import ClassificationCorrection

EXPORT_VERSION = "reviewed-corrections-v1"
LABEL_DEFINITION_VERSION = "correction-v1"
REPO_ROOT = Path(__file__).resolve().parents[5]  # repo root (…/backend/apps/classification/management/commands)

COLUMNS = [
    "sample_id",
    "classification_id",
    "correction_id",
    "original_predicted_category",
    "corrected_category",
    "evidence_status",
    "is_unknown",
    "yolo_status",
    "ocr_status",
    "threshold_version",
    "rules_version",
    "model_version",
    "reviewer",
    "reason",
    "review_date",
    "label_definition_version",
    "export_version",
]


class Command(BaseCommand):
    help = (
        "Export immutable classification corrections to a versioned CSV "
        "dataset (refuses when nothing has been reviewed)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--out-dir",
            default=str(REPO_ROOT / "ml" / "datasets"),
            help="output directory (default: ml/datasets)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="report what would be exported; writes nothing",
        )

    def handle(self, *args, **options) -> None:
        corrections = list(
            ClassificationCorrection.objects.select_related("job", "reviewer")
            .order_by("created_at", "pk")
        )
        if not corrections:
            raise CommandError(
                "no reviewed corrections exist -- nothing to export. "
                "Corrections are created through "
                "POST /api/v1/classifications/{id}/corrections/ by a "
                "reviewer; unreviewed predictions are never exported "
                "as ground truth."
            )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        out_dir = Path(options["out_dir"])
        csv_path = out_dir / f"reviewed_corrections_{stamp}.csv"
        meta_path = out_dir / f"reviewed_corrections_{stamp}.meta.json"

        if options["dry_run"]:
            self.stdout.write(
                f"status: dry_run rows={len(corrections)} "
                f"jobs={len({c.job_id for c in corrections})} "
                f"would_write={csv_path}"
            )
            return

        out_dir.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            for correction in corrections:
                job = correction.job
                writer.writerow(
                    {
                        "sample_id": (
                            f"cls-{job.pk}-c{correction.pk}"
                        ),
                        "classification_id": job.pk,
                        "correction_id": correction.pk,
                        "original_predicted_category": (
                            correction.original_category
                        ),
                        "corrected_category": correction.corrected_category,
                        "evidence_status": job.evidence_status,
                        "is_unknown": str(job.is_unknown).lower(),
                        "yolo_status": job.yolo_status,
                        "ocr_status": job.ocr_status,
                        "threshold_version": job.threshold_version,
                        "rules_version": job.rules_version,
                        "model_version": job.model_version,
                        "reviewer": correction.reviewer.email,
                        "reason": correction.reason,
                        "review_date": correction.created_at.date().isoformat(),
                        "label_definition_version": (
                            LABEL_DEFINITION_VERSION
                        ),
                        "export_version": EXPORT_VERSION,
                    }
                )

        digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        meta = {
            "export_version": EXPORT_VERSION,
            "exported_at": stamp,
            "csv": csv_path.name,
            "csv_sha256": digest,
            "rows": len(corrections),
            "jobs": len({c.job_id for c in corrections}),
            "correction_id_min": min(c.pk for c in corrections),
            "correction_id_max": max(c.pk for c in corrections),
            "source": "apps.classification.ClassificationCorrection",
            "label_definition_version": LABEL_DEFINITION_VERSION,
            "note": (
                "Object-class review events for the YOLO side; NOT "
                "Random Forest polymer ground truth (that CSV is "
                "annotated separately from "
                "ml/templates/rf_ground_truth_template.csv)."
            ),
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        self.stdout.write(
            self.style.SUCCESS(
                f"exported {len(corrections)} correction(s) from "
                f"{meta['jobs']} job(s) -> {csv_path}"
            )
        )
        self.stdout.write(f"sha256: {digest}")
        self.stdout.write(f"metadata: {meta_path}")
