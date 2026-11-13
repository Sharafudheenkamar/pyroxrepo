import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import 'dashboard_models.dart';

/// Dashboard use-cases against the real backend. Both endpoints return
/// live database aggregations (no cached/hardcoded chart data on
/// either side); errors normalize to [ApiException] like everywhere
/// else in the app.
class DashboardRepository {
  DashboardRepository(this._client);

  final ApiClient _client;

  /// `GET /analytics/summary/` -- counts and weights, optionally
  /// restricted to an ISO date range.
  Future<DashboardSummary> fetchSummary({String? dateFrom, String? dateTo}) async {
    try {
      final response = await _client.get('/analytics/summary/', query: {
        if (dateFrom != null && dateFrom.isNotEmpty) 'date_from': dateFrom,
        if (dateTo != null && dateTo.isNotEmpty) 'date_to': dateTo,
      });
      return DashboardSummary.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `GET /analytics/trends/?days=` -- zero-filled daily series.
  Future<DashboardTrends> fetchTrends({int days = 7}) async {
    try {
      final response =
          await _client.get('/analytics/trends/', query: {'days': '$days'});
      return DashboardTrends.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }
}

final dashboardRepositoryProvider = Provider<DashboardRepository>((ref) {
  return DashboardRepository(ref.watch(apiClientProvider));
});
