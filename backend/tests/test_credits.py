"""Phase 10: EcoCredit rules, accounts and the immutable ledger.

Honesty rules asserted here (MASTER section 5.13):

* the formula is explicit and administrator-approved -- rules start
  inactive, only approval activates them, and the ONLY computation is
  `credits = factor * quantity_kg` (factor_x_quantity_v1);
* no universal/default credit value exists -- posting without an
  approved rule requires an explicit administrator amount;
* the ledger is immutable (updates and deletes raise) and idempotent
  (the same idempotency_key never double-credits a balance);
* provenance is recorded on every row (rule_derived vs manual_admin);
* citizens see only their own account and ledger.
"""
from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.credits.models import (
    FORMULA_ID,
    FORMULA_TEXT,
    CreditProvenance,
    EcoCreditAccount,
    EcoCreditEstimate,
    EcoCreditRule,
    EcoCreditTransaction,
    TransactionType,
)
from apps.credits.services import (
    approve_rule,
    compute_rule_amount,
    get_account,
    next_version,
    post_transaction,
)

ACCOUNT_API = "/api/v1/credits/account/"
TRANSACTIONS_API = "/api/v1/credits/transactions/"
CREATE_TRANSACTION_API = "/api/v1/credits/transactions/create/"
RULES_API = "/api/v1/credits/rules/"
ESTIMATES_API = "/api/v1/credits/estimates/"

User = get_user_model()


def make_user(email: str, role: str = "citizen") -> User:
    return User.objects.create_user(
        email=email, password="Passw0rd!", role=role
    )


def make_rule(
    name: str = "Reported plastic credit",
    factor: str = "2.5000",
    *,
    version: int = 1,
    active: bool = False,
    approver: User | None = None,
) -> EcoCreditRule:
    rule = EcoCreditRule.objects.create(
        name=name,
        version=version,
        factor=Decimal(factor),
        created_by=approver,
    )
    if active:
        rule = approve_rule(rule, approver=approver)
    return rule


class RuleModelTests(TestCase):
    def test_rule_requires_positive_factor(self):
        with self.assertRaises(ValidationError) as ctx:
            EcoCreditRule.objects.create(
                name="Bad", version=1, factor=Decimal("0")
            )
        self.assertIn("factor", ctx.exception.error_dict)

    def test_rule_rejects_unknown_formula(self):
        with self.assertRaises(ValidationError) as ctx:
            EcoCreditRule.objects.create(
                name="Bad2",
                version=1,
                factor=Decimal("1"),
                formula_id="mystery_formula",
            )
        self.assertIn("formula_id", ctx.exception.error_dict)

    def test_rule_name_version_unique(self):
        EcoCreditRule.objects.create(
            name="N", version=1, factor=Decimal("1")
        )
        # full_clean() runs in save() and reports the clash before the
        # database constraint is ever needed.
        with self.assertRaises(ValidationError):
            EcoCreditRule.objects.create(
                name="N", version=1, factor=Decimal("2")
            )

    def test_next_version_increments_per_name(self):
        self.assertEqual(next_version("fresh"), 1)
        make_rule("fresh", version=1)
        make_rule("fresh", version=2)
        self.assertEqual(next_version("fresh"), 3)
        self.assertEqual(next_version("other"), 1)

    def test_approval_activates_and_supersedes_same_name(self):
        v1 = make_rule(version=1)
        v2 = make_rule(version=2)
        approver = make_user("approver@example.com", "administrator")
        v1 = approve_rule(v1, approver=approver)
        self.assertTrue(v1.is_active)
        self.assertEqual(v1.approved_by_id, approver.pk)
        self.assertIsNotNone(v1.approved_at)

        v2 = approve_rule(v2, approver=approver)
        v1.refresh_from_db()
        self.assertTrue(v2.is_active)
        self.assertFalse(v1.is_active, "only one version active at a time")


