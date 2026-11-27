import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import 'report_models.dart';
import 'reports_controller.dart';
import 'reports_repository.dart';

/// Collector report review (D-025): every report the backend serves
/// to this account, with the legal status transitions as buttons.
///
/// The buttons are cosmetic -- `POST /waste-reports/{id}/status/`
/// re-validates the role (collector/administrator only) and the
/// transition map server-side, so an illegal move comes back as an
/// honest 400 that is shown verbatim. Citizens never reach this
/// screen (router guard); their own reports are read-only in the app.
class ReportManageScreen extends ConsumerWidget {
  const ReportManageScreen({super.key});

  Future<void> _transition(
    BuildContext context,
    WidgetRef ref,
    WasteReport report,
    String target,
  ) async {
    try {
      await ref
          .read(reportsRepositoryProvider)
          .changeStatus(report.id, status: target);
      ref.invalidate(reportsListProvider);
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Report #${report.id} -> ${target.replaceAll('_', ' ')}.',
          ),
        ),
      );
    } on ApiException catch (e) {
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message)),
      );
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final reports = ref.watch(reportsListProvider);
    final theme = Theme.of(context);

    return Scaffold(
      drawer: const AppDrawer(),
      appBar: AppBar(
        title: const Text('Report review'),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(reportsListProvider),
          ),
        ],
      ),
      body: reports.when(
        loading: () => const LoadingView(label: 'Loading reports…'),
        error: (error, _) => ErrorView(
          message: error is ApiException
              ? error.message
              : 'Could not load reports for review.',
          onRetry: () => ref.invalidate(reportsListProvider),
        ),
        data: (rows) => rows.isEmpty
            ? const EmptyView(
                message: 'No reports to review right now.',
                icon: Icons.fact_check_outlined,
              )
            : RefreshIndicator(
                onRefresh: () async => ref.invalidate(reportsListProvider),
                child: ListView.builder(
                  padding: const EdgeInsets.all(12),
                  itemCount: rows.length,
                  itemBuilder: (context, index) {
                    final report = rows[index];
                    final targets = report.nextStatuses.toList()..sort();
                    return Card(
                      margin: const EdgeInsets.only(bottom: 8),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(12),
                        onTap: () => context.push('/reports/${report.id}'),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      report.description.isEmpty
                                          ? 'Report #${report.id}'
                                          : report.description,
                                      maxLines: 2,
                                      overflow: TextOverflow.ellipsis,
                                      style: theme.textTheme.titleSmall
                                          ?.copyWith(
                                            fontWeight: FontWeight.w600,
                                          ),
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  Chip(
                                    key: Key('reportStatus${report.id}'),
                                    label: Text(report.statusLabel),
                                    backgroundColor:
                                        theme.colorScheme.primaryContainer,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Text(
                                'Reported by ${report.owner.displayName} · '
                                '${report.categoryName ?? 'uncategorised'}',
                                style: theme.textTheme.bodySmall,
                              ),
                              if (targets.isNotEmpty) ...[
                                const SizedBox(height: 8),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 8,
                                  children: [
                                    for (final target in targets)
                                      FilledButton.tonal(
                                        key: Key(
                                          'reportStatus_${report.id}_$target',
                                        ),
                                        onPressed: () => _transition(
                                          context,
                                          ref,
                                          report,
                                          target,
                                        ),
                                        child: Text(_labelFor(target)),
                                      ),
                                  ],
                                ),
                              ] else ...[
                                const SizedBox(height: 6),
                                Text(
                                  'Terminal state -- no further moves.',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    fontStyle: FontStyle.italic,
                                    color: theme.colorScheme.outline,
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ),
      ),
    );
  }

  static String _labelFor(String target) => switch (target) {
    'under_review' => 'Start review',
    'resolved' => 'Resolve',
    'rejected' => 'Reject',
    _ => target,
  };
}
