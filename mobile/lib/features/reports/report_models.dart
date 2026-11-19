/// Typed models for waste reporting (`/api/v1/waste-categories/`,
/// `/api/v1/waste-reports/`).
///
/// All fields map directly to backend responses; nullable provenance
/// fields stay null when the backend reports them as absent (never
/// defaulted to invented values).
class WasteCategory {
  const WasteCategory({
    required this.id,
    required this.name,
    required this.slug,
    required this.description,
    required this.isSupported,
  });

  final int id;
  final String name;
  final String slug;
  final String description;
  final bool isSupported;

  factory WasteCategory.fromJson(Map<String, dynamic> json) {
    return WasteCategory(
      id: (json['id'] as num?)?.toInt() ?? 0,
      name: json['name'] as String? ?? '',
      slug: json['slug'] as String? ?? '',
      description: json['description'] as String? ?? '',
      isSupported: json['is_supported'] as bool? ?? true,
    );
  }

  @override
  String toString() => name;
}

/// Image metadata + access-controlled content URL (JWT-protected).
class ReportImageRef {
  const ReportImageRef({
    required this.id,
    required this.url,
    required this.mimeType,
    required this.sizeBytes,
    required this.width,
    required this.height,
    required this.checksumSha256,
  });

  final int id;
  final String url;
  final String mimeType;
  final int sizeBytes;
  final int width;
  final int height;
  final String checksumSha256;

  factory ReportImageRef.fromJson(Map<String, dynamic> json) {
    return ReportImageRef(
      id: (json['id'] as num?)?.toInt() ?? 0,
      url: json['url'] as String? ?? '',
      mimeType: json['mime_type'] as String? ?? '',
      sizeBytes: (json['size_bytes'] as num?)?.toInt() ?? 0,
      width: (json['width'] as num?)?.toInt() ?? 0,
      height: (json['height'] as num?)?.toInt() ?? 0,
      checksumSha256: json['checksum_sha256'] as String? ?? '',
    );
  }
}

class ReportOwner {
  const ReportOwner({
    required this.id,
    required this.email,
    required this.firstName,
    required this.lastName,
    required this.role,
  });

  final int id;
  final String email;
  final String firstName;
  final String lastName;
  final String role;

  String get displayName {
    final name = '$firstName $lastName'.trim();
    return name.isEmpty ? email : name;
  }

  factory ReportOwner.fromJson(Map<String, dynamic> json) {
    return ReportOwner(
      id: (json['id'] as num?)?.toInt() ?? 0,
      email: json['email'] as String? ?? '',
      firstName: json['first_name'] as String? ?? '',
      lastName: json['last_name'] as String? ?? '',
      role: json['role'] as String? ?? 'citizen',
    );
  }
}

/// A waste report as returned by the API.
class WasteReport {
  const WasteReport({
    required this.id,
    required this.owner,
    required this.categoryName,
    required this.description,
    required this.colour,
    required this.condition,
    required this.contamination,
    required this.status,
    required this.weightValue,
    required this.weightUnit,
    required this.weightKg,
    required this.weightSource,
    required this.locationConsent,
    required this.latitude,
    required this.longitude,
    required this.locationAccuracyMeters,
    required this.images,
    required this.createdAt,
    required this.updatedAt,
  });

  final int id;
  final ReportOwner owner;
  final String? categoryName;
  final String description;
  final String colour;
  final String condition;
  final String contamination;
  final String status;
  final double? weightValue;
  final String weightUnit;
  final double? weightKg;
  final String weightSource;
  final bool locationConsent;
  final double? latitude;
  final double? longitude;
  final double? locationAccuracyMeters;
  final List<ReportImageRef> images;
  final String createdAt;
  final String updatedAt;

  /// Backend lifecycle: only `submitted` reports can be edited/deleted
  /// by their owner.
  bool get isEditable => status == 'submitted';

  /// Legal next statuses (mirror of backend `REPORT_STATUS_TRANSITIONS`
  /// in `apps/waste/models.py`). The backend re-validates every move --
  /// this only decides which buttons the review UI offers.
  static const transitions = <String, Set<String>>{
    'submitted': {'under_review', 'rejected'},
    'under_review': {'resolved', 'rejected'},
    'resolved': <String>{},
    'rejected': <String>{},
  };

  /// Next statuses offered for the served status (empty = terminal).
  Set<String> get nextStatuses => transitions[status] ?? const <String>{};

  String get statusLabel => switch (status) {
    'submitted' => 'Submitted',
    'under_review' => 'Under review',
    'resolved' => 'Resolved',
    'rejected' => 'Rejected',
    _ => status,
  };

  /// Weight display with explicit provenance (never shown without it).
  String get weightLabel {
    final value = weightValue;
    if (value == null) return 'No weight recorded';
    final source = switch (weightSource) {
      'user_entered' => 'entered by reporter',
      'scale_measured' => 'measured on a scale',
      _ => 'source unknown',
    };
    return '$value $weightUnit ($source)';
  }

  factory WasteReport.fromJson(Map<String, dynamic> json) {
    final owner = json['owner'];
    final category = json['category'];
    final images = json['images'] as List? ?? const [];
    return WasteReport(
      id: (json['id'] as num?)?.toInt() ?? 0,
      owner: owner is Map<String, dynamic>
          ? ReportOwner.fromJson(owner)
          : const ReportOwner(
              id: 0,
              email: '',
              firstName: '',
              lastName: '',
              role: 'citizen',
            ),
      categoryName: category is Map<String, dynamic>
          ? category['name'] as String?
          : null,
      description: json['description'] as String? ?? '',
      colour: json['colour'] as String? ?? '',
      condition: json['condition'] as String? ?? 'unknown',
      contamination: json['contamination'] as String? ?? 'unknown',
      status: json['status'] as String? ?? 'submitted',
      // DRF serialises DecimalFields as JSON strings ("2.50"), while
      // integer/float fields arrive as num -- accept both.
      weightValue: _toDouble(json['weight_value']),
      weightUnit: json['weight_unit'] as String? ?? '',
      weightKg: _toDouble(json['weight_kg']),
      weightSource: json['weight_source'] as String? ?? 'unknown',
      locationConsent: json['location_consent'] as bool? ?? false,
      latitude: _toDouble(json['latitude']),
      longitude: _toDouble(json['longitude']),
      locationAccuracyMeters: _toDouble(json['location_accuracy_m']),
      images: images
          .map(
            (e) => ReportImageRef.fromJson(Map<String, dynamic>.from(e as Map)),
          )
          .toList(),
      createdAt: json['created_at'] as String? ?? '',
      updatedAt: json['updated_at'] as String? ?? '',
    );
  }
}

/// Parse a paginated list response (or a bare list) into rows.
List<Map<String, dynamic>> parseResults(Object? data) {
  if (data is List) {
    return data.map((e) => Map<String, dynamic>.from(e as Map)).toList();
  }
  if (data is Map<String, dynamic>) {
    final results = data['results'];
    if (results is List) {
      return results.map((e) => Map<String, dynamic>.from(e as Map)).toList();
    }
  }
  return const [];
}

/// Coerce a JSON number or decimal string (DRF DecimalField) to double.
double? _toDouble(Object? value) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value);
  return null;
}
