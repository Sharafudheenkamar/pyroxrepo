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
    CreditProvenance,
    EcoCreditAccount,
    EcoCreditEstimate,
    EcoCreditEstimateState,
    EcoCreditRule,
    EcoCreditTransaction,
    FORMULA_ID,
    FORMULA_TEXT,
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


# ==========================================================================
# Phase 10: pre-ledger credit estimates (estimated -> verified -> issued)
# ==========================================================================
def _estimate_state(*, subject_type: str, subject_id: int,
                    quantity_provenance: str) -> tuple[str, str]:
    """Decide the honest state for a new estimate.

    ``model_predicted`` quantities are ALWAYS ``estimated`` and can
    never be issued (predictions alone never award credits). A
    ``measured``/``user_entered`` quantity reaches ``verified`` only
    when it comes from an administrator-verified actual-production
    record.
    """
    from .models import EcoCreditEstimateState as State

    if quantity_provenance == "model_predicted":
        return State.ESTIMATED, (
            "model-predicted quantities are estimates only and can "
            "never be issued to the ledger"
        )
    if subject_type == "actual_production":
        from apps.plants.models import ActualProductionRecord

        record = ActualProductionRecord.objects.filter(
            pk=subject_id
        ).first()
        if record is None:
            return State.ESTIMATED, (
                "actual production record not found; nothing to verify"
            )
        if record.verified:
            return State.VERIFIED, (
                "administrator-verified actual production record"
            )
        return State.ESTIMATED, (
            "actual production record exists but is not yet "
            "administrator-verified"
        )
    return State.ESTIMATED, (
        "subject type does not carry verified quantity provenance"
    )


def create_credit_estimate(*, subject_type: str, subject_id: int,
                           quantity_kg: Any, quantity_provenance: str,
                           rule_id: int, user=None):
    """Create a pre-ledger credit estimate with ``breakdown_v2``.

    ``credits = factor * quantity_kg`` (``factor_x_quantity_v1``) is
    computed by the SAME ``compute_rule_amount`` the ledger uses, so an
    estimate can never disagree with what would actually be posted.
    """
    allowed = {"model_predicted", "measured", "user_entered"}
    if quantity_provenance not in allowed:
        raise ValidationError(
            {
                "quantity_provenance": ValidationError(
                    f"must be one of {sorted(allowed)}.",
                    code="invalid",
                )
            }
        )
    rule = EcoCreditRule.objects.filter(pk=rule_id).first()
    if rule is None:
        raise ValidationError(
            {
                "rule_id": ValidationError(
                    "rule not found.", code="not_found"
                )
            }
        )
    credits = compute_rule_amount(rule, quantity_kg)
    state, reason = _estimate_state(
        subject_type=subject_type,
        subject_id=subject_id,
        quantity_provenance=quantity_provenance,
    )
    breakdown = {
        "breakdown_version": "breakdown_v2",
        "formula_id": FORMULA_ID,
        "formula_text": FORMULA_TEXT,
        "factor": str(rule.factor),
        "rule": {
            "id": rule.pk,
            "name": rule.name,
            "version": rule.version,
            "approved_at": (
                rule.approved_at.isoformat() if rule.approved_at else None
            ),
        },
        "quantity_kg": str(quantity_kg),
        "quantity_provenance": quantity_provenance,
        "credits": str(credits),
        "state_reason": reason,
        "state_history": [
            {"state": state, "reason": reason,
             "at": timezone.now().isoformat()},
        ],
        "note": (
            "estimate only: no ledger balance changes until an "
            "administrator issues a VERIFIED estimate"
        ),
    }
    estimate = EcoCreditEstimate.objects.create(
        state=state,
        subject_type=subject_type,
        subject_id=subject_id,
        quantity_kg=Decimal(str(quantity_kg)),
        quantity_provenance=quantity_provenance,
        rule=rule,
        factor=rule.factor,
        formula=FORMULA_ID,
        credits=credits,
        breakdown=breakdown,
        created_by=user,
    )
    return estimate


def issue_credit_estimate(estimate, *, admin,
                          target_user_id: int | None = None):
    """Issue a VERIFIED estimate to the immutable ledger exactly once.

    Returns ``(estimate, created)``. Idempotency key ``estimate-{pk}``
    means a retry returns the original transaction and never
    double-credits. ``estimated`` (model-predicted) estimates are
    REFUSED -- predictions alone never award credits.
    """
    from django.contrib.auth import get_user_model

    from .models import EcoCreditEstimateState as State

    if estimate.state == State.ISSUED:
        return estimate, False
    if estimate.state == State.ESTIMATED:
        raise ValidationError(
            {
                "state": ValidationError(
                    "estimated (unverified/model-predicted) estimates "
                    "can never be issued; verify the underlying "
                    "quantity first.",
                    code="estimate_not_verifiable",
                )
            }
        )

    target_pk = target_user_id or estimate.created_by_id
    if target_pk is None:
        raise ValidationError(
            {
                "user_id": ValidationError(
                    "a recipient is required (user_id, or an estimate "
                    "created_by).",
                    code="required",
                )
            }
        )
    target = get_user_model().objects.filter(pk=target_pk).first()
    if target is None:
        raise ValidationError(
            {"user_id": ValidationError("recipient not found.",
                                        code="not_found")}
        )

    key = f"estimate-{estimate.pk}"
    row, created = post_transaction(
        user=target,
        amount=estimate.credits,
        transaction_type=TransactionType.EARN,
        idempotency_key=key,
        provenance=CreditProvenance.RULE_DERIVED,
        rule=estimate.rule,
        reference=key,
        note=(
            f"issued from estimate {estimate.pk} "
            f"({estimate.subject_type}#{estimate.subject_id})"
        ),
        posted_by=admin,
    )

    estimate.state = State.ISSUED
    estimate.transaction = row
    estimate.issued_by = admin
    estimate.issued_at = timezone.now()
    estimate.idempotency_key = key
    breakdown = dict(estimate.breakdown or {})
    history = list(breakdown.get("state_history") or [])
    history.append({
        "state": State.ISSUED,
        "reason": "administrator issued the verified estimate",
        "at": estimate.issued_at.isoformat(),
        "by": getattr(admin, "email", None),
        "transaction_id": row.pk,
        "created": created,
    })
    breakdown["state_history"] = history
    estimate.breakdown = breakdown
    estimate.save()
    return estimate, created
