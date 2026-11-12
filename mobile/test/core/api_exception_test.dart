import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/core/api/api_exception.dart';

void main() {
  final options = RequestOptions(path: '/api/v1/me/');

  group('ApiException.fromDio', () {
    test('reads the backend error contract {code, message}', () {
      final error = DioException(
        requestOptions: options,
        type: DioExceptionType.badResponse,
        response: Response(
          requestOptions: options,
          statusCode: 400,
          data: {
            'code': 'validation_error',
            'message': 'This field is required.',
            'details': {
              'email': ['This field is required.'],
            },
          },
        ),
      );
      final api = ApiException.fromDio(error);
      expect(api.code, 'validation_error');
      expect(api.message, 'This field is required.');
      expect(api.statusCode, 400);
      expect(api.isValidation, isTrue);
      expect(api.details, isNotNull);
    });

    test('maps connection failures to an honest network error', () {
      final error = DioException(
        requestOptions: options,
        type: DioExceptionType.connectionError,
      );
      final api = ApiException.fromDio(error);
      expect(api.code, 'network_error');
      expect(api.isNetwork, isTrue);
      expect(api.message, contains('reach the server'));
    });

    test('derives a code from status when the body is not our contract', () {
      final error = DioException(
        requestOptions: options,
        type: DioExceptionType.badResponse,
        response: Response(requestOptions: options, statusCode: 403),
      );
      final api = ApiException.fromDio(error);
      expect(api.code, 'permission_denied');
      expect(api.statusCode, 403);
    });

    test('marks 401s as unauthenticated', () {
      final error = DioException(
        requestOptions: options,
        type: DioExceptionType.badResponse,
        response: Response(requestOptions: options, statusCode: 401),
      );
      expect(ApiException.fromDio(error).isUnauthenticated, isTrue);
    });
  });
}
