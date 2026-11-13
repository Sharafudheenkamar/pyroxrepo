import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

/// Explicit non-200 response for the fake backend.
class RawResponse {
  RawResponse(this.body, this.status);
  final Object? body;
  final int status;
}

/// Binary (non-JSON) response for the fake backend, e.g. image content.
class RawBytesResponse {
  RawBytesResponse(
    this.bytes,
    this.status, {
    this.contentType = 'application/octet-stream',
  });
  final List<int> bytes;
  final int status;
  final String contentType;
}

/// Routes requests to canned JSON responses without any network.
class FakeAdapter implements HttpClientAdapter {
  FakeAdapter(this.routes);

  /// `'<METHOD> <path>'` key -> response factory.
  final Map<String, Object? Function(RequestOptions options)> routes;
  final List<RequestOptions> requests = [];

  /// Raw encoded request bodies, index-aligned with [requests]
  /// (multipart uploads can be inspected here; empty when there is no
  /// body).
  final List<Uint8List> requestBodies = [];

  static String keyOf(RequestOptions o) => '${o.method} ${o.path}';

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    if (requestStream != null) {
      final chunks = await requestStream.toList();
      requestBodies.add(Uint8List.fromList(chunks.expand((c) => c).toList()));
    } else {
      requestBodies.add(Uint8List(0));
    }
    final handler = routes[keyOf(options)];
    if (handler == null) {
      return _json({
        'code': 'not_found',
        'message': 'No route for ${keyOf(options)}',
      }, 404);
    }
    final result = handler(options);
    if (result is RawBytesResponse) {
      return ResponseBody.fromBytes(
        result.bytes,
        result.status,
        headers: {
          Headers.contentTypeHeader: [result.contentType],
        },
      );
    }
    if (result is RawResponse) {
      return _json(result.body, result.status);
    }
    return _json(result, 200);
  }

  @override
  void close({bool force = false}) {}

  static ResponseBody _json(Object? body, int status) {
    return ResponseBody.fromString(
      jsonEncode(body),
      status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  /// How often a `'METHOD path'` route was hit.
  int count(String methodPath) =>
      requests.where((r) => '${r.method} ${r.path}' == methodPath).length;

  /// Raw body of the n-th request as a latin-1 string (byte-preserving,
  /// so binary multipart payloads can be searched with substring
  /// checks).
  String bodyString(int index) => String.fromCharCodes(requestBodies[index]);
}

/// Decodes a request body regardless of whether dio handed the adapter
/// the original object or the encoded JSON string.
Map<String, dynamic> decodeJsonBody(RequestOptions o) {
  final data = o.data;
  if (data is String) {
    return jsonDecode(data) as Map<String, dynamic>;
  }
  if (data is Map) {
    return Map<String, dynamic>.from(data);
  }
  throw StateError('Unexpected request body type: ${data.runtimeType}');
}
