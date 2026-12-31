"""Phase 3 waste reporting tests: upload validation, ownership/IDOR,
lifecycle, consent and provenance.

Media files are isolated in a per-test temporary MEDIA_ROOT; nothing is
written into the repository media directory.
"""
import io
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.waste.models import ReportImage, ReportStatus, WasteReport

User = get_user_model()

API = "/api/v1"


def png_bytes(width=8, height=8, color=(12, 200, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def gif_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("P", (8, 8), 1).save(buf, format="GIF")
    return buf.getvalue()


class MediaIsolatedTestCase(APITestCase):
    """APITestCase + isolated MEDIA_ROOT + auth/upload helpers."""

    def setUp(self):
        super().setUp()
        self.media_tmp = tempfile.mkdtemp(prefix="pyrox-test-media-")
        self._media_override = override_settings(MEDIA_ROOT=self.media_tmp)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self.media_tmp, ignore_errors=True)

    # --- helpers -----------------------------------------------------
    def make_user(self, email: str, role: str = "citizen", **extra):
        return User.objects.create_user(
            email=email, password="TestPassw0rd!", role=role, **extra
        )

    def auth(self, user):
        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def clear_auth(self):
        self.client.credentials()

    @staticmethod
    def upload(content, name="photo.png", content_type="image/png"):
        """Wrap bytes in an upload; pass an existing upload through."""
        if isinstance(content, (bytes, bytearray)):
            return SimpleUploadedFile(name, content, content_type=content_type)
        return content

    def post_report(self, image=..., **fields):
        """POST /waste-reports/ with defaults; `image=None` omits it."""
        if image is ...:
            image = png_bytes()
        data = {"description": "Bag of mixed plastic"}
        data.update(fields)
        if image is not None:
            data["image"] = self.upload(image)
        return self.client.post(f"{API}/waste-reports/", data, format="multipart")

    def media_files(self) -> list[Path]:
        root = Path(self.media_tmp)
        if not root.exists():
            return []
        return [p for p in root.rglob("*") if p.is_file()]


class CategoryTests(MediaIsolatedTestCase):
    def test_seeded_categories_are_listed(self):
        user = self.make_user("cat@example.com")
        self.auth(user)
        response = self.client.get(f"{API}/waste-categories/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.json()["results"]
        slugs = {row["slug"] for row in results}
        self.assertTrue(
            {"pet", "hdpe", "pvc", "ldpe", "lldpe", "pp", "ps", "other"}
            <= slugs
        )
        self.assertEqual(len(results), 8)

    def test_categories_require_authentication(self):
        response = self.client.get(f"{API}/waste-categories/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()["code"], "authentication_failed")


class ReportCreateTests(MediaIsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.auth(self.owner)

    def test_report_with_image_is_persisted(self):
        png = png_bytes()
        response = self.post_report(
            description="Two PET bottles",
            location_consent="true",
            latitude="51.507400",
            longitude="-0.127800",
            location_accuracy_m="12.5",
            weight_value="500",
            weight_unit="g",
            weight_source="user_entered",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.json())
        body = response.json()

        self.assertEqual(body["status"], ReportStatus.SUBMITTED)
        self.assertEqual(body["owner"]["email"], "owner@example.com")
        self.assertEqual(body["weight_source"], "user_entered")
        self.assertEqual(Decimal(str(body["weight_kg"])), Decimal("0.5"))
        self.assertTrue(body["location_consent"])
        self.assertIsNotNone(body["location_consent_at"])
        self.assertEqual(Decimal(str(body["latitude"])), Decimal("51.507400"))

        # Image metadata + access-controlled URL, no storage internals.
        self.assertEqual(len(body["images"]), 1)
        image = body["images"][0]
        self.assertEqual(image["mime_type"], "image/png")
        self.assertEqual(image["size_bytes"], len(png))
        self.assertEqual(len(image["checksum_sha256"]), 64)
        self.assertIn("/images/", image["url"])
        serialized = response.content.decode()
        self.assertNotIn("storage_key", serialized)
        self.assertNotIn(self.media_tmp, serialized)

        report = WasteReport.objects.get(pk=body["id"])
        self.assertEqual(report.owner_id, self.owner.id)
        stored = report.images.get()
        file_path = Path(self.media_tmp) / stored.storage_key
        self.assertTrue(file_path.exists())
        self.assertEqual(file_path.read_bytes(), png)

    def test_create_requires_authentication(self):
        self.clear_auth()
        response = self.post_report()
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_requires_image(self):
        response = self.post_report(image=None)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", response.json()["details"])

    def test_bad_mime_text_bytes_rejected(self):
        response = self.post_report(
            image=self.upload(b"<html>definitely not an image</html>", "fake.png")
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["image"]["code"], "invalid_image")
        self.assertEqual(WasteReport.objects.count(), 0)
        self.assertEqual(self.media_files(), [])

    @override_settings(MAX_UPLOAD_SIZE=16)
    def test_oversize_upload_rejected(self):
        response = self.post_report()  # a real PNG larger than 16 bytes
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["image"]["code"], "file_too_large")
        self.assertEqual(WasteReport.objects.count(), 0)
        self.assertEqual(self.media_files(), [])

    def test_corrupt_truncated_png_rejected(self):
        png = png_bytes()
        response = self.post_report(image=png[: len(png) // 2])
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["image"]["code"], "invalid_image")
        self.assertEqual(WasteReport.objects.count(), 0)

    def test_unsupported_format_gif_rejected(self):
        response = self.post_report(
            image=self.upload(gif_bytes(), "anim.gif", "image/gif")
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        details = response.json()["details"]
        self.assertEqual(details["image"]["code"], "unsupported_format")
        self.assertEqual(WasteReport.objects.count(), 0)

    def test_coordinates_without_consent_rejected(self):
        response = self.post_report(
            latitude="51.5", longitude="-0.1", location_consent="false"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("location_consent", response.json()["details"])
        self.assertEqual(WasteReport.objects.count(), 0)

    def test_weight_value_requires_source(self):
        response = self.post_report(weight_value="2.5", weight_unit="kg")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("weight_source", response.json()["details"])

    def test_weight_source_without_value_rejected(self):
        response = self.post_report(weight_source="scale_measured")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("weight_source", response.json()["details"])

    def test_weight_unit_normalization(self):
        response = self.post_report(
            weight_value="16", weight_unit="oz", weight_source="user_entered"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.json())
        body = response.json()
        # 16 oz = 0.45359237 kg, normalized to the gram.
        self.assertEqual(Decimal(str(body["weight_kg"])), Decimal("0.454"))
        self.assertEqual(body["weight_unit"], "oz")

    def test_unknown_weight_source_stored_when_no_weight(self):
        response = self.post_report()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.json())
        body = response.json()
        self.assertEqual(body["weight_source"], "unknown")
        self.assertIsNone(body["weight_kg"])


class ReportAccessTests(MediaIsolatedTestCase):
    """Ownership rules: no IDOR on list, detail, edit, delete or image."""

    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice@example.com")
        self.bob = self.make_user("bob@example.com")
        self.admin = self.make_user(
            "admin@example.com", role=User.Role.ADMINISTRATOR
        )

        self.auth(self.alice)
        self.alice_response = self.post_report(description="Alice waste")
        assert self.alice_response.status_code == status.HTTP_201_CREATED
        self.alice_report = self.alice_response.json()

        self.auth(self.bob)
        self.bob_response = self.post_report(description="Bob waste")
        assert self.bob_response.status_code == status.HTTP_201_CREATED
        self.bob_report = self.bob_response.json()

    def test_list_shows_only_own_reports(self):
        response = self.client.get(f"{API}/waste-reports/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {row["id"] for row in response.json()["results"]}
        self.assertEqual(ids, {self.bob_report["id"]})

    def test_admin_list_sees_every_report(self):
        self.auth(self.admin)
        response = self.client.get(f"{API}/waste-reports/")
        ids = {row["id"] for row in response.json()["results"]}
        self.assertEqual(
            ids, {self.alice_report["id"], self.bob_report["id"]}
        )

    def test_detail_of_other_users_report_is_404(self):
        response = self.client.get(
            f"{API}/waste-reports/{self.alice_report['id']}/"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.json()["code"], "not_found")

    def test_edit_of_other_users_report_is_404(self):
        response = self.client.patch(
            f"{API}/waste-reports/{self.alice_report['id']}/",
            {"description": "hijack"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_of_other_users_report_is_404(self):
        response = self.client.delete(
            f"{API}/waste-reports/{self.alice_report['id']}/"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(
            WasteReport.objects.filter(pk=self.alice_report["id"]).exists()
        )

    def test_image_content_of_other_users_report_is_404(self):
        url = self.alice_report["images"][0]["url"]
        response = self.client.get(urlparse(url).path)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_detail_is_401(self):
        self.clear_auth()
        response = self.client.get(
            f"{API}/waste-reports/{self.alice_report['id']}/"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_can_read_image_bytes(self):
        self.auth(self.alice)
        url = self.alice_report["images"][0]["url"]
        response = self.client.get(urlparse(url).path)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(response.streaming_content), png_bytes())

    def test_image_storage_key_never_exposed(self):
        report = WasteReport.objects.get(pk=self.alice_report["id"])
        stored = report.images.get()
        self.auth(self.alice)
        detail = self.client.get(f"{API}/waste-reports/{report.pk}/")
        self.assertNotIn(stored.storage_key, detail.content.decode())


class ReportLifecycleTests(MediaIsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.collector = self.make_user(
            "collector@example.com", role=User.Role.COLLECTOR
        )
        self.admin = self.make_user(
            "admin@example.com", role=User.Role.ADMINISTRATOR
        )
        self.auth(self.owner)
        response = self.post_report(description="Lifecycle report")
        assert response.status_code == status.HTTP_201_CREATED
        self.report_id = response.json()["id"]

    def test_owner_edits_while_submitted(self):
        response = self.client.patch(
            f"{API}/waste-reports/{self.report_id}/",
            {"description": "Updated description", "colour": "blue"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.json())
        self.assertEqual(response.json()["description"], "Updated description")
        self.assertEqual(response.json()["colour"], "blue")

    def test_owner_cannot_edit_after_status_change(self):
        WasteReport.objects.filter(pk=self.report_id).update(
            status=ReportStatus.UNDER_REVIEW
        )
        response = self.client.patch(
            f"{API}/waste-reports/{self.report_id}/",
            {"description": "Too late"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()["code"], "permission_denied")

    def test_citizen_cannot_change_status(self):
        response = self.client.post(
            f"{API}/waste-reports/{self.report_id}/status/",
            {"status": ReportStatus.UNDER_REVIEW},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_transitions_status(self):
        self.auth(self.admin)
        response = self.client.post(
            f"{API}/waste-reports/{self.report_id}/status/",
            {"status": ReportStatus.UNDER_REVIEW},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.json())
        self.assertEqual(response.json()["status"], "under_review")
        report = WasteReport.objects.get(pk=self.report_id)
        self.assertEqual(report.status, ReportStatus.UNDER_REVIEW)

    def test_collector_transitions_status(self):
        self.auth(self.collector)
        response = self.client.post(
            f"{API}/waste-reports/{self.report_id}/status/",
            {"status": ReportStatus.REJECTED},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_illegal_transition_rejected(self):
        WasteReport.objects.filter(pk=self.report_id).update(
            status=ReportStatus.UNDER_REVIEW
        )
        self.auth(self.admin)
        response = self.client.post(
            f"{API}/waste-reports/{self.report_id}/status/",
            {"status": ReportStatus.SUBMITTED},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", response.json()["details"])

    def test_terminal_state_is_final(self):
        WasteReport.objects.filter(pk=self.report_id).update(
            status=ReportStatus.RESOLVED
        )
        self.auth(self.admin)
        for target in (
            ReportStatus.SUBMITTED,
            ReportStatus.UNDER_REVIEW,
            ReportStatus.REJECTED,
        ):
            response = self.client.post(
                f"{API}/waste-reports/{self.report_id}/status/",
                {"status": target},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_deletes_report_and_image_files(self):
        report = WasteReport.objects.get(pk=self.report_id)
        file_paths = [
            Path(self.media_tmp) / img.storage_key
            for img in report.images.all()
        ]
        self.assertTrue(all(p.exists() for p in file_paths))

        response = self.client.delete(f"{API}/waste-reports/{self.report_id}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(WasteReport.objects.filter(pk=self.report_id).exists())
        self.assertEqual(ReportImage.objects.count(), 0)
        self.assertTrue(all(not p.exists() for p in file_paths))

    def test_owner_cannot_delete_after_review(self):
        WasteReport.objects.filter(pk=self.report_id).update(
            status=ReportStatus.UNDER_REVIEW
        )
        response = self.client.delete(f"{API}/waste-reports/{self.report_id}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(
            WasteReport.objects.filter(pk=self.report_id).exists()
        )

    def test_collector_cannot_delete_others_report(self):
        self.auth(self.collector)
        response = self.client.delete(f"{API}/waste-reports/{self.report_id}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(
            WasteReport.objects.filter(pk=self.report_id).exists()
        )

    def test_admin_can_delete_any_report(self):
        self.auth(self.admin)
        response = self.client.delete(f"{API}/waste-reports/{self.report_id}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(WasteReport.objects.filter(pk=self.report_id).exists())


class LocationConsentTests(MediaIsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.auth(self.owner)
        response = self.post_report(
            location_consent="true",
            latitude="10.123456",
            longitude="20.654321",
            location_accuracy_m="8.0",
        )
        assert response.status_code == status.HTTP_201_CREATED
        self.report_id = response.json()["id"]

    def test_revoking_consent_clears_coordinates(self):
        response = self.client.patch(
            f"{API}/waste-reports/{self.report_id}/",
            {"location_consent": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.json())
        body = response.json()
        self.assertFalse(body["location_consent"])
        self.assertIsNone(body["latitude"])
        self.assertIsNone(body["longitude"])
        self.assertIsNone(body["location_consent_at"])
        report = WasteReport.objects.get(pk=self.report_id)
        self.assertIsNone(report.latitude)
        self.assertIsNone(report.longitude)
        self.assertIsNone(report.location_consent_at)

    def test_update_cannot_add_coordinates_without_consent(self):
        WasteReport.objects.filter(pk=self.report_id).update(
            location_consent=False, latitude=None, longitude=None
        )
        response = self.client.patch(
            f"{API}/waste-reports/{self.report_id}/",
            {"latitude": "1.5", "longitude": "2.5"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("location_consent", response.json()["details"])

    def test_consent_timestamp_kept_when_already_consented(self):
        before = WasteReport.objects.get(pk=self.report_id).location_consent_at
        response = self.client.patch(
            f"{API}/waste-reports/{self.report_id}/",
            {"description": "still mine"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        after = WasteReport.objects.get(pk=self.report_id).location_consent_at
        self.assertEqual(before, after)


class ReportListFilterTests(MediaIsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.auth(self.owner)
        self.post_report(description="First")
        second = self.post_report(description="Second")
        report_id = second.json()["id"]
        WasteReport.objects.filter(pk=report_id).update(
            status=ReportStatus.UNDER_REVIEW
        )

    def test_status_filter(self):
        response = self.client.get(
            f"{API}/waste-reports/", {"status": "under_review"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "under_review")

    def test_invalid_status_filter_rejected(self):
        response = self.client.get(f"{API}/waste-reports/", {"status": "bogus"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
