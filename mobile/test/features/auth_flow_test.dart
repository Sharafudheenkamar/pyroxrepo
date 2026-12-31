import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/app/app.dart';
import 'package:pyrox/core/api/api_client.dart';
import 'package:pyrox/core/storage/token_storage.dart';

import '../helpers/fake_adapter.dart';

/// End-to-end widget flows: real AuthController + AuthRepository +
/// ApiClient against a canned backend (no network, no fake UI data).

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

  /// Pumps a bounded number of frames (spinners animate forever, so
  /// pumpAndSettle cannot be used while they are on screen).
  Future<void> pumpFrames(WidgetTester tester, [int frames = 40]) async {
    for (var i = 0; i < frames; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Map<String, Object?> mePayload({
    int id = 1,
    String email = 'ada@example.com',
    String firstName = 'Ada',
    String lastName = 'Lovelace',
    String role = 'citizen',
  }) {
    return {
      'id': id,
      'email': email,
      'first_name': firstName,
      'last_name': lastName,
      'role': role,
      'phone': '',
      'privacy_consent': false,
    };
  }

  setUp(() {
    storage = InMemoryTokenStorage();
    adapter = FakeAdapter({});
  });

  testWidgets('login flow: validation, sign-in, lands on home with profile', (
    tester,
  ) async {
    adapter = FakeAdapter({
      'POST /auth/login/': (o) => {
        'access': 'access-1',
        'refresh': 'refresh-1',
        'role': 'citizen',
        'first_name': 'Ada',
      },
      'GET /me/': (o) => mePayload(),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester); // splash restores session -> /login

    expect(find.text('Welcome to PyroX'), findsOneWidget);

    // Client-side validation blocks an empty submit.
    await tester.tap(find.text('Sign in'));
    await tester.pump();
    expect(find.text('Email is required'), findsOneWidget);
    expect(adapter.count('POST /auth/login/'), 0);

    // Invalid email format.
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'not-an-email',
    );
    await tester.tap(find.text('Sign in'));
    await tester.pump();
    expect(find.text('Enter a valid email'), findsOneWidget);

    // Valid credentials -> real repository call -> home.
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'ada@example.com',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'Str0ng-Passw0rd!',
    );
    await tester.tap(find.text('Sign in'));
    await pumpFrames(tester);

    expect(find.text('Welcome, Ada Lovelace'), findsOneWidget);
    expect(find.text('ada@example.com'), findsOneWidget);
    expect(await storage.accessToken(), 'access-1');
    expect(await storage.refreshToken(), 'refresh-1');
    expect(adapter.count('POST /auth/login/'), 1);
    expect(adapter.count('GET /me/'), 1);
  });

  testWidgets('shows backend error message for bad credentials', (
    tester,
  ) async {
    adapter = FakeAdapter({
      'POST /auth/login/': (o) => RawResponse({
        'code': 'authentication_failed',
        'message': 'Incorrect email or password.',
      }, 401),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'a@b.c',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'wrong-pass',
    );
    await tester.tap(find.text('Sign in'));
    await pumpFrames(tester);

    expect(find.text('Incorrect email or password.'), findsOneWidget);
    expect(find.text('Welcome to PyroX'), findsOneWidget); // still logged out
  });

  testWidgets('restores an existing session straight to home', (tester) async {
    await storage.saveTokens(
      access: 'stored-access',
      refresh: 'stored-refresh',
    );
    adapter = FakeAdapter({
      'GET /me/': (o) {
        expect(o.headers['Authorization'], 'Bearer stored-access');
        return mePayload(firstName: 'Grace');
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    expect(find.text('Welcome, Grace Lovelace'), findsOneWidget);
    expect(find.byType(Scaffold), findsOneWidget);
  });

  testWidgets('expired session with failed refresh returns to login', (
    tester,
  ) async {
    await storage.saveTokens(access: 'expired', refresh: 'dead');
    adapter = FakeAdapter({
      'GET /me/': (o) => RawResponse({
        'code': 'authentication_failed',
        'message': 'Token expired.',
      }, 401),
      'POST /auth/refresh/': (o) => RawResponse({
        'code': 'token_error',
        'message': 'Token is invalid or expired.',
      }, 401),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    // Session could not be restored -> sign-in screen, tokens cleared.
    expect(find.text('Welcome to PyroX'), findsOneWidget);
    expect(await storage.accessToken(), isNull);
    expect(await storage.refreshToken(), isNull);
  });

  testWidgets('logout clears the session and returns to login', (tester) async {
    await storage.saveTokens(access: 'a', refresh: 'r');
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(firstName: 'Ada'),
      'POST /auth/logout/': (o) {
        final body = decodeJsonBody(o);
        expect(body['refresh'], 'r');
        return {'code': 'ok', 'message': 'Signed out.'};
      },
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);
    expect(find.text('Welcome, Ada Lovelace'), findsOneWidget);

    await tester.tap(find.byTooltip('Sign out'));
    await pumpFrames(tester);

    expect(find.text('Welcome to PyroX'), findsOneWidget);
    expect(await storage.accessToken(), isNull);
    expect(await storage.refreshToken(), isNull);
  });

  testWidgets('register flow creates the account and signs in', (tester) async {
    adapter = FakeAdapter({
      'POST /auth/register/': (o) => {
        'id': 5,
        'email': 'new@user.dev',
        'role': 'citizen',
      },
      'POST /auth/login/': (o) => {
        'access': 'a-new',
        'refresh': 'r-new',
        'role': 'citizen',
        'first_name': 'New',
      },
      'GET /me/': (o) => mePayload(
        id: 5,
        email: 'new@user.dev',
        firstName: 'New',
        lastName: 'User',
      ),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await tester.tap(find.text("Don't have an account? Register"));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('Join PyroX'), findsOneWidget);

    await tester.enterText(
      find.descendant(
        of: find.byKey(const Key('registerFirstName')),
        matching: find.byType(TextFormField),
      ),
      'New',
    );
    await tester.enterText(
      find.descendant(
        of: find.byKey(const Key('registerLastName')),
        matching: find.byType(TextFormField),
      ),
      'User',
    );
    await tester.enterText(
      find.descendant(
        of: find.byKey(const Key('registerEmail')),
        matching: find.byType(TextFormField),
      ),
      'new@user.dev',
    );
    await tester.enterText(
      find.descendant(
        of: find.byKey(const Key('registerPassword')),
        matching: find.byType(TextFormField),
      ),
      'Str0ng-Passw0rd!',
    );
    await tester.enterText(
      find.descendant(
        of: find.byKey(const Key('registerPasswordConfirmation')),
        matching: find.byType(TextFormField),
      ),
      'Str0ng-Passw0rd!',
    );

    await tester.tap(find.widgetWithText(FilledButton, 'Create account'));
    await pumpFrames(tester);

    expect(find.text('Welcome, New User'), findsOneWidget);
    expect(adapter.count('POST /auth/register/'), 1);
    expect(await storage.accessToken(), 'a-new');
  });

  testWidgets('refuses an administrator sign-in and clears the session', (
    tester,
  ) async {
    adapter = FakeAdapter({
      'POST /auth/login/': (o) => {
        'access': 'access-admin',
        'refresh': 'refresh-admin',
        'role': 'administrator',
        'first_name': 'Ada',
      },
      'GET /me/': (o) => mePayload(role: 'administrator'),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'admin@example.com',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'Str0ng-Passw0rd!',
    );
    await tester.tap(find.text('Sign in'));
    await pumpFrames(tester);

    // D-025: the app serves citizen + collector only. The refused
    // role never lands on home and its tokens are wiped.
    expect(find.text('Welcome to PyroX'), findsOneWidget);
    expect(
      find.textContaining('This app is for citizens and collectors'),
      findsOneWidget,
    );
    expect(find.text('Welcome, Ada Lovelace'), findsNothing);
    expect(await storage.accessToken(), isNull);
    expect(await storage.refreshToken(), isNull);
    expect(adapter.count('POST /auth/login/'), 1);
    expect(adapter.count('GET /me/'), 1);
  });

  testWidgets('refuses a restored plant-manager session at startup', (
    tester,
  ) async {
    await storage.saveTokens(access: 'stored-manager', refresh: 'r');
    adapter = FakeAdapter({
      'GET /me/': (o) => mePayload(role: 'plant_manager'),
    });

    await tester.pumpWidget(buildApp());
    await pumpFrames(tester);

    // Session restore hits the same role gate: login screen + a
    // clear message, tokens wiped so the session cannot resume.
    expect(find.text('Welcome to PyroX'), findsOneWidget);
    expect(
      find.textContaining('This app is for citizens and collectors'),
      findsOneWidget,
    );
    expect(await storage.accessToken(), isNull);
    expect(await storage.refreshToken(), isNull);
  });
}
