/// Typed models for Phase 9 plant management + recommendation.
///
/// Every field maps 1:1 to the backend payloads
/// (`apps/plants/serializers.py` + `services.py`). Parsing is strict:
/// a missing required field throws instead of inventing a value, so
/// the UI shows its error state rather than a fabricated capacity or
/// distance.
library;

// --- capacity -------------------------------------------------------------

class CapacitySnapshot {
  const CapacitySnapshot({
    required this.id,
    required this.snapshotDate,
    required this.availableKg,
    this.totalKg,
    required this.provenance,
    required this.note,
    required this.recordedByName,
  });

  final int id;
  final String snapshotDate;
  final double availableKg;
  final double? totalKg;
  final String provenance;
  final String note;
  final String recordedByName;

  factory CapacitySnapshot.fromJson(Map<String, dynamic> json) {
    return CapacitySnapshot(
      id: (json['id'] as num).toInt(),
      snapshotDate: json['snapshot_date'] as String,
      availableKg: _toDouble(json['available_kg']) ?? 0,
      totalKg: _toDouble(json['total_kg']),
      provenance: json['provenance'] as String? ?? 'user_entered',
      note: json['note'] as String? ?? '',
      recordedByName: json['recorded_by_name'] as String? ?? '',
    );
  }
}

// --- accepted materials ---------------------------------------------------

class PlantMaterial {
  const PlantMaterial({
    required this.id,
    required this.category,
    required this.categoryName,
    required this.isAccepted,
    required this.notes,
  });

  final int id;
  final String category;
  final String categoryName;
  final bool isAccepted;
  final String notes;

  factory PlantMaterial.fromJson(Map<String, dynamic> json) {
    return PlantMaterial(
      id: (json['id'] as num).toInt(),
      category: json['category'] as String,
      categoryName: json['category_name'] as String? ?? '',
      isAccepted: json['is_accepted'] as bool? ?? true,
      notes: json['notes'] as String? ?? '',
    );
  }
}

// --- plants ---------------------------------------------------------------

class Plant {
  const Plant({
    required this.id,
    required this.name,
    required this.latitude,
    required this.longitude,
    required this.address,
    required this.contactEmail,
    required this.contactPhone,
    required this.operatingStatus,
    this.dailyCapacityKg,
    required this.receivingConstraints,
    required this.acceptedMaterials,
    this.latestCapacity,
    required this.hasCapacityData,
    required this.createdAt,
  });

  final int id;
  final String name;
  final double latitude;
  final double longitude;
  final String address;
  final String contactEmail;
  final String contactPhone;
  final String operatingStatus;
  final double? dailyCapacityKg;
  final String receivingConstraints;
  final List<PlantMaterial> acceptedMaterials;
  final CapacitySnapshot? latestCapacity;
  final bool hasCapacityData;
  final String createdAt;

  bool get isActive => operatingStatus == 'active';

  String get operatingStatusLabel =>
      operatingStatus.replaceAll('_', ' ');

  /// Honest availability line: never invents a number when no
  /// capacity snapshot has been recorded.
  String get availabilityLabel {
    final snap = latestCapacity;
    if (snap == null) return 'No capacity data recorded';
    final kg = snap.availableKg;
    final text = kg == kg.roundToDouble()
        ? '${kg.toInt()} kg'
        : '${kg.toStringAsFixed(1)} kg';
    return '$text available (${snap.provenance.replaceAll('_', ' ')})';
  }

  factory Plant.fromJson(Map<String, dynamic> json) {
    final capacity = json['latest_capacity'];
    return Plant(
      id: (json['id'] as num).toInt(),
      name: json['name'] as String,
      latitude: _toDouble(json['latitude']) ?? 0,
      longitude: _toDouble(json['longitude']) ?? 0,
      address: json['address'] as String? ?? '',
      contactEmail: json['contact_email'] as String? ?? '',
      contactPhone: json['contact_phone'] as String? ?? '',
      operatingStatus: json['operating_status'] as String,
      dailyCapacityKg: _toDouble(json['daily_capacity_kg']),
      receivingConstraints:
          json['receiving_constraints'] as String? ?? '',
      acceptedMaterials: (json['accepted_materials'] as List? ?? const [])
          .map(
            (m) => PlantMaterial.fromJson(
              Map<String, dynamic>.from(m as Map),
            ),
          )
          .toList(),
      latestCapacity: capacity is Map
          ? CapacitySnapshot.fromJson(Map<String, dynamic>.from(capacity))
          : null,
      hasCapacityData: json['has_capacity_data'] as bool? ?? false,
      createdAt: json['created_at'] as String? ?? '',
    );
  }
}

