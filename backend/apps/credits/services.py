"""EcoCredit services: rule approval + idempotent ledger posting.

Formula (formula id ``factor_x_quantity_v1``)::

    credits = factor * quantity_kg

That is the ONLY computation performed -- the factor comes from an
administrator-approved rule version, the quantity is supplied by the
caller with its unit, and the resulting amount is recorded with
provenance ``rule_derived``. Manual administrator postings carry
provenance ``manual_admin``. Nothing is ever defaulted or guessed.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    EcoCreditAccount,
    EcoCreditRule,
    EcoCreditTransaction,
    TransactionType,
)


def next_version(name: str) -> int:
    """Next version number for a rule name (1 for a new name)."""
    latest = (
        EcoCreditRule.objects.filter(name=name)
        .order_by("-version")
        .values_list("version", flat=True)
        .first()
    )
    return int(latest or 0) + 1


def approve_rule(rule: EcoCreditRule, *, approver) -> EcoCreditRule:
    """Administrator approval: stamp who/when and activate the rule.

    Other rules with the same name are deactivated so exactly one
    version of a name is active at a time.
    """
    with transaction.atomic():
        EcoCreditRule.objects.filter(name=rule.name, is_active=True).exclude(
            pk=rule.pk
        ).update(is_active=False)
        rule.is_active = True
        rule.approved_by = approver
        rule.approved_at = timezone.now()
        rule.save(
            update_fields=[
                "is_active",
                "approved_by",
                "approved_at",
                "updated_at",
            ]
        )
    return rule


def compute_rule_amount(rule: EcoCreditRule, quantity_kg: Any) -> Decimal:
    """credits = factor * quantity_kg (formula factor_x_quantity_v1)."""
    if not rule.is_active or rule.approved_at is None:
        raise ValidationError(
            {
                "rule_id": ValidationError(
                    "rule is not administrator-approved/active.",
                    code="rule_not_active",
                )
            }
        )
    try:
        quantity = Decimal(str(quantity_kg))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            {
                "quantity_kg": ValidationError(
                    "quantity_kg must be a number.", code="invalid"
                )
            }
        ) from exc
    if quantity <= 0:
        raise ValidationError(
            {
                "quantity_kg": ValidationError(
                    "quantity_kg must be greater than 0.", code="invalid"
                )
            }
        )
    # Quantize the product to the ledger precision (4 dp) with
    # ROUND_HALF_UP -- deterministic and documented.
    amount = (rule.factor * quantity).quantize(Decimal("0.0001"))
    if amount == 0:
        raise ValidationError(
            {
                "quantity_kg": ValidationError(
                    "computed credit amount rounds to 0; increase the "
                    "quantity or factor.",
                    code="zero_amount",
                )
            }
        )
    return amount


def get_account(user) -> EcoCreditAccount:
    account, _ = EcoCreditAccount.objects.get_or_create(user=user)
    return account


def post_transaction(
    *,
    user,
    amount: Decimal,
    transaction_type: str,
    idempotency_key: str,
    provenance: str,
    rule: EcoCreditRule | None = None,
    reference: str = "",
    note: str = "",
    posted_by=None,
) -> tuple[EcoCreditTransaction, bool]:
    """Post one ledger row exactly once.

    Returns ``(transaction, created)``. A retry with the same
    ``idempotency_key`` returns the ORIGINAL row with ``created=False``
    and never changes any balance (DATABASE_API_PLAN invariant:
    credit transactions cannot be duplicated by retries).

    Raises ``ValidationError`` when the posting would drive the balance
    negative (a revoke/adjust larger than the current balance).
    """
    key = (idempotency_key or "").strip()
    if not key:
        raise ValidationError(
            {
                "idempotency_key": ValidationError(
                    "idempotency_key is required.", code="required"
                )
            }
        )
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            {
                "amount": ValidationError(
                    "amount must be a number.", code="invalid"
                )
            }
        ) from exc
    EcoCreditTransaction.validate_amount(transaction_type, amount)

    with transaction.atomic():
        account = EcoCreditAccount.objects.select_for_update().get(
            pk=get_account(user).pk
        )
        existing = EcoCreditTransaction.objects.filter(
            idempotency_key=key
        ).first()
        if existing is not None:
            return existing, False

        new_balance = account.balance + amount
        if new_balance < 0:
            raise ValidationError(
                {
                    "amount": ValidationError(
                        f"posting {amount} would make the balance "
                        f"negative ({account.balance}).",
                        code="negative_balance",
                    )
                }
            )

        try:
            row = EcoCreditTransaction.objects.create(
                account=account,
                transaction_type=transaction_type,
                amount=amount,
                provenance=provenance,
                rule=rule,
                idempotency_key=key,
                reference=reference,
                note=note,
                balance_after=new_balance,
                posted_by=posted_by,
            )
        except IntegrityError:
            # Concurrent retry won the unique race: return its row.
            existing = EcoCreditTransaction.objects.filter(
                idempotency_key=key
            ).first()
            if existing is not None:
                return existing, False
            raise

        account.balance = new_balance
        account.save(update_fields=["balance", "updated_at"])
        return row, True
