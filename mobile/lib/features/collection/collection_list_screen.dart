import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'collection_controller.dart';
import 'collection_models.dart';

/// Role-aware collection request list (Phase 8).
///
/// * citizens see their own requests + can create new ones,
/// * collectors see requests they are actively assigned to (`mine=1`),
/// * dispatchers/plant managers see everything operational.
/// All scoping is enforced by the backend; this screen only renders
/// what the API returns.
class CollectionListScreen extends ConsumerWidget {
  const CollectionListScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final user = auth.user;
    final isCollector = user?.role == 'collector';
    final mineArg = isCollector ? '1' : null;
    final requestsAsync = ref.watch(collectionRequestsProvider(mineArg));

    Future<void> retry() async {
      ref.invalidate(collectionRequestsProvider(mineArg));
    }

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as the dashboard).
    if (requestsAsync.hasError) {
      body = ErrorView(
        title: 'Requests unavailable',
        message: requestsAsync.error is ApiException
            ? (requestsAsync.error as ApiException).message
            : 'Something went wrong while loading requests.',
        onRetry: retry,
      );
    } else if (requestsAsync.isLoading) {
      body = const LoadingView(label: 'Loading collection requests…');
    } else if (requestsAsync.value!.isEmpty) {
      body = EmptyView(
        message: isCollector
            ? 'No tasks are assigned to you right now.'
            : 'No collection requests yet. Create one to schedule a '
                'pickup.',
        icon: Icons.recycling_outlined,
      );
    } else {
      body = RefreshIndicator(
        onRefresh: retry,
        child: ListView.separated(
          padding: const EdgeInsets.all(12),
          itemCount: requestsAsync.value!.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (context, index) {
            final request = requestsAsync.value![index];
            return _RequestTile(request: request);
          },
        ),
      );
    }

    return Scaffold(
      drawer: const AppDrawer(),
      appBar: AppBar(title: const Text('Collection')),
      floatingActionButton: (user?.role == 'citizen')
          ? FloatingActionButton.extended(
              key: const Key('newRequestFab'),
              onPressed: () => context.push('/collection/new'),
              icon: const Icon(Icons.add),
              label: const Text('New request'),
            )
          : null,
      body: body,
    );
  }
}

class _RequestTile extends StatelessWidget {
  const _RequestTile({required this.request});

  final CollectionRequest request;

  static const _priorityColors = <String, Color>{
    'urgent': Colors.red,
    'high': Colors.orange,
    'normal': Colors.blue,
    'low': Colors.grey,
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: ListTile(
        key: Key('requestTile${request.id}'),
        onTap: () => context.push('/collection/${request.id}'),
        leading: CircleAvatar(
          backgroundColor: scheme.surfaceContainerHighest,
          child: Icon(
            request.hasLocation ? Icons.place : Icons.place_outlined,
            size: 20,
            color: request.hasLocation ? scheme.primary : scheme.outline,
          ),
        ),
        title: Row(
          children: [
            Expanded(
              child: Text(
                request.note.isEmpty
                    ? 'Request #${request.id}'
                    : request.note,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: _priorityColors[request.priority]
                    ?.withValues(alpha: 0.15),
                borderRadius: BorderRadius.circular(6),
                border: Border.all(
                  color: _priorityColors[request.priority] ?? scheme.outline,
                ),
              ),
              child: Text(
                request.priority,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: _priorityColors[request.priority],
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ],
        ),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Status: ${request.statusLabel}'
              '${request.activeCollector != null ? ' · ${request.activeCollector!.name}' : ''}',
              style: theme.textTheme.bodySmall,
            ),
            if (request.estimatedWeightKg != null)
              Text(
                '~${request.estimatedWeightKg!.toStringAsFixed(1)} kg '
                '(self-reported estimate)',
                style: theme.textTheme.bodySmall?.copyWith(
                  fontStyle: FontStyle.italic,
                  color: scheme.outline,
                ),
              ),
          ],
        ),
        trailing: const Icon(Icons.chevron_right),
      ),
    );
  }
}
