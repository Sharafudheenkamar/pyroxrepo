"""Error response shape, RBAC permission classes and OpenAPI schema."""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.permissions import (
    IsAdministrator,
    IsAdministratorOrReadOnly,
    IsCollector,
    IsPlantManager,
    role_or_403,
)

User = get_user_model()


class ErrorResponseShapeTests(TestCase):
    def test_unknown_api_route_returns_json_error_shape(self):
        response = self.client.get("/api/v1/no-such-endpoint/")
        self.assertEqual(response.status_code, 404)
        data = response.json()
        self.assertEqual(data["code"], "not_found")
        self.assertIn("message", data)

    def test_method_not_allowed_returns_json_error_shape(self):
        response = self.client.post("/api/v1/system/health/")
        self.assertEqual(response.status_code, 405)
        data = response.json()
        self.assertEqual(data["code"], "method_not_allowed")
        self.assertIn("message", data)

    def test_validation_error_uses_consistent_code(self):
        response = self.client.post(
            "/api/v1/auth/register/", {"email": "bad"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["code"], "validation_error")
        self.assertIn("details", data)


class RolePermissionTests(TestCase):
    """Unit tests for the RBAC classes (backend is the security boundary)."""

    def setUp(self):
        self.citizen = User.objects.create_user(
            email="c@example.com", password="x-Str0ng-Pass!"
        )
        self.collector = User.objects.create_user(
            email="col@example.com",
            password="x-Str0ng-Pass!",
            role=User.Role.COLLECTOR,
        )
        self.plant = User.objects.create_user(
            email="pm@example.com",
            password="x-Str0ng-Pass!",
            role=User.Role.PLANT_MANAGER,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com", password="x-Str0ng-Pass!"
        )

    @staticmethod
    def request_for(user, method="GET"):
        return SimpleNamespace(user=user, method=method)

    def test_is_administrator(self):
        perm = IsAdministrator()
        self.assertTrue(perm.has_permission(self.request_for(self.admin), None))
        self.assertFalse(perm.has_permission(self.request_for(self.citizen), None))
        self.assertFalse(perm.has_permission(self.request_for(None), None))

    def test_is_collector_and_plant_manager(self):
        self.assertTrue(
            IsCollector().has_permission(self.request_for(self.collector), None)
        )
        self.assertFalse(IsCollector().has_permission(self.request_for(self.admin), None))
        self.assertTrue(
            IsPlantManager().has_permission(self.request_for(self.plant), None)
        )

    def test_administrator_or_read_only(self):
        perm = IsAdministratorOrReadOnly()
        self.assertTrue(perm.has_permission(self.request_for(self.citizen, "GET"), None))
        self.assertFalse(
            perm.has_permission(self.request_for(self.citizen, "POST"), None)
        )
        self.assertTrue(
            perm.has_permission(self.request_for(self.admin, "POST"), None)
        )

    def test_role_helper_for_ownership_checks(self):
        self.assertTrue(role_or_403(self.admin, User.Role.ADMINISTRATOR))
        self.assertFalse(role_or_403(self.citizen, User.Role.ADMINISTRATOR))
        self.assertFalse(role_or_403(None, User.Role.CITIZEN))

    def test_superuser_gets_administrator_role(self):
        self.assertEqual(self.admin.role, User.Role.ADMINISTRATOR)
        self.assertTrue(self.admin.is_administrator)


class SchemaTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_openapi_schema_is_public_and_versioned(self):
        response = self.client.get("/api/v1/schema/")
        self.assertEqual(response.status_code, 200)
        # drf-spectacular serves OpenAPI YAML by default.
        import yaml

        schema = yaml.safe_load(response.content)
        self.assertEqual(schema["openapi"][:2], "3.")
        self.assertIn("/api/v1/auth/login/", schema["paths"])
        self.assertIn("/api/v1/auth/register/", schema["paths"])
        self.assertIn("/api/v1/me/", schema["paths"])
        self.assertIn("/api/v1/system/health/", schema["paths"])

    def test_swagger_ui_is_served(self):
        response = self.client.get("/api/v1/docs/")
        self.assertEqual(response.status_code, 200)
