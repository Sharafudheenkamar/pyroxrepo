import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/core/models/auth_models.dart';
import 'package:pyrox/core/models/user_model.dart';

void main() {
  group('User', () {
    test('parses a full profile payload', () {
      final user = User.fromJson({
        'id': 7,
        'email': 'ada@example.com',
        'first_name': 'Ada',
        'last_name': 'Lovelace',
        'role': 'collector',
        'phone': '+123',
        'privacy_consent': true,
      });
      expect(user.id, 7);
      expect(user.email, 'ada@example.com');
      expect(user.firstName, 'Ada');
      expect(user.lastName, 'Lovelace');
      expect(user.role, 'collector');
      expect(user.phone, '+123');
      expect(user.privacyConsent, isTrue);
      expect(user.isCollector, isTrue);
      expect(user.isAdministrator, isFalse);
      expect(user.displayName, 'Ada Lovelace');
    });

    test('tolerates missing optional fields without throwing', () {
      final user = User.fromJson({});
      expect(user.id, 0);
      expect(user.role, 'citizen');
      expect(user.privacyConsent, isFalse);
      expect(user.displayName, ''); // email fallback is empty too
    });

    test('displayName falls back to email when names are empty', () {
      final user = User.fromJson({'id': 1, 'email': 'x@y.z'});
      expect(user.displayName, 'x@y.z');
    });

    test('round-trips through toJson', () {
      final user = User.fromJson({
        'id': 3,
        'email': 'a@b.c',
        'first_name': 'A',
        'last_name': 'B',
        'role': 'administrator',
        'phone': '',
        'privacy_consent': false,
      });
      final again = User.fromJson(user.toJson());
      expect(again, user);
      expect(again.isAdministrator, isTrue);
    });
  });

  group('AuthTokens', () {
    test('parses login payload with role', () {
      final tokens = AuthTokens.fromJson({
        'access': 'access-123',
        'refresh': 'refresh-456',
        'role': 'citizen',
        'first_name': 'Ada',
      });
      expect(tokens.access, 'access-123');
      expect(tokens.refresh, 'refresh-456');
      expect(tokens.role, 'citizen');
      expect(tokens.firstName, 'Ada');
    });

    test('does not silently invent tokens for malformed payloads', () {
      final tokens = AuthTokens.fromJson(const {});
      expect(tokens.access, isEmpty);
      expect(tokens.refresh, isEmpty);
    });
  });
}
