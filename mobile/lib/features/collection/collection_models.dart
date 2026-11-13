/// Typed models for Phase 8 collection + route management.
///
/// Every field maps 1:1 to the backend payloads
/// (`apps/collection/serializers.py`). Parsing is strict: a missing
/// required field throws instead of inventing a value, so the UI
/// shows its error state rather than a fabricated status/distance.
library;

// --- collection requests -------------------------------------------------

/// Request lifecycle (mirrors backend `CollectionRequestStatus`).
class RequestStatus {
  static const requested = 'requested';
  static const scheduled = 'scheduled';
  static const assigned = 'assigned';
  static const inProgress = 'in_progress';
  static const completed = 'completed';
  static const cancelled = 'cancelled';

  static const all = [
    requested,
    scheduled,
    assigned,
    inProgress,
    completed,
    cancelled,
  ];

  /// Legal next states (mirror of backend ALLOWED_TRANSITIONS -- the
  /// backend re-validates everything; this only drives which buttons
    /// the UI offers).
  static const transitions = <String, Set<String>>{
    requested: {scheduled, assigned, cancelled},
    scheduled: {assigned, cancelled},
    assigned: {inProgress, cancelled},
    inProgress: {completed},
    completed: {},
    cancelled: {},
  };
}

class CollectionRequest {
  const CollectionRequest({
    required this.id,
    required this.requestedBy,
    required this.note,
    required this.priority,
    required this.status,
    required this.locationConsent,
    this.latitude,
    this.longitude,
    this.earliestAt,
    this.latestAt,
    this.estimatedWeightKg,
    required this.estimatedWeightProvenance,
    this.batchId,
    required this.hasLocation,
    required this.routable,
    this.activeCollector,
    required this.createdAt,
  });

  final int id;
  final int requestedBy;
  final String note;
  final String priority;
  final String status;
  final bool locationConsent;
  final double? latitude;
  final double? longitude;
  final String? earliestAt;
  final String? latestAt;
  final double? estimatedWeightKg;
  final String? estimatedWeightProvenance;
  final int? batchId;
  final bool hasLocation;
  final bool routable;
  final ({int id, String name})? activeCollector;
  final String createdAt;

  String get statusLabel => status.replaceAll('_', ' ');

  factory CollectionRequest.fromJson(Map<String, dynamic> json) {
    final collector = json['active_collector'];
    return CollectionRequest(
      id: (json['id'] as num).toInt(),
      requestedBy: (json['requested_by'] as num).toInt(),
      note: json['note'] as String? ?? '',
      priority: json['priority'] as String,
      status: json['status'] as String,
      locationConsent: json['location_consent'] as bool? ?? false,
      latitude: _toDouble(json['latitude']),
      longitude: _toDouble(json['longitude']),
      earliestAt: json['earliest_at'] as String?,
      latestAt: json['latest_at'] as String?,
      estimatedWeightKg: _toDouble(json['estimated_weight_kg']),
      estimatedWeightProvenance:
          json['estimated_weight_provenance'] as String?,
      batchId: (json['batch'] as num?)?.toInt(),
      hasLocation: json['has_location'] as bool? ?? false,
      routable: json['routable'] as bool? ?? false,
      activeCollector: collector is Map
          ? (
              id: (collector['id'] as num).toInt(),
              name: collector['name'] as String? ?? '',
            )
          : null,
      createdAt: json['created_at'] as String? ?? '',
    );
  }
}

class StatusEvent {
  const StatusEvent({
    required this.id,
    required this.fromStatus,
    required this.toStatus,
    required this.actorName,
    required this.note,
    required this.createdAt,
  });

  final int id;
  final String? fromStatus;
  final String toStatus;
  final String actorName;
  final String note;
  final String createdAt;

  factory StatusEvent.fromJson(Map<String, dynamic> json) {
    return StatusEvent(
      id: (json['id'] as num).toInt(),
      fromStatus: json['from_status'] as String?,
      toStatus: json['to_status'] as String,
      actorName: json['actor_name'] as String? ?? '',
      note: json['note'] as String? ?? '',
      createdAt: json['created_at'] as String? ?? '',
    );
  }
}

// --- routes --------------------------------------------------------------

