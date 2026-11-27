/// Compile-time application configuration.
///
/// The API base URL can be overridden at build time:
/// `flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8010`
///
/// Default targets the Android emulator loopback alias (10.0.2.2 ->
/// host machine) where the Django dev server listens on port 8010
/// (docs/DECISIONS.md D-015). Production must use HTTPS.
class AppConfig {
  AppConfig._();

  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://192.168.220.42:5000/',
  );

  /// API version prefix shared by all endpoints.
  static const String apiPrefix = '/api/v1';
}
