import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import 'dashboard_controller.dart';
import 'dashboard_models.dart';

/// Statistics dashboard (Phase 7, MASTER section 5.10).
///
/// Every number on this screen comes from the live aggregation
/// endpoints (`/analytics/summary/`, `/analytics/trends/`) at request
/// time -- there are no placeholder, cached or seeded values anywhere.
/// Loading, empty, error and per-section states are all handled;
/// weight provenance (measured vs self-reported vs unknown) is always
/// displayed separately and never silently merged.
class DashboardScreen extends ConsumerWidget {
  const DashboardScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summaryAsync = ref.watch(dashboardSummaryProvider);
    final days = ref.watch(trendDaysProvider);
    final trendsAsync = ref.watch(dashboardTrendsProvider(days));

    Future<void> retry() async {
      ref.invalidate(dashboardSummaryProvider);
      ref.invalidate(dashboardTrendsProvider(days));
    }

    // Order matters: riverpod 3 keeps `hasError` true while it is
    // auto-retrying a failed fetch (and `value` can be null when only
    // one of the two requests has finished), so the error branch must
    // come before the loading/value branches -- `value!` below is only
    // ever reached with a parsed, error-free summary.
    final Widget body;
    if (summaryAsync.hasError) {
      body = ErrorView(
        title: 'Statistics unavailable',
        message: _messageOf(summaryAsync.error),
        onRetry: retry,
      );
    } else if (summaryAsync.isLoading || !summaryAsync.hasValue) {
      body = const LoadingView(label: 'Loading statistics…');
    } else if (summaryAsync.value!.isEmpty) {
      body = _EmptyDashboard(onReport: () => context.push('/reports/new'));
    } else {
      body = _DashboardBody(
        summary: summaryAsync.value!,
        days: days,
        trends: trendsAsync,
        onRetryTrends: retry,
        onDaysChanged: (value) =>
            ref.read(trendDaysProvider.notifier).select(value),
      );
    }

    return Scaffold(
      drawer: const AppDrawer(),
      appBar: AppBar(
        title: const Text('Dashboard'),
        actions: [
          IconButton(
            tooltip: 'Refresh statistics',
            icon: const Icon(Icons.refresh),
            onPressed: retry,
          ),
        ],
      ),
      body: body,
    );
  }
}

String _messageOf(Object? error) {
  if (error is ApiException) return error.message;
  return 'Something went wrong while loading statistics. Please try again.';
}

// ---------------------------------------------------------------------

class _EmptyDashboard extends StatelessWidget {
  const _EmptyDashboard({required this.onReport});

