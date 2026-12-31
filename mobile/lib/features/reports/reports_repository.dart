import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http_parser/http_parser.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../../core/media/media_picker.dart';
import 'classification_models.dart';
import 'report_models.dart';

/// Waste-reporting use-cases against the real backend. Errors are
/// normalized to [ApiException]; validation details (e.g. rejected
/// image uploads) stay available via `ApiException.details`.
class ReportsRepository {
  ReportsRepository(this._client);

  final ApiClient _client;

  /// Categories offered in the report form.
  Future<List<WasteCategory>> fetchCategories() async {
    try {
      final response = await _client.get('/waste-categories/');
      return parseResults(response.data).map(WasteCategory.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Reports visible to the signed-in user (backend enforces
  /// ownership; citizens only ever receive their own).
  Future<List<WasteReport>> fetchReports({String? status}) async {
    try {
      final response = await _client.get(
        '/waste-reports/',
        query: {if (status != null && status.isNotEmpty) 'status': status},
      );
      return parseResults(response.data).map(WasteReport.fromJson).toList();
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  Future<WasteReport> fetchReport(int id) async {
    try {
      final response = await _client.get('/waste-reports/$id/');
      return WasteReport.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `POST /waste-reports/{id}/status/` -- lifecycle transition.
  ///
  /// Collector/administrator only; the backend re-validates the role
  /// and `REPORT_STATUS_TRANSITIONS`, so an illegal move comes back
  /// as an honest 400 instead of a silent no-op.
  Future<WasteReport> changeStatus(int id, {required String status}) async {
    try {
      final response = await _client.post(
        '/waste-reports/$id/status/',
        data: {'status': status},
      );
      return WasteReport.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// `POST /classifications/` -- run the backend YOLO + OCR pipeline on
  /// one photo and return its persisted evidence/decision.
  ///
  /// This does not create a waste report; the report form uses the
  /// result only to suggest a category. The backend is the single source
  /// of model output (the app never fabricates a polymer).
  Future<ClassificationResult> classifyImage(
    PickedMedia image, {
    String? declaredResin,
  }) async {
    final fields = <String, dynamic>{
      'image': MultipartFile.fromBytes(
        image.bytes,
        filename: image.fileName,
        contentType: MediaType.parse(image.mimeType),
      ),
    };
    if (declaredResin != null && declaredResin.isNotEmpty) {
      fields['declared_resin'] = declaredResin;
    }
    try {
      final response = await _client.post(
        '/classifications/',
        data: FormData.fromMap(fields),
      );
      return ClassificationResult.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Submit a report with its photo as one multipart request.
  ///
  /// Location coordinates are only ever sent together with
  /// `location_consent=true` (the backend rejects them otherwise).
  Future<WasteReport> submitReport({
    required String description,
    required PickedMedia image,
    required bool locationConsent,
    int? categoryId,
    String? colour,
    String? condition,
    String? contamination,
    double? weightValue,
    String? weightUnit,
    String? weightSource,
    double? latitude,
    double? longitude,
    double? accuracyMeters,
  }) async {
    final form = _buildForm(
      description: description,
      image: image,
      locationConsent: locationConsent,
      categoryId: categoryId,
      colour: colour,
      condition: condition,
      contamination: contamination,
      weightValue: weightValue,
      weightUnit: weightUnit,
      weightSource: weightSource,
      latitude: latitude,
      longitude: longitude,
      accuracyMeters: accuracyMeters,
    );
    try {
      final response = await _client.post('/waste-reports/', data: form);
      return WasteReport.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (e) {
      throw ApiException.fromDio(e);
    }
  }

  /// Assembles the multipart body. Coordinates are only ever added in
  /// the same branch that proves consent, so a non-consented submit
  /// can never carry them.
  static FormData _buildForm({
    required String description,
    required PickedMedia image,
    required bool locationConsent,
    int? categoryId,
    String? colour,
    String? condition,
    String? contamination,
    double? weightValue,
    String? weightUnit,
    String? weightSource,
    double? latitude,
    double? longitude,
    double? accuracyMeters,
  }) {
    final fields = <String, dynamic>{
      'description': description,
      'image': MultipartFile.fromBytes(
        image.bytes,
        filename: image.fileName,
        contentType: MediaType.parse(image.mimeType),
      ),
      'location_consent': locationConsent ? 'true' : 'false',
    };
    if (categoryId != null) fields['category'] = '$categoryId';
    if (colour != null && colour.isNotEmpty) fields['colour'] = colour;
    if (condition != null) fields['condition'] = condition;
    if (contamination != null) fields['contamination'] = contamination;
    if (weightValue != null) {
      fields['weight_value'] = weightValue.toStringAsFixed(3);
      if (weightUnit != null) fields['weight_unit'] = weightUnit;
      if (weightSource != null) fields['weight_source'] = weightSource;
    }
    if (latitude != null && longitude != null && locationConsent) {
      fields['latitude'] = latitude.toStringAsFixed(6);
      fields['longitude'] = longitude.toStringAsFixed(6);
      if (accuracyMeters != null) {
        fields['location_accuracy_m'] = accuracyMeters.toStringAsFixed(1);
      }
    }
    return FormData.fromMap(fields);
  }
}

final reportsRepositoryProvider = Provider<ReportsRepository>((ref) {
  return ReportsRepository(ref.watch(apiClientProvider));
});
