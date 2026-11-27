import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// Phase 10 EcoCredit flows: the screen renders exactly what the fake
/// backend served -- balance, ledger rows with their provenance
/// labels, and the explicit administrator-approved formula. No value
/// is computed or invented client-side.

void main() {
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

  Finder scrollContainer(WidgetTester tester) {
    final list = find.byType(ListView);
    if (list.evaluate().isNotEmpty) return list.first;
    final single = find.byType(SingleChildScrollView);
    if (single.evaluate().isNotEmpty) return single.first;
    throw StateError('No scroll container found on screen.');
  }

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

  Future<void> open(WidgetTester tester, String label) async {
    await show(tester, find.text(label));
    await tester.tap(find.text(label));
    await pumpFrames(tester);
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

  Map<String, Object?> accountPayload(String balance) => {
    'id': 5,
    'email': 'ada@example.com',
    'balance': balance,
    'updated_at': '2026-11-14T08:00:00+00:00',
  };

  Map<String, Object?> txPayload({
    int id = 1,
    String type = 'earn',
    String amount = '25.0000',
    String provenance = 'rule_derived',
    String? ruleName = 'Reported plastic credit v1',
    String note = '',
    String balanceAfter = '25.0000',
  }) => {
    'id': id,
    'transaction_type': type,
    'amount': amount,
    'provenance': provenance,
    'rule': 3,
    'rule_name': ruleName,
    'idempotency_key': 'rule-$id',
    'reference': '',
    'note': note,
    'balance_after': balanceAfter,
    'created_at': '2026-11-14T07:30:00+00:00',
  };

  Map<String, Object?> rulePayload({
    int id = 3,
    String name = 'Reported plastic credit',
    int version = 1,
    bool active = true,
    String factor = '2.5000',
  }) => {
    'id': id,
    'name': name,
    'version': version,
    'formula_id': 'factor_x_quantity_v1',
    'formula': 'credits = factor * quantity_kg',
    'factor': factor,
    'quantity_unit': 'kg',
    'scope_category': null,
    'description': '',
    'is_active': active,
    'approved_by_email': active ? 'admin@example.com' : null,
    'approved_at': active ? '2026-11-13T10:00:00+00:00' : null,
    'created_at': '2026-11-12T10:00:00+00:00',
  };

  Map<String, Object?> paginated(List<Map<String, Object?>> rows) => {
    'count': rows.length,
    'next': null,
    'previous': null,
    'results': rows,
  };

  Future<void> seedSession() async {
    await storage.saveTokens(access: 'access-1', refresh: 'refresh-1');
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = FakeAdapter({});
  });

  testWidgets('credits screen serves balance, ledger provenance and '
      'explicit formula', (tester) async {
    // Tall viewport so every section (balance, rules, ledger) is
    // built at once and can be asserted together.
    await tester.binding.setSurfaceSize(const Size(900, 1600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /credits/account/': (o) => accountPayload('25.0000'),
      'GET /credits/transactions/': (o) => paginated([
        txPayload(),
        txPayload(
          id: 2,
          type: 'revoke',
          amount: '-5.0000',
          provenance: 'manual_admin',
          ruleName: null,
          note: 'campaign correction',
          balanceAfter: '20.0000',
        ),
      ]),
      'GET /credits/rules/': (o) => paginated([
        rulePayload(),
        rulePayload(id: 4, version: 2, active: false, factor: '3.0000'),
      ]),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'EcoCredits');

    // Balance comes from the served account, never computed.
    expect(find.byKey(const Key('creditBalance')), findsOneWidget);
    expect(find.text('25.0000 credits'), findsOneWidget);

    // Ledger rows show served amounts + provenance labels.
    expect(find.byKey(const Key('creditTx1')), findsOneWidget);
    expect(find.text('Earned: 25.0000'), findsOneWidget);
    expect(find.textContaining('Rule-derived'), findsWidgets);
    expect(find.textContaining('Rule: Reported plastic credit v1'),
        findsOneWidget);
    expect(find.text('Revoked: -5.0000'), findsOneWidget);
    expect(find.textContaining('Manual (administrator)'), findsOneWidget);
    expect(find.textContaining('Balance after: 20.0000'), findsOneWidget);

    // Formula section: explicit formula + approval state.
    expect(find.text('Credit formula'), findsOneWidget);
    expect(
      find.textContaining('credits = factor * quantity_kg'),
      findsWidgets,
    );
    expect(find.byKey(const Key('creditRule3')), findsOneWidget);
    expect(
      find.textContaining('Reported plastic credit v1 — Active (approved)'),
      findsOneWidget,
    );
    expect(
      find.textContaining('Reported plastic credit v2 — Pending approval'),
      findsOneWidget,
    );
    expect(
      find.textContaining('no universal credit value is used'),
      findsOneWidget,
    );
  });

  testWidgets('empty ledger shows the honest empty state', (tester) async {
    await tester.binding.setSurfaceSize(const Size(900, 1400));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /credits/account/': (o) => accountPayload('0.0000'),
      'GET /credits/transactions/': (o) => paginated(const []),
      'GET /credits/rules/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'EcoCredits');

    expect(find.text('0.0000 credits'), findsOneWidget);
    expect(find.text('No credit transactions yet.'), findsOneWidget);
    expect(find.text('No credit rules are configured yet.'), findsOneWidget);
  });

  testWidgets('error state offers Retry and recovers', (tester) async {
    await seedSession();
    var failing = true;
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /credits/account/': (o) {
        if (failing) {
          return RawResponse(
            {'code': 'server_error', 'message': 'boom'},
            500,
          );
        }
        return accountPayload('7.5000');
      },
      'GET /credits/transactions/': (o) => paginated(const []),
      'GET /credits/rules/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    await open(tester, 'EcoCredits');

    expect(find.text('Credits unavailable'), findsOneWidget);
    expect(find.text('boom'), findsOneWidget);

    failing = false;
    await tester.tap(find.text('Retry'));
    await pumpFrames(tester, 20);

    expect(find.text('Credits unavailable'), findsNothing);
    expect(find.text('7.5000 credits'), findsOneWidget);
  });

  testWidgets('home entry navigates to the credits route', (tester) async {
    await seedSession();
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(),
      'GET /credits/account/': (o) => accountPayload('0.0000'),
      'GET /credits/transactions/': (o) => paginated(const []),
      'GET /credits/rules/': (o) => paginated(const []),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    expect(find.byKey(const Key('creditsEntry')), findsOneWidget);
    await open(tester, 'EcoCredits');
    expect(find.text('EcoCredits'), findsWidgets);
    expect(find.text('0.0000 credits'), findsOneWidget);
    expect(adapter.count('GET /credits/account/'), greaterThanOrEqualTo(1));
  });
}
