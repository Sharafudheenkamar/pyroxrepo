import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/location/location_service.dart';
import 'package:pyrox/core/media/media_picker.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// End-to-end widget flows for waste reporting (Phase 3): real
/// controllers + repositories + ApiClient against a canned backend.
///
/// Camera, gallery and GPS are substituted through the overridable
/// providers -- no platform channels in tests.

/// Valid 1x1 PNG used as the picked photo.
final Uint8List testPhoto = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8'
  'z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
);

class FakeMediaPicker implements MediaPicker {
  FakeMediaPicker({this.camera, this.gallery});

  final PickedMedia? camera;
  final PickedMedia? gallery;
  int cameraCalls = 0;
  int galleryCalls = 0;

  @override
  Future<PickedMedia?> pickFromCamera() async {
    cameraCalls++;
    return camera;
  }

  @override
  Future<PickedMedia?> pickFromGallery() async {
    galleryCalls++;
    return gallery;
  }
}

class FakeLocation implements LocationService {
  FakeLocation({this.result, this.error});

  final LocationCapture? result;
  final LocationException? error;
  int calls = 0;

  @override
  Future<LocationCapture> capture() async {
    calls++;
    final failure = error;
    if (failure != null) throw failure;
    return result ??
        const LocationCapture(
          latitude: 51.5074,
          longitude: -0.1278,
          accuracyMeters: 12.5,
        );
  }
}