  final VoidCallback onReport;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            EmptyView(
              message:
                  'No reports or classifications yet. Statistics will '
                  'appear here once there is real data to show.',
              icon: Icons.bar_chart,
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: onReport,
              icon: const Icon(Icons.add_a_photo),
              label: const Text('Report waste'),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _DashboardBody extends StatelessWidget {
  const _DashboardBody({
    required this.summary,
    required this.days,
    required this.trends,
    required this.onRetryTrends,
    required this.onDaysChanged,
  });

  final DashboardSummary summary;
  final int days;
  final AsyncValue<DashboardTrends> trends;
  final VoidCallback onRetryTrends;
  final ValueChanged<int> onDaysChanged;

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: () async => onRetryTrends(),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _StatCards(summary: summary),
          const SizedBox(height: 16),
          _WeightCard(weight: summary.weight),
          const SizedBox(height: 16),
          _BreakdownCard(
            title: 'Reports by status',
            rows: summary.reports.byStatus.entries
                .map((e) => (label: e.key, count: e.value))
                .toList(),
            emptyMessage: 'No reports in this window.',
          ),
          const SizedBox(height: 16),
          _BreakdownCard(
            title: 'Reports by category',
            rows: summary.reports.byCategory
                .map((c) => (label: c.category, count: c.count))
                .toList(),
            emptyMessage: summary.reports.total == 0
                ? 'No reports in this window.'
                : 'No categorised reports yet '
                    '(${summary.reports.uncategorised} uncategorised).',
          ),
          const SizedBox(height: 16),
          _ClassificationsCard(classifications: summary.classifications),
          const SizedBox(height: 16),
          _TrendsCard(
            days: days,
            trends: trends,
            onDaysChanged: onDaysChanged,
            onRetry: onRetryTrends,
          ),
          const SizedBox(height: 16),
          _IntegrityFooter(summary: summary),
          const SizedBox(height: 24),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _StatCards extends StatelessWidget {
  const _StatCards({required this.summary});

  final DashboardSummary summary;

  @override
  Widget build(BuildContext context) {
    final reports = summary.reports;
    final classifications = summary.classifications;
    final corrections = summary.corrections;
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        _StatCard(
          key: const Key('statReports'),
          label: 'Reports',
          value: '${reports.total}',
          icon: Icons.assignment_outlined,
        ),
        _StatCard(
          key: const Key('statClassifications'),
          label: 'Classifications',
          value: '${classifications.total}',
          icon: Icons.category_outlined,
        ),
        _StatCard(
          key: const Key('statReview'),
          label: 'Needs review',
          value: '${classifications.needsHumanReviewCount}',
          icon: Icons.rate_review_outlined,
        ),
        _StatCard(
          key: const Key('statCorrections'),
          label: 'Corrections',
          value: '${corrections.total}',
          icon: Icons.edit_note,
        ),
      ],
    );
  }
}

class _StatCard extends StatelessWidget {
  const _StatCard({
    super.key,
    required this.label,
    required this.value,
    required this.icon,
  });

