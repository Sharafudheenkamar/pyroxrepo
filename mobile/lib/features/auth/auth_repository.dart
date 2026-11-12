import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../../core/models/auth_models.dart';
import '../../core/models/user_model.dart';
import '../../core/storage/token_storage.dart';

/// Authentication use-cases. All calls hit the real backend
/// `/api/v1/auth/*` endpoints; errors are normalized to [ApiException].
class AuthRepository {
  AuthRepository(this._client, this._storage);

  final ApiClient _client;
  final TokenStorage _storage;

  /// Register a new citizen account, then sign in automatically
  /// (the register endpoint does not issue tokens).
  Future<AuthSession> register({
    required String email,
    required String password,
    required String firstName,
    required String lastName,
  }) async {
    try {
      await _client.post(
        '/auth/register/',
        data: {
          'email': email,
          'password': password,
          'first_name': firstName,
          'last_name': lastName,
        },
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
    return login(email: email, password: password);
  }

  /// Sign in and fetch the profile so role-aware UI has real data.
  Future<AuthSession> login({
    required String email,
    required String password,
  }) async {
    final AuthTokens tokens;
    try {
      final response = await _client.post(
        '/auth/login/',
        data: {'email': email, 'password': password},
      );
      tokens = AuthTokens.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
    if (tokens.access.isEmpty) {
      throw const ApiException(
        code: 'server_error',
        message: 'Sign-in succeeded but no token was returned.',
      );
    }
    await _storage.saveTokens(access: tokens.access, refresh: tokens.refresh);
    try {
      final user = await me();
      return AuthSession(tokens: tokens, user: user);
    } on ApiException {
      await _storage.clear();
      rethrow;
    }
  }

  /// Fetch the current profile (`GET /me/`).
  Future<User> me() async {
    try {
      final response = await _client.get('/me/');
      return User.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Revoke the refresh token server-side, then clear local tokens
  /// regardless of the API outcome (sign-out must always succeed
  /// locally).
  Future<void> logout() async {
    final refresh = await _storage.refreshToken();
    try {
      if (refresh != null && refresh.isNotEmpty) {
        await _client.post('/auth/logout/', data: {'refresh': refresh});
      }
    } on DioException {
      // Best effort: local session is cleared below either way.
    } finally {
      await _storage.clear();
    }
  }
}

final authRepositoryProvider = Provider<AuthRepository>((ref) {
  return AuthRepository(
    ref.watch(apiClientProvider),
    ref.watch(tokenStorageProvider),
  );
});
