import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../../core/models/user_model.dart';
import 'auth_repository.dart';

/// Authentication/session state for the whole app.
class AuthState {
  const AuthState({
    this.initialized = false,
    this.user,
    this.isLoading = false,
    this.errorMessage,
  });

  /// True once the stored session has been checked at app start.
  final bool initialized;

  /// The signed-in user (null = signed out).
  final User? user;

  /// True while a sign-in/sign-up request is running.
  final bool isLoading;

  /// Form-level error from the last failed attempt.
  final String? errorMessage;

  bool get isAuthenticated => user != null;

  AuthState copyWith({
    bool? initialized,
    User? Function()? user,
    bool? isLoading,
    String? Function()? errorMessage,
  }) {
    return AuthState(
      initialized: initialized ?? this.initialized,
      user: user != null ? user() : this.user,
      isLoading: isLoading ?? this.isLoading,
      errorMessage: errorMessage != null ? errorMessage() : this.errorMessage,
    );
  }
}

class AuthController extends Notifier<AuthState> {
  @override
  AuthState build() => const AuthState();

  AuthRepository get _repo => ref.read(authRepositoryProvider);

  /// Restore the session at app start (splash screen calls this).
  Future<void> initialize() async {
    if (state.initialized) return;
    final storage = ref.read(tokenStorageProvider);
    final hasToken = await storage.accessToken();
    if (hasToken != null && hasToken.isNotEmpty) {
      try {
        final user = await _repo.me();
        if (AuthRepository.dashboardOnlyRoles.contains(user.role)) {
          // D-025: a stored manager/admin session is refused the same
          // way a fresh sign-in is -- tokens cleared, honest message.
          await storage.clear();
          state = const AuthState(
            initialized: true,
            errorMessage: AuthRepository.dashboardOnlyMessage,
          );
          return;
        }
        state = AuthState(initialized: true, user: user);
        return;
      } on ApiException {
        await storage.clear();
      }
    }
    state = const AuthState(initialized: true);
  }

  Future<bool> login({required String email, required String password}) async {
    state = state.copyWith(isLoading: true, errorMessage: () => null);
    try {
      final session = await _repo.login(email: email, password: password);
      state = AuthState(initialized: true, user: session.user);
      return true;
    } on ApiException catch (e) {
      state = state.copyWith(isLoading: false, errorMessage: () => e.message);
      return false;
    }
  }

  Future<bool> register({
    required String email,
    required String password,
    required String firstName,
    required String lastName,
  }) async {
    state = state.copyWith(isLoading: true, errorMessage: () => null);
    try {
      final session = await _repo.register(
        email: email,
        password: password,
        firstName: firstName,
        lastName: lastName,
      );
      state = AuthState(initialized: true, user: session.user);
      return true;
    } on ApiException catch (e) {
      state = state.copyWith(isLoading: false, errorMessage: () => e.message);
      return false;
    }
  }

  Future<void> logout() async {
    await _repo.logout();
    state = const AuthState(initialized: true);
  }

  /// Re-fetch `/me/` (used by retry buttons).
  Future<void> refreshProfile() async {
    try {
      final user = await _repo.me();
      if (AuthRepository.dashboardOnlyRoles.contains(user.role)) {
        // Role changed to a dashboard-only account mid-session:
        // end the session here too instead of showing a stale scope.
        await _repo.logout();
        state = const AuthState(
          initialized: true,
          errorMessage: AuthRepository.dashboardOnlyMessage,
        );
        return;
      }
      state = state.copyWith(user: () => user);
    } on ApiException catch (e) {
      state = state.copyWith(errorMessage: () => e.message);
    }
  }

  /// Edit the signed-in profile (`PATCH /me/`) and refresh state.
  Future<bool> updateProfile({
    required String firstName,
    required String lastName,
    String phone = '',
  }) async {
    state = state.copyWith(isLoading: true, errorMessage: () => null);
    try {
      final user = await _repo.updateProfile(
        firstName: firstName,
        lastName: lastName,
        phone: phone,
      );
      state = state.copyWith(isLoading: false, user: () => user);
      return true;
    } on ApiException catch (e) {
      state = state.copyWith(isLoading: false, errorMessage: () => e.message);
      return false;
    }
  }

  /// Rotate the password. On success the backend has revoked every
  /// refresh token, so this controller signs the session out locally
  /// too -- the caller lands on the login screen with the message.
  Future<bool> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    state = state.copyWith(isLoading: true, errorMessage: () => null);
    try {
      await _repo.changePassword(
        currentPassword: currentPassword,
        newPassword: newPassword,
      );
      await _repo.logout();
      state = const AuthState(
        initialized: true,
        errorMessage: 'Password changed. Please sign in again.',
      );
      return true;
    } on ApiException catch (e) {
      state = state.copyWith(isLoading: false, errorMessage: () => e.message);
      return false;
    }
  }

  void clearError() {
    if (state.errorMessage != null) {
      state = state.copyWith(errorMessage: () => null);
    }
  }
}

final authControllerProvider = NotifierProvider<AuthController, AuthState>(
  AuthController.new,
);
