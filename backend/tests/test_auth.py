"""Authentication, profile and token lifecycle tests."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

User = get_user_model()

REGISTER_URL = "/api/v1/auth/register/"
LOGIN_URL = "/api/v1/auth/login/"
REFRESH_URL = "/api/v1/auth/refresh/"
LOGOUT_URL = "/api/v1/auth/logout/"
ME_URL = "/api/v1/me/"


def register(client, email="citizen@example.com", password="Str0ng-Passw0rd!", **extra):
    payload = {
        "email": email,
        "password": password,
        "first_name": "Citi",
        "last_name": "Zen",
    }
    payload.update(extra)
    return client.post(REGISTER_URL, payload, format="json")


class RegistrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_creates_citizen(self):
        response = register(self.client)
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(email="citizen@example.com")
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertFalse(user.is_staff)
        self.assertNotIn("password", response.json())
        # Client needs the role for role-aware navigation.
        self.assertEqual(response.json()["role"], "citizen")

    def test_password_is_hashed_not_stored_in_clear(self):
        register(self.client, password="Str0ng-Passw0rd!")
        user = User.objects.get(email="citizen@example.com")
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "scrypt")))
        self.assertNotEqual(user.password, "Str0ng-Passw0rd!")

    def test_client_cannot_self_assign_administrator_role(self):
        response = register(self.client, role="administrator")
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(email="citizen@example.com")
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertFalse(user.is_administrator)

    def test_duplicate_email_rejected(self):
        register(self.client)
        response = register(self.client)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "validation_error")

    def test_invalid_email_rejected(self):
        response = register(self.client, email="not-an-email")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "validation_error")

    def test_weak_password_rejected(self):
        response = register(self.client, password="123")
        self.assertEqual(response.status_code, 400)


class TokenLifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        register(self.client)

    def login(self, email="citizen@example.com", password="Str0ng-Passw0rd!"):
        return self.client.post(
            LOGIN_URL, {"email": email, "password": password}, format="json"
        )

    def test_login_returns_tokens_and_role(self):
        response = self.login()
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertEqual(data["role"], "citizen")

    def test_login_with_wrong_password_fails(self):
        response = self.login(password="wrong-password")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "authentication_failed")

    def test_login_email_is_case_insensitive(self):
        # Mobile keyboards auto-capitalize; the stored address and the
        # typed address must authenticate identically.
        register(self.client, email="Case.User@Example.COM")
        response = self.login(email="case.user@example.com")
        self.assertEqual(response.status_code, 200, response.content)

    def test_login_unknown_email_still_fails(self):
        response = self.login(email="nobody@example.com")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "authentication_failed")

    def test_refresh_rotates_token(self):
        refresh = self.login().json()["refresh"]
        response = self.client.post(REFRESH_URL, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("access", response.json())

    def test_logout_blacklists_refresh_token(self):
        login = self.login()
        refresh = login.json()["refresh"]
        access = login.json()["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        logout = self.client.post(LOGOUT_URL, {"refresh": refresh}, format="json")
        self.assertEqual(logout.status_code, 200, logout.content)

        self.client.credentials()
        response = self.client.post(REFRESH_URL, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_logout_requires_authentication(self):
        self.client.credentials()
        response = self.client.post(
            LOGOUT_URL, {"refresh": "whatever"}, format="json"
        )
        self.assertEqual(response.status_code, 401)


class ProfileTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        register(self.client, email="a@example.com")
        login = self.client.post(
            LOGIN_URL,
            {"email": "a@example.com", "password": "Str0ng-Passw0rd!"},
            format="json",
        )
        self.access = login.json()["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.access}")

    def test_me_requires_authentication(self):
        anon = APIClient()
        response = anon.get(ME_URL)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "authentication_failed")

    def test_me_returns_own_profile(self):
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["email"], "a@example.com")
        self.assertEqual(data["role"], "citizen")

    def test_patch_updates_profile_but_not_role(self):
        response = self.client.patch(
            ME_URL,
            {"phone": "+1234567890", "role": "administrator", "is_staff": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        user = User.objects.get(email="a@example.com")
        self.assertEqual(user.phone, "+1234567890")
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertFalse(user.is_staff)

    def test_privacy_consent_timestamp_recorded(self):
        self.assertIsNone(self.client.get(ME_URL).json()["privacy_consent_at"])
        response = self.client.patch(
            ME_URL, {"privacy_consent": True}, format="json"
        )
        self.assertTrue(response.json()["privacy_consent"])
        self.assertIsNotNone(response.json()["privacy_consent_at"])
        # Revoking clears the timestamp again.
        response = self.client.patch(
            ME_URL, {"privacy_consent": False}, format="json"
        )
        self.assertIsNone(response.json()["privacy_consent_at"])

    def test_me_is_always_self_no_idor_surface(self):
        other = APIClient()
        register(other, email="b@example.com")
        # Even a request crafted with another user's id cannot address
        # them: /me/ has no identifier in the URL.
        response = self.client.get(ME_URL + "2/")
        self.assertEqual(response.status_code, 404)
