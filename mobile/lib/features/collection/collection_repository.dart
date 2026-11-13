import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../reports/report_models.dart' show parseResults;
import 'collection_models.dart';

/// Collection/route use-cases against the real backend. Errors
/// normalize to [ApiException]; role rules and state-machine checks
/// are enforced server-side (the UI never fakes them).
class CollectionRepository {
  CollectionRepository(this._client);

  final ApiClient _client;

  /// `GET /collection-requests/` -- scope/filter come from the
  /// backend (citizens only ever receive their own rows).
  Future<List<CollectionRequest>> fetchRequests({String? mine}) async {
    try {
      final response = await _client.get(
        '/collection-requests/',
        query: {
          'mine': ?mine,
        },
      );
      return parseResults(response.data)
          .map(CollectionRequest.fromJson)
          .toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `GET /collection-requests/{id}/` (404 for other users' rows).
  Future<CollectionRequest> fetchRequest(int id) async {
    try {
      final response = await _client.get('/collection-requests/$id/');
      return CollectionRequest.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Immutable status timeline for one request.
  Future<List<StatusEvent>> fetchEvents(int id) async {
    try {
      final response = await _client.get('/collection-requests/$id/events/');
      return parseResults(response.data).map(StatusEvent.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Create a request; coordinates are only sent together with the
  /// explicit consent flag (the backend rejects the other combos).
  Future<CollectionRequest> createRequest({
    required String note,
    required String priority,
    required bool locationConsent,
    double? latitude,
    double? longitude,
    double? accuracyMeters,
    double? estimatedWeightKg,
    String? earliestAt,
    String? latestAt,
  }) async {
    try {
      final response = await _client.post(
        '/collection-requests/',
        data: {
          'note': note,
          'priority': priority,
          'location_consent': locationConsent,
          if (locationConsent && latitude != null) 'latitude': latitude,
          if (locationConsent && longitude != null) 'longitude': longitude,
          if (locationConsent && accuracyMeters != null)
            'location_accuracy_m': accuracyMeters,
          'estimated_weight_kg': ?estimatedWeightKg,
          'earliest_at': ?earliestAt,
          'latest_at': ?latestAt,
        },
      );
      return CollectionRequest.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// State-machine transition; the backend decides legality + roles.
  Future<CollectionRequest> transition(
    int id, {
    required String toStatus,
    String note = '',
  }) async {
    try {
      final response = await _client.post(
        '/collection-requests/$id/transition/',
        data: {'to_status': toStatus, 'note': note},
      );
      return CollectionRequest.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Dispatcher-only collector assignment.
  Future<CollectionRequest> assign(int id, {required int collectorId}) async {
    try {
      final response = await _client.post(
        '/collection-requests/$id/assign/',
        data: {'collector_id': collectorId},
      );
      return CollectionRequest.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<List<Collector>> fetchCollectors() async {
    try {
      final response = await _client.get('/collectors/');
      return parseResults(response.data).map(Collector.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<List<Vehicle>> fetchVehicles() async {
    try {
      final response = await _client.get('/vehicles/');
      return parseResults(response.data).map(Vehicle.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Dispatcher-only DBSCAN run; counts are what the server computed.
  Future<ClusteringRun> runClustering({double? epsM, int? minSamples}) async {
    try {
      final response = await _client.post(
        '/clustering/runs/',
        data: {
          'eps_m': ?epsM,
          'min_samples': ?minSamples,
        },
      );
      return ClusteringRun.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<List<PlannedRoute>> fetchRoutes() async {
    try {
      final response = await _client.get('/routes/');
      return parseResults(response.data).map(PlannedRoute.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<PlannedRoute> fetchRoute(int id) async {
    try {
      final response = await _client.get('/routes/$id/');
      return PlannedRoute.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Dispatcher-only route plan (conventional NN baseline).
  Future<PlannedRoute> planRoute({
    required int collectorId,
    required String serviceDate,
    int? vehicleId,
    List<int>? requestIds,
  }) async {
    try {
      final response = await _client.post(
        '/routes/',
        data: {
          'collector_id': collectorId,
          'service_date': serviceDate,
          'vehicle_id': ?vehicleId,
          'request_ids': ?requestIds,
        },
      );
      return PlannedRoute.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Dispatcher-only manual override (audited server-side).
  Future<PlannedRoute> overrideRoute(
    int id, {
    required List<int> stopRequestIds,
    String note = '',
  }) async {
    try {
      final response = await _client.post(
        '/routes/$id/override/',
        data: {'stop_request_ids': stopRequestIds, 'note': note},
      );
      return PlannedRoute.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }
}

final collectionRepositoryProvider = Provider<CollectionRepository>((ref) {
  return CollectionRepository(ref.watch(apiClientProvider));
});
