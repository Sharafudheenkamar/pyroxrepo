import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'credit_models.dart';
import 'credit_repository.dart';

/// The signed-in user's credit balance (server-provided, never faked).
final creditAccountProvider = FutureProvider.autoDispose<CreditAccount>(
  (ref) => ref.watch(creditRepositoryProvider).fetchAccount(),
);

/// The signed-in user's ledger, newest first.
final creditTransactionsProvider =
    FutureProvider.autoDispose<List<CreditTransaction>>(
  (ref) => ref.watch(creditRepositoryProvider).fetchTransactions(),
);

/// Versioned credit rules with their explicit formulas.
final creditRulesProvider = FutureProvider.autoDispose<List<CreditRule>>(
  (ref) => ref.watch(creditRepositoryProvider).fetchRules(),
);
