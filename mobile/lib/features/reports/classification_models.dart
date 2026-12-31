/// Typed models for `/api/v1/classifications/` responses.
///
/// The backend returns raw detector evidence (labels, boxes, confidence)
/// and a separate rule-derived decision. These models keep that
/// separation: raw labels stay raw, and polymer codes are normalized
/// only for display and category selection.
///
/// A polymer code is never invented from object shape. The shipped
/// detector exposes numbered polymer classes (``1-PET`` ... ``7-OTHER``);
/// labels such as ``plastic_bottle`` are object-level and return no
/// polymer code.
class ClassificationDetection {
  const ClassificationDetection({
    required this.classId,
    required this.label,
    required this.confidence,
    required this.bbox,
  });

  final int classId;
  final String label;
  final double confidence;

  /// Source-image box `[x1, y1, x2, y2]` in pixels (empty when absent).
  final List<double> bbox;

  String? get polymerCode => polymerCodeFromLabel(label);

  factory ClassificationDetection.fromJson(Map<String, dynamic> json) {
    final rawBox = json['bbox_xyxy'];
    return ClassificationDetection(
      classId: (json['class_id'] as num?)?.toInt() ?? 0,
      label: json['label'] as String? ?? '',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
      bbox: rawBox is List
          ? rawBox.whereType<num>().map((value) => value.toDouble()).toList()
          : const [],
    );
  }
}

class ClassificationResult {
  const ClassificationResult({
    required this.id,
    required this.predictedCategory,
    required this.evidenceStatus,
    required this.isUnknown,
    required this.unknownReason,
    required this.needsHumanReview,
    required this.yoloStatus,
    required this.ocrStatus,
    required this.detectionAvailable,
    required this.ocrAvailable,
    required this.detectionModel,
    required this.detectionConfidence,
    required this.yoloDetail,
    required this.ocrDetail,
    required this.detections,
    required this.ocrText,
    required this.ocrResinCode,
    required this.ocrConfidence,
    required this.visualPolymerCode,
    required this.modelVersion,
    required this.detail,
    required this.recommendation,
    required this.thresholdValue,
    required this.thresholdProvisional,
    required this.provenance,
  });

  final int id;
  final String predictedCategory;
  final String evidenceStatus;
  final bool isUnknown;
  final String? unknownReason;
  final bool needsHumanReview;
  final String yoloStatus;
  final String ocrStatus;

  /// Whether the backend detector actually ran for this job.
  final bool detectionAvailable;

  /// OCR is optional: false never disables plastic detection.
  final bool ocrAvailable;

  /// Weights file name reported by the backend (e.g. ``best.pt``).
  final String? detectionModel;

  /// Raw confidence of the strongest detection (never combined).
  final double? detectionConfidence;

  /// Adapter error/reason when detection or OCR failed.
  final String? yoloDetail;
  final String? ocrDetail;
  final List<ClassificationDetection> detections;
  final String? ocrText;
  final String? ocrResinCode;
  final double? ocrConfidence;

  /// Canonical polymer code read from the detector label, if any.
  final String? visualPolymerCode;
  final String? modelVersion;
  final String? detail;
  final String? recommendation;
  final double? thresholdValue;
  final bool thresholdProvisional;
  final Map<String, dynamic> provenance;

  factory ClassificationResult.fromJson(Map<String, dynamic> json) {
    final decision = json['decision'] is Map
        ? Map<String, dynamic>.from(json['decision'] as Map)
        : const <String, dynamic>{};
    final rawDetections = json['yolo_detections'] as List? ?? const [];
    final yoloStatus = json['yolo_status'] as String? ?? 'not_configured';
    final ocrStatus = json['ocr_status'] as String? ?? 'not_configured';
    final modelVersion = _nonEmpty(json['model_version']);
    return ClassificationResult(
      id: (json['id'] as num?)?.toInt() ?? 0,
      predictedCategory: json['predicted_category'] as String? ?? 'unknown',
      evidenceStatus: json['evidence_status'] as String? ?? 'incomplete',
      isUnknown: json['is_unknown'] as bool? ?? true,
      unknownReason: _nonEmpty(json['unknown_reason']),
      needsHumanReview: json['needs_human_review'] as bool? ?? true,
      yoloStatus: yoloStatus,
      ocrStatus: ocrStatus,
      // Older responses lack the derived fields; fall back to status.
      detectionAvailable:
          json['detection_available'] as bool? ?? yoloStatus == 'ready',
      ocrAvailable: json['ocr_available'] as bool? ?? ocrStatus == 'ready',
      detectionModel:
          _nonEmpty(json['detection_model']) ??
          _modelNameFromVersion(decision['yolo_model'] ?? modelVersion),
      detectionConfidence: _toDouble(json['detection_confidence']),
      yoloDetail: _nonEmpty(json['yolo_detail']),
      ocrDetail: _nonEmpty(json['ocr_detail']),
      detections: rawDetections
          .whereType<Map>()
          .map(
            (row) => ClassificationDetection.fromJson(
              Map<String, dynamic>.from(row),
            ),
          )
          .toList(),
      ocrText: _nonEmpty(decision['ocr_text']),
      ocrResinCode: _nonEmpty(decision['ocr_resin_code']),
      ocrConfidence: _toDouble(decision['ocr_confidence']),
      visualPolymerCode: _nonEmpty(decision['visual_polymer_code']),
      modelVersion: modelVersion,
      detail: _nonEmpty(decision['detail']),
      recommendation: _nonEmpty(decision['recommendation']),
      thresholdValue: _toDouble(decision['threshold_value']),
      thresholdProvisional: decision['threshold_provisional'] as bool? ?? true,
      provenance: decision['provenance'] is Map
          ? Map<String, dynamic>.from(decision['provenance'] as Map)
          : const {},
    );
  }

