import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/location/location_service.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// Phase 9 plant flows: every screen renders exactly what the fake
/// backend served (status, availability with provenance, explicit
/// material decisions, recommendation reasons and the honest method/
/// FAISS metadata) and every write posts the payload the repository
/// promises. Role gating in the UI is cosmetic -- the backend
/// enforces the real rules (covered by the 47 Django tests).

class FakeLocation implements LocationService {
  FakeLocation({this.result});

  final LocationCapture? result;
  int calls = 0;

  @override
  Future<LocationCapture> capture() async {
    calls++;
    return result ??
        const LocationCapture(
          latitude: 51.5074,
          longitude: -0.1278,
          accuracyMeters: 8.0,
        );
  }
}

void main() {
  late InMemoryTokenStorage storage;
  late FakeAdapter adapter;

  Widget buildApp({LocationService? location}) {
    final client = ApiClient(
      baseUrl: 'http://pyrox.test/api/v1',
      storage: storage,
      adapter: adapter,
    );
    return ProviderScope(
      overrides: [
        tokenStorageProvider.overrideWithValue(storage),
        apiClientProvider.overrideWithValue(client),
        if (location != null)
          locationServiceProvider.overrideWithValue(location),
      ],
      child: const PyroxApp(),
    );
  }

  Future<void> pumpFrames(WidgetTester tester, [int frames = 14]) async {
    for (var i = 0; i < frames; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  /// Finder for the screen's scrollable (lazy ListView on feature
  /// screens, SingleChildScrollView on home).
  Finder scrollContainer(WidgetTester tester) {
    final list = find.byType(ListView);
    if (list.evaluate().isNotEmpty) return list.first;
    final single = find.byType(SingleChildScrollView);
    if (single.evaluate().isNotEmpty) return single.first;
    throw StateError('No scroll container found on screen.');
  }

  /// Drags the screen's scroll container until [finder] is built
  /// (lazy ListView children below the fold) -- tries down, then up.
  Future<void> reveal(WidgetTester tester, Finder finder) async {
    for (var pass = 0; pass < 2 && finder.evaluate().isEmpty; pass++) {
      final delta = pass == 0 ? const Offset(0, -300) : const Offset(0, 300);
      final container = scrollContainer(tester);
      for (var i = 0; i < 25 && finder.evaluate().isEmpty; i++) {
        await tester.drag(container, delta);
        await tester.pump(const Duration(milliseconds: 80));
      }
    }
    expect(
      finder.evaluate(),
      isNotEmpty,
      reason: 'never scrolled into view',
    );
  }

  /// Reveals [finder] if it is a lazy child, then scrolls it into
  /// view and waits for the scroll to settle.
  Future<void> show(WidgetTester tester, Finder finder) async {
    if (finder.evaluate().isEmpty) {
      await reveal(tester, finder);
    }
    await tester.pump(const Duration(milliseconds: 100));
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.ensureVisible(finder.first);
    await tester.pump(const Duration(milliseconds: 100));
    for (var i = 0; i < 30; i++) {
      final state = Scrollable.maybeOf(tester.element(finder.first));
      if (state == null || !state.position.isScrollingNotifier.value) break;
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
    'privacy_consent': true,
  };

  Map<String, Object?> categoryPayload(int id, String slug, String name) => {
    'id': id,
    'name': name,
    'slug': slug,
    'description': '',
    'is_supported': true,
  };

  /// Exactly the shape of `PlantSerializer`.
  Map<String, Object?> plantPayload({
    int id = 1,
    String name = 'Lagos Pyrolysis Co',
    String status = 'active',
    bool withCapacity = true,
    bool withMaterials = true,
  }) {
    Map<String, Object?> snap(int snapId, String available) => {
      'id': snapId,
      'snapshot_date': '2026-11-14',
      'available_kg': available,
      'total_kg': '1000.00',
      'provenance': 'measured',
      'note': 'morning scale reading',
      'recorded_by_name': 'Plant Manager',
      'created_at': '2026-11-14T07:00:00+00:00',
    };

    return {
      'id': id,
      'name': name,
      'latitude': '6.524400',
      'longitude': '3.379200',
      'address': '12 Wharf Rd',
      'contact_email': 'ops@example.com',
      'contact_phone': '+234 1 234 5678',
      'operating_status': status,
      'daily_capacity_kg': '1500.00',
      'receiving_constraints': 'Gate open 08:00-16:00. No PVC feed.',
      'accepted_materials': withMaterials
          ? <Map<String, Object?>>[
              {
                'id': 11,
                'category': 'pet',
                'category_name': 'PET',
                'is_accepted': true,
                'notes': 'clear bottles only',
                'updated_at': '2026-11-10T09:00:00+00:00',
              },
              {
                'id': 12,
                'category': 'hdpe',
                'category_name': 'HDPE',
                'is_accepted': false,
                'notes': 'no rigid HDPE',
                'updated_at': '2026-11-10T09:00:00+00:00',
              },
            ]
          : <Map<String, Object?>>[],
      'latest_capacity': withCapacity ? snap(3, '400.00') : null,
      'has_capacity_data': withCapacity,
      'created_at': '2026-11-01T10:00:00+00:00',
      'updated_at': '2026-11-14T07:00:00+00:00',
    };
  }

  Map<String, Object?> paginated(List<Map<String, Object?>> rows) => {
    'count': rows.length,
    'next': null,
    'previous': null,
    'results': rows,
  };

  Map<String, Object?> reason(String code, String message) => {
    'code': code,
    'message': message,
  };

  /// Exactly the shape of `recommend_plants()` in services.py.
  Map<String, Object?> recommendPayload() => {
    'method': 'rules-filter-ranker-v1',
    'stages': [
      'operating_status == active',
      'explicit accepted material row for the requested category '
          '(absent row = unspecified = excluded)',
      'latest capacity snapshot exists, available_kg > 0, and covers '
          'the requested weight when given',
      'distance ranking (haversine) over survivors -- only when an '
          'origin was supplied',
    ],
    'faiss': {
      'used': false,
      'reason': 'No embedding corpus or vector index exists for '
          'plant/material profiles; a transparent rules filter + '
          'haversine rank answers this lookup directly.',
    },
    'material': 'pet',
    'requested_weight_kg': '10',
    'origin': {'latitude': '51.5074', 'longitude': '-0.1278'},
    'ranking': 'distance (haversine) ascending',
    'counts': {'considered': 3, 'recommended': 1, 'excluded': 2},
    'results': [
      {
        'plant': plantPayload(id: 1, name: 'Near Plant'),
        'distance_km': 1.5,
        'distance_source': 'haversine',
        'capacity': {
          'id': 3,
          'snapshot_date': '2026-11-14',
          'available_kg': '400.00',
          'total_kg': '1000.00',
          'provenance': 'measured',
          'note': '',
          'recorded_by_name': 'Plant Manager',
          'created_at': '2026-11-14T07:00:00+00:00',
        },
        'reasons': [
          reason('plant_active', 'Plant is active and receiving.'),
          reason('material_accepted', "Plant explicitly accepts 'pet'."),
          reason('capacity_available',
              'Latest snapshot (2026-11-14) records 400.00 kg '
              'available [provenance: measured].'),
          reason('distance',
              '1.5 km straight-line (haversine) from the supplied '
              'origin.'),
        ],
      },
    ],
    'excluded': [
      {
        'plant': plantPayload(id: 2, name: 'Closed Plant', status: 'closed'),
        'reasons': [
          reason('operating_status',
              "Plant operating status is 'closed', not 'active'."),
          reason('material_unspecified',
              'No recorded decision for material \'pet\' -- '
              'compatibility is unspecified, so it cannot be assumed.'),
          reason('capacity_unknown',
              'No capacity snapshot recorded -- availability is '
              'unknown and is not guessed.'),
        ],
      },
      {
        'plant': plantPayload(id: 3, name: 'Rejecting Plant'),
        'reasons': [
          reason('material_rejected',
              "Plant explicitly rejects 'pet'. (no rigid HDPE)"),
        ],
      },
    ],
  };

  Future<void> seedSession() async {
    await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
  }

  Future<void> open(WidgetTester tester, String label) async {
    await show(tester, find.text(label));
    await tester.tap(find.text(label));
    await pumpFrames(tester);
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = FakeAdapter({});
  });

  testWidgets('admin plant list renders served status and honest '
      'availability', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'administrator'),
      'GET /plants/': (o) => paginated([
        plantPayload(),
        plantPayload(
          id: 2,
          name: 'Cold Plant',
          status: 'maintenance',
          withCapacity: false,
          withMaterials: false,
        ),
      ]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');

    expect(find.byKey(const Key('plantTile1')), findsOneWidget);
    expect(find.byKey(const Key('plantTile2')), findsOneWidget);
    expect(find.text('Lagos Pyrolysis Co'), findsOneWidget);
    expect(find.text('Status: active'), findsOneWidget);
    expect(
      find.text('400 kg available (measured)'),
      findsOneWidget,
    );
    // No snapshot -> honest "no data" line, never a made-up number.
    expect(find.text('Status: maintenance'), findsOneWidget);
    expect(
      find.text('No capacity data recorded'),
      findsOneWidget,
    );
    // Admin sees the create FAB and the recommend action.
    expect(find.byKey(const Key('newPlantFab')), findsOneWidget);
    expect(find.byKey(const Key('recommendAction')), findsOneWidget);
  });

  testWidgets('citizen never sees the new-plant action', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /plants/': (o) => paginated([plantPayload()]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');

    expect(find.byKey(const Key('plantTile1')), findsOneWidget);
    expect(find.byKey(const Key('newPlantFab')), findsNothing);
    // Recommendation stays available to every role.
    expect(find.byKey(const Key('recommendAction')), findsOneWidget);
  });

  testWidgets('empty plant list shows the honest empty state', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /plants/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');

    expect(find.text('No plants are registered yet.'), findsOneWidget);
    expect(find.byKey(const Key('plantTile1')), findsNothing);
  });

  testWidgets('plant list error state + Retry recovers with fresh rows', (
    tester,
  ) async {
    await seedSession();
    var fail = true;
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /plants/': (o) {
        if (fail) {
          return RawResponse(
            {'code': 'server_error', 'message': 'Plants down (test).'},
            500,
          );
        }
        return paginated([plantPayload()]);
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');

    expect(find.text('Plants unavailable'), findsOneWidget);
    expect(find.text('Plants down (test).'), findsOneWidget);
    expect(find.byKey(const Key('plantTile1')), findsNothing);

    fail = false;
    await tester.tap(find.text('Retry'));
    await pumpFrames(tester);

    expect(find.text('Plants unavailable'), findsNothing);
    expect(find.byKey(const Key('plantTile1')), findsOneWidget);
  });

  testWidgets('plant detail shows materials, capacity provenance and '
      'history', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'administrator'),
      'GET /plants/': (o) => paginated([plantPayload()]),
      'GET /plants/1/': (o) => plantPayload(),
      'GET /plants/1/capacity-snapshots/': (o) => paginated([
        {
          'id': 3,
          'snapshot_date': '2026-11-14',
          'available_kg': '400.00',
          'total_kg': '1000.00',
          'provenance': 'measured',
          'note': 'morning scale reading',
          'recorded_by_name': 'Plant Manager',
          'created_at': '2026-11-14T07:00:00+00:00',
        },
        {
          'id': 2,
          'snapshot_date': '2026-11-13',
          'available_kg': '650.00',
          'total_kg': '1000.00',
          'provenance': 'user_entered',
          'note': '',
          'recorded_by_name': 'Plant Manager',
          'created_at': '2026-11-13T18:00:00+00:00',
        },
      ]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');
    await tester.tap(find.byKey(const Key('plantTile1')));
    await pumpFrames(tester);

    expect(find.byKey(const Key('plantName')), findsOneWidget);
    expect(find.text('Lagos Pyrolysis Co'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('statusChip')),
        matching: find.text('active'),
      ),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('plantCoordinates')),
      findsOneWidget,
    );
    expect(
      find.textContaining('6.5244, 3.3792'),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('receivingConstraints')),
      findsOneWidget,
    );
    // Explicit material decisions as served (accept + reject) live
    // below the fold in the lazy list.
    await reveal(tester, find.byKey(const Key('material_pet')));
    expect(find.byKey(const Key('material_pet')), findsOneWidget);
    expect(find.text('PET -- accepts'), findsOneWidget);
    expect(find.text('clear bottles only'), findsOneWidget);
    expect(find.byKey(const Key('material_hdpe')), findsOneWidget);
    expect(find.text('HDPE -- rejects'), findsOneWidget);
    expect(find.text('no rigid HDPE'), findsOneWidget);
    // Admin capacity controls + latest capacity with provenance.
    await reveal(tester, find.byKey(const Key('recordCapacityButton')));
    expect(find.byKey(const Key('recordCapacityButton')), findsOneWidget);
    expect(find.byKey(const Key('editPlantButton')), findsOneWidget);
    expect(find.byKey(const Key('latestCapacity')), findsOneWidget);
    expect(
      find.text('400 kg available (measured)'),
      findsOneWidget,
    );
    expect(
      find.text('Snapshot 2026-11-14 · provenance: measured'),
      findsOneWidget,
    );
    // History rows (newest first, as served).
    await reveal(tester, find.byKey(const Key('snapshot_2026-11-14_3')));
    expect(find.byKey(const Key('snapshot_2026-11-14_3')), findsOneWidget);
    await reveal(tester, find.byKey(const Key('snapshot_2026-11-13_2')));
    expect(find.byKey(const Key('snapshot_2026-11-13_2')), findsOneWidget);
  });

  testWidgets('recommend submits the chosen query and renders served '
      'reasons, exclusions and FAISS note', (tester) async {
    await seedSession();
    var recommendCalls = 0;
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /plants/': (o) => paginated([plantPayload()]),
      'GET /waste-categories/': (o) => paginated([
        categoryPayload(1, 'pet', 'PET'),
        categoryPayload(2, 'hdpe', 'HDPE'),
      ]),
      'GET /plants/recommend/': (o) {
        recommendCalls++;
        expect(o.queryParameters['material'], 'pet');
        expect(o.queryParameters['latitude'], '51.5074');
        expect(o.queryParameters['longitude'], '-0.1278');
        // double.toString() of the entered "10".
        expect(o.queryParameters['weight_kg'], '10.0');
        return recommendPayload();
      },
    });

    await tester.pumpWidget(buildApp(location: FakeLocation()));
    await pumpFrames(tester);
    await open(tester, 'Plants');
    await tester.tap(find.byKey(const Key('recommendAction')));
    await pumpFrames(tester);

    // Choose the material from the served category list.
    await show(tester, find.byKey(const Key('materialField')));
    await tester.tap(find.byKey(const Key('materialField')));
    await pumpFrames(tester);
    await tester.tap(find.text('PET'));
    await pumpFrames(tester);

    // Capture an origin (provenance: GPS fix from the service).
    await show(tester, find.byKey(const Key('captureOrigin')));
    await tester.tap(find.byKey(const Key('captureOrigin')));
    await pumpFrames(tester);
    expect(find.byKey(const Key('capturedOrigin')), findsOneWidget);

    await show(tester, find.byKey(const Key('weightField')));
    await tester.enterText(
      find.byKey(const Key('weightField')),
      '10',
    );
    await show(tester, find.byKey(const Key('recommendSubmit')));
    await tester.tap(find.byKey(const Key('recommendSubmit')));
    await pumpFrames(tester);

    expect(recommendCalls, 1);
    // The results section sits below the form in the lazy list.
    await reveal(tester, find.byKey(const Key('methodLabel')));
    // Honest method + FAISS metadata served by the API (the keys sit
    // ON the Text widgets, so match the text directly).
    expect(
      find.textContaining('rules-filter-ranker-v1'),
      findsOneWidget,
    );
    expect(
      find.textContaining('FAISS used: false'),
      findsOneWidget,
    );
    expect(
      find.textContaining('distance (haversine) ascending'),
      findsOneWidget,
    );
    // Ranked result rendered with its reasons + served capacity.
    await reveal(tester, find.byKey(const Key('recommended_1')));
    expect(find.byKey(const Key('recommended_1')), findsOneWidget);
    expect(find.text('Near Plant'), findsOneWidget);
    expect(find.byKey(const Key('distance_1')), findsOneWidget);
    expect(find.text('1.5 km'), findsOneWidget);
    expect(
      find.byKey(const Key('capacity_1')),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('reason_1_material_accepted')),
      findsOneWidget,
    );
    expect(
      find.text("• Plant explicitly accepts 'pet'."),
      findsOneWidget,
    );
    // Excluded plants with their exact served reasons.
    await reveal(tester, find.byKey(const Key('excludedHeader')));
    expect(find.byKey(const Key('excludedHeader')), findsOneWidget);
    expect(find.byKey(const Key('excluded_2')), findsOneWidget);
    await reveal(tester, find.byKey(const Key('excluded_3')));
    expect(find.byKey(const Key('excluded_3')), findsOneWidget);
    expect(
      find.text(
        '• Plant operating status is \'closed\', not \'active\'.',
      ),
      findsOneWidget,
    );
    expect(
      find.text("• Plant explicitly rejects 'pet'. (no rigid HDPE)"),
      findsOneWidget,
    );
  });

  testWidgets('admin create form posts the profile payload', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'administrator'),
      'GET /plants/': (o) => paginated(const []),
      'GET /waste-categories/': (o) => paginated([
        categoryPayload(1, 'pet', 'PET'),
      ]),
      'POST /plants/': (o) {
        final body = decodeJsonBody(o);
        expect(body['name'], 'New Pyro Plant');
        expect(body['latitude'], '6.900000');
        expect(body['longitude'], '3.700000');
        expect(body['operating_status'], 'active');
        expect(body['daily_capacity_kg'], '250.00');
        expect(body['receiving_constraints'], 'Weekdays only.');
        return plantPayload(id: 9, name: 'New Pyro Plant');
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Plants');
    // Empty list still offers the admin create action.
    expect(find.byKey(const Key('newPlantFab')), findsOneWidget);
    await tester.tap(find.byKey(const Key('newPlantFab')));
    await pumpFrames(tester);

    await tester.enterText(
      find.byKey(const Key('plantNameField')),
      'New Pyro Plant',
    );
    await tester.enterText(
      find.byKey(const Key('plantLatField')),
      '6.900000',
    );
    await tester.enterText(
      find.byKey(const Key('plantLonField')),
      '3.700000',
    );
    await show(tester, find.byKey(const Key('plantCapacityField')));
    await tester.enterText(
      find.byKey(const Key('plantCapacityField')),
      '250.00',
    );
    await show(tester, find.byKey(const Key('plantConstraintsField')));
    await tester.enterText(
      find.byKey(const Key('plantConstraintsField')),
      'Weekdays only.',
    );
    await show(tester, find.byKey(const Key('submitPlant')));
    await tester.tap(find.byKey(const Key('submitPlant')));
    await pumpFrames(tester);

    expect(adapter.count('POST /plants/'), 1);
    expect(find.text('Plant created.'), findsOneWidget);
    // Popped back to the (invalidated + refetched) list.
    expect(find.text('No plants are registered yet.'), findsOneWidget);
  });
}