  final String label;
  final String value;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      width: 160,
      child: Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, size: 20, color: scheme.primary),
              const SizedBox(height: 8),
              Text(
                value,
                style: Theme.of(context).textTheme.headlineSmall
                    ?.copyWith(fontWeight: FontWeight.bold),
              ),
              Text(label, style: Theme.of(context).textTheme.bodySmall),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _WeightCard extends StatelessWidget {
  const _WeightCard({required this.weight});

  final WeightStats weight;

  static const _sourceLabels = <String, String>{
    'scale_measured': 'Scale measured (measured)',
    'user_entered': 'Entered by reporter (self-reported)',
    'unknown': 'Unknown provenance',
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final sources = weight.bySourceKg.entries.toList()
      ..sort((a, b) => b.value.compareTo(a.value));
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Reported weight', style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(
              '${weight.totalReportedKg.toStringAsFixed(2)} kg total',
              key: const Key('weightTotal'),
              style: theme.textTheme.headlineSmall
                  ?.copyWith(fontWeight: FontWeight.bold),
            ),
            Text(
              '${weight.reportsWithWeight} report(s) carry a weight',
              style: theme.textTheme.bodySmall,
            ),
            const SizedBox(height: 12),
            for (final entry in sources)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        _sourceLabels[entry.key] ?? entry.key,
                        style: theme.textTheme.bodyMedium,
                      ),
                    ),
                    Text(
                      '${entry.value.toStringAsFixed(2)} kg',
                      style: theme.textTheme.bodyMedium
                          ?.copyWith(fontWeight: FontWeight.w600),
                    ),
                  ],
                ),
              ),
            const Divider(height: 20),
            Text(
              weight.note,
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.outline),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _BreakdownCard extends StatelessWidget {
  const _BreakdownCard({
    required this.title,
    required this.rows,
    required this.emptyMessage,
  });

  final String title;
  final List<({String label, int count})> rows;
  final String emptyMessage;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final max = rows.isEmpty
        ? 1
        : rows.map((r) => r.count).reduce((a, b) => a > b ? a : b);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: theme.textTheme.titleMedium),
            const SizedBox(height: 12),
            if (rows.isEmpty)
              Text(emptyMessage, style: theme.textTheme.bodyMedium)
            else
              for (final row in rows)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    children: [
                      SizedBox(
                        width: 150,
                        child: Text(
                          humanizeLabel(row.label),
                          style: theme.textTheme.bodyMedium,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      Expanded(
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(4),
                          child: FractionallySizedBox(
                            alignment: Alignment.centerLeft,
                            widthFactor:
                                max == 0 ? 0 : row.count / max,
                            child: Container(
                              key: Key(
                                  'bar_${row.label}_${row.count}'),
                              height: 14,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 40,
                        child: Text(
                          '${row.count}',
                          textAlign: TextAlign.end,
                          style: theme.textTheme.bodyMedium
                              ?.copyWith(fontWeight: FontWeight.w600),
                        ),
                      ),
                    ],
                  ),
                ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _ClassificationsCard extends StatelessWidget {
  const _ClassificationsCard({required this.classifications});

  final ClassificationStats classifications;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final categories = classifications.byPredictedCategory.entries
        .map((e) => (label: e.key, count: e.value))
        .toList()
      ..sort((a, b) => b.count.compareTo(a.count));
    final evidence = classifications.byEvidenceStatus.entries
        .map((e) => (label: e.key, count: e.value))
        .toList()
      ..sort((a, b) => b.count.compareTo(a.count));
    final max = categories.isEmpty
        ? 1
        : categories.map((r) => r.count).reduce((a, b) => a > b ? a : b);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Classifications', style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _miniStat(theme, 'Unknown', classifications.unknownCount),
                _miniStat(
                    theme, 'Needs review', classifications.needsHumanReviewCount),
                _miniStat(theme, 'Corrected', classifications.correctedCount),
              ],
            ),
            const SizedBox(height: 12),
            if (categories.isEmpty)
              Text(
                'No classifications yet.',
                style: theme.textTheme.bodyMedium,
              )
            else
              for (final row in categories)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    children: [
                      SizedBox(
                        width: 150,
                        child: Text(
                          humanizeLabel(row.label),
                          style: theme.textTheme.bodyMedium,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      Expanded(
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(4),
                          child: FractionallySizedBox(
                            alignment: Alignment.centerLeft,
                            widthFactor: max == 0 ? 0 : row.count / max,
                            child: Container(
                              key: Key('clsbar_${row.label}_${row.count}'),
                              height: 14,
                              color: theme.colorScheme.tertiary,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      SizedBox(
                        width: 40,
                        child: Text(
                          '${row.count}',
                          textAlign: TextAlign.end,
                          style: theme.textTheme.bodyMedium
                              ?.copyWith(fontWeight: FontWeight.w600),
                        ),
                      ),
                    ],
                  ),
                ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final row in evidence)
                  Chip(
                    visualDensity: VisualDensity.compact,
                    avatar: const Icon(Icons.fact_check_outlined, size: 16),
                    label: Text(
                      '${humanizeLabel(row.label)}: ${row.count}',
                      style: theme.textTheme.bodySmall,
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _miniStat(ThemeData theme, String label, int value) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        '$label: $value',
        style: theme.textTheme.bodySmall
            ?.copyWith(fontWeight: FontWeight.w600),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _TrendsCard extends StatelessWidget {
  const _TrendsCard({
    required this.days,
    required this.trends,
    required this.onDaysChanged,
    required this.onRetry,
  });

  final int days;
  final AsyncValue<DashboardTrends> trends;
  final ValueChanged<int> onDaysChanged;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text('Daily activity',
                      style: theme.textTheme.titleMedium),
                ),
                SegmentedButton<int>(
                  segments: const [
                    ButtonSegment(value: 7, label: Text('7d')),
                    ButtonSegment(value: 14, label: Text('14d')),
                    ButtonSegment(value: 30, label: Text('30d')),
                  ],
                  selected: {days},
                  onSelectionChanged: (selection) =>
                      onDaysChanged(selection.first),
                  showSelectedIcon: false,
                ),
              ],
            ),
            const SizedBox(height: 12),
            trends.when(
              loading: () => const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (error, _) => Column(
                children: [
                  Text(
                    _messageOf(error),
                    style: theme.textTheme.bodyMedium,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: onRetry,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Retry'),
                  ),
                ],
              ),
              data: (data) => _TrendChart(data: data),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

/// Zero-dependency bar chart over the real daily series (two bars per
/// day: reports + classifications). Height of every bar is a fixed
/// fraction of the observed maximum -- no synthetic smoothing or
/// interpolation of any kind.
class _TrendChart extends StatelessWidget {
  const _TrendChart({required this.data});

  final DashboardTrends data;

  static const double _plotHeight = 120;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (data.series.isEmpty || data.maxCount == 0) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 16),
        child: Text(
          'No activity in the last ${data.days} days.',
          style: theme.textTheme.bodyMedium,
        ),
      );
    }
    final labelEvery = data.days > 10 ? ((data.days / 6).ceil()) : 1;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          height: _plotHeight,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (var i = 0; i < data.series.length; i++)
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 1),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Expanded(
                          child: _bar(
                            theme.colorScheme.primary,
                            data.series[i].reports,
                            'reports ${data.series[i].date.day}',
                          ),
                        ),
                        Expanded(
                          child: _bar(
                            theme.colorScheme.tertiary,
                            data.series[i].classifications,
                            'classifications ${data.series[i].date.day}',
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            for (var i = 0; i < data.series.length; i++)
              Expanded(
                child: Text(
                  i % labelEvery == 0 ? data.series[i].label : '',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.labelSmall,
                ),
              ),
          ],
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 12,
          children: [
            _legend(theme.colorScheme.primary,
                'Reports (${data.totalsReports})'),
            _legend(theme.colorScheme.tertiary,
                'Classifications (${data.totalsClassifications})'),
          ],
        ),
      ],
    );
  }

  Widget _bar(Color color, int value, String semantics) {
    final height = value <= 0
        ? 0.0
        : (_plotHeight * value / data.maxCount)
            .clamp(2.0, _plotHeight)
            .toDouble();
    return Tooltip(
      message: '$semantics: $value',
      child: Container(
        height: height,
        decoration: BoxDecoration(
          color: value <= 0 ? null : color,
          borderRadius: BorderRadius.circular(2),
        ),
      ),
    );
  }

  Widget _legend(Color color, String label) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(width: 12, height: 12, color: color),
        const SizedBox(width: 4),
        Text(label, style: const TextStyle(fontSize: 12)),
      ],
    );
  }
}

