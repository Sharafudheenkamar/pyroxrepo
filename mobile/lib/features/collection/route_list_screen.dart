import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_drawer.dart';
import '../../core/widgets/state_views.dart';
import 'collection_controller.dart';
import 'collection_models.dart';

/// Planned routes list (Phase 8). Read-only in the app (D-025):
/// collectors see their own routes; planning lives in the web
/// dashboard, so this screen never offers a plan action.
class RouteListScreen extends ConsumerWidget {
  const RouteListScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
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
        message: 'No routes planned yet.',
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
      drawer: const AppDrawer(),
      appBar: AppBar(title: const Text('Routes')),
      body: body,
    );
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
