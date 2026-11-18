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
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.classification.models import (
    ClassificationCorrection,
    ClassificationJob,
)
from apps.collection.models import CollectionRequest
from apps.credits.models import EcoCreditRule
from apps.plants.models import CapacitySnapshot, Plant
from apps.waste.models import WasteReport

from tests.test_analytics_api import make_report
from tests.test_corrections import make_job

PASSWORD = "WebDash2026!"

SHARED_PAGES = ("web:overview", "web:collection", "web:plants", "web:review")
ADMIN_PAGES = ("web:users", "web:credits")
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