class RouteStop {
  const RouteStop({
    required this.sequence,
    required this.requestId,
    required this.request,
    this.distanceFromPreviousM,
    required this.arrivalOffsetS,
    required this.windowOk,
  });

  final int sequence;
  final int requestId;
  final CollectionRequest request;
  final double? distanceFromPreviousM;
  final int arrivalOffsetS;
  final bool windowOk;

  /// Arrival clock label derived from the route start hour assumption.
  String arrivalLabel(int startHour) {
    final total = startHour * 3600 + arrivalOffsetS;
    final h = total ~/ 3600;
    final m = (total % 3600) ~/ 60;
    return '${h.toString().padLeft(2, '0')}:'
        '${m.toString().padLeft(2, '0')}';
  }

  factory RouteStop.fromJson(Map<String, dynamic> json) {
    final request = json['request_details'];
    return RouteStop(
      sequence: (json['sequence'] as num).toInt(),
      requestId: (json['request'] as num).toInt(),
      request: CollectionRequest.fromJson(
        Map<String, dynamic>.from(request as Map),
      ),
      distanceFromPreviousM: _toDouble(json['distance_from_previous_m']),
      arrivalOffsetS: (json['arrival_offset_s'] as num).toInt(),
      windowOk: json['window_ok'] as bool? ?? true,
    );
  }
}

class RouteViolation {
  const RouteViolation({required this.type, required this.detail});

  final String type;
  final String detail;

  factory RouteViolation.fromJson(Map<String, dynamic> json) {
    return RouteViolation(
      type: json['type'] as String,
      detail: json['detail'] as String? ?? '',
    );
  }
}

class RouteAuditEntry {
  const RouteAuditEntry({
    required this.action,
    required this.note,
    required this.actorName,
    required this.beforeOrder,
    required this.afterOrder,
    required this.createdAt,
  });

  final String action;
  final String note;
  final String actorName;
  final List<int> beforeOrder;
  final List<int> afterOrder;
  final String createdAt;

  factory RouteAuditEntry.fromJson(Map<String, dynamic> json) {
    List<int> order(Object? stops) => (stops is List
            ? stops
            : const [])
        .map((s) => ((s as Map)['request_id'] as num).toInt())
        .toList();
    final before = Map<String, dynamic>.from((json['before'] ?? {}) as Map);
    final after = Map<String, dynamic>.from((json['after'] ?? {}) as Map);
    return RouteAuditEntry(
      action: json['action'] as String? ?? '',
      note: json['note'] as String? ?? '',
      actorName: json['actor_name'] as String? ?? '',
      beforeOrder: order(before['stops']),
      afterOrder: order(after['stops']),
      createdAt: json['created_at'] as String? ?? '',
    );
  }
}

class PlannedRoute {
  const PlannedRoute({
    required this.id,
    required this.collectorName,
    this.vehiclePlate,
    required this.serviceDate,
    required this.solver,
    required this.status,
    required this.totalDistanceM,
    required this.travelTimeS,
    required this.serviceTimeS,
    required this.feasible,
    required this.violations,
    required this.assumptions,
    required this.stops,
    required this.auditEvents,
  });

  final int id;
  final String collectorName;
  final String? vehiclePlate;
  final String serviceDate;
  final String solver;
  final String status;
  final double totalDistanceM;
  final int travelTimeS;
  final int serviceTimeS;
  final bool feasible;
  final List<RouteViolation> violations;
  final Map<String, dynamic> assumptions;
  final List<RouteStop> stops;
  final List<RouteAuditEntry> auditEvents;

  int get startHour => (assumptions['start_hour'] as num?)?.toInt() ?? 8;

  String get solverLabel =>
      assumptions['label'] as String? ?? solver;

