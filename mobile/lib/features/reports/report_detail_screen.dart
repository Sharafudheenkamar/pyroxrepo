import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import 'report_models.dart';
import 'reports_controller.dart';

/// Report detail: full record + the stored photo (fetched as
/// authenticated bytes from the access-controlled image endpoint).
class ReportDetailScreen extends ConsumerWidget {
  const ReportDetailScreen({super.key, required this.reportId});

  final int reportId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final report = ref.watch(reportDetailProvider(reportId));

    return Scaffold(
      appBar: AppBar(title: Text('Report #$reportId')),
      body: report.when(
        loading: () => const LoadingView(label: 'Loading report…'),
        error: (error, _) => ErrorView(
          message: error is ApiException
              ? error.message
              : 'Could not load this report.',
          onRetry: () => ref.invalidate(reportDetailProvider(reportId)),
        ),
        data: (data) => _ReportDetail(report: data),
      ),
    );
  }
}

class _ReportDetail extends StatelessWidget {
  const _ReportDetail({required this.report});

  final WasteReport report;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final image in report.images) ...[
                _ReportImageBox(url: image.url),
                const SizedBox(height: 12),
              ],
              Row(
                children: [
                  Chip(
                    avatar: Icon(
                      Icons.circle,
                      size: 12,
                      color: switch (report.status) {
                        'resolved' => scheme.primary,
                        'rejected' => scheme.error,
                        'under_review' => scheme.tertiary,
                        _ => scheme.outline,
                      },
                    ),
                    label: Text(report.statusLabel),
                  ),
                  const SizedBox(width: 8),
                  if (report.categoryName != null)
                    Chip(label: Text(report.categoryName!)),
                ],
              ),
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Description',
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                      const SizedBox(height: 4),
                      Text(report.description),
                      const Divider(height: 24),
                      _Row(label: 'Condition', value: report.condition),
                      _Row(label: 'Contamination', value: report.contamination),
                      if (report.colour.isNotEmpty)
                        _Row(label: 'Colour', value: report.colour),
                      _Row(label: 'Weight', value: report.weightLabel),
                      _Row(
                        label: 'Reported by',
                        value: report.owner.displayName,
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Location',
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        report.locationConsent
                            ? (report.latitude != null &&
                                      report.longitude != null
                                  ? '${report.latitude!.toStringAsFixed(5)}, '
                                        '${report.longitude!.toStringAsFixed(5)}'
                                  : 'Shared (no coordinates captured)')
                            : 'Not shared',
                      ),
                      const Divider(height: 24),
                      _Row(label: 'Created', value: report.createdAt),
                      _Row(label: 'Updated', value: report.updatedAt),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              const SizedBox(height: 32),
            ],
          ),
        ),
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 120,
            child: Text(label, style: Theme.of(context).textTheme.bodySmall),
          ),
          Expanded(child: Text(value)),
        ],
      ),
    );
  }
}

class _ReportImageBox extends ConsumerWidget {
  const _ReportImageBox({required this.url});

  final String url;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bytes = ref.watch(reportImageBytesProvider(url));
    return ClipRRect(
      borderRadius: BorderRadius.circular(12),
      child: AspectRatio(
        aspectRatio: 16 / 9,
        child: bytes.when(
          loading: () => Container(
            color: Theme.of(context).colorScheme.surfaceContainerHighest,
            child: const Center(
              child: SizedBox(
                height: 24,
                width: 24,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
            ),
          ),
          error: (error, _) => Container(
            color: Theme.of(context).colorScheme.surfaceContainerHighest,
            child: const Center(child: Icon(Icons.broken_image, size: 40)),
          ),
          data: (data) => Image.memory(
            data,
            fit: BoxFit.cover,
            errorBuilder: (context, error, stack) =>
                const Center(child: Icon(Icons.broken_image, size: 40)),
          ),
        ),
      ),
    );
  }
}
