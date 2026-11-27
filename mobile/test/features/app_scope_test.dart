import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/app/router.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// D-025 app scope: the Flutter app serves citizen + collector only.
///
/// Two layers are covered here:
/// * the pure [appRedirect] role matrix (every guard, no pumping), and
/// * the home module map each role actually renders.
///
/// None of this is a security boundary -- the backend enforces the
/// same rules on every API call (dashboard/API Django tests).

void main() {
  group('appRedirect (role scope guards)', () {
    String? redirect({
      bool initialized = true,
      bool isAuthenticated = true,
      String role = 'citizen',
      required String location,
    }) => appRedirect(
      initialized: initialized,
      isAuthenticated: isAuthenticated,
      role: role,
      location: location,
    );

    test('session restore keeps everything on splash', () {
      expect(redirect(initialized: false, location: '/home'), '/splash');
      expect(redirect(initialized: false, location: '/login'), '/splash');
      expect(redirect(initialized: false, location: '/splash'), isNull);
    });

    test('signed-out users only reach the sign-in screens', () {
      expect(redirect(isAuthenticated: false, location: '/home'), '/login');
      expect(redirect(isAuthenticated: false, location: '/reports'), '/login');
      expect(redirect(isAuthenticated: false, location: '/splash'), '/login');
      expect(redirect(isAuthenticated: false, location: '/login'), isNull);
      expect(redirect(isAuthenticated: false, location: '/register'), isNull);
    });

    test('signed-in users never sit on sign-in or splash screens', () {
      expect(redirect(location: '/login'), '/home');
      expect(redirect(location: '/register'), '/home');
      expect(redirect(location: '/splash'), '/home');
    });

    test('citizens are blocked from collector-only screens', () {
      expect(redirect(location: '/routes'), '/home');
      expect(redirect(location: '/routes/5'), '/home');
      expect(redirect(location: '/reports/manage'), '/home');
    });

    test('every citizen flow stays reachable', () {
      const citizenFlows = [
        '/home',
        '/reports',
        '/reports/new',
        '/reports/7',
        '/collection',
        '/collection/new',
        '/collection/3',
        '/credits',
        '/dashboard',
        '/plants',
        '/plants/2',
        '/plants/recommend',
      ];
      for (final location in citizenFlows) {
        expect(redirect(location: location), isNull, reason: location);
      }
    });

    test('collectors are blocked from citizen-only screens', () {
      const blocked = [
        '/reports',
        '/reports/new',
        '/collection/new',
        '/credits',
        '/dashboard',
      ];
      for (final location in blocked) {
        expect(
          redirect(role: 'collector', location: location),
          '/home',
          reason: location,
        );
      }
    });

    test('every collector flow stays reachable', () {
      const collectorFlows = [
        '/home',
        '/collection',
        '/collection/3',
        '/routes',
        '/routes/5',
        '/reports/manage',
        '/reports/7',
        '/plants',
        '/plants/2',
        '/plants/recommend',
      ];
      for (final location in collectorFlows) {
        expect(
          redirect(role: 'collector', location: location),
          isNull,
          reason: location,
        );
      }
    });
  });

  group('home module map', () {
    late InMemoryTokenStorage storage;
    late FakeAdapter adapter;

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

    /// Scrolls [finder] into view (lazy grid rows below the fold).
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

    Map<String, Object?> mePayload({String role = 'citizen'}) => {
      'id': 1,
      'email': 'ada@example.com',
      'first_name': 'Ada',
      'last_name': 'Lovelace',
      'role': role,
      'phone': '',
      'privacy_consent': true,
    };

    setUp(() {
      storage = InMemoryTokenStorage();
      adapter = FakeAdapter({});
    });

    testWidgets('citizen home offers reporting modules and no routes or '
        'report review', (tester) async {
      await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
      adapter = FakeAdapter({'GET /me/': (o) => mePayload()});

      await tester.pumpWidget(buildApp());
      await pumpFrames(tester);

      // Promoted cards, then each secondary module (shown + labelled
      // together so the assertion runs while the tile is on screen).
      await show(tester, find.byKey(const Key('reportWasteEntry')));
      expect(find.byKey(const Key('reportWasteEntry')), findsOneWidget);
      expect(find.text('Report waste'), findsOneWidget);
      await show(tester, find.byKey(const Key('creditsEntry')));
      expect(find.byKey(const Key('creditsEntry')), findsOneWidget);
      expect(find.text('EcoCredits'), findsOneWidget);
      await show(tester, find.byKey(const Key('myReportsEntry')));
      expect(find.byKey(const Key('myReportsEntry')), findsOneWidget);
      expect(find.text('My reports'), findsOneWidget);
      await show(tester, find.byKey(const Key('collectionEntry')));
      expect(find.byKey(const Key('collectionEntry')), findsOneWidget);
      expect(find.text('Collection requests'), findsOneWidget);
      await show(tester, find.byKey(const Key('dashboardEntry')));
      expect(find.byKey(const Key('dashboardEntry')), findsOneWidget);
      expect(find.text('Statistics dashboard'), findsOneWidget);
      await show(tester, find.byKey(const Key('plantsEntry')));
      expect(find.byKey(const Key('plantsEntry')), findsOneWidget);
      expect(find.text('Plants'), findsOneWidget);

      // Absent: collector-only entries (D-025).
      expect(find.byKey(const Key('routesEntry')), findsNothing);
      expect(find.byKey(const Key('manageReportsEntry')), findsNothing);
      expect(find.text('Routes'), findsNothing);
      expect(find.text('Review reports'), findsNothing);
    });

    testWidgets('collector home offers collection, routes and report '
        'review -- no citizen modules', (tester) async {
      await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
      adapter = FakeAdapter({
        'GET /me/': (o) => mePayload(role: 'collector'),
      });

      await tester.pumpWidget(buildApp());
      await pumpFrames(tester);

      // Promoted collection + routes, then review + plants.
      await show(tester, find.byKey(const Key('collectionEntry')));
      expect(find.byKey(const Key('collectionEntry')), findsOneWidget);
      expect(find.text('Collection requests'), findsOneWidget);
      await show(tester, find.byKey(const Key('routesEntry')));
      expect(find.byKey(const Key('routesEntry')), findsOneWidget);
      expect(find.text('Routes'), findsOneWidget);
      await show(tester, find.byKey(const Key('manageReportsEntry')));
      expect(find.byKey(const Key('manageReportsEntry')), findsOneWidget);
      expect(find.text('Review reports'), findsOneWidget);
      await show(tester, find.byKey(const Key('plantsEntry')));
      expect(find.byKey(const Key('plantsEntry')), findsOneWidget);
      expect(find.text('Plants'), findsOneWidget);

      // Absent: citizen-only entries (D-025).
      expect(find.byKey(const Key('reportWasteEntry')), findsNothing);
      expect(find.byKey(const Key('myReportsEntry')), findsNothing);
      expect(find.byKey(const Key('dashboardEntry')), findsNothing);
      expect(find.byKey(const Key('creditsEntry')), findsNothing);
      expect(find.text('Report waste'), findsNothing);
      expect(find.text('My reports'), findsNothing);
      expect(find.text('Statistics dashboard'), findsNothing);
      expect(find.text('EcoCredits'), findsNothing);
    });
  });
}
