import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import 'report_models.dart';
import 'reports_controller.dart';

/// List of the signed-in user's reports (backend returns only what the
/// account may see).
class ReportListScreen extends ConsumerWidget {
  const ReportListScreen({super.key});

  String _messageOf(Object error) =>
      error is ApiException ? error.message : 'Could not load your reports.';

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final reports = ref.watch(reportsListProvider);

    return Scaffold(
      drawer: const AppDrawer(),
      appBar: AppBar(
        title: const Text('My reports'),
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
          message: _messageOf(error),
          onRetry: () => ref.invalidate(reportsListProvider),
        ),
        data: (rows) => rows.isEmpty
            ? const EmptyView(
                message: 'No reports yet. Submit your first photo report.',
                icon: Icons.camera_alt_outlined,
              )
            : RefreshIndicator(
                onRefresh: () async => ref.invalidate(reportsListProvider),
                child: ListView.builder(
                  itemCount: rows.length,
                  itemBuilder: (context, index) =>
                      _ReportTile(report: rows[index]),
                ),
              ),
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => context.push('/reports/new'),
        icon: const Icon(Icons.add_a_photo),
        label: const Text('Report waste'),
      ),
    );
  }
}

class _ReportTile extends StatelessWidget {
  const _ReportTile({required this.report});

  final WasteReport report;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final date = report.createdAt.length >= 10
        ? report.createdAt.substring(0, 10)
        : report.createdAt;
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: ListTile(
        leading: Icon(Icons.receipt_long, color: scheme.primary),
        title: Text(
          report.description,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
        ),
        subtitle: Text(
          '${report.statusLabel}  •  $date  •  ${report.weightLabel}',
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => context.push('/reports/${report.id}'),
      ),
    );
  }
}