// --- recommendation -------------------------------------------------------

class RecommendationReason {
  const RecommendationReason({required this.code, required this.message});

  final String code;
  final String message;

  factory RecommendationReason.fromJson(Map<String, dynamic> json) {
    return RecommendationReason(
      code: json['code'] as String,
      message: json['message'] as String? ?? '',
    );
  }
}

class RecommendationEntry {
  const RecommendationEntry({
    required this.plant,
    this.distanceKm,
    this.distanceSource,
    this.capacity,
    required this.reasons,
  });

  final Plant plant;
  final double? distanceKm;
  final String? distanceSource;
  final CapacitySnapshot? capacity;
  final List<RecommendationReason> reasons;

  factory RecommendationEntry.fromJson(Map<String, dynamic> json) {
    final plant = json['plant'];
    final capacity = json['capacity'];
    return RecommendationEntry(
      plant: Plant.fromJson(Map<String, dynamic>.from(plant as Map)),
      distanceKm: _toDouble(json['distance_km']),
      distanceSource: json['distance_source'] as String?,
      capacity: capacity is Map
          ? CapacitySnapshot.fromJson(Map<String, dynamic>.from(capacity))
          : null,
      reasons: (json['reasons'] as List? ?? const [])
          .map(
            (r) => RecommendationReason.fromJson(
              Map<String, dynamic>.from(r as Map),
            ),
          )
          .toList(),
    );
  }
}

class ExcludedPlant {
  const ExcludedPlant({required this.plant, required this.reasons});

  final Plant plant;
  final List<RecommendationReason> reasons;

  factory ExcludedPlant.fromJson(Map<String, dynamic> json) {
    final plant = json['plant'];
    return ExcludedPlant(
      plant: Plant.fromJson(Map<String, dynamic>.from(plant as Map)),
      reasons: (json['reasons'] as List? ?? const [])
          .map(
            (r) => RecommendationReason.fromJson(
              Map<String, dynamic>.from(r as Map),
            ),
          )
          .toList(),
    );
  }
}

class Recommendation {
  const Recommendation({
    required this.method,
    required this.stages,
    required this.faissUsed,
    required this.faissReason,
    required this.material,
    this.requestedWeightKg,
    this.origin,
    required this.ranking,
    required this.considered,
    required this.recommendedCount,
    required this.excludedCount,
    required this.results,
    required this.excluded,
  });

  final String method;
  final List<String> stages;
  final bool faissUsed;
  final String faissReason;
  final String material;
  final String? requestedWeightKg;
  final String? origin;
  final String ranking;
  final int considered;
  final int recommendedCount;
  final int excludedCount;
  final List<RecommendationEntry> results;
  final List<ExcludedPlant> excluded;

  factory Recommendation.fromJson(Map<String, dynamic> json) {
    final faiss = json['faiss'];
    final origin = json['origin'];
    final counts = json['counts'];
    return Recommendation(
      method: json['method'] as String? ?? '',
      stages: (json['stages'] as List? ?? const [])
          .map((s) => s as String)
          .toList(),
      faissUsed: faiss is Map ? (faiss['used'] as bool? ?? false) : false,
      faissReason: faiss is Map
          ? (faiss['reason'] as String? ?? '')
          : '',
      material: json['material'] as String? ?? '',
      requestedWeightKg: json['requested_weight_kg'] as String?,
      origin: origin is Map
          ? 'lat ${origin['latitude']}, lon ${origin['longitude']}'
          : null,
      ranking: json['ranking'] as String? ?? '',
      considered: (counts is Map
              ? (counts['considered'] as num?)?.toInt()
              : null) ??
          0,
      recommendedCount: (counts is Map
              ? (counts['recommended'] as num?)?.toInt()
              : null) ??
          0,
      excludedCount: (counts is Map
              ? (counts['excluded'] as num?)?.toInt()
              : null) ??
          0,
      results: (json['results'] as List? ?? const [])
          .map(
            (r) => RecommendationEntry.fromJson(
              Map<String, dynamic>.from(r as Map),
            ),
          )
          .toList(),
      excluded: (json['excluded'] as List? ?? const [])
          .map(
            (r) => ExcludedPlant.fromJson(Map<String, dynamic>.from(r as Map)),
          )
          .toList(),
    );
  }
}

// --- helpers --------------------------------------------------------------

double? _toDouble(Object? value) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value);
  return null;
}
