import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../reports/report_models.dart' show parseResults;
import 'plant_models.dart';

/// Plant use-cases against the real backend. Errors normalize to
/// [ApiException]; role rules (admin CRUD, manager capacity writes)
/// are enforced server-side -- the UI never fakes them.
class PlantRepository {
  PlantRepository(this._client);

  final ApiClient _client;

  /// `GET /plants/` -- optional `operating_status` / `material`
  /// filters come from the query string (server-side).
  Future<List<Plant>> fetchPlants({
    String? operatingStatus,
    String? material,
  }) async {
    try {
      final response = await _client.get(
        '/plants/',
        query: {
          'operating_status': ?operatingStatus,
          'material': ?material,
        },
      );
      return parseResults(response.data).map(Plant.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<Plant> fetchPlant(int id) async {
    try {
      final response = await _client.get('/plants/$id/');
      return Plant.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Administrator-only plant create (server enforces the role).
  Future<Plant> createPlant(Map<String, Object?> data) async {
    try {
      final response = await _client.post('/plants/', data: data);
      return Plant.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Administrator-only plant update (server enforces the role).
  Future<Plant> updatePlant(int id, Map<String, Object?> data) async {
    try {
      final response = await _client.patch('/plants/$id/', data: data);
      return Plant.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Administrator-only REPLACE of the whole accepted-materials set.
  Future<List<PlantMaterial>> replaceMaterials(
    int id,
    List<Map<String, Object?>> materials,
  ) async {
    try {
      final response = await _client.put(
        '/plants/$id/materials/',
        data: {'materials': materials},
      );
      return parseResults(response.data).map(PlantMaterial.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Capacity history (newest first, server-ordered).
  Future<List<CapacitySnapshot>> fetchSnapshots(int plantId) async {
    try {
      final response = await _client.get(
        '/plants/$plantId/capacity-snapshots/',
      );
      return parseResults(response.data)
          .map(CapacitySnapshot.fromJson)
          .toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Record current availability (administrator/plant_manager only).
  Future<CapacitySnapshot> createSnapshot(
    int plantId,
    Map<String, Object?> data,
  ) async {
    try {
      final response = await _client.post(
        '/plants/$plantId/capacity-snapshots/',
        data: data,
      );
      return CapacitySnapshot.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Explainable rules-based recommendation (filter, then rank).
  Future<Recommendation> recommend({
    required String material,
    double? latitude,
    double? longitude,
    double? weightKg,
  }) async {
    try {
      final response = await _client.get(
        '/plants/recommend/',
        query: {
          'material': material,
          'latitude': ?latitude?.toString(),
          'longitude': ?longitude?.toString(),
          'weight_kg': ?weightKg?.toString(),
        },
      );
      return Recommendation.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }
}

final plantRepositoryProvider = Provider<PlantRepository>((ref) {
  return PlantRepository(ref.watch(apiClientProvider));
});
