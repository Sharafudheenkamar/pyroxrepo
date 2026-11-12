"""Health/readiness endpoint tests (real database probe)."""
from django.test import TestCase


class HealthEndpointTests(TestCase):
    def test_health_returns_ok(self):
        response = self.client.get("/api/v1/system/health/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "pyrox-api")

    def test_ready_reports_real_database_status(self):
        response = self.client.get("/api/v1/system/ready/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["database"], "ok")

    def test_health_rejects_post(self):
        response = self.client.post("/api/v1/system/health/")
        self.assertEqual(response.status_code, 405)
