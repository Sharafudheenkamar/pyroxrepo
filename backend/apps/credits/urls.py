from django.urls import path

from apps.credits.views import (
    CreditAccountView,
    CreditRuleApproveView,
    CreditRuleListCreateView,
    CreditTransactionCreateView,
    CreditTransactionListView,
)

app_name = "credits"

urlpatterns = [
    path(
        "credits/account/",
        CreditAccountView.as_view(),
        name="credit-account",
    ),
    path(
        "credits/transactions/",
        CreditTransactionListView.as_view(),
        name="credit-transactions",
    ),
    path(
        "credits/transactions/create/",
        CreditTransactionCreateView.as_view(),
        name="credit-transaction-create",
    ),
    path(
        "credits/rules/",
        CreditRuleListCreateView.as_view(),
        name="credit-rules",
    ),
    path(
        "credits/rules/<int:pk>/approve/",
        CreditRuleApproveView.as_view(),
        name="credit-rule-approve",
    ),
]
