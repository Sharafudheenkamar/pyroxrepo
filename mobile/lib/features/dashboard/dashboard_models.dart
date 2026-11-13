/// Typed models for the Phase 7 statistics dashboard.
///
/// Every field maps 1:1 to the live aggregation payload returned by
/// `GET /api/v1/analytics/summary/` and `GET /api/v1/analytics/trends/`
/// (backend `apps/analytics/services.py`). There are NO default/
/// fallback values here: a missing or malformed field throws during
/// parsing and the screen shows its error state instead of inventing
/// a number (MASTER section 5.10 -- "Do not invent dashboard
/// metrics").
library;

class IntegrityInfo {
  const IntegrityInfo({required this.source, required this.hardcodedValues});

  final String source;
  final bool hardcodedValues;

  factory IntegrityInfo.fromJson(Map<String, dynamic> json) {
    return IntegrityInfo(
      source: json['source'] as String,
      hardcodedValues: json['hardcoded_values'] as bool,
    );
  }
}

class CategoryCount {
  const CategoryCount({required this.category, required this.count});

  final String category;
  final int count;

  factory CategoryCount.fromJson(Map<String, dynamic> json) {
    return CategoryCount(
      category: json['category'] as String,
      count: (json['count'] as num).toInt(),
    );
  }
}

class ReportStats {
  const ReportStats({
    required this.total,
    required this.byStatus,
    required this.byCategory,
    required this.uncategorised,
  });

  final int total;
  final Map<String, int> byStatus;
  final List<CategoryCount> byCategory;
  final int uncategorised;

  factory ReportStats.fromJson(Map<String, dynamic> json) {
    return ReportStats(
      total: (json['total'] as num).toInt(),
      byStatus: _intMap(json['by_status']),
      byCategory: (json['by_category'] as List)
          .map((row) => CategoryCount.fromJson(
              Map<String, dynamic>.from(row as Map)))
          .toList(),
      uncategorised: (json['uncategorised'] as num).toInt(),
    );
  }
}

class WeightStats {
  const WeightStats({
    required this.note,
    required this.totalReportedKg,
    required this.reportsWithWeight,
    required this.bySourceKg,
    required this.byStatusKg,
  });

  final String note;
  final double totalReportedKg;
  final int reportsWithWeight;
  final Map<String, double> bySourceKg;
  final Map<String, double> byStatusKg;

  factory WeightStats.fromJson(Map<String, dynamic> json) {
    return WeightStats(
      note: json['note'] as String,
      totalReportedKg: (json['total_reported_kg'] as num).toDouble(),
      reportsWithWeight: (json['reports_with_weight'] as num).toInt(),
      bySourceKg: _doubleMap(json['by_source_kg']),
      byStatusKg: _doubleMap(json['by_status_kg']),
    );
  }
}

class ClassificationStats {
  const ClassificationStats({
    required this.total,
    required this.byPredictedCategory,
    required this.byEvidenceStatus,
    required this.unknownCount,
    required this.needsHumanReviewCount,
    required this.correctedCount,
  });

  final int total;
  final Map<String, int> byPredictedCategory;
  final Map<String, int> byEvidenceStatus;
  final int unknownCount;
  final int needsHumanReviewCount;
  final int correctedCount;

  factory ClassificationStats.fromJson(Map<String, dynamic> json) {
    return ClassificationStats(
      total: (json['total'] as num).toInt(),
      byPredictedCategory: _intMap(json['by_predicted_category']),
      byEvidenceStatus: _intMap(json['by_evidence_status']),
      unknownCount: (json['unknown_count'] as num).toInt(),
      needsHumanReviewCount: (json['needs_human_review_count'] as num).toInt(),
      correctedCount: (json['corrected_count'] as num).toInt(),
    );
  }
}

class CorrectionStats {
  const CorrectionStats({required this.total, required this.byCorrectedCategory});

  final int total;
  final Map<String, int> byCorrectedCategory;

  factory CorrectionStats.fromJson(Map<String, dynamic> json) {
    return CorrectionStats(
      total: (json['total'] as num).toInt(),
      byCorrectedCategory: _intMap(json['by_corrected_category']),
    );
  }
}

class DashboardSummary {
  const DashboardSummary({
    required this.generatedAt,
    required this.reports,
    required this.weight,
    required this.classifications,
    required this.corrections,
    required this.integrity,
  });

  final DateTime? generatedAt;
  final ReportStats reports;
  final WeightStats weight;
  final ClassificationStats classifications;
  final CorrectionStats corrections;
  final IntegrityInfo integrity;

  /// True when the database genuinely holds nothing to chart yet --
  /// the screen shows its empty state instead of zero-height bars.
  bool get isEmpty =>
      reports.total == 0 && classifications.total == 0 && corrections.total == 0;

  factory DashboardSummary.fromJson(Map<String, dynamic> json) {
    return DashboardSummary(
      generatedAt: DateTime.tryParse(json['generated_at'] as String? ?? ''),
      reports: ReportStats.fromJson(
          Map<String, dynamic>.from(json['reports'] as Map)),
      weight: WeightStats.fromJson(
          Map<String, dynamic>.from(json['weight'] as Map)),
      classifications: ClassificationStats.fromJson(
          Map<String, dynamic>.from(json['classifications'] as Map)),
      corrections: CorrectionStats.fromJson(
          Map<String, dynamic>.from(json['corrections'] as Map)),
      integrity: IntegrityInfo.fromJson(
          Map<String, dynamic>.from(json['integrity'] as Map)),
    );
  }
}

class TrendPoint {
  const TrendPoint({
    required this.date,
    required this.reports,
    required this.classifications,
  });

  final DateTime date;
  final int reports;
  final int classifications;

  String get label => '${date.month}/${date.day}';

  factory TrendPoint.fromJson(Map<String, dynamic> json) {
    final parsed = DateTime.parse(json['date'] as String);
    return TrendPoint(
      date: DateTime(parsed.year, parsed.month, parsed.day),
      reports: (json['reports'] as num).toInt(),
      classifications: (json['classifications'] as num).toInt(),
    );
  }
}

class DashboardTrends {
  const DashboardTrends({
    required this.days,
    required this.series,
    required this.totalsReports,
    required this.totalsClassifications,
    required this.integrity,
  });

  final int days;
  final List<TrendPoint> series;
  final int totalsReports;
  final int totalsClassifications;
  final IntegrityInfo integrity;

  int get maxCount {
    var max = 0;
    for (final point in series) {
      if (point.reports > max) max = point.reports;
      if (point.classifications > max) max = point.classifications;
    }
    return max;
  }

  factory DashboardTrends.fromJson(Map<String, dynamic> json) {
    return DashboardTrends(
      days: (json['days'] as num).toInt(),
      series: (json['series'] as List)
          .map((row) =>
              TrendPoint.fromJson(Map<String, dynamic>.from(row as Map)))
          .toList(),
      totalsReports: (json['totals']['reports'] as num).toInt(),
      totalsClassifications: (json['totals']['classifications'] as num).toInt(),
      integrity: IntegrityInfo.fromJson(
          Map<String, dynamic>.from(json['integrity'] as Map)),
    );
  }
}

// --- parsing helpers (throw on wrong shapes; never invent values) ---

Map<String, int> _intMap(Object? raw) {
  final map = Map<String, dynamic>.from(raw as Map);
  return map.map((key, value) => MapEntry(key, (value as num).toInt()));
}

Map<String, double> _doubleMap(Object? raw) {
  final map = Map<String, dynamic>.from(raw as Map);
  return map.map((key, value) => MapEntry(key, (value as num).toDouble()));
}