  bool get yoloReady => detectionAvailable;
  bool get ocrReady => ocrAvailable;

  /// Detections that carry a supported polymer code, strongest first.
  List<ClassificationDetection> get polymerDetections {
    final rows =
        detections.where((detection) => detection.polymerCode != null).toList()
          ..sort((a, b) => b.confidence.compareTo(a.confidence));
    return rows;
  }

  /// Strongest polymer evidence, preferring a specific resin over
  /// "OTHER", then OCR's printed code, then a broad "OTHER" result.
  String? get bestPolymerCode {
    final visual =
        normalizePolymerCode(visualPolymerCode) ??
        normalizePolymerCode(predictedCategory);
    if (visual != null && visual != 'OTHER') return visual;
    for (final detection in polymerDetections) {
      final code = detection.polymerCode;
      if (code != null && code != 'OTHER') return code;
    }
    final ocr = normalizePolymerCode(ocrResinCode);
    if (ocr != null && ocr != 'OTHER') return ocr;
    if (visual == 'OTHER' || ocr == 'OTHER') return 'OTHER';
    return null;
  }

  /// Whether the backend result is strong enough to pre-fill the
  /// report category without asking the user to confirm it first.
  bool get canAutoSelect =>
      !isUnknown &&
      bestPolymerCode != null &&
      (evidenceStatus == 'consistent' || evidenceStatus == 'incomplete');

  /// Strongest detection that carries a polymer code.
  ClassificationDetection? get bestPolymerDetection {
    final rows = polymerDetections;
    return rows.isEmpty ? null : rows.first;
  }

  /// Confidence of the strongest polymer detection, else the backend's
  /// top detection score, else OCR. Never a combined/calibrated score.
  int? get confidencePercent {
    final visual = bestPolymerDetection;
    if (visual != null) return (visual.confidence * 100).round();
    if (detectionConfidence != null) {
      return (detectionConfidence! * 100).round();
    }
    final ocr = ocrConfidence;
    if (ocr != null) return (ocr * 100).round();
    return null;
  }

  String get polymerDisplayName {
    final code = bestPolymerCode;
    return code == null || code == 'OTHER' ? 'Other / unknown' : code;
  }

  String get evidenceLabel => switch (evidenceStatus) {
    'consistent' => 'Visual and printed-resin evidence agree',
    'incomplete' =>
      isUnknown ? 'Not enough evidence to confirm' : 'Visual detection only',
    'conflicting' => 'Conflicting evidence — review needed',
    'no_detection' => 'No plastic object detected',
    'manual_review' => 'Human review recorded',
    _ => evidenceStatus,
  };
}

/// Normalize a raw detector/decision label to a supported resin code.
///
/// Returns null for object-level labels (`plastic_bottle`) and
/// non-plastic labels. `OTHER` is a valid broad class, not a polymer.
String? polymerCodeFromLabel(String label) {
  var text = label.trim().toUpperCase();
  text = text.replaceFirst(RegExp(r'^\d+\s*[-_ ]\s*'), '');
  text = text.replaceAll('_', ' ').trim();
  return switch (text) {
    'PET' || 'PETE' => 'PET',
    'HDPE' => 'HDPE',
    'PVC' => 'PVC',
    'LDPE' => 'LDPE',
    'LLDPE' => 'LLDPE',
    'PP' => 'PP',
    'PS' => 'PS',
    'OTHER' || 'OTHER PLASTIC OBJECT' || 'OTHER PLASTIC' => 'OTHER',
    _ => null,
  };
}

/// Accept a canonical code or a numbered detector label.
String? normalizePolymerCode(String? value) {
  if (value == null) return null;
  final fromLabel = polymerCodeFromLabel(value);
  if (fromLabel != null) return fromLabel;
  final upper = value.trim().toUpperCase();
  return _supportedPolymerCodes.contains(upper) ? upper : null;
}

const _supportedPolymerCodes = {
  'PET',
  'HDPE',
  'PVC',
  'LDPE',
  'LLDPE',
  'PP',
  'PS',
  'OTHER',
};

String? _nonEmpty(Object? value) {
  if (value is String && value.trim().isNotEmpty) return value;
  return null;
}

double? _toDouble(Object? value) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value);
  return null;
}

/// Extract the weights file name from ``best.pt@hash`` or the combined
/// ``yolo=best.pt@hash|ocr=...`` version string.
String? _modelNameFromVersion(Object? value) {
  if (value is! String) return null;
  var text = value.trim();
  if (text.isEmpty) return null;
  if (text.startsWith('yolo=')) {
    text = text.substring('yolo='.length);
  }
  text = text.split('|').first.split('@').first.trim();
  return text.isEmpty ? null : text;
}
