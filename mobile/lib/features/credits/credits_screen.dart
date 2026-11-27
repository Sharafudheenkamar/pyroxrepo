import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import 'credit_controller.dart';
import 'credit_models.dart';

/// EcoCredits screen (Phase 10): the signed-in user's REAL balance,
/// ledger and the explicit credit formulas served by the backend.
///
/// Nothing here is computed client-side -- balance, amounts,
/// provenance and formula text come from the API. Admin postings and
/// rule approvals are backend-only operations (no write UI in this
/// read-only view).
class CreditsScreen extends ConsumerWidget {
  const CreditsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final accountAsync = ref.watch(creditAccountProvider);
    final transactionsAsync = ref.watch(creditTransactionsProvider);
    final rulesAsync = ref.watch(creditRulesProvider);

    Future<void> retry() async {
      ref.invalidate(creditAccountProvider);
      ref.invalidate(creditTransactionsProvider);
      ref.invalidate(creditRulesProvider);
    }

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as other screens).
    if (accountAsync.hasError || transactionsAsync.hasError) {
      final error = accountAsync.hasError
          ? accountAsync.error
          : transactionsAsync.error;
      body = ErrorView(
        title: 'Credits unavailable',
        message: error is ApiException
            ? error.message
            : 'Something went wrong while loading your credits.',
        onRetry: retry,
      );
    } else if (accountAsync.isLoading || transactionsAsync.isLoading) {
      body = const LoadingView(label: 'Loading credits…');
    } else {
      body = RefreshIndicator(
        onRefresh: retry,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            _BalanceCard(account: accountAsync.value!),
            const SizedBox(height: 12),
            _RulesSection(rulesAsync: rulesAsync),
            const SizedBox(height: 12),
            _LedgerSection(transactions: transactionsAsync.value!),
          ],
        ),
      );
    }

    return Scaffold(
      drawer: const AppDrawer(),
      appBar: AppBar(title: const Text('EcoCredits')),
      body: body,
    );
  }
}

class _BalanceCard extends StatelessWidget {
  const _BalanceCard({required this.account});

  final CreditAccount account;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Current balance', style: theme.textTheme.titleMedium),
            const SizedBox(height: 4),
            Text(
              key: const Key('creditBalance'),
              '${account.balance.toStringAsFixed(4)} credits',
              style: theme.textTheme.headlineSmall
                  ?.copyWith(fontWeight: FontWeight.bold, color: scheme.primary),
            ),
            const SizedBox(height: 4),
            Text(
              'Served by the ledger; every transaction records its '
              'provenance.',
              style: theme.textTheme.bodySmall?.copyWith(
                fontStyle: FontStyle.italic,
                color: scheme.outline,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _RulesSection extends StatelessWidget {
  const _RulesSection({required this.rulesAsync});

  final AsyncValue<List<CreditRule>> rulesAsync;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (rulesAsync.hasError) {
      return Card(
        child: ListTile(
          leading: const Icon(Icons.error_outline),
          title: const Text('Credit rules could not be loaded'),
          subtitle: Text(
            rulesAsync.error is ApiException
                ? (rulesAsync.error as ApiException).message
                : 'Unknown error',
          ),
        ),
      );
    }
    if (rulesAsync.isLoading) {
      return const Card(
        child: ListTile(
          leading: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
          title: Text('Loading credit rules…'),
        ),
      );
    }
    final rules = rulesAsync.value!;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Credit formula', style: theme.textTheme.titleMedium),
            const SizedBox(height: 4),
            if (rules.isEmpty)
              Text(
                'No credit rules are configured yet.',
                style: theme.textTheme.bodyMedium,
              )
            else
              ...rules.map((rule) => ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    key: Key('creditRule${rule.id}'),
                    leading: Icon(
                      rule.isActive ? Icons.verified : Icons.pending_actions,
                      size: 20,
                    ),
                    title: Text(
                      '${rule.name} v${rule.version} — ${rule.statusLabel}',
                    ),
                    subtitle: Text(
                      '${rule.formula} (factor ${rule.factor} per '
                      '${rule.quantityUnit})',
                    ),
                  )),
            Text(
              'Only administrator-approved rules can compute credits; '
              'no universal credit value is used.',
              style: theme.textTheme.bodySmall?.copyWith(
                fontStyle: FontStyle.italic,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _LedgerSection extends StatelessWidget {
  const _LedgerSection({required this.transactions});

  final List<CreditTransaction> transactions;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (transactions.isEmpty) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              const Icon(Icons.receipt_long_outlined),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  'No credit transactions yet.',
                  style: theme.textTheme.bodyMedium,
                ),
              ),
            ],
          ),
        ),
      );
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Transactions', style: theme.textTheme.titleMedium),
            const SizedBox(height: 4),
            ...transactions.map((tx) => ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  key: Key('creditTx${tx.id}'),
                  leading: Icon(
                    tx.amount >= 0 ? Icons.add_circle : Icons.remove_circle,
                    color: tx.amount >= 0 ? Colors.green : Colors.red,
                    size: 20,
                  ),
                  title: Text(
                    '${tx.typeLabel}: ${tx.amount.toStringAsFixed(4)}',
                  ),
                  subtitle: Text(
                    [
                      tx.provenanceLabel,
                      if (tx.ruleName != null) 'Rule: ${tx.ruleName}',
                      if (tx.note.isNotEmpty) tx.note,
                      'Balance after: ${tx.balanceAfter.toStringAsFixed(4)}',
                    ].join(' • '),
                  ),
                  trailing: Text(
                    tx.createdAt.substring(
                      0,
                      tx.createdAt.length >= 10 ? 10 : tx.createdAt.length,
                    ),
                    style: theme.textTheme.bodySmall,
                  ),
                )),
          ],
        ),
      ),
    );
  }
}
