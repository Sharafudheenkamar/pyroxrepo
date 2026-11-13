import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import 'report_models.dart';
import 'reports_repository.dart';

/// Categories for the report form (real API data).
final categoriesProvider = FutureProvider.autoDispose<List<WasteCategory>>(
  (ref) => ref.watch(reportsRepositoryProvider).fetchCategories(),
);

/// Reports visible to the signed-in user (backend-enforced visibility).
final reportsListProvider = FutureProvider.autoDispose<List<WasteReport>>(
  (ref) => ref.watch(reportsRepositoryProvider).fetchReports(),
);

/// Single report detail by id.
final reportDetailProvider = FutureProvider.autoDispose
    .family<WasteReport, int>(
      (ref, id) => ref.watch(reportsRepositoryProvider).fetchReport(id),
    );

/// Raw bytes for one report image.
///
/// The image endpoint is JWT-protected (private storage), so bytes are
/// fetched through the authenticated API client instead of
/// `Image.network`, which cannot attach an Authorization header.
final reportImageBytesProvider = FutureProvider.autoDispose
    .family<Uint8List, String>((ref, url) async {
      final client = ref.watch(apiClientProvider);
      final response = await client.dio.get<List<int>>(
        url,
        options: Options(responseType: ResponseType.bytes),
      );
      return Uint8List.fromList(response.data ?? const <int>[]);
    });