class RuleComputationTests(TestCase):
    def test_amount_is_factor_times_quantity(self):
        rule = make_rule(factor="2.5000", active=True)
        self.assertEqual(
            compute_rule_amount(rule, "10"), Decimal("25.0000")
        )

    def test_inactive_rule_refuses_computation(self):
        rule = make_rule(active=False)
        with self.assertRaises(ValidationError) as ctx:
            compute_rule_amount(rule, "10")
        self.assertEqual(
            ctx.exception.error_dict["rule_id"][0].code, "rule_not_active"
        )

    def test_non_positive_quantity_refused(self):
        rule = make_rule(active=True)
        with self.assertRaises(ValidationError):
            compute_rule_amount(rule, "0")
        with self.assertRaises(ValidationError):
            compute_rule_amount(rule, "-5")

    def test_non_numeric_quantity_refused(self):
        rule = make_rule(active=True)
        with self.assertRaises(ValidationError):
            compute_rule_amount(rule, "lots")


class LedgerImmutabilityTests(TestCase):
    def setUp(self):
        self.user = make_user("ledger@example.com")
        self.account = get_account(self.user)

    def _row(self) -> EcoCreditTransaction:
        row, created = post_transaction(
            user=self.user,
            amount=Decimal("10"),
            transaction_type=TransactionType.EARN,
            idempotency_key="immutable-1",
            provenance=CreditProvenance.MANUAL_ADMIN,
        )
        self.assertTrue(created)
        return row

    def test_update_refused(self):
        row = self._row()
        row.amount = Decimal("999")
        with self.assertRaises(ValidationError):
            row.save()

    def test_delete_refused(self):
        row = self._row()
        with self.assertRaises(ValidationError):
            row.delete()
        self.assertTrue(
            EcoCreditTransaction.objects.filter(pk=row.pk).exists()
        )


