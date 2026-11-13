import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../reports/report_models.dart' show parseResults;
import 'credit_models.dart';

/// EcoCredit use-cases against the real backend. Errors normalize to
/// [ApiException]; role rules (admin postings/approvals) are enforced
/// server-side -- the UI never fakes them.
class CreditRepository {
  CreditRepository(this._client);

  final ApiClient _client;

  /// `GET /credits/account/` -- the signed-in user's own balance.
  Future<CreditAccount> fetchAccount() async {
    try {
      final response = await _client.get('/credits/account/');
      return CreditAccount.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `GET /credits/transactions/` -- own ledger, newest first.
  Future<List<CreditTransaction>> fetchTransactions() async {
    try {
      final response = await _client.get('/credits/transactions/');
      return parseResults(response.data)
          .map(CreditTransaction.fromJson)
          .toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `GET /credits/rules/` -- versioned formulas (any authenticated).
  Future<List<CreditRule>> fetchRules() async {
    try {
      final response = await _client.get('/credits/rules/');
      return parseResults(response.data).map(CreditRule.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }
}

final creditRepositoryProvider = Provider<CreditRepository>((ref) {
  return CreditRepository(ref.watch(apiClientProvider));
});
