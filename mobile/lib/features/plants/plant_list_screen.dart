import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'plant_controller.dart';
import 'plant_models.dart';

/// Plant directory (Phase 9): renders exactly what `GET /plants/`
/// returns -- status, availability (or the honest "no capacity data"
/// line) and nothing invented. New-plant creation is admin-only in
/// the UI and enforced by the backend regardless.
class PlantListScreen extends ConsumerWidget {
  const PlantListScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final isAdmin = auth.user?.role == 'administrator';
    final plantsAsync = ref.watch(plantsProvider);

    Future<void> retry() async {
      ref.invalidate(plantsProvider);
    }

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as dashboard).
    if (plantsAsync.hasError) {
      body = ErrorView(
        title: 'Plants unavailable',
        message: plantsAsync.error is ApiException
            ? (plantsAsync.error as ApiException).message
            : 'Something went wrong while loading plants.',
        onRetry: retry,
      );
    } else if (plantsAsync.isLoading) {
      body = const LoadingView(label: 'Loading plants…');
    } else if (plantsAsync.value!.isEmpty) {
      body = const EmptyView(
        message: 'No plants are registered yet.',
        icon: Icons.factory_outlined,
      );
    } else {
      body = RefreshIndicator(
        onRefresh: retry,
        child: ListView.separated(
          padding: const EdgeInsets.all(12),
          itemCount: plantsAsync.value!.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (context, index) {
            final plant = plantsAsync.value![index];
            return _PlantTile(plant: plant);
          },
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(
        title: const Text('Plants'),
        actions: [
          IconButton(
            key: const Key('recommendAction'),
            tooltip: 'Recommend a plant',
            onPressed: () => context.push('/plants/recommend'),
            icon: const Icon(Icons.lightbulb_outline),
          ),
        ],
      ),
      floatingActionButton: isAdmin
          ? FloatingActionButton.extended(
              key: const Key('newPlantFab'),
              onPressed: () => context.push('/plants/new'),
              icon: const Icon(Icons.add),
              label: const Text('New plant'),
            )
          : null,
      body: body,
    );
  }
}

class _PlantTile extends StatelessWidget {
  const _PlantTile({required this.plant});

  final Plant plant;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final active = plant.isActive;
    return Card(
      margin: EdgeInsets.zero,
      child: ListTile(
        key: Key('plantTile${plant.id}'),
        onTap: () => context.push('/plants/${plant.id}'),
        leading: CircleAvatar(
          backgroundColor: scheme.surfaceContainerHighest,
          child: Icon(
            active ? Icons.factory : Icons.factory_outlined,
            size: 20,
            color: active ? scheme.primary : scheme.outline,
          ),
        ),
        title: Text(plant.name),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Status: ${plant.operatingStatusLabel}',
              style: theme.textTheme.bodySmall,
            ),
            Text(
              plant.availabilityLabel,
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
