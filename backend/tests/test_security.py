"""Phase 11: security review assertions (IDOR, mass assignment,
upload abuse, host-header handling, rate limiting, anonymous denial).

These are regression guards for the review documented in
`docs/HARDENING.md` -- each test proves one review finding on the real
code path rather than trusting the write-up.
"""
from __future__ import annotations

import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase
from PIL import Image

REGISTER_API = "/api/v1/auth/register/"
LOGIN_API = "/api/v1/auth/login/"
ME_API = "/api/v1/me/"
REPORTS_API = "/api/v1/waste-reports/"
REQUESTS_API = "/api/v1/collection-requests/"
CREDITS_TX_API = "/api/v1/credits/transactions/"

User = get_user_model()


def png_bytes(width: int = 16, height: int = 16) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (12, 200, 60)).save(buf, format="PNG")
    return buf.getvalue()


def large_png_bytes(min_bytes: int) -> bytes:
    """A valid PNG that is at least [min_bytes] (noise compresses
    poorly, so the file really is that large on disk)."""
    import os

    side = 2048
    noise = os.urandom(side * side * 3)
    image = Image.frombytes("RGB", (side, side), noise)
    buf = io.BytesIO()
    image.save(buf, format="PNG", compress_level=1)
    data = buf.getvalue()
    if len(data) < min_bytes:  # pragma: no cover - safety net
        raise AssertionError("noise PNG came out smaller than expected")
    return data


