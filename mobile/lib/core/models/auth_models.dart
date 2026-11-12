import 'user_model.dart';

/// JWT pair returned by `POST /api/v1/auth/login/`.
class AuthTokens {
  const AuthTokens({
    required this.access,
    required this.refresh,
    this.role,
    this.firstName,
  });

  final String access;
  final String refresh;
  final String? role;
  final String? firstName;

  factory AuthTokens.fromJson(Map<String, dynamic> json) {
    return AuthTokens(
      access: json['access'] as String? ?? '',
      refresh: json['refresh'] as String? ?? '',
      role: json['role'] as String?,
      firstName: json['first_name'] as String?,
    );
  }
}

/// A successful sign-in: tokens plus the fetched profile.
class AuthSession {
  const AuthSession({required this.tokens, required this.user});

  final AuthTokens tokens;
  final User user;
}
