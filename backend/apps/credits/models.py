"""EcoCredit models (Phase 10, MASTER_PROMPT section 5.13).

Design invariants:

* The credit FORMULA is explicit and administrator-approved: a rule
  documents its formula text and carries a configurable factor; the
  only computation the service performs is ``credits = factor *
  quantity_kg`` (formula id ``factor_x_quantity_v1``) -- no hidden or
  universal credit value is ever invented.
* Rules are versioned and inactive until an administrator approves
  them; approval records who and when.
* The ledger is IMMUTABLE: a ``EcoCreditTransaction`` can never be
  updated or deleted after creation (corrections are new transactions).
* Posting is idempotent via a unique ``idempotency_key`` -- retries
  can never double-credit an account (DATABASE_API_PLAN invariant).
* Every transaction records its provenance: ``rule_derived`` (amount
  computed server-side from an approved rule) or ``manual_admin``
  (an administrator posted an explicit amount).
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


#: The ONLY formula the service computes. The rule's ``formula`` text
#: documents this verbatim for humans; anything else is rejected.
FORMULA_ID = "factor_x_quantity_v1"
FORMULA_TEXT = "credits = factor * quantity_kg"


class TransactionType(models.TextChoices):
    EARN = "earn", "Earn"
    REVOKE = "revoke", "Revoke"
    ADJUST = "adjust", "Adjust"


class CreditProvenance(models.TextChoices):
    RULE_DERIVED = "rule_derived", "Rule-derived"
    MANUAL_ADMIN = "manual_admin", "Manual (administrator)"


class EcoCreditRule(models.Model):
    """One version of an explicit, admin-approved credit formula."""

    name = models.CharField(
        max_length=120,
        help_text="Human name of the rule (e.g. 'Reported plastic "
        "credit').",
    )
    version = models.PositiveIntegerField(
        help_text="Monotonic version per rule name; set by the API.",
    )
    formula_id = models.CharField(
        max_length=40,
        default=FORMULA_ID,
        help_text="Machine id of the computed formula -- only "
        "factor_x_quantity_v1 is executable.",
    )
    formula = models.CharField(
        max_length=255,
        default=FORMULA_TEXT,
        help_text="Explicit human-readable formula the factor implements.",
    )
    factor = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
        help_text="Credits granted per quantity_kg (configurable; never "
        "a universal default).",
    )
    quantity_unit = models.CharField(
        max_length=20,
        default="kg",
        help_text="Unit of the quantity the factor applies to.",
    )
    scope_category = models.ForeignKey(
        "waste.WasteCategory",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Restrict the rule to one category; empty = any "
        "category.",
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(
        default=False,
        help_text="Only approved+active rules can compute credits.",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_credit_rules",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_credit_rules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "version"],
                name="unique_rule_name_version",
            )
        ]

    def clean(self) -> None:
        if self.factor is not None and self.factor <= 0:
            raise ValidationError(
                {
                    "factor": ValidationError(
                        "factor must be greater than 0.",
                        code="invalid",
                    )
                }
            )
        if self.formula_id != FORMULA_ID:
            raise ValidationError(
                {
                    "formula_id": ValidationError(
                        f"only {FORMULA_ID} is executable.",
                        code="unsupported_formula",
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        state = "active" if self.is_active else "pending"
        return f"{self.name} v{self.version} ({state})"


class EcoCreditAccount(models.Model):
    """One user's credit balance (the ledger lives in transactions)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="credit_account",
    )
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=Decimal("0"),
        help_text="Derived from the immutable ledger; never edited "
        "directly.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["user_id"]

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"account {self.user_id}: {self.balance}"


class EcoCreditTransaction(models.Model):
    """Immutable ledger row. Updates and deletes are refused."""

    account = models.ForeignKey(
        EcoCreditAccount,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    transaction_type = models.CharField(
        max_length=10, choices=TransactionType.choices
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        help_text="Signed amount: earn > 0, revoke < 0, adjust != 0.",
    )
    provenance = models.CharField(
        max_length=20,
        choices=CreditProvenance.choices,
        help_text="rule_derived = computed from an approved rule; "
        "manual_admin = explicit administrator amount.",
    )
    rule = models.ForeignKey(
        EcoCreditRule,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transactions",
    )
    idempotency_key = models.CharField(
        max_length=100,
        unique=True,
        help_text="Client-supplied key; retries return the original row.",
    )
    reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="Optional source object (e.g. 'waste_report:12').",
    )
    note = models.CharField(max_length=255, blank=True)
    balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        help_text="Account balance immediately after this row (audit).",
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posted_credit_transactions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "eco credit transactions"
        indexes = [
            # The ledger query is account -> newest first; the FK gets
            # its own index, this composite covers the sort (Phase 11
            # performance review).
            models.Index(fields=["account", "-created_at"]),
        ]

    def save(self, *args, **kwargs) -> None:
        if self.pk is not None:
            raise ValidationError(
                "EcoCreditTransactions are immutable; post a new "
                "transaction instead."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> None:  # type: ignore[override]
        raise ValidationError(
            "EcoCreditTransactions are immutable and cannot be deleted."
        )

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.transaction_type} {self.amount} ({self.provenance})"

    @property
    def posted_at(self):
        """Alias kept explicit: ledger time is creation time only."""
        return self.created_at

    @staticmethod
    def validate_amount(transaction_type: str, amount: Decimal) -> None:
        if amount == 0:
            raise ValidationError(
                {
                    "amount": ValidationError(
                        "amount must be non-zero.", code="invalid"
                    )
                }
            )
        if transaction_type == TransactionType.EARN and amount < 0:
            raise ValidationError(
                {
                    "amount": ValidationError(
                        "earn amounts must be positive.", code="invalid"
                    )
                }
            )
        if transaction_type == TransactionType.REVOKE and amount > 0:
            raise ValidationError(
                {
                    "amount": ValidationError(
                        "revoke amounts must be negative.", code="invalid"
                    )
                }
            )


