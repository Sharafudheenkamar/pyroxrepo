import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/app_config.dart';
import '../storage/token_storage.dart';

/// Base provider for token storage (overridden with in-memory storage
/// in tests).
final tokenStorageProvider = Provider<TokenStorage>((ref) {
  return SecureTokenStorage();
});

/// Central API client. All HTTP traffic goes through here so that
/// authentication, token refresh and error mapping stay in one place.
final apiClientProvider = Provider<ApiClient>((ref) {
  return ApiClient(
    baseUrl: '${AppConfig.apiBaseUrl}${AppConfig.apiPrefix}',
    storage: ref.watch(tokenStorageProvider),
  );
});

class ApiClient {
  ApiClient({
    required String baseUrl,
    required this.storage,
    Dio? dio,
    HttpClientAdapter? adapter,
  }) {
    final mainDio =
        dio ??
        Dio(
          BaseOptions(
            baseUrl: baseUrl,
            connectTimeout: const Duration(seconds: 15),
            receiveTimeout: const Duration(seconds: 30),
            contentType: Headers.jsonContentType,
            responseType: ResponseType.json,
          ),
        );
    this.dio = mainDio;
    // Dedicated plain client for refresh calls: it must NOT carry the
    // auth interceptor or a 401 there would recurse. It shares the
    // transport so custom adapters apply to both.
    _refreshDio = Dio(
      BaseOptions(
        baseUrl: baseUrl,
        connectTimeout: const Duration(seconds: 15),
        receiveTimeout: const Duration(seconds: 15),
        contentType: Headers.jsonContentType,
        responseType: ResponseType.json,
      ),
    );
    if (adapter != null) {
      mainDio.httpClientAdapter = adapter;
      _refreshDio.httpClientAdapter = adapter;
    }

    mainDio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) async {
          final token = await storage.accessToken();
          if (token != null && token.isNotEmpty) {
            options.headers['Authorization'] = 'Bearer $token';
          }
          handler.next(options);
        },
        onError: (error, handler) async {
          if (_shouldAttemptRefresh(error)) {
            final newAccess = await _refreshAccess();
            if (newAccess != null) {
              // Retry the original request once with the new token.
              error.requestOptions.extra[_retriedKey] = true;
              error.requestOptions.headers['Authorization'] =
                  'Bearer $newAccess';
              try {
                final response = await mainDio.fetch<dynamic>(
                  error.requestOptions,
                );
                return handler.resolve(response);
              } on DioException catch (retryError) {
                return handler.next(retryError);
              }
            }
            // Refresh failed -> session is over; clear stale tokens.
            await storage.clear();
          }
          handler.next(error);
        },
      ),
    );
  }

  static const _retriedKey = 'pyrox_auth_retried';

  late final Dio dio;
  late final Dio _refreshDio;
  final TokenStorage storage;

  bool _refreshInFlight = false;
  Completer<String?>? _refreshCompleter;

  bool _shouldAttemptRefresh(DioException error) {
    if (error.response?.statusCode != 401) return false;
    if (error.requestOptions.extra[_retriedKey] == true) return false;
    final path = error.requestOptions.path;
    if (path.contains('/auth/refresh/') ||
        path.contains('/auth/login/') ||
        path.contains('/auth/register/')) {
      return false;
    }
    return true;
  }

  /// Single-flight refresh: concurrent 401s share one refresh request.
  Future<String?> _refreshAccess() {
    if (_refreshInFlight) return _refreshCompleter!.future;
    _refreshInFlight = true;
    final completer = Completer<String?>();
    _refreshCompleter = completer;

    () async {
      try {
        final refresh = await storage.refreshToken();
        if (refresh == null || refresh.isEmpty) {
          completer.complete(null);
          return;
        }
        final response = await _refreshDio.post<Map<String, dynamic>>(
          '/auth/refresh/',
          data: {'refresh': refresh},
        );
        final data = response.data ?? <String, dynamic>{};
        final access = data['access'] as String?;
        final newRefresh = data['refresh'] as String?;
        if (access == null || access.isEmpty) {
          completer.complete(null);
          return;
        }
        await storage.saveTokens(
          access: access,
          refresh: newRefresh ?? refresh,
        );
        completer.complete(access);
      } catch (_) {
        completer.complete(null);
      } finally {
        _refreshInFlight = false;
      }
    }();

    return completer.future;
  }

  // --- Convenience verbs (errors are mapped by callers via
  // ApiException.fromDio) ---

  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? query}) {
    return dio.get<T>(path, queryParameters: query);
  }

  Future<Response<T>> post<T>(String path, {Object? data}) {
    return dio.post<T>(path, data: data);
  }

  Future<Response<T>> patch<T>(String path, {Object? data}) {
    return dio.patch<T>(path, data: data);
  }

  Future<Response<T>> put<T>(String path, {Object? data}) {
    return dio.put<T>(path, data: data);
  }

  Future<Response<T>> delete<T>(String path) => dio.delete<T>(path);

  void close() {
    dio.close(force: true);
    _refreshDio.close(force: true);
  }
}
