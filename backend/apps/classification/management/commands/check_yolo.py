"""Diagnose the YOLO plastic detector (path, dependencies, classes, inference).

Usage:
    python manage.py check_yolo
    python manage.py check_yolo --image path/to/photo.jpg

Exit codes:
    0  model loaded and, with ``--image``, inference ran
    1  model unavailable or inference failed (the real error is printed)

This command never fabricates a prediction: when the model is not ready it
prints the adapter's status/detail and exits non-zero. It does not modify
the database or any file.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from ai import YoloDetector
from apps.classification.services import get_default_detector


class Command(BaseCommand):
    help = "Check YOLO weights, dependencies, class map and optional inference."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--image",
            help="Optional image file to run real inference on.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Print the diagnostic result as JSON.",
        )

    def handle(self, *args, **options) -> None:
        image_path = options.get("image")
        as_json = options.get("json", False)

        detector = get_default_detector()
        status = str(detector.status)
        detail = detector.status_detail()

        report = {
            "weights_path": detector.weights_path or None,
            "fallback_path": detector.fallback_path or None,
            "resolved_path": (
                str(detector.resolved_weights_path)
                if detector.resolved_weights_path
                else None
            ),
            "file_exists": bool(
                detector.resolved_weights_path
                and detector.resolved_weights_path.is_file()
            ),
            "file_readable": self._readable(detector.resolved_weights_path),
            "model_name": detector.model_name,
            "model_version": detector.model_version,
            "status": status,
            "detail": detail,
            "dependencies": {
                name: importlib.util.find_spec(name) is not None
                for name in ("ultralytics", "torch", "PIL", "easyocr")
            },
            "class_names": None,
            "inference": None,
        }

        if status == "ready":
            # Loading the model here surfaces the real exception instead of
            # leaving the backend to report a vague "unavailable" state.
            try:
                report["class_names"] = detector.class_names
            except Exception as exc:  # noqa: BLE001 - diagnostic command
                report["status"] = "error"
                report["detail"] = f"{type(exc).__name__}: {exc}"
                status = "error"
        else:
            # Surface the underlying load failure when a file exists.
            if report["file_exists"]:
                try:
                    detector.class_names  # forces model load
                except Exception as exc:  # noqa: BLE001
                    report["detail"] = f"{type(exc).__name__}: {exc}"

        if image_path:
            report["inference"] = self._infer(detector, Path(image_path))
            if report["inference"].get("error"):
                status = "error"

        if as_json:
            self.stdout.write(json.dumps(report, indent=2, default=str))
        else:
            self._print_report(report)

        if status != "ready" or (
            report["inference"] and report["inference"].get("error")
        ):
            raise CommandError(
                "YOLO detector is not usable; see diagnostics above."
            )

    @staticmethod
    def _readable(path: Path | None) -> bool:
        if path is None:
            return False
        try:
            with path.open("rb") as handle:
                handle.read(1)
            return True
        except OSError:
            return False

    @staticmethod
    def _infer(detector: YoloDetector, path: Path) -> dict:
        if not path.is_file():
            return {"error": f"image not found: {path}"}
        try:
            with Image.open(path) as image:
                result = detector.predict(image.convert("RGB"))
        except Exception as exc:  # noqa: BLE001 - diagnostic command
            return {"error": f"{type(exc).__name__}: {exc}"}
        detections = [
            {
                "class_id": detection.class_id,
                "label": detection.label,
                "confidence": round(detection.confidence, 6),
                "bbox_xyxy": [round(v, 2) for v in detection.bbox_xyxy],
            }
            for detection in result.detections
        ]
        top = max(result.detections, key=lambda d: d.confidence, default=None)
        return {
            "status": str(result.status),
            "detail": result.detail,
            "model_version": result.model_version,
            "detection_count": len(detections),
            "top_prediction": (
                {"label": top.label, "confidence": round(top.confidence, 6)}
                if top
                else None
            ),
            "detections": detections,
        }

    def _print_report(self, report: dict) -> None:
        style = self.style
        self.stdout.write(style.MIGRATE_HEADING("YOLO detector diagnostics"))
        for key in (
            "weights_path",
            "fallback_path",
            "resolved_path",
            "file_exists",
            "file_readable",
            "model_name",
            "model_version",
            "status",
            "detail",
        ):
            self.stdout.write(f"  {key}: {report.get(key)}")
        deps = report["dependencies"]
        self.stdout.write("  dependencies:")
        for name, available in deps.items():
            mark = style.SUCCESS("OK") if available else style.WARNING("missing")
            self.stdout.write(f"    {name}: {mark}")
        classes = report.get("class_names")
        if classes:
            self.stdout.write("  class_names:")
            for index, label in classes.items():
                self.stdout.write(f"    {index}: {label}")
        inference = report.get("inference")
        if inference:
            self.stdout.write("  inference:")
            if inference.get("error"):
                self.stdout.write(style.ERROR(f"    error: {inference['error']}"))
                return
            top = inference.get("top_prediction")
            self.stdout.write(
                f"    detections: {inference['detection_count']}"
            )
            if top:
                self.stdout.write(
                    style.SUCCESS(
                        f"    top prediction: {top['label']} "
                        f"(confidence {top['confidence']:.4f})"
                    )
                )
            else:
                self.stdout.write(
                    "    no objects detected above the configured threshold"
                )