void main() {
  late InMemoryTokenStorage storage;
  late FakeAdapter adapter;

  Widget buildApp({MediaPicker? picker, LocationService? location}) {
    final client = ApiClient(
      baseUrl: 'http://pyrox.test/api/v1',
      storage: storage,
      adapter: adapter,
    );
    return ProviderScope(
      overrides: [
        tokenStorageProvider.overrideWithValue(storage),
        apiClientProvider.overrideWithValue(client),
        if (picker != null) mediaPickerProvider.overrideWithValue(picker),
        if (location != null)
          locationServiceProvider.overrideWithValue(location),
      ],
      child: const PyroxApp(),
    );
  }

  Future<void> pumpFrames(WidgetTester tester, [int frames = 12]) async {
    for (var i = 0; i < frames; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  /// Shows [finder] by scrolling it into view, then pumps until the
  /// containing scrollable is idle.
  ///
  /// Two hazards make a naive `ensureVisible` + `tap` fail here:
  ///
  /// 1. `enterText` queues a focus/text-change caret-reveal animation
  ///    (DrivenScrollActivity) that fires on the NEXT pump — after the
  ///    ensureVisible jump — re-scrolling the form away from the
  ///    target.
  /// 2. While any such animation runs, the Scrollable sets its
  ///    viewport's IgnorePointer to `ignoring: true`, so a `tap()`
  ///    misses its target entirely.
  ///
  /// So: flush pending frames, unfocus (no focused field → no caret
  /// reveals), jump to the target (which kills any running animation),
  /// then drain residual scroll activity — all bounded.
  Future<void> show(WidgetTester tester, Finder finder) async {
    // Flush queued editing-value / focus callbacks so their caret
    // reveal starts (and is later killed) before we jump.
    await tester.pump(const Duration(milliseconds: 100));
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pump(const Duration(milliseconds: 50));
    await tester.ensureVisible(finder.first);
    await tester.pump(const Duration(milliseconds: 100));
    for (var i = 0; i < 30; i++) {
      final state = Scrollable.maybeOf(tester.element(finder.first));
      if (state == null || !state.position.isScrollingNotifier.value) {
        break;
      }
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Map<String, Object?> mePayload({String role = 'citizen'}) => {
    'id': 1,
    'email': 'ada@example.com',
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'role': role,
    'phone': '',
    'privacy_consent': false,
  };

  Map<String, Object?> imageJson({int reportId = 7, int id = 1}) => {
    'id': id,
    'url':
        'http://pyrox.test/api/v1/waste-reports/$reportId/images/$id/content/',
    'mime_type': 'image/png',
    'size_bytes': testPhoto.length,
    'width': 1,
    'height': 1,
    'checksum_sha256': 'a' * 64,
    'created_at': '2026-11-13T10:00:00+0000',
  };

  Map<String, Object?> reportJson({int id = 7, String status = 'submitted'}) =>
      {
        'id': id,
        'owner': {
          'id': 1,
          'email': 'ada@example.com',
          'first_name': 'Ada',
          'last_name': 'Lovelace',
          'role': 'citizen',
        },
        'category': {
          'id': 1,
          'name': 'PET',
          'slug': 'pet',
          'description': '',
          'is_supported': true,
        },
        'description': 'Plastic bottles by the river',
        'colour': '',
        'condition': 'good',
        'contamination': 'none',
        'status': status,
        // DRF DecimalFields serialise as JSON strings, exactly as the
        // live API returns them (this is what crashed on device once).
        'weight_value': '500.00',
        'weight_unit': 'kg',
        'weight_kg': '0.500',
        'weight_source': 'user_entered',
        'location_consent': true,
        'location_consent_at': '2026-11-13T10:00:00+0000',
        'latitude': '51.507400',
        'longitude': '-0.127800',
        'location_accuracy_m': '12.50',
        'images': [imageJson(reportId: id)],
        'created_at': '2026-11-13T10:00:00+0000',
        'updated_at': '2026-11-13T10:00:00+0000',
      };

  Map<String, Object?> categoriesJson() => {
    'count': 2,
    'next': null,
    'previous': null,
    'results': [
      {
        'id': 1,
        'name': 'PET',
        'slug': 'pet',
        'description': 'Bottles',
        'is_supported': true,
      },
      {
        'id': 5,
        'name': 'PP',
        'slug': 'pp',
        'description': 'Polypropylene',
        'is_supported': true,
      },
      {
        'id': 7,
        'name': 'Other / unknown',
        'slug': 'other',
        'description': '',
        'is_supported': true,
      },
    ],
  };

  Map<String, Object?> listJson(List<Map<String, Object?>> rows) => {
    'count': rows.length,
    'next': null,
    'previous': null,
    'results': rows,
  };

  /// Classification response as persisted by the backend. Raw detector
  /// labels stay raw; the decision carries the normalized polymer code.
  Map<String, Object?> classificationJson({
    String predictedCategory = 'PET',
    String evidenceStatus = 'consistent',
    bool isUnknown = false,
    String? unknownReason,
    bool needsHumanReview = false,
    String yoloStatus = 'ready',
    String ocrStatus = 'ready',
    bool? detectionAvailable,
    bool? ocrAvailable,
    String? detectionModel = 'best.pt',
    double? detectionConfidence = 0.88,
    String? yoloDetail,
    String? ocrDetail,
    String? visualPolymerCode = 'PET',
    String? ocrResinCode = 'PET',
    List<Map<String, Object?>> detections = const [
      {
        'class_id': 0,
        'label': '1-PET',
        'confidence': 0.88,
        'bbox_xyxy': [10.0, 10.0, 100.0, 200.0],
      },
    ],
  }) {
    final yoloAvailable = detectionAvailable ?? yoloStatus == 'ready';
    final ocrIsAvailable = ocrAvailable ?? ocrStatus == 'ready';
    final decision = <String, Object?>{
      'predicted_category': predictedCategory,
      'yolo_class': detections.isEmpty ? null : detections.first['label'],
      'yolo_confidence': detections.isEmpty
          ? null
          : detections.first['confidence'],
      'visual_polymer_code': visualPolymerCode,
      'ocr_text': ocrResinCode,
      'ocr_resin_code': ocrResinCode,
      'ocr_confidence': ocrResinCode == null ? null : 0.9,
      'manual_resin_code': null,
      'evidence_status': evidenceStatus,
      'classification_confidence': null,
      'is_unknown': isUnknown,
      'unknown_reason': unknownReason,
      'needs_human_review': needsHumanReview,
      'recommendation': isUnknown ? 'human_review' : 'accept',
      'heuristic_score': 0.88,
      'heuristic_score_label': 'heuristic score (uncalibrated)',
      'threshold_value': 0.55,
      'threshold_version': 'provisional-v1',
      'threshold_provisional': true,
      'rules_version': 'rules-v1',
      'yolo_status': yoloStatus,
      'yolo_detail': yoloDetail,
      'yolo_model': detectionModel == null
          ? null
          : '$detectionModel@42425d04ea02',
      'yolo_model_name': detectionModel,
      'ocr_status': ocrStatus,
      'ocr_detail': ocrDetail,
      'detection_available': yoloAvailable,
      'ocr_available': ocrIsAvailable,
      'model_version': 'yolo=best.pt@42425d04ea02|ocr=easyocr==1.7.2',
      'detail': isUnknown
          ? 'visual-only evidence; below the provisional threshold'
          : 'visual object evidence and resin evidence agree',
      'provenance': {
        'yolo': yoloStatus == 'ready' ? 'model_predicted' : 'none',
        'ocr': ocrStatus == 'ready' ? 'model_predicted' : 'none',
        'predicted_category': 'rule_derived',
      },
    };
    return {
      'id': 42,
      'created_at': '2026-11-27T10:00:00+0000',
      'has_image': true,
      'yolo_status': yoloStatus,
      'ocr_status': ocrStatus,
      'detection_available': yoloAvailable,
      'ocr_available': ocrIsAvailable,
      'detection_model': detectionModel,
      'detection_confidence': detectionConfidence,
      'yolo_detail': yoloDetail,
      'ocr_detail': ocrDetail,
      'yolo_detections': detections,
      'ocr_observations': ocrResinCode == null
          ? []
          : [
              {
                'raw_text': ocrResinCode,
                'confidence': 0.9,
                'crop_ref_xyxy': null,
                'line_index': 0,
              },
            ],
      'ocr_preprocessing': const [],
      'predicted_category': predictedCategory,
      'corrected_category': null,
      'correction_count': 0,
      'evidence_status': evidenceStatus,
      'is_unknown': isUnknown,
      'unknown_reason': unknownReason ?? '',
      'needs_human_review': needsHumanReview,
      'threshold_value': 0.55,
      'threshold_version': 'provisional-v1',
      'rules_version': 'rules-v1',
      'model_version': 'yolo=best.pt@42425d04ea02|ocr=easyocr==1.7.2',
      'provenance': decision['provenance'],
      'decision': decision,
    };
  }

  /// Session already signed in (splash restores it straight to home).
  Future<void> seedSession() async {
    await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
  }

  String bodyFor(String methodPath) {
    final index = adapter.requests.indexWhere(
      (r) => '${r.method} ${r.path}' == methodPath,
    );
    expect(
      index,
      greaterThanOrEqualTo(0),
      reason: 'no request for $methodPath',
    );
    return adapter.bodyString(index);
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = FakeAdapter({});
  });

  testWidgets('form validation blocks empty submit without any request', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);
    expect(find.text('Submit report'), findsOneWidget);

    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    expect(find.text('Please describe the waste.'), findsOneWidget);
    expect(find.text('A photo is required for every report.'), findsOneWidget);
    expect(adapter.count('POST /waste-reports/'), 0);
  });

  testWidgets('photo, weight and consented location submit as multipart', (
    tester,
  ) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'photo.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(classificationJson(), 201),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker, location: FakeLocation()));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);
    expect(find.text('Take photo'), findsOneWidget);

    // Photo: camera picker -> preview, no gallery call.
    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);
    expect(find.byType(Image), findsOneWidget);
    expect(picker.cameraCalls, 1);
    expect(picker.galleryCalls, 0);

    // Description + weight (kg entered by reporter by default).
    await show(tester, find.widgetWithText(TextFormField, 'Description'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Description'),
      'Plastic bottles by the river',
    );
    await show(tester, find.widgetWithText(TextFormField, 'Weight (optional)'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Weight (optional)'),
      '500',
    );

    // Location consent -> explicit capture button -> GPS fix.
    await show(tester, find.byType(Switch));
    await tester.tap(find.byType(Switch));
    await pumpFrames(tester);
    expect(find.byKey(const Key('chooseReportLocationOnMap')), findsOneWidget);
    await show(tester, find.text('Capture current location'));
    await tester.tap(find.text('Capture current location'));
    await pumpFrames(tester);
    expect(find.byKey(const Key('capturedLocation')), findsOneWidget);

    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    // Landed back on home after a successful submit.
    expect(find.text('Welcome, Ada Lovelace'), findsOneWidget);
    expect(adapter.count('POST /waste-reports/'), 1);

    // Multipart body carries the real photo bytes + provenance fields.
    final body = bodyFor('POST /waste-reports/');
    expect(body, contains('name="description"'));
    expect(body, contains('Plastic bottles by the river'));
    expect(body, contains('name="image"'));
    expect(body, contains('filename="photo.jpg"'));
    expect(body, contains('name="weight_value"'));
    expect(body, contains('500.000'));
    expect(body, contains('name="weight_source"'));
    expect(body, contains('user_entered'));
    expect(body, contains('name="location_consent"'));
    expect(body, contains('name="latitude"'));
    expect(body, contains('51.507400'));
  });

  testWidgets('photo classification auto-selects the matching category', (
    tester,
  ) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'bottle.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(classificationJson(), 201),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);

    expect(adapter.count('POST /classifications/'), 1);
    expect(find.byKey(const Key('classificationResult')), findsOneWidget);
    expect(find.text('PET'), findsWidgets);
    expect(find.byKey(const Key('classificationAutoSelected')), findsOneWidget);

    await show(tester, find.widgetWithText(TextFormField, 'Description'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Description'),
      'PET bottle',
    );
    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    expect(adapter.count('POST /waste-reports/'), 1);
    final body = bodyFor('POST /waste-reports/');
    expect(body, contains('name="category"'));
    expect(body, contains('name="category"\r\n\r\n1'));
  });

  testWidgets('detection works even when OCR is unavailable', (tester) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'bottle.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(
        classificationJson(
          evidenceStatus: 'incomplete',
          ocrStatus: 'not_configured',
          ocrAvailable: false,
          ocrDetail: 'easyocr is not installed; OCR evidence is unavailable',
          ocrResinCode: null,
        ),
        201,
      ),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);

    expect(find.byKey(const Key('classificationResult')), findsOneWidget);
    expect(find.byKey(const Key('classificationDetectorReady')), findsOneWidget);
    expect(find.textContaining('best.pt'), findsWidgets);
    expect(find.byKey(const Key('classificationOcrUnavailable')), findsOneWidget);
    expect(find.byKey(const Key('classificationUnavailable')), findsNothing);
    expect(find.byKey(const Key('classificationPolymer')), findsOneWidget);
    expect(find.text('PET'), findsWidgets);
    expect(find.text('88%'), findsWidgets);
    expect(find.byKey(const Key('classificationAutoSelected')), findsOneWidget);
  });

  testWidgets('detector failure shows the server detail and manual choice', (
    tester,
  ) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'broken.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(
        classificationJson(
          predictedCategory: 'unknown',
          evidenceStatus: 'incomplete',
          isUnknown: true,
          unknownReason: 'models_unavailable(yolo=error,ocr=not_configured)',
          needsHumanReview: true,
          yoloStatus: 'error',
          detectionAvailable: false,
          ocrStatus: 'not_configured',
          ocrAvailable: false,
          detectionConfidence: null,
          visualPolymerCode: null,
          ocrResinCode: null,
          detections: const [],
          yoloDetail: 'model load failed: OSError: corrupt weights',
        ),
        201,
      ),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);

    expect(find.byKey(const Key('classificationUnavailable')), findsOneWidget);
    expect(
      find.textContaining('corrupt weights'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('classificationDetectorReady')), findsNothing);
    expect(find.byKey(const Key('classificationPolymer')), findsNothing);
    expect(find.byKey(const Key('classificationAutoSelected')), findsNothing);
    expect(find.textContaining('Choose the category yourself'), findsOneWidget);
  });

  testWidgets('long camera filename fits a phone-width photo row', (
    tester,
  ) async {
    // Logical 384 x 853, close to the SM A336E the app runs on. Camera
    // captures use long UUID cache filenames.
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.8125;
    addTearDown(tester.view.reset);

    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'fc3a52d2-f642-4adb-b3b5-1187a7f4dcba8188102704653183681.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(classificationJson(), 201),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);
    expect(tester.takeException(), isNull);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);
    expect(tester.takeException(), isNull);

    expect(find.byKey(const Key('removeReportPhoto')), findsOneWidget);
  });

  testWidgets(
    'low-confidence classification suggests but does not auto-select',
    (tester) async {
      await seedSession();
      final picker = FakeMediaPicker(
        camera: PickedMedia(
          bytes: testPhoto,
          fileName: 'cup.jpg',
          mimeType: 'image/jpeg',
        ),
      );
      adapter = FakeAdapter({
        'GET /me/': (o) => mePayload(),
        'GET /waste-categories/': (o) => categoriesJson(),
        'POST /classifications/': (o) => RawResponse(
          classificationJson(
            predictedCategory: 'PP',
            evidenceStatus: 'incomplete',
            isUnknown: true,
            unknownReason: 'low_confidence',
            visualPolymerCode: 'PP',
            ocrResinCode: null,
            detections: const [
              {
                'class_id': 4,
                'label': '5-PP',
                'confidence': 0.53,
                'bbox_xyxy': [10.0, 10.0, 100.0, 200.0],
              },
            ],
          ),
          201,
        ),
        'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
      });

      await tester.pumpWidget(buildApp(picker: picker));
      await pumpFrames(tester);

      await show(tester, find.text('Report waste'));
      await tester.tap(find.text('Report waste'));
      await pumpFrames(tester);

      await tester.tap(find.text('Take photo'));
      await pumpFrames(tester);

      expect(find.byKey(const Key('classificationResult')), findsOneWidget);
      expect(find.byKey(const Key('classificationUnknown')), findsOneWidget);
      expect(find.textContaining('Low confidence'), findsOneWidget);
      expect(find.byKey(const Key('classificationAutoSelected')), findsNothing);
      expect(
        find.byKey(const Key('useClassificationSuggestion')),
        findsOneWidget,
      );

      await show(tester, find.byKey(const Key('useClassificationSuggestion')));
      await tester.tap(find.byKey(const Key('useClassificationSuggestion')));
      await pumpFrames(tester);

      await show(tester, find.widgetWithText(TextFormField, 'Description'));
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Description'),
        'PP cup',
      );
      await show(tester, find.text('Submit report'));
      await tester.tap(find.text('Submit report'));
      await pumpFrames(tester);

      expect(adapter.count('POST /waste-reports/'), 1);
      final body = bodyFor('POST /waste-reports/');
      expect(body, contains('name="category"'));
      expect(body, contains('name="category"\r\n\r\n5'));
    },
  );

  testWidgets('classification failure is shown but does not block the report', (
    tester,
  ) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'unknown.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse({
        'code': 'server_error',
        'message': 'Classification temporarily unavailable.',
      }, 503),
      'POST /waste-reports/': (o) => RawResponse(reportJson(), 201),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);

    expect(find.byKey(const Key('classificationError')), findsOneWidget);
    expect(
      find.text('Classification temporarily unavailable.'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('retryClassification')), findsOneWidget);

    await show(tester, find.widgetWithText(TextFormField, 'Description'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Description'),
      'Report without AI',
    );
    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    expect(adapter.count('POST /waste-reports/'), 1);
    final body = bodyFor('POST /waste-reports/');
    expect(body, isNot(contains('name="category"')));
    expect(find.text('Welcome, Ada Lovelace'), findsOneWidget);
  });

  testWidgets('list screen renders reports returned by the API', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-reports/': (o) => listJson([reportJson()]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await show(tester, find.text('My reports'));
    await tester.tap(find.text('My reports'));
    await pumpFrames(tester);

    expect(find.text('Plastic bottles by the river'), findsOneWidget);
    expect(find.textContaining('Submitted'), findsOneWidget);
    expect(
      find.textContaining('500.0 kg (entered by reporter)'),
      findsOneWidget,
    );
  });

  testWidgets('list screen shows the empty state when there are no reports', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-reports/': (o) => listJson(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await show(tester, find.text('My reports'));
    await tester.tap(find.text('My reports'));
    await pumpFrames(tester);

    expect(
      find.text('No reports yet. Submit your first photo report.'),
      findsOneWidget,
    );
  });

  testWidgets('detail screen shows fields and loads the photo bytes', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-reports/': (o) => listJson([reportJson()]),
      'GET /waste-reports/7/': (o) => reportJson(),
      'GET http://pyrox.test/api/v1/waste-reports/7/images/1/content/': (o) =>
          RawBytesResponse(testPhoto, 200, contentType: 'image/png'),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await show(tester, find.text('My reports'));
    await tester.tap(find.text('My reports'));
    await pumpFrames(tester);

    await show(tester, find.text('Plastic bottles by the river'));
    await tester.tap(find.text('Plastic bottles by the river'));
    await pumpFrames(tester);

    expect(find.text('Report #7'), findsOneWidget);
    expect(find.text('500.0 kg (entered by reporter)'), findsOneWidget);
    expect(find.text('51.50740, -0.12780'), findsOneWidget);
    // Authenticated image bytes rendered (no raw storage paths anywhere).
    expect(find.byType(Image), findsOneWidget);
    expect(adapter.count('GET /waste-reports/7/'), 1);
  });

  testWidgets('server-side image rejection is shown on the form', (
    tester,
  ) async {
    await seedSession();
    final picker = FakeMediaPicker(
      camera: PickedMedia(
        bytes: testPhoto,
        fileName: 'photo.jpg',
        mimeType: 'image/jpeg',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(classificationJson(), 201),
      'POST /waste-reports/': (o) => RawResponse({
        'code': 'validation_error',
        'message': 'Request failed validation.',
        'details': {
          'image': {
            'code': 'unsupported_format',
            'message': 'Only JPEG, PNG and WebP images are accepted.',
          },
        },
      }, 400),
    });

    await tester.pumpWidget(buildApp(picker: picker));
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    await tester.tap(find.text('Take photo'));
    await pumpFrames(tester);
    await show(tester, find.widgetWithText(TextFormField, 'Description'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Description'),
      'Sneaky upload',
    );
    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    expect(adapter.count('POST /waste-reports/'), 1);
    expect(find.text('Submit report'), findsOneWidget); // still on form
    expect(
      find.text('Only JPEG, PNG and WebP images are accepted.'),
      findsOneWidget,
    );
  });

  testWidgets('denied location shows an honest message; submit sends no '
      'coordinates', (tester) async {
    await seedSession();
    final picker = FakeMediaPicker(
      gallery: PickedMedia(
        bytes: testPhoto,
        fileName: 'gallery.png',
        mimeType: 'image/png',
      ),
    );
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /waste-categories/': (o) => categoriesJson(),
      'POST /classifications/': (o) => RawResponse(classificationJson(), 201),
      'POST /waste-reports/': (o) => RawResponse(reportJson(id: 9), 201),
    });

    await tester.pumpWidget(
      buildApp(
        picker: picker,
        location: FakeLocation(
          error: const LocationException(
            'permission_denied',
            'Location permission was denied.',
          ),
        ),
      ),
    );
    await pumpFrames(tester);

    await show(tester, find.text('Report waste'));
    await tester.tap(find.text('Report waste'));
    await pumpFrames(tester);

    // Gallery path works as well.
    await tester.tap(find.text('Choose from gallery'));
    await pumpFrames(tester);
    expect(find.byType(Image), findsOneWidget);
    expect(picker.galleryCalls, 1);

    await show(tester, find.widgetWithText(TextFormField, 'Description'));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Description'),
      'Report without coordinates',
    );

    await show(tester, find.byType(Switch));
    await tester.tap(find.byType(Switch));
    await pumpFrames(tester);
    await show(tester, find.text('Capture current location'));
    await tester.tap(find.text('Capture current location'));
    await pumpFrames(tester);
    expect(find.byKey(const Key('locationError')), findsOneWidget);
    expect(find.text('Location permission was denied.'), findsOneWidget);

    await show(tester, find.text('Submit report'));
    await tester.tap(find.text('Submit report'));
    await pumpFrames(tester);

    expect(adapter.count('POST /waste-reports/'), 1);
    final body = bodyFor('POST /waste-reports/');
    expect(body, contains('name="location_consent"'));
    expect(body, isNot(contains('name="latitude"')));
    expect(body, isNot(contains('name="longitude"')));
    expect(find.text('Welcome, Ada Lovelace'), findsOneWidget);
  });

  testWidgets('collector review screen transitions a report and shows '
      'terminal states honestly', (tester) async {
    await seedSession();
    var listCalls = 0;
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'collector'),
      'GET /waste-reports/': (o) {
        listCalls++;
        return listJson([
          // Still in the collector's workflow: two legal moves.
          reportJson(id: 7, status: 'submitted'),
          // Terminal: no buttons, honest note instead.
          reportJson(id: 8, status: 'resolved'),
        ]);
      },
      'POST /waste-reports/7/status/': (o) {
        final body = bodyFor('POST /waste-reports/7/status/');
        expect(jsonDecode(body), {'status': 'under_review'});
        return reportJson(id: 7, status: 'under_review');
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    // Collector home -> Review reports (D-025 module map).
    await show(tester, find.byKey(const Key('manageReportsEntry')));
    await tester.tap(find.byKey(const Key('manageReportsEntry')));
    await pumpFrames(tester);

    expect(find.text('Report review'), findsOneWidget);
    expect(find.byKey(const Key('reportStatus7')), findsOneWidget);
    expect(
      find.byKey(const Key('reportStatus_7_under_review')),
      findsOneWidget,
    );
    expect(find.byKey(const Key('reportStatus_7_rejected')), findsOneWidget);

    // Legal move: submitted -> under_review.
    await show(tester, find.byKey(const Key('reportStatus_7_under_review')));
    await tester.tap(find.byKey(const Key('reportStatus_7_under_review')));
    await pumpFrames(tester);

    expect(adapter.count('POST /waste-reports/7/status/'), 1);
    expect(find.text('Report #7 -> under review.'), findsOneWidget);
    // The list was invalidated and refetched after the transition.
    expect(listCalls, greaterThanOrEqualTo(2));

    // Terminal report: no transition buttons, honest terminal note.
    await show(tester, find.byKey(const Key('reportStatus8')));
    expect(find.byKey(const Key('reportStatus_8_resolved')), findsNothing);
    expect(find.byKey(const Key('reportStatus_8_rejected')), findsNothing);
    expect(find.textContaining('Terminal state'), findsOneWidget);
  });
}