class EcoCreditEstimateState(models.TextChoices):
    ESTIMATED = "estimated", "Estimated (not issuable)"
    VERIFIED = "verified", "Verified (awaiting issue)"
    ISSUED = "issued", "Issued to the ledger"


class EcoCreditEstimate(models.Model):
    """Pre-ledger credit estimate with exactly three states.

    State machine (backend-enforced, MASTER_PROMPT honesty rules):

    * ``estimated``  -- quantity provenance is ``model_predicted`` (or
      otherwise unverified): ``credits`` is an ESTIMATE only and the
      row can NEVER be issued to the ledger;
    * ``verified``   -- quantity comes from a VERIFIED actual-production
      record (``measured``/``user_entered`` + verification): an
      administrator may issue it;
    * ``issued``     -- posted exactly once to the immutable ledger via
      ``post_transaction`` with idempotency key ``estimate-{pk}``
      (retries return the original transaction, never double-credit).

    ``breakdown`` (``breakdown_v2``) records every input: formula id,
    factor + rule version, quantity + its provenance, and the state
    transitions. The ledger formula itself stays ``factor_x_quantity_v1``.
    """

    state = models.CharField(
        max_length=16,
        choices=EcoCreditEstimateState.choices,
        default=EcoCreditEstimateState.ESTIMATED,
    )
    subject_type = models.CharField(
        max_length=32,
        help_text="What the quantity came from, e.g. "
        "fuel_prediction | actual_production | waste_forecast.",
    )
    subject_id = models.PositiveIntegerField(
        help_text="Primary key of the subject record."
    )
    quantity_kg = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0"))],
    )
    quantity_provenance = models.CharField(
        max_length=24,
        help_text="model_predicted | measured | user_entered -- "
        "determines whether the estimate may ever be issued.",
    )
    rule = models.ForeignKey(
        EcoCreditRule,
        on_delete=models.PROTECT,
        related_name="estimates",
        help_text="Approved rule version whose factor was used.",
    )
    factor = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        help_text="Snapshot of the rule factor at estimation time.",
    )
    formula = models.CharField(
        max_length=40, default=FORMULA_ID,
        help_text="Ledger formula id (factor_x_quantity_v1).",
    )
    credits = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="factor * quantity -- an ESTIMATE until issued.",
    )
    breakdown = models.JSONField(
        blank=True,
        default=dict,
        help_text="breakdown_v2: formula text, factor, quantity "
        "provenance and state history.",
    )
    idempotency_key = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Ledger idempotency key set on issue (estimate-{pk}).",
    )
    transaction = models.ForeignKey(
        EcoCreditTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_credit_estimates",
    )
    issued_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="credit_estimates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["state", "-created_at"]),
        ]

    def clean(self) -> None:
        if self.quantity_kg < 0:
            raise ValidationError(
                {
                    "quantity_kg": ValidationError(
                        "quantity must be >= 0.", code="invalid"
                    )
                }
            )
        if (
            self.state == EcoCreditEstimateState.ISSUED
            and not self.idempotency_key
        ):
            raise ValidationError(
                {
                    "state": ValidationError(
                        "an issued estimate must carry its ledger "
                        "idempotency key.",
                        code="missing_idempotency_key",
                    )
                }
            )

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - admin convenience
        return f"{self.subject_type}#{self.subject_id} {self.credits} ({self.state})"


# Re-export for convenience in services/views.
__all__ = [
    "CreditProvenance",
    "EcoCreditAccount",
    "EcoCreditEstimate",
    "EcoCreditEstimateState",
    "EcoCreditRule",
    "EcoCreditTransaction",
    "FORMULA_ID",
    "FORMULA_TEXT",
    "TransactionType",
]
