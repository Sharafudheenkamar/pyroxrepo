"""Real aggregation functions for the Phase 7 dashboard.

Every value is computed from persisted rows at call time -- there is no
cached, seeded or hardcoded number in this module (MASTER section 5.10:
"Do not invent dashboard metrics").

Weight provenance is kept explicit end-to-end: ``scale_measured`` is
measured, ``user_entered`` is self-reported (estimated), ``unknown`` is
reported separately -- never silently merged. Collected weight needs the
Phase 8 collection events; until then only reported/resolved weights
exist and they are labelled as such.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Count, DecimalField, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.classification.models import ClassificationCorrection, ClassificationJob
from apps.waste.models import ReportStatus, WasteReport

# Dashboard window bounds (sanity, not a metric).
MAX_TREND_DAYS = 366
DEFAULT_TREND_DAYS = 30


def _float(value) -> float:
    return float(value) if value is not None else 0.0


def _apply_date_range(qs, date_from: date | None, date_to: date | None):
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    return qs


def dashboard_summary(
    date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Counts + weights for reports, classifications and corrections."""
    reports = _apply_date_range(WasteReport.objects.all(), date_from, date_to)
    jobs = _apply_date_range(ClassificationJob.objects.all(), date_from, date_to)
    corrections = _apply_date_range(
        ClassificationCorrection.objects.all(), date_from, date_to
    )

    # --- reports -------------------------------------------------------
    total_reports = reports.count()
    by_status = {status: 0 for status, _ in ReportStatus.choices}
    by_status.update(
        {
            row["status"]: row["n"]
            for row in reports.values("status").annotate(n=Count("id"))
        }
    )
    by_category = list(
        reports.filter(category__isnull=False)
        .values("category__name")
        .annotate(n=Count("id"))
        .order_by("-n", "category__name")
    )
    uncategorised = reports.filter(category__isnull=True).count()

    # --- weight: measured vs self-reported vs unknown (never merged) ---
    weight_rows = reports.filter(weight_kg__isnull=False).values(
        "weight_source"
    ).annotate(
        total=Sum("weight_kg", output_field=DecimalField(max_digits=12)),
        n=Count("id"),
    )
    by_source = {"scale_measured": 0.0, "user_entered": 0.0, "unknown": 0.0}
    reports_with_weight = 0
    total_kg = 0.0
    for row in weight_rows:
        source = row["weight_source"]
        kilograms = _float(row["total"])
        by_source[source] = kilograms + by_source.get(source, 0.0)
        reports_with_weight += row["n"]
        total_kg += kilograms

    weight_by_status = {
        status: _float(
            reports.filter(status=status, weight_kg__isnull=False).aggregate(
                total=Sum("weight_kg", output_field=DecimalField(max_digits=12))
            )["total"]
        )
        for status, _ in ReportStatus.choices
    }

    # --- classifications ------------------------------------------------
    total_jobs = jobs.count()
    jobs_by_category = {
        row["predicted_category"]: row["n"]
        for row in jobs.values("predicted_category").annotate(n=Count("id"))
    }
    jobs_by_evidence = {
        row["evidence_status"]: row["n"]
        for row in jobs.values("evidence_status").annotate(n=Count("id"))
    }
    unknown_jobs = jobs.filter(is_unknown=True).count()
    review_jobs = jobs.filter(needs_human_review=True).count()
    corrected_jobs = jobs.filter(corrections__isnull=False).distinct().count()

    # --- corrections ----------------------------------------------------
    corrections_by_category = {
        row["corrected_category"]: row["n"]
        for row in corrections.values("corrected_category").annotate(
            n=Count("id")
        )
    }

    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "generated_at": timezone.now().isoformat(),
        "reports": {
            "total": total_reports,
            "by_status": by_status,
            "by_category": [
                {"category": row["category__name"], "count": row["n"]}
                for row in by_category
            ],
            "uncategorised": uncategorised,
        },
        "weight": {
            "note": (
                "scale_measured = measured; user_entered = self-reported "
                "(estimated); unknown provenance kept separate. Collected "
                "weight is reported once Phase 8 collection events exist."
            ),
            "total_reported_kg": round(total_kg, 3),
            "reports_with_weight": reports_with_weight,
            "by_source_kg": {
                source: round(value, 3)
                for source, value in sorted(by_source.items())
            },
            "by_status_kg": {
                status: round(value, 3)
                for status, value in sorted(weight_by_status.items())
            },
        },
        "classifications": {
            "total": total_jobs,
            "by_predicted_category": jobs_by_category,
            "by_evidence_status": jobs_by_evidence,
            "unknown_count": unknown_jobs,
            "needs_human_review_count": review_jobs,
            "corrected_count": corrected_jobs,
        },
        "corrections": {
            "total": corrections.count(),
            "by_corrected_category": corrections_by_category,
        },
        "integrity": {
            "source": "live ORM aggregation over persisted rows",
            "hardcoded_values": False,
        },
    }


def trends(days: int = DEFAULT_TREND_DAYS) -> dict:
    """Zero-filled daily series of reports and classifications."""
    if days < 1 or days > MAX_TREND_DAYS:
        raise ValueError(f"days must be in 1..{MAX_TREND_DAYS}")
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)

    def daily(qs) -> dict[str, int]:
        rows = (
            qs.filter(created_at__date__gte=start)
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(n=Count("id"))
        )
        return {row["day"].isoformat(): row["n"] for row in rows}

    report_counts = daily(WasteReport.objects.all())
    job_counts = daily(ClassificationJob.objects.all())

    series = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        series.append(
            {
                "date": day,
                "reports": report_counts.get(day, 0),
                "classifications": job_counts.get(day, 0),
            }
        )

    return {
        "days": days,
        "date_from": start.isoformat(),
        "date_to": today.isoformat(),
        "series": series,
        "totals": {
            "reports": sum(point["reports"] for point in series),
            "classifications": sum(
                point["classifications"] for point in series
            ),
        },
        "integrity": {
            "source": "live ORM aggregation over persisted rows",
            "hardcoded_values": False,
        },
    }
