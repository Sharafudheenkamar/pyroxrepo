import 'package:dio/dio.dart';

/// Single error type surfaced by the API layer.
///
/// The backend contract is `{"code", "message", "details"?}` for API
/// errors (see `backend/config/api.py`); network and unknown failures
/// get synthetic but honest codes so the UI never shows a raw exception.
class ApiException implements Exception {
  const ApiException({
    required this.code,
    required this.message,
    this.statusCode,
    this.details,
  });

  final String code;
  final String message;
  final int? statusCode;
  final Map<String, dynamic>? details;

  bool get isUnauthenticated =>
      code == 'authentication_failed' ||
      code == 'not_authenticated' ||
      statusCode == 401;
  bool get isNetwork => code == 'network_error';
  bool get isValidation => code == 'validation_error';

  factory ApiException.fromDio(DioException error) {
    final status = error.response?.statusCode;
    final data = error.response?.data;

    if (data is Map<String, dynamic> && data['message'] is String) {
      return ApiException(
        code: data['code'] as String? ?? _codeForStatus(status),
        message: data['message'] as String,
        statusCode: status,
        details: data['details'] is Map<String, dynamic>
            ? data['details'] as Map<String, dynamic>
            : null,
      );
    }

    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.connectionError:
        return const ApiException(
          code: 'network_error',
          message: 'Could not reach the server. Check your connection and try again.',
        );
      default:
        return ApiException(
          code: _codeForStatus(status),
          message: 'Something went wrong. Please try again.',
          statusCode: status,
        );
    }
  }

  static String _codeForStatus(int? status) {
    switch (status) {
      case 400:
        return 'validation_error';
      case 401:
        return 'authentication_failed';
      case 403:
        return 'permission_denied';
      case 404:
        return 'not_found';
      case 429:
        return 'throttled';
      default:
        return 'server_error';
    }
  }

  @override
  String toString() => 'ApiException($code): $message';
}
