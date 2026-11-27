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

  /// Roles whose work lives in the web dashboard (D-025): the app
  /// refuses their sessions instead of rendering a half-scoped UI.
  ///
  /// This is a client-side scope rule, NOT a security boundary --
  /// every API permission is still enforced by the backend.
  static const dashboardOnlyRoles = {'administrator', 'plant_manager'};

  /// Shown when a dashboard-only account tries to use the app.
  static const dashboardOnlyMessage =
      'This app is for citizens and collectors. '
      'Administrator and plant-manager work lives in the web dashboard.';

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
      if (dashboardOnlyRoles.contains(user.role)) {
        // D-025: manager/admin operations live in the web dashboard.
        // The `on ApiException` below clears the just-stored tokens,
        // so a refused role never leaves a usable session behind.
        throw const ApiException(
          code: 'role_not_supported',
          message: dashboardOnlyMessage,
        );
      }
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

  /// Edit the caller's own profile (`PATCH /me/`): name + phone only.
  /// Email and role are read-only server-side and never sent.
  Future<User> updateProfile({
    required String firstName,
    required String lastName,
    String phone = '',
  }) async {
    try {
      final response = await _client.patch(
        '/me/',
        data: {
          'first_name': firstName,
          'last_name': lastName,
          'phone': phone,
        },
      );
      return User.fromJson(Map<String, dynamic>.from(response.data as Map));
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Rotate the caller's password (`POST /auth/change-password/`).
  ///
  /// The backend verifies `currentPassword`, runs the validator chain
  /// and blacklists every refresh token, so the caller is signed out
  /// everywhere after a successful change.
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    try {
      await _client.post(
        '/auth/change-password/',
        data: {
          'current_password': currentPassword,
          'new_password': newPassword,
        },
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Ask for a password-reset link (`POST /auth/password-reset/`).
  ///
  /// The backend answers with the same generic message whether or not
  /// the address exists (no account enumeration).
  Future<void> requestPasswordReset({required String email}) async {
    try {
      await _client.post('/auth/password-reset/', data: {'email': email});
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