class IdempotentPostTests(TestCase):
    def setUp(self):
        self.user = make_user("idem@example.com")

    def test_retry_returns_original_and_never_double_credits(self):
        first, created1 = post_transaction(
            user=self.user,
            amount=Decimal("12.5"),
            transaction_type=TransactionType.EARN,
            idempotency_key="same-key",
            provenance=CreditProvenance.MANUAL_ADMIN,
        )
        second, created2 = post_transaction(
            user=self.user,
            amount=Decimal("12.5"),
            transaction_type=TransactionType.EARN,
            idempotency_key="same-key",
            provenance=CreditProvenance.MANUAL_ADMIN,
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(first.pk, second.pk)
        account = EcoCreditAccount.objects.get(user=self.user)
        self.assertEqual(account.balance, Decimal("12.5000"))
        self.assertEqual(
            EcoCreditTransaction.objects.filter(
                idempotency_key="same-key"
            ).count(),
            1,
        )

    def test_missing_key_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            post_transaction(
                user=self.user,
                amount=Decimal("1"),
                transaction_type=TransactionType.EARN,
                idempotency_key="  ",
                provenance=CreditProvenance.MANUAL_ADMIN,
            )
        self.assertIn("idempotency_key", ctx.exception.error_dict)

    def test_balance_cannot_go_negative(self):
        with self.assertRaises(ValidationError) as ctx:
            post_transaction(
                user=self.user,
                amount=Decimal("-5"),
                transaction_type=TransactionType.REVOKE,
                idempotency_key="too-much",
                provenance=CreditProvenance.MANUAL_ADMIN,
            )
        self.assertEqual(
            ctx.exception.error_dict["amount"][0].code,
            "negative_balance",
        )

    def test_sign_rules_per_type(self):
        with self.assertRaises(ValidationError):
            post_transaction(
                user=self.user,
                amount=Decimal("-1"),
                transaction_type=TransactionType.EARN,
                idempotency_key="bad-earn",
                provenance=CreditProvenance.MANUAL_ADMIN,
            )
        with self.assertRaises(ValidationError):
            post_transaction(
                user=self.user,
                amount=Decimal("1"),
                transaction_type=TransactionType.REVOKE,
                idempotency_key="bad-revoke",
                provenance=CreditProvenance.MANUAL_ADMIN,
            )


class CreditApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("admin.credit@example.com", "administrator")
        self.citizen = make_user("citizen.credit@example.com")
        self.other = make_user("other.credit@example.com")

    def test_anonymous_account_is_401(self):
        response = self.client.get(ACCOUNT_API)
        self.assertEqual(
            response.status_code, status.HTTP_401_UNAUTHORIZED
        )

    def test_account_and_ledger_are_own_and_scoped(self):
        post_transaction(
            user=self.citizen,
            amount=Decimal("7"),
            transaction_type=TransactionType.EARN,
            idempotency_key="c-1",
            provenance=CreditProvenance.MANUAL_ADMIN,
        )
        post_transaction(
            user=self.other,
            amount=Decimal("99"),
            transaction_type=TransactionType.EARN,
            idempotency_key="o-1",
            provenance=CreditProvenance.MANUAL_ADMIN,
        )
        self.client.force_authenticate(self.citizen)

        account = self.client.get(ACCOUNT_API)
        self.assertEqual(account.status_code, status.HTTP_200_OK)
        self.assertEqual(
            account.json()["balance"], "7.0000"
        )
        self.assertEqual(account.json()["email"], self.citizen.email)

        ledger = self.client.get(TRANSACTIONS_API)
        self.assertEqual(ledger.status_code, status.HTTP_200_OK)
        rows = ledger.json()["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["idempotency_key"], "c-1")

    def test_citizen_cannot_create_rule_or_post(self):
        self.client.force_authenticate(self.citizen)
        create_rule = self.client.post(
            RULES_API,
            {"name": "sneaky", "factor": "1.0000"},
            format="json",
        )
        self.assertEqual(
            create_rule.status_code, status.HTTP_403_FORBIDDEN
        )
        post = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "amount": "10.0000",
                "transaction_type": "earn",
                "idempotency_key": "sneaky-1",
            },
            format="json",
        )
        self.assertEqual(post.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_creates_versioned_inactive_rules(self):
        self.client.force_authenticate(self.admin)
        first = self.client.post(
            RULES_API,
            {
                "name": "Reported plastic credit",
                "factor": "2.5000",
                "description": "credits per kg reported",
            },
            format="json",
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        body = first.json()
        self.assertEqual(body["version"], 1)
        self.assertFalse(body["is_active"])
        self.assertEqual(body["formula_id"], FORMULA_ID)
        self.assertEqual(body["formula"], FORMULA_TEXT)
        self.assertIsNone(body["approved_by_email"])

        second = self.client.post(
            RULES_API,
            {"name": "Reported plastic credit", "factor": "3.0000"},
            format="json",
        )
        self.assertEqual(second.json()["version"], 2)

    def test_admin_rule_with_zero_factor_is_400(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            RULES_API,
            {"name": "zero", "factor": "0.0000"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()["code"], "validation_error")

    def test_approve_requires_admin(self):
        rule = make_rule()
        self.client.force_authenticate(self.citizen)
        response = self.client.post(f"{RULES_API}{rule.pk}/approve/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        approved = self.client.post(f"{RULES_API}{rule.pk}/approve/")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertTrue(approved.json()["is_active"])
        self.assertEqual(
            approved.json()["approved_by_email"], self.admin.email
        )

    def test_rule_based_post_computes_amount_server_side(self):
        rule = make_rule(factor="2.5000")
        self.client.force_authenticate(self.admin)
        approved = self.client.post(f"{RULES_API}{rule.pk}/approve/")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)

        # The client CANNOT supply the amount for a rule-based post.
        response = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "rule_id": rule.pk,
                "quantity_kg": "10.0000",
                "amount": "999.0000",
                "idempotency_key": "rule-1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["amount"], "25.0000")
        self.assertEqual(body["provenance"], "rule_derived")
        self.assertEqual(body["balance_after"], "25.0000")

        # Idempotent retry returns the SAME row (200, not a new credit).
        retry = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "rule_id": rule.pk,
                "quantity_kg": "10.0000",
                "idempotency_key": "rule-1",
            },
            format="json",
        )
        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertEqual(retry.json()["id"], body["id"])

        account = self.client.get(
            ACCOUNT_API
        )  # admin's own account -- check citizen via DB instead
        self.assertEqual(
            EcoCreditAccount.objects.get(user=self.citizen).balance,
            Decimal("25.0000"),
        )

    def test_rule_post_with_inactive_rule_is_400(self):
        rule = make_rule(active=False)
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "rule_id": rule.pk,
                "quantity_kg": "10.0000",
                "idempotency_key": "inactive-1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["rule_id"]["code"],
            "rule_not_active",
        )

    def test_manual_post_records_manual_admin_provenance(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "amount": "5.0000",
                "transaction_type": "earn",
                "idempotency_key": "manual-1",
                "note": "campaign bonus",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["provenance"], "manual_admin")
        self.assertEqual(body["amount"], "5.0000")

    def test_manual_revoke_larger_than_balance_is_400(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": self.citizen.pk,
                "amount": "-5.0000",
                "transaction_type": "revoke",
                "idempotency_key": "over-revoke",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json()["details"]["amount"]["code"],
            "negative_balance",
        )

    def test_unknown_target_user_is_404(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            CREATE_TRANSACTION_API,
            {
                "user_id": 999999,
                "amount": "1.0000",
                "transaction_type": "earn",
                "idempotency_key": "ghost-1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


# ==========================================================================
# Phase 10: pre-ledger credit estimates (estimated -> verified -> issued)
# ==========================================================================
class CreditEstimateTests(APITestCase):
    """The 3-state estimate machine, backend-enforced.

    * ``model_predicted`` quantities are ALWAYS ``estimated`` and can
      never be issued -- predictions alone never award credits;
    * ``measured``/``user_entered`` reaches ``verified`` only through an
      administrator-verified actual-production record;
    * issuing is administrator-only, idempotent (``estimate-{pk}``) and
      posts exactly one immutable ledger transaction.
    """

    def setUp(self):
        from apps.plants.models import ActualProductionRecord

        self.RecordModel = ActualProductionRecord
        self.admin = make_user("admin.est@example.com", "administrator")
        self.citizen = make_user("citizen.est@example.com")
        self.rule = make_rule(
            "Plastic credit", "2.5000", active=True, approver=self.admin
        )

    def _plant(self, name: str = "Estimate Plant"):
        from apps.plants.models import Plant

        return Plant.objects.create(
            name=name,
            latitude=Decimal("6.500000"),
            longitude=Decimal("3.400000"),
        )

    def _record(self, *, verified: bool, plant):
        return self.RecordModel.objects.create(
            plant=plant,
            produced_at=timezone.localdate(),
            oil_yield_kg=Decimal("50.000"),
            provenance="measured",
            verified=verified,
            verified_by=self.admin if verified else None,
            verified_at=timezone.now() if verified else None,
        )

    def _post_estimate(self, **extra):
        payload = {
            "subject_type": "fuel_prediction",
            "subject_id": 1,
            "quantity_kg": "100.000",
            "quantity_provenance": "model_predicted",
            "rule_id": self.rule.pk,
        }
        payload.update(extra)
        return self.client.post(ESTIMATES_API, payload, format="json")

    def test_model_predicted_estimate_never_issues(self):
        self.client.force_authenticate(self.citizen)
        created = self._post_estimate()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        body = created.json()
        self.assertEqual(body["state"], "estimated")
        self.assertEqual(Decimal(body["credits"]), Decimal("250"))
        self.assertEqual(body["breakdown"]["breakdown_version"], "breakdown_v2")
        self.assertEqual(body["breakdown"]["formula_id"], FORMULA_ID)
        self.assertEqual(
            body["breakdown"]["quantity_provenance"], "model_predicted"
        )
        self.assertEqual(len(body["breakdown"]["state_history"]), 1)
        # Creating an estimate NEVER touches the ledger.
        self.assertEqual(EcoCreditTransaction.objects.count(), 0)

        # Issuing is administrator-only...
        denied = self.client.post(
            f"{ESTIMATES_API}{body['id']}/issue/", {}, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        # ...and even an admin can never issue an ESTIMATED estimate.
        self.client.force_authenticate(self.admin)
        refused = self.client.post(
            f"{ESTIMATES_API}{body['id']}/issue/", {}, format="json"
        )
        self.assertEqual(refused.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            refused.json()["details"]["state"]["code"],
            "estimate_not_verifiable",
        )
        self.assertEqual(EcoCreditTransaction.objects.count(), 0)

    def test_unverified_production_record_stays_estimated(self):
        record = self._record(verified=False, plant=self._plant())
        self.client.force_authenticate(self.citizen)
        created = self._post_estimate(
            subject_type="actual_production",
            subject_id=record.pk,
            quantity_provenance="measured",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.json()["state"], "estimated")

        self.client.force_authenticate(self.admin)
        refused = self.client.post(
            f"{ESTIMATES_API}{created.json()['id']}/issue/",
            {},
            format="json",
        )
        self.assertEqual(refused.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            refused.json()["details"]["state"]["code"],
            "estimate_not_verifiable",
        )

    def test_verified_record_estimate_issues_exactly_once(self):
        record = self._record(verified=True, plant=self._plant())
        self.client.force_authenticate(self.citizen)
        created = self._post_estimate(
            subject_type="actual_production",
            subject_id=record.pk,
            quantity_provenance="measured",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        body = created.json()
        self.assertEqual(body["state"], "verified")
        pk = body["id"]

        self.client.force_authenticate(self.admin)
        issued = self.client.post(
            f"{ESTIMATES_API}{pk}/issue/", {}, format="json"
        )
        self.assertEqual(issued.status_code, status.HTTP_201_CREATED)
        issued_body = issued.json()
        self.assertTrue(issued_body["created"])
        self.assertIsNotNone(issued_body["transaction_id"])
        self.assertEqual(issued_body["estimate"]["state"], "issued")

        # Exactly ONE immutable ledger row, credited once.
        self.assertEqual(EcoCreditTransaction.objects.count(), 1)
        transaction = EcoCreditTransaction.objects.get()
        self.assertEqual(transaction.amount, Decimal("250"))
        self.assertEqual(transaction.idempotency_key, f"estimate-{pk}")
        account = EcoCreditAccount.objects.get(user=self.citizen)
        self.assertEqual(account.balance, Decimal("250"))

        # Retry: 200, created=False, SAME transaction, balance unchanged.
        retry = self.client.post(
            f"{ESTIMATES_API}{pk}/issue/", {}, format="json"
        )
        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertFalse(retry.json()["created"])
        self.assertEqual(EcoCreditTransaction.objects.count(), 1)
        account.refresh_from_db()
        self.assertEqual(account.balance, Decimal("250"))

    def test_unknown_rule_is_400(self):
        self.client.force_authenticate(self.citizen)
        created = self._post_estimate(rule_id=999999)
        self.assertEqual(created.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rule_id", created.json()["details"])
        self.assertEqual(EcoCreditEstimate.objects.count(), 0)

    def test_invalid_provenance_is_400(self):
        self.client.force_authenticate(self.citizen)
        created = self._post_estimate(quantity_provenance="made_up")
        self.assertEqual(created.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quantity_provenance", created.json()["details"])
