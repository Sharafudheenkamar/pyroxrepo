import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'dashboard_models.dart';
import 'dashboard_repository.dart';

/// Summary statistics (live aggregation) for the signed-in caller.
final dashboardSummaryProvider = FutureProvider.autoDispose<DashboardSummary>(
  (ref) => ref.watch(dashboardRepositoryProvider).fetchSummary(),
);

/// Selected trend window in days (user-switchable on the screen).
class TrendDaysNotifier extends Notifier<int> {
  @override
  int build() => 7;

  void select(int days) => state = days;
}

final trendDaysProvider = NotifierProvider<TrendDaysNotifier, int>(
  TrendDaysNotifier.new,
);

/// Daily series for the selected window. Family key = window length,
/// so switching back to a previously loaded window is instant while
/// the API call itself still only happens when the key changes.
final dashboardTrendsProvider = FutureProvider.autoDispose
    .family<DashboardTrends, int>(
      (ref, days) =>
          ref.watch(dashboardRepositoryProvider).fetchTrends(days: days),
    );