// ---------------------------------------------------------------------

class _IntegrityFooter extends StatelessWidget {
  const _IntegrityFooter({required this.summary});

  final DashboardSummary summary;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final integrity = summary.integrity;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Icon(
              integrity.hardcodedValues
                  ? Icons.warning_amber
                  : Icons.verified_outlined,
              size: 16,
              color: integrity.hardcodedValues
                  ? theme.colorScheme.error
                  : theme.colorScheme.primary,
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                integrity.hardcodedValues
                    ? 'This payload reports hardcoded values -- treat it '
                        'as untrusted.'
                    : 'All figures above are live database aggregates; '
                        'no hardcoded values.',
                key: const Key('integrityFooter'),
                style: theme.textTheme.bodySmall,
              ),
            ),
          ],
        ),
        if (summary.generatedAt != null)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              'Generated ${summary.generatedAt!.toLocal()}',
              style: theme.textTheme.labelSmall,
            ),
          ),
      ],
    );
  }
}

// ---------------------------------------------------------------------

/// `plastic_bottle` -> `Plastic bottle`, `under_review` -> `Under
/// review` (display only; the API payload stays the source of truth).
String humanize(String raw) =>
    raw
        .replaceAll('_', ' ')
        .trim()
        .replaceAllMapped(
          RegExp(r'^[a-z]'),
          (m) => m.group(0)!.toUpperCase(),
        );

/// Humanize but keep ALL-CAPS acronyms (e.g. `PET` stays `PET`).
String humanizeLabel(String raw) =>
    raw == raw.toUpperCase() ? raw : humanize(raw);
