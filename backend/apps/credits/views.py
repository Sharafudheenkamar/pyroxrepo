"""EcoCredit endpoints (Phase 10).

Permission rules (backend-enforced):

* Balance, own ledger, and rule listings are available to any
  authenticated user (citizens see only THEIR OWN account/ledger).
* Rule creation/approval and ledger postings are **administrator**
  only (403 otherwise).
* Rule-based postings compute the amount server-side from the
  approved rule -- the client never supplies the number.
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    CreditProvenance,
    EcoCreditEstimate,
    EcoCreditRule,
    EcoCreditTransaction,
    TransactionType,
)
from .serializers import (
    CreditEstimateCreateSerializer,
    EcoCreditAccountSerializer,
    EcoCreditEstimateSerializer,
    EcoCreditRuleCreateSerializer,
    EcoCreditRuleSerializer,
    EcoCreditTransactionSerializer,
    IssueEstimateSerializer,
    ManualTransactionSerializer,
    RuleTransactionSerializer,
)
from .services import (
    approve_rule,
    compute_rule_amount,
    create_credit_estimate,
    get_account,
    issue_credit_estimate,
    next_version,
    post_transaction,
)

User = get_user_model()


def _admin_or_403(user) -> None:
    if not (user and user.is_authenticated and user.is_administrator):
        raise PermissionDenied("Administrator role required.")


def _api_error(exc: DjangoValidationError) -> ValidationError:
    if hasattr(exc, "error_dict"):
        detail = {
            field: {
                "code": errors[0].code or "invalid",
                "message": errors[0].messages[0],
            }
            for field, errors in exc.error_dict.items()
        }
    else:
        detail = {
            "non_field_errors": {
                "code": "invalid",
                "message": exc.messages[0],
            }
        }
    return ValidationError(detail)


class CreditAccountView(APIView):
    """GET /api/v1/credits/account/ -- own balance (lazily created)."""

    def get(self, request):
        account = get_account(request.user)
        return Response(EcoCreditAccountSerializer(account).data)


class CreditTransactionListView(generics.ListAPIView):
    """GET /api/v1/credits/transactions/ -- own ledger, newest first."""

    serializer_class = EcoCreditTransactionSerializer

    def get_queryset(self):
        account = get_account(self.request.user)
        return account.transactions.select_related("rule").order_by(
            "-created_at", "-id"
        )


class CreditRuleListCreateView(generics.ListCreateAPIView):
    """GET rules (any authenticated) / POST rule (admin only).

    Creation always stores the next version for the name and leaves
    the rule INACTIVE until an administrator approves it.
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return EcoCreditRuleCreateSerializer
        return EcoCreditRuleSerializer

    def get_queryset(self):
        return EcoCreditRule.objects.select_related(
            "scope_category", "approved_by"
        ).order_by("name", "-version")

    def create(self, request, *args, **kwargs):
        _admin_or_403(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            rule = EcoCreditRule.objects.create(
                name=data["name"],
                version=next_version(data["name"]),
                factor=data["factor"],
                quantity_unit=data.get("quantity_unit", "kg"),
                scope_category=data.get("scope_category"),
                description=data.get("description", ""),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            EcoCreditRuleSerializer(rule).data,
            status=status.HTTP_201_CREATED,
        )


class CreditRuleApproveView(APIView):
    """POST /api/v1/credits/rules/{id}/approve/ -- admin approval."""

    def post(self, request, pk: int):
        _admin_or_403(request.user)
        rule = get_object_or_404(EcoCreditRule, pk=pk)
        if rule.is_active:
            return Response(EcoCreditRuleSerializer(rule).data)
        rule = approve_rule(rule, approver=request.user)
        return Response(EcoCreditRuleSerializer(rule).data)


class CreditTransactionCreateView(APIView):
    """POST /api/v1/credits/transactions/ -- admin ledger posting.

    Two mutually exclusive bodies:

    * ``rule_id`` + ``quantity_kg`` -> amount computed server-side
      from the approved rule (provenance ``rule_derived``);
    * ``amount`` + ``transaction_type`` -> explicit administrator
      amount (provenance ``manual_admin``).

    ``idempotency_key`` is required; a retry returns the original row.
    """

    def post(self, request):
        _admin_or_403(request.user)

        if "rule_id" in request.data:
            serializer = RuleTransactionSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            rule = get_object_or_404(
                EcoCreditRule, pk=data["rule_id"]
            )
            try:
                amount = compute_rule_amount(rule, data["quantity_kg"])
            except DjangoValidationError as exc:
                raise _api_error(exc) from exc
            transaction_type = TransactionType.EARN
            provenance = CreditProvenance.RULE_DERIVED
        else:
            serializer = ManualTransactionSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            rule = None
            amount = data["amount"]
            transaction_type = data["transaction_type"]
            provenance = CreditProvenance.MANUAL_ADMIN

        target = get_object_or_404(User, pk=data["user_id"])
        try:
            row, created = post_transaction(
                user=target,
                amount=amount,
                transaction_type=transaction_type,
                idempotency_key=data["idempotency_key"],
                provenance=provenance,
                rule=rule,
                reference=data.get("reference", ""),
                note=data.get("note", ""),
                posted_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            EcoCreditTransactionSerializer(row).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


# ==========================================================================
# Phase 10: pre-ledger credit estimates (estimated -> verified -> issued)
# ==========================================================================
class CreditEstimateListCreateView(generics.ListCreateAPIView):
    """GET estimates (own for citizens, all for admin/plant_manager) /
    POST create one (any authenticated).

    Creating an ESTIMATE never touches the ledger: the amount is
    computed server-side from the approved rule
    (``factor_x_quantity_v1``) and the state is decided from the
    quantity's provenance -- model-predicted quantities stay
    ``estimated`` and can never be issued.
    """

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CreditEstimateCreateSerializer
        return EcoCreditEstimateSerializer

    def get_queryset(self):
        qs = EcoCreditEstimate.objects.select_related(
            "rule", "created_by", "transaction"
        )
        privileged = (
            self.request.user.is_administrator
            or self.request.user.is_plant_manager
        )
        if not privileged:
            qs = qs.filter(created_by=self.request.user)
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            estimate = create_credit_estimate(
                subject_type=data["subject_type"],
                subject_id=data["subject_id"],
                quantity_kg=data["quantity_kg"],
                quantity_provenance=data["quantity_provenance"],
                rule_id=data["rule_id"],
                user=request.user,
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            EcoCreditEstimateSerializer(estimate).data,
            status=status.HTTP_201_CREATED,
        )


class CreditEstimateIssueView(APIView):
    """POST /api/v1/credits/estimates/{id}/issue/ -- ADMIN only.

    Issues a VERIFIED estimate to the immutable ledger exactly once
    (idempotency key ``estimate-{pk}``); ``estimated`` estimates are
    refused (400 ``estimate_not_verifiable``) -- predictions alone
    never award credits.
    """

    def post(self, request, pk: int):
        _admin_or_403(request.user)
        estimate = get_object_or_404(EcoCreditEstimate, pk=pk)
        serializer = IssueEstimateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            estimate, created = issue_credit_estimate(
                estimate,
                admin=request.user,
                target_user_id=serializer.validated_data.get("user_id"),
            )
        except DjangoValidationError as exc:
            raise _api_error(exc) from exc
        return Response(
            {
                "estimate": EcoCreditEstimateSerializer(estimate).data,
                "created": created,
                "transaction_id": estimate.transaction_id,
                "note": (
                    "posted to the ledger"
                    if created else
                    "already issued; original transaction returned"
                ),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