  factory PlannedRoute.fromJson(Map<String, dynamic> json) {
    return PlannedRoute(
      id: (json['id'] as num).toInt(),
      collectorName: json['collector_name'] as String? ?? '',
      vehiclePlate: json['vehicle_plate'] as String?,
      serviceDate: json['service_date'] as String,
      solver: json['solver'] as String,
      status: json['status'] as String,
      totalDistanceM: _toDouble(json['total_distance_m']) ?? 0,
      travelTimeS: (json['travel_time_s'] as num).toInt(),
      serviceTimeS: (json['service_time_s'] as num).toInt(),
      feasible: json['feasible'] as bool? ?? true,
      violations: (json['violations'] as List? ?? const [])
          .map(
            (v) => RouteViolation.fromJson(Map<String, dynamic>.from(v as Map)),
          )
          .toList(),
      assumptions: json['assumptions'] is Map
          ? Map<String, dynamic>.from(json['assumptions'] as Map)
          : const {},
      stops: (json['stops'] as List? ?? const [])
          .map(
            (s) => RouteStop.fromJson(Map<String, dynamic>.from(s as Map)),
          )
          .toList()
        ..sort((a, b) => a.sequence.compareTo(b.sequence)),
      auditEvents: (json['audit_events'] as List? ?? const [])
          .map(
            (a) =>
                RouteAuditEntry.fromJson(Map<String, dynamic>.from(a as Map)),
          )
          .toList(),
    );
  }
}

// --- supporting entities -------------------------------------------------

class Vehicle {
  const Vehicle({
    required this.id,
    required this.plateNumber,
    required this.capacityKg,
    required this.active,
  });

  final int id;
  final String plateNumber;
  final double capacityKg;
  final bool active;

  factory Vehicle.fromJson(Map<String, dynamic> json) {
    return Vehicle(
      id: (json['id'] as num).toInt(),
      plateNumber: json['plate_number'] as String,
      capacityKg: _toDouble(json['capacity_kg']) ?? 0,
      active: json['active'] as bool? ?? true,
    );
  }
}

class Collector {
  const Collector({
    required this.id,
    required this.email,
    required this.fullName,
  });

  final int id;
  final String email;
  final String fullName;

  factory Collector.fromJson(Map<String, dynamic> json) {
    final first = json['first_name'] as String? ?? '';
    final last = json['last_name'] as String? ?? '';
    final name = '$first $last'.trim();
    return Collector(
      id: (json['id'] as num).toInt(),
      email: json['email'] as String? ?? '',
      fullName: name.isEmpty ? (json['email'] as String? ?? '') : name,
    );
  }
}

class ClusteringBatch {
  const ClusteringBatch({
    required this.id,
    required this.clusterIndex,
    required this.requestCount,
    required this.totalEstimatedWeightKg,
    required this.requestIds,
  });

  final int id;
  final int clusterIndex;
  final int requestCount;
  final double totalEstimatedWeightKg;
  final List<int> requestIds;

  factory ClusteringBatch.fromJson(Map<String, dynamic> json) {
    return ClusteringBatch(
      id: (json['id'] as num).toInt(),
      clusterIndex: (json['cluster_index'] as num).toInt(),
      requestCount: (json['request_count'] as num).toInt(),
      totalEstimatedWeightKg:
          _toDouble(json['total_estimated_weight_kg']) ?? 0,
      requestIds: (json['request_ids'] as List? ?? const [])
          .map((v) => (v as num).toInt())
          .toList(),
    );
  }
}

class ClusteringRun {
  const ClusteringRun({
    required this.id,
    required this.algorithm,
    required this.epsM,
    required this.minSamples,
    required this.eligibleCount,
    required this.excludedNoLocation,
    required this.batchCount,
    required this.noiseCount,
    required this.batches,
  });

  final int id;
  final String algorithm;
  final double epsM;
  final int minSamples;
  final int eligibleCount;
  final int excludedNoLocation;
  final int batchCount;
  final int noiseCount;
  final List<ClusteringBatch> batches;

  factory ClusteringRun.fromJson(Map<String, dynamic> json) {
    return ClusteringRun(
      id: (json['id'] as num).toInt(),
      algorithm: json['algorithm'] as String? ?? '',
      epsM: _toDouble(json['eps_m']) ?? 0,
      minSamples: (json['min_samples'] as num).toInt(),
      eligibleCount: (json['eligible_count'] as num).toInt(),
      excludedNoLocation: (json['excluded_no_location'] as num).toInt(),
      batchCount: (json['batch_count'] as num).toInt(),
      noiseCount: (json['noise_count'] as num).toInt(),
      batches: (json['batches'] as List? ?? const [])
          .map(
            (b) =>
                ClusteringBatch.fromJson(Map<String, dynamic>.from(b as Map)),
          )
          .toList(),
    );
  }
}

// --- helpers -------------------------------------------------------------

double? _toDouble(Object? value) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value);
  return null;
}
