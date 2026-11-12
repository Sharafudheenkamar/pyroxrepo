import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/api/api_exception.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

void main() {
  late InMemoryTokenStorage storage;
  late FakeAdapter adapter;
  late ApiClient client;

  ApiClient buildClient() {
    return ApiClient(
      baseUrl: 'http://pyrox.test/api/v1',
      storage: storage,
      adapter: adapter,
    );
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = FakeAdapter({});
    client = buildClient();
  });

  tearDown(() => client.close());

  group('auth header', () {
    test('attaches the stored access token', () async {
      await storage.saveTokens(access: 'tok-1', refresh: 'r-1');
      adapter = FakeAdapter({
        'GET /me/': (o) => {'id': 1, 'email': 'a@b.c'},
      });
      client = buildClient();

      await client.get('/me/');
      expect(adapter.requests.first.headers['Authorization'], 'Bearer tok-1');
    });

    test('sends no header when signed out', () async {
      adapter = FakeAdapter({
        'GET /me/': (o) => {'id': 1},
      });
      client = buildClient();
      await client.get('/me/');
      expect(
        adapter.requests.first.headers.containsKey('Authorization'),
        isFalse,
      );
    });
  });

  group('token refresh', () {
    test('refreshes once on 401 and retries the original request', () async {
      await storage.saveTokens(access: 'old', refresh: 'refresh-1');
      var meCalls = 0;
      adapter = FakeAdapter({
        'GET /me/': (o) {
          meCalls++;
          final auth = o.headers['Authorization'];
          if (meCalls == 1 || auth != 'Bearer new-access') {
            return RawResponse({
              'code': 'authentication_failed',
              'message': 'Token expired.',
            }, 401);
          }
          return {'id': 9, 'email': 'real@user.dev', 'role': 'citizen'};
        },
        'POST /auth/refresh/': (o) {
          final body = decodeJsonBody(o);
          expect(body['refresh'], 'refresh-1');
          return {'access': 'new-access', 'refresh': 'refresh-2'};
        },
      });
      client = buildClient();

      final response = await client.get<Map<String, dynamic>>('/me/');
      expect(response.statusCode, 200);
      expect(response.data?['email'], 'real@user.dev');
      expect(adapter.count('POST /auth/refresh/'), 1);
      expect(await storage.accessToken(), 'new-access');
      expect(await storage.refreshToken(), 'refresh-2');
    });

    test('clears tokens and surfaces the error when refresh fails', () async {
      await storage.saveTokens(access: 'old', refresh: 'dead');
      adapter = FakeAdapter({
        'GET /me/': (o) => RawResponse({
          'code': 'authentication_failed',
          'message': 'Token expired.',
        }, 401),
        'POST /auth/refresh/': (o) => RawResponse({
          'code': 'token_error',
          'message': 'Token is invalid or expired.',
        }, 401),
      });
      client = buildClient();

      await expectLater(client.get('/me/'), throwsA(isA<DioException>()));
      expect(await storage.accessToken(), isNull);
      expect(await storage.refreshToken(), isNull);
      // Only one attempt: no refresh loop.
      expect(adapter.count('POST /auth/refresh/'), 1);
    });

    test('does not try to refresh 401s from login itself', () async {
      adapter = FakeAdapter({
        'POST /auth/login/': (o) => RawResponse({
          'code': 'authentication_failed',
          'message': 'Incorrect email or password.',
        }, 401),
      });
      client = buildClient();

      await expectLater(
        client.post('/auth/login/', data: {'email': 'a@b.c', 'password': 'x'}),
        throwsA(isA<DioException>()),
      );
      expect(adapter.count('POST /auth/refresh/'), 0);
    });

    test('maps a failed request into ApiException for the UI', () async {
      adapter = FakeAdapter({
        'GET /me/': (o) => RawResponse({
          'code': 'permission_denied',
          'message': 'Not yours.',
        }, 403),
      });
      client = buildClient();

      try {
        await client.get('/me/');
        fail('expected an error');
      } on DioException catch (e) {
        final api = ApiException.fromDio(e);
        expect(api.code, 'permission_denied');
        expect(api.message, 'Not yours.');
      }
    });
  });
}
