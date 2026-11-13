"""EcoCredit serializers (Phase 10)."""
from decimal import Decimal

from rest_framework import serializers

from apps.waste.models import WasteCategory

from .models import (
    EcoCreditAccount,
    EcoCreditRule,
    EcoCreditTransaction,
)


class EcoCreditRuleSerializer(serializers.ModelSerializer):
    scope_category = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=WasteCategory.objects.all(),
        allow_null=True,
        required=False,
    )
    approved_by_email = serializers.SerializerMethodField()

    class Meta:
        model = EcoCreditRule
        fields = [
            "id",
            "name",
            "version",
            "formula_id",
            "formula",
            "factor",
            "quantity_unit",
            "scope_category",
            "description",
            "is_active",
            "approved_by_email",
            "approved_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "version",
            "formula_id",
            "formula",
            "is_active",
            "approved_by_email",
            "approved_at",
            "created_at",
        ]

    def get_approved_by_email(self, obj) -> str | None:
        if obj.approved_by_id is None:
            return None
        return obj.approved_by.email


class EcoCreditRuleCreateSerializer(serializers.ModelSerializer):
    """Admin create payload: factor + docs; version/formula set by API."""

    factor = serializers.DecimalField(
        max_digits=10,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )

    class Meta:
        model = EcoCreditRule
        fields = [
            "name",
            "factor",
            "quantity_unit",
            "scope_category",
            "description",
        ]


class EcoCreditTransactionSerializer(serializers.ModelSerializer):
    rule_name = serializers.SerializerMethodField()

    class Meta:
        model = EcoCreditTransaction
        fields = [
            "id",
            "transaction_type",
            "amount",
            "provenance",
            "rule",
            "rule_name",
            "idempotency_key",
            "reference",
            "note",
            "balance_after",
            "created_at",
        ]
        read_only_fields = fields

    def get_rule_name(self, obj) -> str | None:
        if obj.rule_id is None:
            return None
        return f"{obj.rule.name} v{obj.rule.version}"


class EcoCreditAccountSerializer(serializers.ModelSerializer):
    email = serializers.SerializerMethodField()

    class Meta:
        model = EcoCreditAccount
        fields = ["id", "email", "balance", "updated_at"]
        read_only_fields = fields

    def get_email(self, obj) -> str:
        return obj.user.email


class ManualTransactionSerializer(serializers.Serializer):
    """Admin manual posting (provenance manual_admin)."""

    user_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=4)
    transaction_type = serializers.ChoiceField(
        choices=["earn", "revoke", "adjust"]
    )
    idempotency_key = serializers.CharField(max_length=100)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)


class RuleTransactionSerializer(serializers.Serializer):
    """Rule-derived posting: amount is computed server-side ONLY."""

    user_id = serializers.IntegerField()
    rule_id = serializers.IntegerField()
    quantity_kg = serializers.DecimalField(max_digits=12, decimal_places=4)
    idempotency_key = serializers.CharField(max_length=100)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)