class IdorTests(APITestCase):
    """Cross-user object access is refused server-side (404), so a
    stolen/leaked id never exposes another user's data."""

    def setUp(self):
        self.alice = User.objects.create_user(
            email="alice@example.com", password="Passw0rd!"
        )
        self.mallory = User.objects.create_user(
            email="mallory@example.com", password="Passw0rd!"
        )

    def test_report_detail_is_owner_only(self):
        self.client.force_authenticate(self.alice)
        created = self.client.post(
            REPORTS_API,
            {
                "description": "alice private report",
                "image": SimpleUploadedFile(
                    "a.png", png_bytes(), content_type="image/png"
                ),
            },
            format="multipart",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        report_id = created.json()["id"]

        # Same id, other user -> 404 (not 403: existence is not leaked
        # beyond ownership).
        self.client.force_authenticate(self.mallory)
        foreign = self.client.get(f"{REPORTS_API}{report_id}/")
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

        # And the id never appears in the stranger's list.
        listing = self.client.get(REPORTS_API)
        ids = [row["id"] for row in listing.json()["results"]]
        self.assertNotIn(report_id, ids)

    def test_collection_request_detail_is_owner_only(self):
        self.client.force_authenticate(self.alice)
        created = self.client.post(
            REQUESTS_API,
            {"note": "private", "location_consent": False},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        request_id = created.json()["id"]

        self.client.force_authenticate(self.mallory)
        foreign = self.client.get(f"{REQUESTS_API}{request_id}/")
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

    def test_credit_ledger_is_scoped_to_the_requester(self):
        # Alice earns credits (admin path exercised elsewhere; here we
        # only need one row to exist for alice).
        from decimal import Decimal

        from apps.credits.services import (
            get_account,
            post_transaction,
        )

        post_transaction(
            user=self.alice,
            amount=Decimal("10"),
            transaction_type="earn",
            idempotency_key="alice-earn-1",
            provenance="manual_admin",
        )

        self.client.force_authenticate(self.mallory)
        ledger = self.client.get(CREDITS_TX_API)
        self.assertEqual(ledger.status_code, status.HTTP_200_OK)
        self.assertEqual(ledger.json()["results"], [])

        account = self.client.get("/api/v1/credits/account/")
        self.assertEqual(account.json()["balance"], "0.0000")
        self.assertEqual(account.json()["email"], "mallory@example.com")


class MassAssignmentTests(APITestCase):
    """Client-supplied privilege fields are never trusted."""

    def test_register_ignores_role_and_superuser_flags(self):
        response = self.client.post(
            REGISTER_API,
            {
                "email": "escalate@example.com",
                "password": "Passw0rd!",
                "role": "administrator",
                "is_superuser": True,
                "is_staff": True,
            },
            format="json",
        )
        self.assertEqual(
            response.status_code, status.HTTP_201_CREATED, response.data
        )
        user = User.objects.get(email="escalate@example.com")
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)

    def test_profile_update_cannot_change_role(self):
        user = User.objects.create_user(
            email="profile@example.com", password="Passw0rd!"
        )
        self.client.force_authenticate(user)
        response = self.client.patch(
            ME_API,
            {"role": "administrator", "first_name": "Updated"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertEqual(user.first_name, "Updated")


class UploadAbuseTests(APITestCase):
    """Oversized and non-image uploads are rejected with the {code,
    message} contract."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="uploader@example.com", password="Passw0rd!"
        )
        self.client.force_authenticate(self.user)

    def test_oversized_image_is_rejected(self):
        from django.conf import settings

        payload = large_png_bytes(settings.MAX_UPLOAD_SIZE + 1_000_000)
        response = self.client.post(
            REPORTS_API,
            {
                "description": "too big",
                "image": SimpleUploadedFile(
                    "big.png", payload, content_type="image/png"
                ),
            },
            format="multipart",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST, response.data
        )
        self.assertEqual(response.json()["code"], "validation_error")

    def test_non_image_upload_is_rejected(self):
        response = self.client.post(
            REPORTS_API,
            {
                "description": "not an image",
                "image": SimpleUploadedFile(
                    "evil.png",
                    b"MZ definitely not a png payload",
                    content_type="image/png",
                ),
            },
            format="multipart",
        )
        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST, response.data
        )
        self.assertEqual(response.json()["code"], "validation_error")


class HostHeaderTests(APITestCase):
    """With DEBUG off, requests for hosts outside ALLOWED_HOSTS are
    refused before they reach any view."""

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["pyrox.example"])
    def test_disallowed_host_is_rejected(self):
        response = self.client.get(
            "/api/v1/system/health/", HTTP_HOST="evil.example"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["pyrox.example"])
    def test_allowed_host_still_serves(self):
        response = self.client.get(
            "/api/v1/system/health/", HTTP_HOST="pyrox.example"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class RateLimitTests(APITestCase):
    """Anonymous login attempts are throttled (brute-force guard).

    The Django test runner clears DRF's default throttle classes (see
    `config/settings.py`) and DRF binds them to the view class at
    import time, so `override_settings(REST_FRAMEWORK=...)` cannot
    re-enable them mid-test. Instead we attach a tiny-rate
    AnonRateThrottle directly to the real LoginView -- the same
    throttle class production uses -- and prove the wiring end to end.
    """

    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # no throttle history leaks between tests

    def tearDown(self):
        from django.core.cache import cache

        cache.clear()

    def test_login_storm_is_throttled(self):
        from unittest import mock

        from apps.accounts.views import LoginView
        from rest_framework.throttling import AnonRateThrottle

        class TinyAnonThrottle(AnonRateThrottle):
            rate = "2/min"

        with mock.patch.object(
            LoginView, "throttle_classes", [TinyAnonThrottle]
        ):
            first = self.client.post(
                LOGIN_API,
                {"email": "nobody@example.com", "password": "wrong"},
                format="json",
            )
            second = self.client.post(
                LOGIN_API,
                {"email": "nobody@example.com", "password": "wrong"},
                format="json",
            )
            third = self.client.post(
                LOGIN_API,
                {"email": "nobody@example.com", "password": "wrong"},
                format="json",
            )

        # First two are ordinary auth failures (bad credentials ->
        # 401); the third crosses the anonymous rate -> 429 with the
        # normalized {code: throttled} contract.
        self.assertIn(
            first.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED),
        )
        self.assertIn(
            second.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED),
        )
        self.assertEqual(
            third.status_code, status.HTTP_429_TOO_MANY_REQUESTS
        )
        self.assertEqual(third.json()["code"], "throttled")
