import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/location/location_service.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// Phase 8 collection + route flows: every screen renders exactly what
/// the fake backend served (states, priorities, distances, violations,
/// assumptions, audit orders) and every write action posts the payload
/// the repository promises. Since D-025 the app is citizen + collector
/// only: routes are read-only here (planning/assignment live in the
/// dashboard) and role gating in the UI is still cosmetic -- the
/// backend enforces the real rules (covered by the Django test suite).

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
          accuracyMeters: 12.5,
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

  /// Shows [finder] by scrolling it into view, then waits for the
  /// scroll to settle (same pattern as the dashboard/report tests).
  Future<void> show(WidgetTester tester, Finder finder) async {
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

  /// Scrolls the detail ListView until [finder] is built (the ListView
  /// only builds what is near the viewport), trying down then up. The
  /// drag starts below the route map so FlutterMap's own pan gesture
  /// does not swallow it.
  Future<void> reveal(WidgetTester tester, Finder finder) async {
    for (var pass = 0; pass < 2 && finder.evaluate().isEmpty; pass++) {
      final delta = pass == 0 ? const Offset(0, -300) : const Offset(0, 300);
      for (var i = 0; i < 25 && finder.evaluate().isEmpty; i++) {
        final rect = tester.getRect(find.byType(ListView));
        await tester.dragFrom(Offset(rect.center.dx, rect.bottom - 40), delta);
        await tester.pump(const Duration(milliseconds: 80));
      }
    }
    expect(finder.evaluate(), isNotEmpty, reason: 'never scrolled into view');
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

  /// Exactly the shape of `CollectionRequestSerializer`.
  Map<String, Object?> requestPayload({
    int id = 11,
    String status = 'requested',
    String priority = 'high',
    String note = 'Two bags behind the market gate',
    bool hasLocation = true,
    Map<String, Object?>? collector,
  }) => {
    'id': id,
    'requested_by': 1,
    'note': note,
    'priority': priority,
    'status': status,
    'location_consent': hasLocation,
    'latitude': hasLocation ? 6.5244 : null,
    'longitude': hasLocation ? 3.3792 : null,
    'location_accuracy_m': 12.5,
    'earliest_at': null,
    'latest_at': null,
    'estimated_weight_kg': 12.5,
    'estimated_weight_provenance': 'user_entered_estimate',
    'batch': null,
    'has_location': hasLocation,
    'routable': hasLocation && (status == 'scheduled' || status == 'assigned'),
    'active_collector': collector,
    'created_at': '2026-11-13T09:00:00+00:00',
    'updated_at': '2026-11-13T09:00:00+00:00',
  };

  /// Exactly the shape of `RouteSerializer`; `order` is the stop
  /// sequence of request ids (an override reorders it and appends the
  /// immutable audit entry).
  Map<String, Object?> routePayload({
    List<int> order = const [11, 12],
    bool feasible = false,
    bool hasLocation = true,
  }) {
    Map<String, Object?> stop(int sequence, int requestId) => {
      'id': sequence,
      'request': requestId,
      'request_details': requestPayload(
        id: requestId,
        status: 'scheduled',
        hasLocation: hasLocation,
      ),
      'sequence': sequence,
      'distance_from_previous_m': sequence == 1 ? null : 111.2,
      'arrival_offset_s': sequence == 1 ? 0 : 14,
      'window_ok': true,
    };

    const before = [11, 12];
    final reordered = order.join(',') != '11,12';
    return {
      'id': 5,
      'collector': 4,
      'collector_name': 'Col Lect',
      'vehicle': 9,
      'vehicle_plate': 'PYR-01',
      'service_date': '2026-12-01',
      'solver': 'nearest-neighbour-haversine-v1',
      'status': 'planned',
      'total_distance_m': 222.4,
      'travel_time_s': 27,
      'service_time_s': 600,
      'feasible': feasible,
      'violations': feasible
          ? <Map<String, Object?>>[]
          : <Map<String, Object?>>[
              {
                'type': 'capacity',
                'request_id': null,
                'detail':
                    'Estimated payload 25.0 kg exceeds vehicle PYR-01 '
                    'capacity 10.00 kg (user-entered estimates, '
                    '2/2 stops estimated).',
              },
            ],
      'assumptions': {
        'solver': 'nearest-neighbour-haversine-v1',
        'label':
            'Conventional nearest-neighbour heuristic over haversine '
            'distances (baseline -- NOT GNN/DRL optimisation).',
        'distance_metric': 'haversine (great-circle, spherical earth)',
        'origin': {
          'latitude': 6.5244,
          'longitude': 3.3792,
          'source': 'seed stop request #11 (no depot configured)',
        },
        'speed_kmh': 30.0,
        'service_seconds_per_stop': 300,
        'start_hour': 8,
        'service_date': '2026-12-01',
        'vehicle_capacity_kg': '10.00',
        'capacity_basis': 'user_entered_estimates',
        'stops': order.length,
        'stops_without_estimate': 0,
        'assumption_note':
            'Distances/times are rule-derived from the recorded '
            'assumptions above; capacity uses user-entered estimates '
            'and is not a measurement.',
      },
      'stops': [for (var i = 0; i < order.length; i++) stop(i + 1, order[i])],
      'audit_events': [
        if (reordered)
          {
            'id': 1,
            'actor': 1,
            'actor_name': 'Plant Manager',
            'action': 'manual_reorder',
            'before': {
              'stops': [
                for (var i = 0; i < before.length; i++)
                  {'sequence': i + 1, 'request_id': before[i]},
              ],
            },
            'after': {
              'stops': [
                for (var i = 0; i < order.length; i++)
                  {'sequence': i + 1, 'request_id': order[i]},
              ],
            },
            'note': 'manual reorder from app',
            'created_at': '2026-11-13T10:00:00+00:00',
          },
      ],
      'created_at': '2026-11-13T09:30:00+00:00',
      'updated_at': '2026-11-13T10:00:00+00:00',
    };
  }

  Map<String, Object?> paginated(List<Map<String, Object?>> rows) => {
    'count': rows.length,
    'next': null,
    'previous': null,
    'results': rows,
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

  testWidgets('citizen collection list renders exactly what the API '
      'returns', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) => paginated([
        requestPayload(),
        requestPayload(
          id: 12,
          status: 'scheduled',
          priority: 'low',
          note: 'Loose film rolls',
          hasLocation: false,
          collector: {'id': 4, 'name': 'Col Lect'},
        ),
      ]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Collection requests');

    expect(find.byKey(const Key('requestTile11')), findsOneWidget);
    expect(find.byKey(const Key('requestTile12')), findsOneWidget);
    // Served fields only: status/priority/estimate as the API gave them.
    expect(find.text('Status: requested'), findsOneWidget);
    expect(find.text('Status: scheduled · Col Lect'), findsOneWidget);
    expect(find.text('high'), findsOneWidget);
    expect(
      find.textContaining('12.5 kg (self-reported estimate)'),
      findsNWidgets(2),
    );
    // No location -> the tile uses the outline pin, and the list
    // invents no coordinates anywhere.
    expect(find.textContaining('6.5244'), findsNothing);
    // Citizens get the create FAB; the backend scopes the rows.
    expect(find.byKey(const Key('newRequestFab')), findsOneWidget);
  });

  testWidgets('empty collection list shows the honest empty state', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Collection requests');

    expect(find.textContaining('No collection requests yet'), findsOneWidget);
    expect(find.byKey(const Key('requestTile11')), findsNothing);
  });

  testWidgets('collection list error state + Retry recovers with fresh '
      'rows', (tester) async {
    await seedSession();
    var fail = true;
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) {
        if (fail) {
          return RawResponse({
            'code': 'server_error',
            'message': 'Collection down (test).',
          }, 500);
        }
        return paginated([requestPayload()]);
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Collection requests');

    expect(find.text('Requests unavailable'), findsOneWidget);
    expect(find.text('Collection down (test).'), findsOneWidget);
    expect(find.byKey(const Key('requestTile11')), findsNothing);

    fail = false;
    await tester.tap(find.text('Retry'));
    await pumpFrames(tester);

    expect(find.text('Requests unavailable'), findsNothing);
    expect(find.byKey(const Key('requestTile11')), findsOneWidget);
  });

  testWidgets('consented form submit sends the captured coordinates '
      'with location_consent true', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) => paginated([requestPayload()]),
      'POST /collection-requests/': (o) {
        final body = decodeJsonBody(o);
        expect(body['location_consent'], true);
        expect(body['latitude'], 51.5074);
        expect(body['longitude'], -0.1278);
        expect(body['location_accuracy_m'], 12.5);
        expect(body['note'], 'Two bags by the market gate');
        return requestPayload();
      },
    });

    await tester.pumpWidget(buildApp(location: FakeLocation()));
    await pumpFrames(tester);
    await open(tester, 'Collection requests');
    await tester.tap(find.byKey(const Key('newRequestFab')));
    await pumpFrames(tester);

    await tester.enterText(
      find.byType(TextFormField).first,
      'Two bags by the market gate',
    );
    await show(tester, find.byType(Switch));
    await tester.tap(find.byType(Switch));
    await tester.pump(const Duration(milliseconds: 100));
    expect(
      find.byKey(const Key('chooseCollectionLocationOnMap')),
      findsOneWidget,
    );
    await show(tester, find.text('Capture current location'));
    await tester.tap(find.text('Capture current location'));
    await pumpFrames(tester);
    expect(find.byKey(const Key('capturedLocation')), findsOneWidget);
    expect(find.textContaining('51.5074'), findsOneWidget);

    await show(tester, find.byKey(const Key('submitRequest')));
    await tester.tap(find.byKey(const Key('submitRequest')));
    await pumpFrames(tester);

    expect(find.text('Collection request submitted.'), findsOneWidget);
    expect(adapter.count('POST /collection-requests/'), 1);
    // Popped back to the list, which was invalidated + refetched.
    expect(find.byKey(const Key('requestTile11')), findsOneWidget);
  });

  testWidgets('without consent the submit carries no coordinates', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) => paginated(const []),
      'POST /collection-requests/': (o) {
        final body = decodeJsonBody(o);
        expect(body['location_consent'], false);
        expect(body.containsKey('latitude'), isFalse);
        expect(body.containsKey('longitude'), isFalse);
        return requestPayload();
      },
    });

    await tester.pumpWidget(buildApp(location: FakeLocation()));
    await pumpFrames(tester);
    await open(tester, 'Collection requests');
    await tester.tap(find.byKey(const Key('newRequestFab')));
    await pumpFrames(tester);

    await tester.enterText(
      find.byType(TextFormField).first,
      'No GPS for this one',
    );
    await show(tester, find.byKey(const Key('submitRequest')));
    await tester.tap(find.byKey(const Key('submitRequest')));
    await pumpFrames(tester);

    expect(find.text('Collection request submitted.'), findsOneWidget);
    expect(adapter.count('POST /collection-requests/'), 1);
  });

  testWidgets('owner transition flow posts the target and the citizen '
      'UI hides dispatcher actions', (tester) async {
    await seedSession();
    var status = 'requested';
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /collection-requests/': (o) =>
          paginated([requestPayload(status: status)]),
      'GET /collection-requests/11/': (o) => requestPayload(status: status),
      'GET /collection-requests/11/events/': (o) => paginated([
        {
          'id': 1,
          'from_status': null,
          'to_status': 'requested',
          'actor_name': 'Ada Lovelace',
          'note': 'request created',
          'created_at': '2026-11-13T09:00:00+00:00',
        },
      ]),
      'POST /collection-requests/11/transition/': (o) {
        final body = decodeJsonBody(o);
        expect(body['to_status'], 'cancelled');
        status = 'cancelled';
        return requestPayload(status: 'cancelled');
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Collection requests');
    await tester.tap(find.byKey(const Key('requestTile11')));
    await pumpFrames(tester);

    // Owner + requested -> only the cancel action is offered, and no
    // dispatcher-only assign card exists for a citizen.
    expect(find.byKey(const Key('statusChip')), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('statusChip')),
        matching: find.text('requested'),
      ),
      findsOneWidget,
    );
    expect(find.byKey(const Key('transition_cancelled')), findsOneWidget);
    expect(find.text('Assign collector'), findsNothing);
    // Immutable timeline as served.
    expect(find.text('Created as requested'), findsOneWidget);
    expect(find.textContaining('Ada Lovelace'), findsOneWidget);

    await show(tester, find.byKey(const Key('transition_cancelled')));
    await tester.tap(find.byKey(const Key('transition_cancelled')));
    await pumpFrames(tester);

    expect(adapter.count('POST /collection-requests/11/transition/'), 1);
    expect(find.text('Status -> cancelled.'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('statusChip')),
        matching: find.text('cancelled'),
      ),
      findsOneWidget,
    );
    // Terminal state -> no further actions are offered.
    expect(find.byKey(const Key('transition_cancelled')), findsNothing);
  });

  testWidgets('collector routes list is read-only -- no plan action', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'collector'),
      'GET /routes/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Routes');

    // Honest empty state; planning is a dashboard action (D-025), so
    // the app never offers a plan control.
    expect(find.textContaining('No routes planned yet'), findsOneWidget);
    expect(find.byKey(const Key('planRouteFab')), findsNothing);
  });

  testWidgets('route detail shows served assumptions, violations and '
      'stops read-only (no override controls)', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'collector'),
      'GET /routes/': (o) => paginated([routePayload()]),
      'GET /routes/5/': (o) => routePayload(),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Routes');
    await tester.tap(find.byKey(const Key('routeTile5')));
    await pumpFrames(tester);

    // Served geometry + honest violation (no invented feasibility).
    expect(find.byKey(const Key('routeMap')), findsOneWidget);
    expect(find.text('2/2 stops mapped'), findsOneWidget);
    // The map is real OSM; the line between stops is explicitly not a
    // road route because the backend stores no road geometry.
    expect(find.textContaining('not a road route'), findsOneWidget);
    expect(find.byKey(const Key('routeOriginNote')), findsOneWidget);
    expect(find.byKey(const Key('feasibilityLabel')), findsOneWidget);
    expect(find.text('Constraint violations found'), findsOneWidget);
    expect(find.byKey(const Key('violation_capacity')), findsOneWidget);
    expect(find.textContaining('not a measurement'), findsNothing);
    // Stats sit below the real map; scroll them into view.
    await reveal(tester, find.text('0.2 km'));
    expect(find.text('0.2 km'), findsOneWidget);
    expect(find.text('10 min'), findsOneWidget);
    // Assumptions card + stops live below the fold in the lazy list.
    await reveal(tester, find.byKey(const Key('solverLabel')));
    // The baseline is labelled honestly, straight from assumptions.
    expect(find.textContaining('NOT GNN/DRL'), findsOneWidget);
    expect(
      find.text('haversine (great-circle, spherical earth)'),
      findsOneWidget,
    );
    expect(find.text('user_entered_estimates'), findsOneWidget);
    // Stops served in sequence with rule-derived arrivals.
    await reveal(tester, find.byKey(const Key('stop1')));
    await reveal(tester, find.byKey(const Key('stop2')));
    expect(find.textContaining('Arrival ~08:00'), findsNWidgets(2));
    expect(find.textContaining('0.11 km from previous'), findsOneWidget);
    // No override was ever made, so no audit entries exist...
    expect(find.text('Override audit trail'), findsNothing);
    // ...and the app offers no reorder controls at all (D-025:
    // reordering happens in the web dashboard).
    expect(find.byKey(const Key('toggleReorder')), findsNothing);
    expect(find.byKey(const Key('up_11')), findsNothing);
    expect(find.byKey(const Key('down_11')), findsNothing);
    expect(find.byKey(const Key('saveOrder')), findsNothing);
    expect(adapter.count('POST /routes/5/override/'), 0);
  });

  testWidgets('route map says so honestly when stops have no coordinates', (
    tester,
  ) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'collector'),
      'GET /routes/': (o) => paginated([routePayload(hasLocation: false)]),
      'GET /routes/5/': (o) => routePayload(hasLocation: false),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'Routes');
    await tester.tap(find.byKey(const Key('routeTile5')));
    await pumpFrames(tester);

    // The map slot still exists, but it reports the missing data
    // instead of drawing invented points.
    expect(find.byKey(const Key('routeMap')), findsOneWidget);
    expect(find.text('No stop coordinates to map'), findsOneWidget);
    expect(
      find.textContaining('No stop coordinates are stored'),
      findsOneWidget,
    );
    expect(find.textContaining('not a road route'), findsNothing);
  });
}
