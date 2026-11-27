"""Web dashboards under /dashboard/ (docs/DECISIONS.md D-006).

What this file proves, all against the test database:

1. **Access control lives in the backend.** Anonymous visitors are sent
   to the login page; citizens and collectors are refused with 403 on
   EVERY page even when they already hold a session; plant managers get
   the shared pages; only administrators get Accounts/Credit rules.
2. **The numbers are real.** Overview figures are compared against
   hand-seeded rows (reports, weights, jobs, corrections, requests,
   plants) and an empty database must render honest zeros + empty
   states -- a hardcoded dashboard value can never pass here.
3. **Approval is the same service as the API**, is POST-only, admin-only
   and idempotence-safe (a second approval does not rewrite history).
4. **Login** is case-insensitive, throttled, CSRF-protected, never
   discloses whether an email exists, and does not grant access to the
   JWT API (session and API auth stay separate).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.classification.models import (
    ClassificationCorrection,
    ClassificationJob,
)
from apps.collection.models import (
    Assignment,
    CollectionRequest,
    Route,
    StatusEvent,
)
from apps.collection.routing import plan_route
from apps.credits.models import EcoCreditRule
from apps.plants.models import CapacitySnapshot, Plant
from apps.waste.models import WasteCategory, WasteReport

from tests.test_analytics_api import make_report
from tests.test_corrections import make_job

PASSWORD = "WebDash2026!"

SHARED_PAGES = (
    "web:overview",
    "web:collection",
    "web:reports",
    "web:routes",
    "web:plants",
    "web:review",
)
ADMIN_PAGES = ("web:users", "web:credits", "web:plant-new")
ALL_PAGES = SHARED_PAGES + ADMIN_PAGES


class WebDashboardTestCase(TestCase):
    """Four role accounts + a clean login-throttle cache per test."""

    def setUp(self) -> None:
        # The web login limiter uses the process cache; a counter left
        # behind by an earlier test would turn its POST into a 429.
        cache.clear()
        self.admin = User.objects.create_user(
            email="admin@web.test",
            password=PASSWORD,
            role=User.Role.ADMINISTRATOR,
        )
        self.manager = User.objects.create_user(
            email="manager@web.test",
            password=PASSWORD,
            role=User.Role.PLANT_MANAGER,
        )
        self.citizen = User.objects.create_user(
            email="citizen@web.test",
            password=PASSWORD,
            role=User.Role.CITIZEN,
        )
        self.collector = User.objects.create_user(
            email="collector@web.test",
            password=PASSWORD,
            role=User.Role.COLLECTOR,
        )

    # --- helpers -----------------------------------------------------
    def assert_no_session(self):
        """No session cookie at all -> the POST created no login."""
        self.assertIsNone(
            self.client.cookies.get(settings.SESSION_COOKIE_NAME)
        )

    @staticmethod
    def alert_of(response) -> str:
        """Text of the rendered error paragraph (empty when absent)."""
        match = re.search(
            r'<p class="alert"[^>]*>(.*?)</p>',
            response.content.decode(),
            re.S,
        )
        return match.group(1).strip() if match else ""

    def post_login(self, email: str, password: str = PASSWORD):
        return self.client.post(
            reverse("web:login"), {"email": email, "password": password}
        )

    def login_as(self, user, password: str = PASSWORD):
        response = self.post_login(user.email, password)
        assert response.status_code == 302, response.status_code
        return response


class AnonymousAccessTests(WebDashboardTestCase):
    def test_root_redirects_to_dashboard_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("web:login"))

    def test_anonymous_is_sent_to_login_with_next_target(self):
        response = self.client.get(reverse("web:overview"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url, f"{reverse('web:login')}?next=/dashboard/"
        )

    def test_anonymous_admin_page_also_redirects(self):
        response = self.client.get(reverse("web:users"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("web:login")))

    def test_django_admin_uses_default_staff_access_gate(self):
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("admin:login")))

        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("admin:login")))

        self.admin.is_staff = True
        self.admin.is_superuser = True
        self.admin.save(update_fields=("is_staff", "is_superuser"))
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)

    def test_login_page_renders_for_anonymous(self):
        response = self.client.get(reverse("web:login"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/login.html")
        self.assertContains(response, "PyroX web dashboard")
        self.assertContains(response, "csrfmiddlewaretoken")
        # The stylesheet is a local static file, no CDN dependency.
        self.assertContains(response, "/static/web/dashboard.css")

    def test_csrf_is_required_for_login_post(self):
        strict = Client(enforce_csrf_checks=True)
        response = strict.post(
            reverse("web:login"),
            {"email": self.admin.email, "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 403)


class LoginTests(WebDashboardTestCase):
    def test_administrator_session_opens_the_overview(self):
        response = self.post_login(self.admin.email)
        self.assertRedirects(
            response, reverse("web:overview"), fetch_redirect_response=False
        )
        page = self.client.get(reverse("web:overview"))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/overview.html")
        self.assertEqual(page.wsgi_request.user, self.admin)

    def test_plant_manager_session_opens_the_overview(self):
        self.login_as(self.manager)
        page = self.client.get(reverse("web:overview"))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.wsgi_request.user, self.manager)

    def test_login_email_is_case_insensitive(self):
        response = self.post_login("ADMIN@Web.Test")
        self.assertEqual(response.status_code, 302)

    def test_citizen_login_is_refused_and_no_session_is_created(self):
        response = self.post_login(self.citizen.email)
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response,
            "does not have web dashboard access",
            status_code=403,
        )
        self.assert_no_session()
        # Still anonymous afterwards.
        page = self.client.get(reverse("web:overview"))
        self.assertEqual(page.status_code, 302)

    def test_collector_login_is_refused_and_no_session_is_created(self):
        response = self.post_login(self.collector.email)
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response,
            "does not have web dashboard access",
            status_code=403,
        )
        self.assert_no_session()

    def test_bad_password_is_401_with_generic_message(self):
        response = self.post_login(self.admin.email, password="wrong-pass")
        self.assertEqual(response.status_code, 401)
        self.assertContains(response, "Invalid email or password.", status_code=401)

    def test_unknown_email_answers_exactly_like_bad_password(self):
        unknown = self.post_login("nobody@web.test", password="whatever")
        wrong = self.post_login(self.admin.email, password="whatever")
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.status_code, 401)

        # The failure text must be byte-identical for an address that
        # does not exist and for a real address with a bad password --
        # otherwise the page discloses which accounts exist.
        unknown_alert = self.alert_of(unknown)
        wrong_alert = self.alert_of(wrong)
        self.assertEqual(unknown_alert, wrong_alert)
        self.assertEqual(unknown_alert, "Invalid email or password.")

        for response in (unknown, wrong):
            body = response.content.decode().lower()
            self.assertNotIn("no account", body)
            self.assertNotIn("not found", body)
            self.assertNotIn("does not exist", body)
            self.assertNotIn("unknown email", body)

    def test_missing_credentials_are_a_form_error(self):
        response = self.client.post(reverse("web:login"), {})
        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "Enter a valid email address and your password.",
            status_code=400,
        )

    def test_next_redirect_honours_local_targets_only(self):
        local = self.client.post(
            reverse("web:login"),
            {
                "email": self.admin.email,
                "password": PASSWORD,
                "next": reverse("web:plants"),
            },
        )
        self.assertEqual(local.status_code, 302)
        self.assertEqual(local.url, reverse("web:plants"))

        external = self.client.post(
            reverse("web:login"),
            {
                "email": self.admin.email,
                "password": PASSWORD,
                "next": "https://evil.example/steal",
            },
        )
        self.assertEqual(external.status_code, 302)
        self.assertEqual(external.url, reverse("web:overview"))

    def test_successful_login_clears_the_throttle_counter(self):
        for _ in range(3):
            self.assertEqual(
                self.post_login(self.admin.email, password="bad").status_code,
                401,
            )
        self.assertIsNotNone(cache.get("web-login-attempts:127.0.0.1"))
        self.login_as(self.admin)
        self.assertIsNone(cache.get("web-login-attempts:127.0.0.1"))

    def test_already_signed_in_admin_is_sent_to_the_overview(self):
        self.login_as(self.admin)
        response = self.client.get(reverse("web:login"))
        self.assertRedirects(
            response, reverse("web:overview"), fetch_redirect_response=False
        )

    def test_logout_ends_dashboard_access(self):
        self.login_as(self.admin)
        self.assertEqual(
            self.client.get(reverse("web:overview")).status_code, 200
        )

        out = self.client.post(reverse("web:logout"))
        self.assertRedirects(
            out, reverse("web:login"), fetch_redirect_response=False
        )
        after = self.client.get(reverse("web:overview"))
        self.assertEqual(after.status_code, 302)
        self.assertTrue(after.url.startswith(reverse("web:login")))


class LoginThrottleTests(WebDashboardTestCase):
    def test_login_attempts_are_rate_limited(self):
        for attempt in range(10):
            response = self.post_login(self.admin.email, password="nope")
            self.assertEqual(
                response.status_code,
                401,
                f"attempt {attempt + 1} should still be allowed",
            )
        blocked = self.post_login(self.admin.email, password="nope")
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(
            blocked, "Too many sign-in attempts", status_code=429
        )
        # Even the CORRECT password is refused while throttled, and no
        # session is created.
        self.assertEqual(
            self.post_login(self.admin.email).status_code, 429
        )
        self.assert_no_session()

    def test_counter_is_shared_across_wrong_and_blocked_attempts(self):
        cache.clear()
        key = "web-login-attempts:127.0.0.1"
        self.assertEqual(cache.get(key), None)
        self.post_login("nobody@web.test")
        self.assertEqual(cache.get(key), 1)


class RoleGateTests(WebDashboardTestCase):
    """Session already exists -- the gate must still refuse."""

    def test_citizen_gets_403_on_every_page(self):
        self.client.force_login(self.citizen)
        for name in ALL_PAGES:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)
                self.assertTemplateUsed(response, "web/forbidden.html")
        # The refusal page must not advertise admin-only sections.
        self.assertNotContains(
            self.client.get(reverse("web:overview")),
            "Credit rules",
            status_code=403,
        )

    def test_collector_gets_403_on_every_page(self):
        self.client.force_login(self.collector)
        for name in ALL_PAGES:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_plant_manager_gets_shared_pages_only(self):
        self.client.force_login(self.manager)
        for name in SHARED_PAGES:
            with self.subTest(page=name):
                self.assertEqual(
                    self.client.get(reverse(name)).status_code, 200
                )
        for name in ADMIN_PAGES:
            with self.subTest(page=name):
                self.assertEqual(
                    self.client.get(reverse(name)).status_code, 403
                )

    def test_administrator_gets_every_page(self):
        self.client.force_login(self.admin)
        for name in ALL_PAGES:
            with self.subTest(page=name):
                self.assertEqual(
                    self.client.get(reverse(name)).status_code, 200
                )
        # Approve is POST-only even for an administrator.
        rule = EcoCreditRule.objects.create(
            name="Read check", version=1, factor=Decimal("1.0000")
        )
        response = self.client.get(
            reverse("web:credit-rule-approve", args=[rule.pk])
        )
        self.assertEqual(response.status_code, 405)

    def test_navigation_hides_admin_links_from_managers(self):
        self.client.force_login(self.manager)
        overview = self.client.get(reverse("web:overview"))
        self.assertContains(overview, "Review queue")
        self.assertNotContains(overview, ">Accounts<")
        self.assertNotContains(overview, "Credit rules")
        self.assertNotContains(overview, "Django Admin")

    def test_django_admin_link_requires_staff_administrator(self):
        self.client.force_login(self.admin)
        overview = self.client.get(reverse("web:overview"))
        self.assertNotContains(overview, "Django Admin")

        self.admin.is_staff = True
        self.admin.save(update_fields=("is_staff",))
        self.client.force_login(self.admin)
        overview = self.client.get(reverse("web:overview"))
        self.assertContains(
            overview,
            f'href="{reverse("admin:index")}"',
        )
        self.assertContains(overview, "Django Admin")

    def test_navigation_includes_the_operation_pages(self):
        self.client.force_login(self.manager)
        overview = self.client.get(reverse("web:overview"))
        self.assertContains(overview, ">Waste reports<")
        self.assertContains(overview, ">Routes<")
        self.assertContains(overview, ">Collection<")


class LiveDataTests(WebDashboardTestCase):
    """Seeded with KNOWN values; every assertion is hand-computed."""

    def setUp(self) -> None:
        super().setUp()
        self.measured = make_report(
            self.citizen,
            weight_value="1.25",
            weight_unit="kg",
            weight_kg="1.250",
            weight_source="scale_measured",
        )
        self.entered = make_report(
            self.citizen,
            weight_value="2.75",
            weight_unit="kg",
            weight_kg="2.750",
            weight_source="user_entered",
        )
        self.flagged = make_job(self.citizen, needs_human_review=True)
        self.resolved_job = make_job(self.citizen, needs_human_review=True)
        ClassificationCorrection.objects.create(
            job=self.resolved_job,
            original_category="unknown",
            corrected_category="plastic_bottle",
            reviewer=self.manager,
            reason="visible bottle",
        )
        self.clean_job = make_job(
            self.citizen, needs_human_review=False, is_unknown=False
        )
        self.request = CollectionRequest.objects.create(
            requested_by=self.citizen,
            note="pick up bottles",
            estimated_weight_kg=Decimal("5.50"),
        )
        self.plant_with = Plant.objects.create(
            name="Alpha plant",
            latitude=Decimal("6.500000"),
            longitude=Decimal("3.400000"),
        )
        CapacitySnapshot.objects.create(
            plant=self.plant_with, available_kg=Decimal("50.00")
        )
        self.plant_without = Plant.objects.create(
            name="Beta plant",
            latitude=Decimal("7.250000"),
            longitude=Decimal("3.900000"),
        )

    def overview(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("web:overview"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/overview.html")
        return response

    def test_overview_matches_the_seeded_database(self):
        response = self.overview()
        summary = response.context["summary"]

        self.assertEqual(summary["reports"]["total"], 2)
        self.assertEqual(summary["weight"]["total_reported_kg"], 4.0)
        self.assertEqual(
            summary["weight"]["by_source_kg"],
            {"scale_measured": 1.25, "user_entered": 2.75, "unknown": 0.0},
        )
        self.assertEqual(summary["classifications"]["total"], 3)
        self.assertEqual(summary["classifications"]["corrected_count"], 1)
        self.assertEqual(summary["corrections"]["total"], 1)

        self.assertEqual(response.context["collection"]["total"], 1)
        self.assertEqual(response.context["collection"]["open"], 1)
        self.assertEqual(
            response.context["plants"]["total"], 2
        )
        self.assertEqual(response.context["plants"]["active"], 2)
        # Only the unresolved flagged job is queued (the corrected one
        # is not), mirroring the API worklist.
        self.assertEqual(response.context["review_queue_count"], 1)

        trends = response.context["trends"]
        self.assertEqual(trends["totals"]["reports"], 2)
        self.assertEqual(trends["totals"]["classifications"], 3)
        self.assertEqual(len(trends["series"]), 30)
        self.assertEqual(len(response.context["trend_rows"]), 30)

    def test_overview_renders_the_real_weight_and_provenance_labels(self):
        response = self.overview()
        self.assertContains(response, "4.000")  # 1.25 + 2.75 kg
        self.assertContains(response, "scale_measured")
        self.assertContains(response, "user_entered")
        self.assertContains(response, "self-reported")

    def test_classifier_state_is_shown_verbatim_not_invented(self):
        job = make_job(
            self.citizen,
            model_version="yolo=not_trained|ocr=not_configured",
        )
        response = self.overview()
        self.assertContains(response, "yolo=not_trained|ocr=not_configured")
        counts = {
            row["model_version"]: row["n"]
            for row in response.context["model_versions"]
        }
        self.assertEqual(counts[job.model_version], 1)
        self.assertEqual(counts["yolo=not_configured|ocr=not_configured"], 3)

    def test_empty_database_renders_honest_zeros_and_empty_states(self):
        # No seeded rows at all: nothing but zeros + empty copy may show.
        for model in (
            WasteReport,
            ClassificationJob,
            ClassificationCorrection,
            CollectionRequest,
            Plant,
        ):
            model.objects.all().delete()

        response = self.overview()
        summary = response.context["summary"]
        self.assertEqual(summary["reports"]["total"], 0)
        self.assertEqual(summary["weight"]["total_reported_kg"], 0.0)
        self.assertEqual(summary["classifications"]["total"], 0)
        self.assertEqual(response.context["collection"]["total"], 0)
        self.assertEqual(response.context["collection"]["open"], 0)
        self.assertEqual(response.context["plants"]["total"], 0)
        self.assertEqual(response.context["review_queue_count"], 0)
        self.assertEqual(response.context["model_versions"], [])

        self.assertContains(response, "No classification jobs yet.")
        self.assertContains(response, "No report has a category yet.")
        self.assertEqual(response.context["trends"]["totals"]["reports"], 0)

    def test_collection_page_lists_the_real_request_with_estimate_label(
        self,
    ):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("web:collection"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/collection.html")
        rows = response.context["requests"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].pk, self.request.pk)
        self.assertEqual(rows[0].requested_by, self.citizen)
        self.assertContains(response, "5.50")
        self.assertContains(
            response, "user-entered estimate, not a measurement"
        )

    def test_plants_page_shows_snapshot_or_honest_gap(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("web:plants"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/plants.html")
        rows = {row["plant"].pk: row["latest"] for row in response.context["rows"]}
        self.assertIsNotNone(rows[self.plant_with.pk])
        self.assertIsNone(rows[self.plant_without.pk])
        self.assertContains(response, "50.00")
        self.assertContains(response, "No capacity data recorded")
        self.assertContains(response, "reference figure")

    def test_review_queue_page_uses_the_api_worklist(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("web:review"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/review.html")
        jobs = response.context["jobs"]
        self.assertEqual(response.context["total"], 1)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].pk, self.flagged.pk)

    def test_users_page_lists_the_seeded_accounts_and_role_counts(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("web:users"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/users.html")
        self.assertEqual(response.context["total"], 4)
        emails = {row.email for row in response.context["users"]}
        self.assertEqual(
            emails,
            {
                self.admin.email,
                self.manager.email,
                self.citizen.email,
                self.collector.email,
            },
        )
        counts = {
            row["role"]: row["n"] for row in response.context["role_counts"]
        }
        self.assertEqual(counts[User.Role.ADMINISTRATOR], 1)
        self.assertEqual(counts[User.Role.PLANT_MANAGER], 1)
        self.assertEqual(counts[User.Role.CITIZEN], 1)
        self.assertEqual(counts[User.Role.COLLECTOR], 1)
        self.assertContains(response, self.admin.email)

    def test_dashboard_session_grants_no_api_access(self):
        self.login_as(self.admin)
        api = self.client.get("/api/v1/analytics/summary/")
        self.assertEqual(api.status_code, 401)


class CreditApprovalTests(WebDashboardTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.rule = EcoCreditRule.objects.create(
            name="Reported plastic credit",
            version=1,
            factor=Decimal("2.5000"),
        )
        self.approve_url = reverse(
            "web:credit-rule-approve", args=[self.rule.pk]
        )

    def test_administrator_approval_is_persisted_by_the_shared_service(
        self,
    ):
        self.client.force_login(self.admin)
        response = self.client.post(self.approve_url)
        self.assertRedirects(
            response, reverse("web:credits"), fetch_redirect_response=False
        )

        self.rule.refresh_from_db()
        self.assertIsNotNone(self.rule.approved_at)
        self.assertEqual(self.rule.approved_by, self.admin)
        self.assertTrue(self.rule.is_active)

        page = self.client.get(reverse("web:credits"))
        self.assertContains(page, "Approved &middot; active")
        self.assertContains(page, self.admin.email)

    def test_manager_cannot_approve_and_rule_is_untouched(self):
        self.client.force_login(self.manager)
        response = self.client.post(self.approve_url)
        self.assertEqual(response.status_code, 403)
        self.rule.refresh_from_db()
        self.assertIsNone(self.rule.approved_at)
        self.assertFalse(self.rule.is_active)

    def test_citizen_cannot_approve(self):
        self.client.force_login(self.citizen)
        response = self.client.post(self.approve_url)
        self.assertEqual(response.status_code, 403)
        self.rule.refresh_from_db()
        self.assertIsNone(self.rule.approved_at)

    def test_anonymous_cannot_approve(self):
        response = self.client.post(self.approve_url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("web:login")))
        self.rule.refresh_from_db()
        self.assertIsNone(self.rule.approved_at)

    def test_second_approval_does_not_rewrite_history(self):
        self.client.force_login(self.admin)
        self.client.post(self.approve_url)
        self.rule.refresh_from_db()
        first_stamp = self.rule.approved_at

        again = self.client.post(self.approve_url)
        self.assertEqual(again.status_code, 302)
        self.rule.refresh_from_db()
        self.assertEqual(self.rule.approved_at, first_stamp)
        self.assertEqual(self.rule.approved_by, self.admin)

    def test_approving_a_new_version_supersedes_the_old_one(self):
        self.client.force_login(self.admin)
        self.client.post(self.approve_url)
        self.rule.refresh_from_db()
        self.assertTrue(self.rule.is_active)

        newer = EcoCreditRule.objects.create(
            name=self.rule.name, version=2, factor=Decimal("3.0000")
        )
        response = self.client.post(
            reverse("web:credit-rule-approve", args=[newer.pk])
        )
        self.assertEqual(response.status_code, 302)

        self.rule.refresh_from_db()
        newer.refresh_from_db()
        self.assertFalse(self.rule.is_active)
        self.assertTrue(newer.is_active)
        self.assertEqual(newer.approved_by, self.admin)

    def test_credits_page_separates_pending_from_approved(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("web:credits"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "web/credits.html")
        self.assertEqual(response.context["pending"], 1)
        self.assertContains(response, "Awaiting approval")
        self.assertContains(response, reverse("web:credit-rule-approve",
                                             args=[self.rule.pk]))


class AccountCreationTests(WebDashboardTestCase):
    """The dashboard Add-account form (administrator-only role assignment).

    Self-registration always creates a citizen (API mass-assignment
    protection), so THIS endpoint is the only in-app way to mint a
    collector / plant manager / administrator. It must therefore be:
    admin-only in the backend, CSRF-protected, validated (unique email,
    password strength, real role) and it must hash the password.
    """

    NEW_PASSWORD = "NewUser2026!"

    def post_create(self, **overrides):
        payload = {
            "email": "newperson@new.test",
            "first_name": "New",
            "last_name": "Person",
            "role": "collector",
            "password": self.NEW_PASSWORD,
        }
        payload.update(overrides)
        return self.client.post(reverse("web:users"), payload)

    # --- rendering ---------------------------------------------------
    def test_users_page_renders_the_add_account_form(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("web:users"))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/users.html")
        self.assertContains(page, 'action="%s"' % reverse("web:users"))
        self.assertContains(page, "csrfmiddlewaretoken")
        self.assertContains(page, "Add account")
        # Role choices come from the model, never hardcoded in the view.
        self.assertContains(page, 'value="collector"')
        self.assertContains(page, 'value="plant_manager"')

    # --- allowed creation --------------------------------------------
    def test_administrator_can_create_accounts_in_every_role(self):
        self.client.force_login(self.admin)
        for role in ("citizen", "collector", "plant_manager", "administrator"):
            response = self.post_create(
                email=f"{role}@new.test", role=role
            )
            self.assertEqual(response.status_code, 302, role)
            user = User.objects.get(email=f"{role}@new.test")
            self.assertEqual(user.role, role, role)
            self.assertTrue(user.check_password(self.NEW_PASSWORD), role)
            self.assertEqual(user.first_name, "New")
        # Four success flashes rendered on the next GET, then consumed.
        page = self.client.get(reverse("web:users"))
        self.assertContains(page, "created as", count=4)

    # --- access control ----------------------------------------------
    def test_non_admin_sessions_are_refused_and_nothing_is_created(self):
        for account in (self.citizen, self.collector, self.manager):
            self.client.force_login(account)
            response = self.post_create(
                email=f"made-by-{account.role}@new.test"
            )
            self.assertEqual(response.status_code, 403, account.role)
        self.assertEqual(User.objects.count(), 4)  # seeded rows only

    def test_anonymous_post_is_sent_to_login_and_creates_nothing(self):
        response = self.post_create(email="anon@new.test")
        self.assertRedirects(
            response,
            f"{reverse('web:login')}?next={reverse('web:users')}",
            fetch_redirect_response=False,
        )
        self.assertFalse(User.objects.filter(email="anon@new.test").exists())

    def test_csrf_is_required_for_account_creation_post(self):
        strict = Client(enforce_csrf_checks=True)
        response = strict.post(reverse("web:users"), {
            "email": "csrf@new.test",
            "role": "collector",
            "password": self.NEW_PASSWORD,
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(email="csrf@new.test").exists())

    # --- validation ----------------------------------------------------
    def test_duplicate_email_is_rejected_case_insensitively(self):
        self.client.force_login(self.admin)
        response = self.post_create(email="ADMIN@WEB.TEST")
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("web:users"))
        self.assertContains(page, "Account not created")
        self.assertContains(page, "already exists")
        self.assertEqual(User.objects.count(), 4)

    def test_weak_password_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.post_create(password="123456")
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("web:users"))
        self.assertContains(page, "Account not created")
        self.assertFalse(User.objects.filter(email="newperson@new.test").exists())

    def test_unknown_role_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.post_create(role="root")
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("web:users"))
        self.assertContains(page, "Account not created")
        self.assertFalse(User.objects.filter(email="newperson@new.test").exists())


# ===========================================================================
# Phase A: operational pages (waste reports, collection actions, routes,
# plant management) -- the dashboard half of the citizen/collector split
# (docs/DECISIONS.md D-025). Everything here must be enforced by the
# BACKEND: role gates, CSRF, state machines and model invariants.
# ===========================================================================
class WasteReportsPageTests(WebDashboardTestCase):
    """GET is a filtered worklist; status moves are admin-only POSTs."""

    def setUp(self) -> None:
        super().setUp()
        self.submitted = make_report(self.citizen)
        self.under_review = make_report(
            self.citizen, status="under_review"
        )
        self.resolved = make_report(self.citizen, status="resolved")

    def test_manager_gets_a_read_only_report_list(self):
        self.client.force_login(self.manager)
        page = self.client.get(reverse("web:reports"))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/reports.html")
        self.assertFalse(page.context["can_act"])
        self.assertEqual(len(page.context["rows"]), 3)
        # No action control is rendered for a read-only role.
        self.assertNotContains(page, 'name="report_id"')
        self.assertContains(page, "read-only")

    def test_admin_sees_only_legal_targets_per_report(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("web:reports"))
        self.assertTrue(page.context["can_act"])
        targets = {
            row["report"].pk: [value for value, _ in row["targets"]]
            for row in page.context["rows"]
        }
        # submitted -> under review / rejected, never straight to resolved
        self.assertEqual(
            sorted(targets[self.submitted.pk]),
            ["rejected", "under_review"],
        )
        # Terminal states offer no move at all.
        self.assertEqual(targets[self.resolved.pk], [])
        self.assertContains(page, 'name="report_id"')
        self.assertContains(page, "no legal move")

    def test_admin_applies_a_legal_transition(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:reports"),
            {"report_id": self.submitted.pk, "status": "under_review"},
        )
        self.assertEqual(response.status_code, 302)
        self.submitted.refresh_from_db()
        self.assertEqual(self.submitted.status, "under_review")
        page = self.client.get(reverse("web:reports"))
        self.assertContains(
            page, f"Report #{self.submitted.pk} is now Under review"
        )

    def test_illegal_transition_is_refused_and_changes_nothing(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:reports"),
            {"report_id": self.resolved.pk, "status": "under_review"},
        )
        self.assertEqual(response.status_code, 302)
        self.resolved.refresh_from_db()
        self.assertEqual(self.resolved.status, "resolved")
        page = self.client.get(reverse("web:reports"))
        self.assertContains(page, "cannot move from")

    def test_manager_status_post_is_403_and_changes_nothing(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("web:reports"),
            {"report_id": self.submitted.pk, "status": "resolved"},
        )
        self.assertEqual(response.status_code, 403)
        self.submitted.refresh_from_db()
        self.assertEqual(self.submitted.status, "submitted")

    def test_csrf_is_required_for_the_status_post(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin)
        response = strict.post(
            reverse("web:reports"),
            {"report_id": self.submitted.pk, "status": "rejected"},
        )
        self.assertEqual(response.status_code, 403)
        self.submitted.refresh_from_db()
        self.assertEqual(self.submitted.status, "submitted")

    def test_status_filter_is_honoured_and_junk_filter_is_ignored(self):
        self.client.force_login(self.admin)
        filtered = self.client.get(
            reverse("web:reports") + "?status=resolved"
        )
        self.assertEqual(len(filtered.context["rows"]), 1)
        self.assertEqual(
            filtered.context["rows"][0]["report"].pk, self.resolved.pk
        )
        junk = self.client.get(reverse("web:reports") + "?status=bogus")
        self.assertEqual(len(junk.context["rows"]), 3)

    def test_empty_database_renders_an_honest_empty_state(self):
        WasteReport.objects.all().delete()
        self.client.force_login(self.admin)
        page = self.client.get(reverse("web:reports"))
        self.assertEqual(page.context["total"], 0)
        self.assertContains(page, "No waste reports recorded yet.")


class CollectionDetailTests(WebDashboardTestCase):
    """Assign + transition POSTs delegate to the same services as the API."""

    def setUp(self) -> None:
        super().setUp()
        self.second_collector = User.objects.create_user(
            email="collector2@web.test",
            password=PASSWORD,
            role=User.Role.COLLECTOR,
        )
        self.request_row = CollectionRequest.objects.create(
            requested_by=self.citizen,
            note="pick up bottles",
            estimated_weight_kg=Decimal("5.50"),
            status="requested",
        )
        self.url = reverse(
            "web:collection-detail", args=[self.request_row.pk]
        )

    def detail(self):
        return self.client.get(self.url)

    def test_detail_page_shows_the_real_request_and_empty_history(self):
        self.client.force_login(self.manager)
        page = self.detail()
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/collection_detail.html")
        self.assertEqual(
            page.context["collection_request"], self.request_row
        )
        self.assertContains(page, "pick up bottles")
        self.assertContains(page, "No status events recorded yet.")
        self.assertContains(page, "Never assigned.")
        self.assertContains(page, "user-entered estimate")
        # requested -> accepted / assigned / cancelled / rejected /
        # scheduled (sorted). accepted + rejected were added for the
        # plant request workflow (spec section 7), so the dashboard
        # offers all five legal targets.
        self.assertEqual(
            [value for value, _ in page.context["allowed_targets"]],
            [
                "accepted",
                "assigned",
                "cancelled",
                "rejected",
                "scheduled",
            ],
        )

    def test_assign_action_assigns_and_moves_the_request(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url,
            {"action": "assign", "collector": self.collector.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "assigned")
        assignment = Assignment.objects.get(request=self.request_row)
        self.assertEqual(assignment.collector, self.collector)
        self.assertEqual(assignment.assigned_by, self.manager)
        self.assertTrue(assignment.active)
        page = self.detail()
        self.assertContains(page, self.collector.email)
        self.assertContains(page, "assigned to")

    def test_assigning_a_non_collector_changes_nothing(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {"action": "assign", "collector": self.citizen.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Assignment.objects.exists())
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "requested")
        page = self.detail()
        self.assertContains(page, "Assignment failed")

    def test_terminal_request_cannot_be_assigned(self):
        self.request_row.status = "completed"
        self.request_row.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {"action": "assign", "collector": self.collector.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Assignment.objects.exists())
        page = self.detail()
        self.assertContains(page, "terminal request cannot be assigned")

    def test_transition_applies_a_legal_move_with_an_audit_event(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url,
            {
                "action": "transition",
                "to_status": "scheduled",
                "note": "fleet free",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "scheduled")
        event = StatusEvent.objects.get(request=self.request_row)
        self.assertEqual(event.from_status, "requested")
        self.assertEqual(event.to_status, "scheduled")
        self.assertEqual(event.actor, self.manager)
        self.assertEqual(event.note, "fleet free")

    def test_illegal_transition_is_refused(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {"action": "transition", "to_status": "completed"},
        )
        self.assertEqual(response.status_code, 302)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "requested")
        self.assertFalse(StatusEvent.objects.exists())
        page = self.detail()
        self.assertContains(page, "Status not changed")

    def test_citizen_session_is_refused_with_403(self):
        self.client.force_login(self.citizen)
        response = self.client.post(
            self.url,
            {"action": "transition", "to_status": "cancelled"},
        )
        self.assertEqual(response.status_code, 403)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "requested")

    def test_csrf_is_required_for_actions(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin)
        response = strict.post(
            self.url,
            {"action": "transition", "to_status": "scheduled"},
        )
        self.assertEqual(response.status_code, 403)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, "requested")

    def test_completing_the_last_stop_completes_the_route(self):
        routable = CollectionRequest.objects.create(
            requested_by=self.citizen,
            status="assigned",
            location_consent=True,
            latitude=Decimal("0.000000"),
            longitude=Decimal("0.001000"),
        )
        route = plan_route(
            collector=self.collector,
            service_date=date(2026, 12, 1),
            created_by=self.manager,
        )
        url = reverse("web:collection-detail", args=[routable.pk])
        self.client.force_login(self.manager)

        self.client.post(
            url, {"action": "transition", "to_status": "in_progress"}
        )
        routable.refresh_from_db()
        route.refresh_from_db()
        self.assertEqual(routable.status, "in_progress")
        self.assertEqual(route.status, "planned")

        self.client.post(
            url, {"action": "transition", "to_status": "completed"}
        )
        routable.refresh_from_db()
        route.refresh_from_db()
        self.assertEqual(routable.status, "completed")
        self.assertEqual(route.status, "completed")


class RoutesPageTests(WebDashboardTestCase):
    """Plan + list + reorder pages (dispatcher work moved from the app)."""

    def setUp(self) -> None:
        super().setUp()
        self.routable_a = CollectionRequest.objects.create(
            requested_by=self.citizen,
            status="scheduled",
            location_consent=True,
            latitude=Decimal("0.000000"),
            longitude=Decimal("0.000000"),
        )
        self.routable_b = CollectionRequest.objects.create(
            requested_by=self.citizen,
            status="scheduled",
            location_consent=True,
            latitude=Decimal("0.000000"),
            longitude=Decimal("0.001000"),
        )
        self.unroutable = CollectionRequest.objects.create(
            requested_by=self.citizen, status="requested"
        )

    def plan(self) -> Route:
        return plan_route(
            collector=self.collector,
            service_date=date(2026, 12, 1),
            created_by=self.manager,
        )

    @staticmethod
    def stop_order(route: Route) -> list[int]:
        return [
            stop.request_id
            for stop in route.stops.order_by("sequence")
        ]

    def test_routes_page_lists_planned_routes(self):
        route = self.plan()
        self.client.force_login(self.manager)
        page = self.client.get(reverse("web:routes"))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/routes.html")
        self.assertEqual(len(page.context["routes"]), 1)
        self.assertContains(
            page, f'href="{reverse("web:route-detail", args=[route.pk])}"'
        )

    def test_plan_form_creates_a_route_and_redirects_to_its_detail(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:routes"),
            {
                "collector": self.collector.pk,
                "service_date": "2026-12-01",
            },
        )
        route = Route.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url, reverse("web:route-detail", args=[route.pk])
        )
        self.assertEqual(route.collector, self.collector)
        self.assertEqual(route.created_by, self.admin)
        # Only the two routable requests are taken; the unroutable one
        # is never silently included.
        self.assertEqual(
            set(self.stop_order(route)),
            {self.routable_a.pk, self.routable_b.pk},
        )
        page = self.client.get(reverse("web:route-detail", args=[route.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/route_detail.html")
        self.assertEqual(len(page.context["stops"]), 2)
        self.assertIn("speed_kmh", page.context["assumptions_json"])
        self.assertContains(page, "No manual reorders recorded.")

    def test_planning_without_routable_requests_is_an_honest_error(self):
        CollectionRequest.objects.all().delete()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:routes"),
            {
                "collector": self.collector.pk,
                "service_date": "2026-12-01",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("web:routes"))
        self.assertEqual(Route.objects.count(), 0)
        page = self.client.get(reverse("web:routes"))
        self.assertContains(page, "No routable requests")

    def test_citizens_cannot_plan_routes(self):
        self.client.force_login(self.citizen)
        response = self.client.post(
            reverse("web:routes"),
            {
                "collector": self.collector.pk,
                "service_date": "2026-12-01",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Route.objects.count(), 0)

    def test_csrf_is_required_for_the_plan_post(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin)
        response = strict.post(
            reverse("web:routes"),
            {
                "collector": self.collector.pk,
                "service_date": "2026-12-01",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Route.objects.count(), 0)

    def test_reordering_a_stop_recomputes_and_records_audit(self):
        route = self.plan()
        before = self.stop_order(route)
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("web:route-detail", args=[route.pk]),
            {"request_id": before[0], "direction": "down"},
        )
        self.assertEqual(response.status_code, 302)
        route.refresh_from_db()
        self.assertEqual(self.stop_order(route), [before[1], before[0]])
        self.assertEqual(route.audit_events.count(), 1)
        self.assertEqual(
            route.audit_events.first().actor, self.manager
        )
        # Distances were recomputed, not left stale: the new first stop
        # has no previous leg.
        first = route.stops.order_by("sequence").first()
        self.assertIsNone(first.distance_from_previous_m)
        page = self.client.get(
            reverse("web:route-detail", args=[route.pk])
        )
        self.assertContains(page, "stop order updated")

    def test_completed_route_cannot_be_reordered(self):
        route = self.plan()
        before = self.stop_order(route)
        route.status = Route.Status.COMPLETED
        route.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:route-detail", args=[route.pk]),
            {"request_id": before[0], "direction": "down"},
        )
        self.assertEqual(response.status_code, 302)
        route.refresh_from_db()
        self.assertEqual(self.stop_order(route), before)
        self.assertEqual(route.audit_events.count(), 0)
        page = self.client.get(
            reverse("web:route-detail", args=[route.pk])
        )
        self.assertContains(page, "Only planned routes can be reordered")

    def test_moving_the_first_stop_up_is_a_no_op_warning(self):
        route = self.plan()
        before = self.stop_order(route)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:route-detail", args=[route.pk]),
            {"request_id": before[0], "direction": "up"},
        )
        self.assertEqual(response.status_code, 302)
        route.refresh_from_db()
        self.assertEqual(self.stop_order(route), before)
        self.assertEqual(route.audit_events.count(), 0)
        page = self.client.get(
            reverse("web:route-detail", args=[route.pk])
        )
        self.assertContains(page, "already at the top")

    def test_empty_routes_page_renders_an_honest_empty_state(self):
        CollectionRequest.objects.all().delete()
        self.client.force_login(self.manager)
        page = self.client.get(reverse("web:routes"))
        self.assertEqual(page.context["total"], 0)
        self.assertContains(page, "No routes planned yet.")


class PlantsManagementTests(WebDashboardTestCase):
    """Admin CRUD + materials, manager capacity (same rules as the API)."""

    def setUp(self) -> None:
        super().setUp()
        # Migration 0002 already seeds a "pet" category; use a slug
        # that exists only in this test.
        self.category = WasteCategory.objects.create(
            name="Phase A PET", slug="phase-a-pet"
        )
        self.plant = Plant.objects.create(
            name="Alpha plant",
            latitude=Decimal("6.500000"),
            longitude=Decimal("3.400000"),
        )

    @staticmethod
    def plant_payload(**overrides) -> dict:
        payload = {
            "name": "Beta plant",
            "latitude": "7.250000",
            "longitude": "3.900000",
            "address": "Kozhikode, Kerala",
            "contact_email": "plant@pyrox.example",
            "contact_phone": "+234 000",
            "operating_status": "active",
            "daily_capacity_kg": "1500.00",
            "min_waste_kg": "50.00",
            "max_contamination_percent": "5.00",
            "collection_radius_km": "30.0",
            "accepted_materials": ["hdpe", "pp", "ldpe"],
            "available_kg": "300.00",
            "receiving_constraints": "Gate hours 8-16",
        }
        payload.update(overrides)
        return payload

    def test_admin_creates_a_plant_through_the_form(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:plant-new"), self.plant_payload()
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("web:plants"))
        plant = Plant.objects.get(name="Beta plant")
        self.assertEqual(plant.address, "Kozhikode, Kerala")
        self.assertEqual(plant.daily_capacity_kg, Decimal("1500.00"))
        # Minimum registration details (2026-11-20).
        self.assertEqual(plant.min_waste_kg, Decimal("50.00"))
        self.assertEqual(
            plant.max_contamination_percent, Decimal("5.00")
        )
        self.assertEqual(plant.collection_radius_km, Decimal("30.0"))
        accepted = set(
            plant.accepted_materials.values_list(
                "category__slug", flat=True
            )
        )
        self.assertEqual(accepted, {"hdpe", "pp", "ldpe"})
        snapshot = plant.latest_capacity_snapshot()
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.available_kg, Decimal("300.00"))
        self.assertEqual(snapshot.total_kg, Decimal("1500.00"))
        self.assertEqual(snapshot.provenance, "user_entered")
        self.assertEqual(snapshot.recorded_by, self.admin)
        page = self.client.get(reverse("web:plants"))
        self.assertContains(page, "Plant &#x27;Beta plant&#x27; created.")

    def test_duplicate_plant_name_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:plant-new"),
            self.plant_payload(name="Alpha plant"),
        )
        self.assertEqual(response.status_code, 200)  # bound form + errors
        self.assertTemplateUsed(response, "web/plant_form.html")
        self.assertContains(response, "already exists")
        self.assertEqual(Plant.objects.count(), 1)

    def test_out_of_range_coordinates_are_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:plant-new"),
            self.plant_payload(latitude="999"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Plant.objects.count(), 1)
        self.assertFalse(Plant.objects.filter(name="Beta plant").exists())

    def test_manager_cannot_create_or_edit_plants(self):
        self.client.force_login(self.manager)
        self.assertEqual(
            self.client.get(reverse("web:plant-new")).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                reverse("web:plant-new"), self.plant_payload()
            ).status_code,
            403,
        )
        edit = reverse("web:plant-edit", args=[self.plant.pk])
        self.assertEqual(self.client.get(edit).status_code, 403)
        self.assertEqual(
            self.client.post(edit, self.plant_payload()).status_code, 403
        )
        self.assertEqual(Plant.objects.count(), 1)
        self.plant.refresh_from_db()
        self.assertEqual(self.plant.address, "")

    def test_admin_edits_a_plant(self):
        self.client.force_login(self.admin)
        edit = reverse("web:plant-edit", args=[self.plant.pk])
        page = self.client.get(edit)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["form"].initial["name"], "Alpha plant")
        response = self.client.post(
            edit,
            self.plant_payload(
                name="Alpha plant",
                latitude="6.500000",
                longitude="3.400000",
                address="Renamed gate",
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.plant.refresh_from_db()
        self.assertEqual(self.plant.address, "Renamed gate")

    def test_manager_records_a_capacity_snapshot(self):
        url = reverse("web:plant-capacity", args=[self.plant.pk])
        self.client.force_login(self.manager)
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "web/plant_capacity.html")
        self.assertContains(page, "No capacity readings recorded yet.")
        response = self.client.post(
            url,
            {
                "snapshot_date": timezone.localdate().isoformat(),
                "available_kg": "10.00",
                "total_kg": "50.00",
                "provenance": "measured",
                "note": "weighbridge",
            },
        )
        self.assertEqual(response.status_code, 302)
        snapshot = CapacitySnapshot.objects.get(plant=self.plant)
        self.assertEqual(snapshot.recorded_by, self.manager)
        self.assertEqual(snapshot.provenance, "measured")
        self.assertEqual(snapshot.available_kg, Decimal("10.00"))
        page = self.client.get(url)
        self.assertContains(page, "weighbridge")
        self.assertContains(page, "recorded as")

    def test_capacity_reading_cannot_exceed_the_total(self):
        url = reverse("web:plant-capacity", args=[self.plant.pk])
        self.client.force_login(self.admin)
        response = self.client.post(
            url,
            {
                "snapshot_date": timezone.localdate().isoformat(),
                "available_kg": "60.00",
                "total_kg": "50.00",
                "provenance": "user_entered",
                "note": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot exceed")
        self.assertEqual(CapacitySnapshot.objects.count(), 0)

    def test_capacity_page_is_forbidden_to_citizens(self):
        self.client.force_login(self.citizen)
        url = reverse("web:plant-capacity", args=[self.plant.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(
                url,
                {
                    "snapshot_date": timezone.localdate().isoformat(),
                    "available_kg": "1.00",
                    "provenance": "measured",
                },
            ).status_code,
            403,
        )
        self.assertEqual(CapacitySnapshot.objects.count(), 0)

    def test_admin_replaces_the_material_set(self):
        url = reverse("web:plant-materials", args=[self.plant.pk])
        self.client.force_login(self.admin)
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "No material decisions recorded")

        response = self.client.post(
            url, {"accepted": [str(self.category.pk)]}
        )
        self.assertEqual(response.status_code, 302)
        row = self.plant.accepted_materials.get()
        self.assertEqual(row.category, self.category)
        self.assertTrue(row.is_accepted)

        # Replace-all: the SAME category flips to an explicit refusal
        # and the set still holds exactly one row.
        response = self.client.post(
            url, {"rejected": [str(self.category.pk)]}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.plant.accepted_materials.count(), 1)
        row = self.plant.accepted_materials.get()
        self.assertFalse(row.is_accepted)

    def test_material_cannot_be_accepted_and_rejected(self):
        url = reverse("web:plant-materials", args=[self.plant.pk])
        self.client.force_login(self.admin)
        response = self.client.post(
            url,
            {
                "accepted": [str(self.category.pk)],
                "rejected": [str(self.category.pk)],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be both")
        self.assertEqual(self.plant.accepted_materials.count(), 0)

    def test_manager_cannot_open_the_materials_editor(self):
        url = reverse("web:plant-materials", args=[self.plant.pk])
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(
                url, {"accepted": [str(self.category.pk)]}
            ).status_code,
            403,
        )
        self.assertEqual(self.plant.accepted_materials.count(), 0)


class OptimizationMapTests(WebDashboardTestCase):
    def test_map_uses_attributed_carto_tiles_and_reports_tile_errors(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("web:optimization"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "https://tile.openstreetmap.de/{z}/{x}/{y}.png",
        )
        self.assertNotContains(response, "basemaps.cartocdn.com")
        self.assertContains(response, "&copy; OpenStreetMap contributors")
        self.assertContains(
            response,
            "Base map tiles could not be loaded; markers and routes "
            "remain available.",
        )
