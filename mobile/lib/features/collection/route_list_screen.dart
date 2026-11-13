import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'collection_controller.dart';
import 'collection_models.dart';
import 'collection_repository.dart';

/// Planned routes list (Phase 8). Scope comes from the backend:
/// collectors see their own routes, dispatchers see all.
class RouteListScreen extends ConsumerWidget {
  const RouteListScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final isDispatcher = auth.user?.role == 'administrator' ||
        auth.user?.role == 'plant_manager';
    final routesAsync = ref.watch(routesListProvider);

    Future<void> retry() async => ref.invalidate(routesListProvider);

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as the dashboard).
    if (routesAsync.hasError) {
      body = ErrorView(
        title: 'Routes unavailable',
        message: routesAsync.error is ApiException
            ? (routesAsync.error as ApiException).message
            : 'Something went wrong while loading routes.',
        onRetry: retry,
      );
    } else if (routesAsync.isLoading) {
      body = const LoadingView(label: 'Loading routes…');
    } else if (routesAsync.value!.isEmpty) {
      body = const EmptyView(
        message: 'No routes planned yet. Dispatchers can plan a route '
            'over routable requests.',
        icon: Icons.route_outlined,
      );
    } else {
      body = RefreshIndicator(
        onRefresh: retry,
        child: ListView.separated(
          padding: const EdgeInsets.all(12),
          itemCount: routesAsync.value!.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (context, index) {
            final route = routesAsync.value![index];
            return _RouteTile(route: route);
          },
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Routes')),
      floatingActionButton: isDispatcher
          ? FloatingActionButton.extended(
              key: const Key('planRouteFab'),
              onPressed: () => _planDialog(context, ref),
              icon: const Icon(Icons.alt_route),
              label: const Text('Plan route'),
            )
          : null,
      body: body,
    );
  }

  /// Dispatcher plan dialog: collector + service date; with no explicit
  /// request ids the backend selects every routable request itself.
  Future<void> _planDialog(BuildContext context, WidgetRef ref) async {
    final collectors = await ref.read(collectorsProvider.future);
    if (!context.mounted) return;
    if (collectors.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No collectors available to assign.')),
      );
      return;
    }
    int? collectorId = collectors.first.id;
    DateTime serviceDate = DateTime.now();

    await showDialog<void>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (dialogContext, setState) => AlertDialog(
          title: const Text('Plan route'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<int>(
                initialValue: collectorId,
                decoration: const InputDecoration(
                  labelText: 'Collector',
                  border: OutlineInputBorder(),
                ),
                items: collectors
                    .map(
                      (c) => DropdownMenuItem(
                        value: c.id,
                        child: Text(c.fullName),
                      ),
                    )
                    .toList(),
                onChanged: (v) => setState(() => collectorId = v),
              ),
              const SizedBox(height: 12),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.calendar_today),
                title: Text(
                  '${serviceDate.year}-'
                  '${serviceDate.month.toString().padLeft(2, '0')}-'
                  '${serviceDate.day.toString().padLeft(2, '0')}',
                ),
                trailing: const Text('Change'),
                onTap: () async {
                  final picked = await showDatePicker(
                    context: dialogContext,
                    initialDate: serviceDate,
                    firstDate: DateTime.now().subtract(
                      const Duration(days: 1),
                    ),
                    lastDate: DateTime.now().add(const Duration(days: 365)),
                  );
                  if (picked != null) {
                    setState(() => serviceDate = picked);
                  }
                },
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Cancel'),
            ),
            FilledButton(
              key: const Key('confirmPlanRoute'),
              onPressed: () async {
                final id = collectorId;
                if (id == null) return;
                Navigator.pop(dialogContext);
                await _plan(context, ref, id, serviceDate);
              },
              child: const Text('Plan'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _plan(
    BuildContext context,
    WidgetRef ref,
    int collectorId,
    DateTime serviceDate,
  ) async {
    try {
      await ref.read(collectionRepositoryProvider).planRoute(
            collectorId: collectorId,
            serviceDate:
                '${serviceDate.year}-'
                '${serviceDate.month.toString().padLeft(2, '0')}-'
                '${serviceDate.day.toString().padLeft(2, '0')}',
          );
      ref.invalidate(routesListProvider);
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Route planned.')),
      );
    } on ApiException catch (e) {
      // Surface the honest server reason (e.g. nothing routable).
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message)),
      );
    }
  }
}

class _RouteTile extends StatelessWidget {
  const _RouteTile({required this.route});

  final PlannedRoute route;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final distanceKm = route.totalDistanceM / 1000;
    return Card(
      margin: EdgeInsets.zero,
      child: ListTile(
        key: Key('routeTile${route.id}'),
        onTap: () => context.push('/routes/${route.id}'),
        leading: CircleAvatar(
          backgroundColor: route.feasible
              ? scheme.primaryContainer
              : scheme.errorContainer,
          child: Icon(
            route.feasible ? Icons.route : Icons.warning_amber,
            size: 20,
            color: route.feasible ? scheme.primary : scheme.error,
          ),
        ),
        title: Text(
          '${route.serviceDate} · ${route.stops.length} stop(s)',
        ),
        subtitle: Text(
          '${distanceKm.toStringAsFixed(1)} km · '
          '${route.collectorName}'
          '${route.status != 'planned' ? ' · ${route.status}' : ''}',
          style: theme.textTheme.bodySmall,
        ),
        trailing: const Icon(Icons.chevron_right),
      ),
    );
  }
}
