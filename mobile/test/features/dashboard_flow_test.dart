import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// Phase 7 dashboard flows: loading -> real API numbers, empty state,
/// error + retry, and trend-window switching. Every assertion checks
/// values the fake backend actually served -- the widget must render
/// whatever the API returns and invent nothing of its own.

/// Fake adapter that can hold `/analytics/` responses until the test
/// releases them -- used to observe the real loading state.
class GatedAdapter extends FakeAdapter {
  GatedAdapter(super.routes);

  bool hold = false;
  final Completer<void> gate = Completer<void>();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (hold && options.path.contains('/analytics/')) {
      await gate.future;
    }
    return super.fetch(options, requestStream, cancelFuture);
  }
}

void main() {
  late InMemoryTokenStorage storage;
  late GatedAdapter adapter;

  Widget buildApp() {
    final client = ApiClient(
      baseUrl: 'http://pyrox.test/api/v1',
      storage: storage,
      adapter: adapter,
    );
    return ProviderScope(
      overrides: [
        tokenStorageProvider.overrideWithValue(storage),
        apiClientProvider.overrideWithValue(client),
      ],
      child: const PyroxApp(),
    );
  }

  Future<void> pumpFrames(WidgetTester tester, [int frames = 14]) async {
    for (var i = 0; i < frames; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  /// Scrolls the dashboard until [finder] is on screen (the ListView
  /// only builds what is near the viewport).
  Future<void> reveal(WidgetTester tester, Finder finder) async {
    for (var i = 0; i < 25 && finder.evaluate().isEmpty; i++) {
      await tester.drag(find.byType(ListView), const Offset(0, -300));
      await tester.pump(const Duration(milliseconds: 120));
    }
    expect(finder, findsOneWidget, reason: 'never scrolled into view');
  }

  /// Scrolls a [finder] on a short screen into view before tapping.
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

  Map<String, Object?> mePayload() => {
    'id': 1,
    'email': 'ada@example.com',
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'role': 'citizen',
    'phone': '',
    'privacy_consent': false,
  };

  /// Exactly the backend shape (apps/analytics/services.py), seeded
  /// with hand-checkable numbers: 3 reports (2.50 measured + 1.25
  /// entered), 3 classifications, 1 correction.
  Map<String, Object?> summaryPayload() => {
    'date_from': null,
    'date_to': null,
    'generated_at': '2026-11-13T15:39:41.548237+00:00',
    'reports': {
      'total': 3,
      'by_status': {
        'submitted': 1,
        'under_review': 1,
        'resolved': 1,
        'rejected': 0,
      },
      'by_category': [
        {'category': 'Films', 'count': 1},
        {'category': 'Plastic bottles', 'count': 2},
      ],
      'uncategorised': 1,
    },
    'weight': {
      'note':
          'scale_measured = measured; user_entered = self-reported '
          '(estimated); unknown provenance kept separate.',
      'total_reported_kg': 3.75,
      'reports_with_weight': 2,
      'by_source_kg': {
        'scale_measured': 2.5,
        'unknown': 0.0,
        'user_entered': 1.25,
      },
      'by_status_kg': {
        'rejected': 0.0,
        'resolved': 2.5,
        'submitted': 1.25,
        'under_review': 0.0,
      },
    },
    'classifications': {
      'total': 3,
      'by_predicted_category': {'plastic_bottle': 2, 'unknown': 1},
      'by_evidence_status': {'incomplete': 3},
      'unknown_count': 1,
      'needs_human_review_count': 2,
      'corrected_count': 1,
    },
    'corrections': {
      'total': 1,
      'by_corrected_category': {'plastic_bottle': 1},
    },
    'integrity': {
      'source': 'live ORM aggregation over persisted rows',
      'hardcoded_values': false,
    },
  };

  Map<String, Object?> emptySummaryPayload() => {
    'date_from': null,
    'date_to': null,
    'generated_at': '2026-11-13T15:39:41.548237+00:00',
    'reports': {
      'total': 0,
      'by_status': {
        'submitted': 0,
        'under_review': 0,
        'resolved': 0,
        'rejected': 0,
      },
      'by_category': <Map<String, Object?>>[],
      'uncategorised': 0,
    },
    'weight': {
      'note': 'measured vs self-reported kept separate.',
      'total_reported_kg': 0.0,
      'reports_with_weight': 0,
      'by_source_kg': {
        'scale_measured': 0.0,
        'unknown': 0.0,
        'user_entered': 0.0,
      },
      'by_status_kg': {
        'rejected': 0.0,
        'resolved': 0.0,
        'submitted': 0.0,
        'under_review': 0.0,
      },
    },
    'classifications': {
      'total': 0,
      'by_predicted_category': <String, Object?>{},
      'by_evidence_status': <String, Object?>{},
      'unknown_count': 0,
      'needs_human_review_count': 0,
      'corrected_count': 0,
    },
    'corrections': {
      'total': 0,
      'by_corrected_category': <String, Object?>{},
    },
    'integrity': {
      'source': 'live ORM aggregation over persisted rows',
      'hardcoded_values': false,
    },
  };

  /// Trends payload for [days] days ending 2026-11-13, with the whole
  /// count on the final day (2 reports / 1 classification).
  Map<String, Object?> trendsFor(int days) {
    final base = DateTime(2026, 11, 13);
    return {
      'days': days,
      'date_from': base.subtract(Duration(days: days - 1)).toIso8601String(),
      'date_to': '2026-11-13T00:00:00.000',
      'series': [
        for (var i = 0; i < days; i++)
          {
            'date': base
                .subtract(Duration(days: days - 1 - i))
                .toIso8601String(),
            'reports': i == days - 1 ? 2 : 0,
            'classifications': i == days - 1 ? 1 : 0,
          },
      ],
      'totals': {'reports': 2, 'classifications': 1},
      'integrity': {
        'source': 'live ORM aggregation over persisted rows',
        'hardcoded_values': false,
      },
    };
  }

  Map<String, Object?> emptyTrends() => {
    'days': 7,
    'date_from': '2026-11-07',
    'date_to': '2026-11-13',
    'series': [
      for (var i = 0; i < 7; i++)
        {
          'date': '2026-11-${(7 + i).toString().padLeft(2, '0')}',
          'reports': 0,
          'classifications': 0,
        },
    ],
    'totals': {'reports': 0, 'classifications': 0},
    'integrity': {
      'source': 'live ORM aggregation over persisted rows',
      'hardcoded_values': false,
    },
  };

  Future<void> seedSession() async {
    await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
  }

  /// Opens the dashboard from home.
  Future<void> openDashboard(WidgetTester tester) async {
    await show(tester, find.text('Statistics dashboard'));
    await tester.tap(find.text('Statistics dashboard'));
    await pumpFrames(tester);
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = GatedAdapter({});
  });

  testWidgets('loading state, then every figure comes from the API', (
    tester,
  ) async {
    await seedSession();
    adapter = GatedAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /analytics/summary/': (o) => summaryPayload(),
      'GET /analytics/trends/': (o) => trendsFor(7),
    })..hold = true;

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await openDashboard(tester);

    // Real loading state while analytics requests are in flight.
    expect(find.text('Loading statistics…'), findsOneWidget);

    adapter.hold = false;
    adapter.gate.complete();
    await pumpFrames(tester);

    // Counts exactly as served by the backend.
    expect(
      find.descendant(
        of: find.byKey(const Key('statReports')),
        matching: find.text('3'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byKey(const Key('statClassifications')),
        matching: find.text('3'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byKey(const Key('statCorrections')),
        matching: find.text('1'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byKey(const Key('statReview')),
        matching: find.text('2'),
      ),
      findsOneWidget,
    );

    // Weight provenance stays separated and formatted from real sums.
    await reveal(tester, find.byKey(const Key('weightTotal')));
    expect(find.text('3.75 kg total'), findsOneWidget);
    expect(find.text('Scale measured (measured)'), findsOneWidget);
    expect(find.text('2.50 kg'), findsOneWidget);
    expect(find.text('Entered by reporter (self-reported)'), findsOneWidget);
    expect(find.text('1.25 kg'), findsOneWidget);

    // Status breakdown humanised from real keys (bar keys are raw).
    await reveal(tester, find.text('Under review'));
    expect(find.byKey(const Key('bar_resolved_1')), findsOneWidget);
    await reveal(tester, find.text('Plastic bottles'));
    expect(find.byKey(const Key('bar_Plastic bottles_2')), findsOneWidget);

    // Classification breakdown bars carry the served counts.
    await reveal(
      tester,
      find.byKey(const Key('clsbar_plastic_bottle_2')),
    );

    // Chart legend totals match the API totals field.
    await reveal(tester, find.text('Reports (2)'));
    expect(find.text('Classifications (1)'), findsOneWidget);

    // Integrity footer states provenance honestly.
    await reveal(tester, find.byKey(const Key('integrityFooter')));
    expect(find.textContaining('no hardcoded values'), findsOneWidget);

    // Both endpoints were actually requested.
    expect(adapter.count('GET /analytics/summary/'), 1);
    expect(adapter.count('GET /analytics/trends/'), 1);
  });

  testWidgets('switching the trend window requests that exact window', (
    tester,
  ) async {
    await seedSession();
    adapter = GatedAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /analytics/summary/': (o) => summaryPayload(),
      'GET /analytics/trends/': (o) =>
          trendsFor(int.parse(o.queryParameters['days']!)),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await openDashboard(tester);
    expect(adapter.count('GET /analytics/trends/'), 1);

    await reveal(tester, find.text('30d'));
    await tester.tap(find.text('30d'));
    await pumpFrames(tester);

    expect(adapter.count('GET /analytics/trends/'), 2);
    final last = adapter.requests.lastWhere(
      (r) => r.path.contains('/analytics/trends/'),
    );
    expect(last.queryParameters['days'], '30');
    // The window totals shown are whatever that call returned.
    await reveal(tester, find.text('Reports (2)'));
    expect(find.text('Classifications (1)'), findsOneWidget);
  });

  testWidgets('empty database shows the honest empty state, no fake bars', (
    tester,
  ) async {
    await seedSession();
    adapter = GatedAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /analytics/summary/': (o) => emptySummaryPayload(),
      'GET /analytics/trends/': (o) => emptyTrends(),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await openDashboard(tester);

    expect(
      find.textContaining('No reports or classifications yet'),
      findsOneWidget,
    );
    expect(find.text('Report waste'), findsOneWidget);
    // No stat numbers are rendered next to the empty state.
    expect(find.byKey(const Key('statReports')), findsNothing);
    expect(find.text('No activity in the last 7 days.'), findsNothing);
  });

  testWidgets('error state is shown and Retry recovers with fresh data', (
    tester,
  ) async {
    await seedSession();
    var failSummary = true;
    var summaryCalls = 0;
    adapter = GatedAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /analytics/summary/': (o) {
        summaryCalls++;
        if (failSummary) {
          return RawResponse(
            {
              'code': 'server_error',
              'message': 'Analytics exploded (test).',
            },
            500,
          );
        }
        return summaryPayload();
      },
      'GET /analytics/trends/': (o) => trendsFor(7),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await openDashboard(tester);

    // The error state stays up even though riverpod auto-retries the
    // failed call in the background (hasError is preserved).
    expect(find.text('Statistics unavailable'), findsOneWidget);
    expect(find.text('Analytics exploded (test).'), findsOneWidget);
    expect(find.text('3.75 kg total'), findsNothing);
    expect(summaryCalls, greaterThanOrEqualTo(1));

    // Backend recovers -> user-driven Retry fetches fresh data.
    failSummary = false;
    final callsBeforeRetry = summaryCalls;
    await tester.tap(find.text('Retry'));
    await pumpFrames(tester);

    expect(find.text('Statistics unavailable'), findsNothing);
    expect(find.text('3.75 kg total'), findsOneWidget);
    expect(summaryCalls, greaterThan(callsBeforeRetry));
    await reveal(tester, find.text('Reports (2)'));
  });
}
