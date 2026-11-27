import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import 'plant_controller.dart';
import 'plant_models.dart';

/// Plant profile: location, contact, operating status, receiving
/// constraints, EXPLICIT accepted-material decisions and capacity
/// snapshots (with provenance). Availability text comes straight from
/// the served snapshot -- when none exists the screen says so instead
/// of guessing a number. Read-only in the app (D-025): edit,
/// capacity recording and materials editing are dashboard actions.
class PlantDetailScreen extends ConsumerWidget {
  const PlantDetailScreen({super.key, required this.plantId});

  final int plantId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final plantAsync = ref.watch(plantDetailProvider(plantId));

    Future<void> retry() async {
      ref.invalidate(plantDetailProvider(plantId));
      ref.invalidate(plantSnapshotsProvider(plantId));
    }

    final Widget body;
    // Error BEFORE loading (Riverpod 3 auto-retry keeps hasError).
    if (plantAsync.hasError) {
      final error = plantAsync.error;
      body = ErrorView(
        title: error is ApiException && error.statusCode == 404
            ? 'Plant not found'
            : 'Plant unavailable',
        message: error is ApiException
            ? error.message
            : 'Something went wrong while loading this plant.',
        onRetry: retry,
      );
    } else if (plantAsync.isLoading) {
      body = const LoadingView(label: 'Loading plant…');
    } else {
      body = _PlantBody(
        plant: plantAsync.value!,
        plantId: plantId,
      );
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Plant')),
      body: body,
    );
  }
}

class _PlantBody extends ConsumerWidget {
  const _PlantBody({
    required this.plant,
    required this.plantId,
  });

  final Plant plant;
  final int plantId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final snapshotsAsync = ref.watch(plantSnapshotsProvider(plantId));

    return RefreshIndicator(
      onRefresh: () async {
        ref.invalidate(plantDetailProvider(plantId));
        ref.invalidate(plantSnapshotsProvider(plantId));
      },
      child: ListView(
        padding: const EdgeInsets.all(12),
        children: [
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          plant.name,
                          key: const Key('plantName'),
                          style: theme.textTheme.titleLarge,
                        ),
                      ),
                      Container(
                        key: const Key('statusChip'),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 8,
                          vertical: 4,
                        ),
                        decoration: BoxDecoration(
                          color: (plant.isActive ? scheme.primary : scheme.outline)
                              .withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(
                            color: plant.isActive
                                ? scheme.primary
                                : scheme.outline,
                          ),
                        ),
                        child: Text(
                          plant.operatingStatusLabel,
                          style: theme.textTheme.labelSmall?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  if (plant.address.isNotEmpty)
                    Text('Address: ${plant.address}'),
                  Text(
                    'Coordinates: ${plant.latitude}, ${plant.longitude}',
                    key: const Key('plantCoordinates'),
                  ),
                  if (plant.contactEmail.isNotEmpty)
                    Text('Contact: ${plant.contactEmail}'),
                  if (plant.contactPhone.isNotEmpty)
                    Text('Phone: ${plant.contactPhone}'),
                  if (plant.dailyCapacityKg != null)
                    Text(
                      'Nameplate capacity: '
                      '${plant.dailyCapacityKg} kg/day (reference figure)',
                    ),
                  if (plant.receivingConstraints.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Text(
                      'Receiving constraints',
                      style: theme.textTheme.titleSmall,
                    ),
                    Text(
                      plant.receivingConstraints,
                      key: const Key('receivingConstraints'),
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          // --- accepted materials (explicit rows only) ---
          Text('Accepted materials', style: theme.textTheme.titleMedium),
          if (plant.acceptedMaterials.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(
                'No material decisions recorded -- compatibility is '
                'unspecified and is never assumed.',
                key: const Key('noMaterialDecisions'),
                style: theme.textTheme.bodySmall?.copyWith(
                  fontStyle: FontStyle.italic,
                  color: scheme.outline,
                ),
              ),
            )
          else
            Card(
              margin: const EdgeInsets.only(top: 4),
              child: Column(
                children: [
                  for (final row in plant.acceptedMaterials)
                    ListTile(
                      dense: true,
                      key: Key('material_${row.category}'),
                      leading: Icon(
                        row.isAccepted
                            ? Icons.check_circle_outline
                            : Icons.cancel_outlined,
                        color: row.isAccepted ? scheme.primary : scheme.error,
                        size: 20,
                      ),
                      title: Text(
                        '${row.categoryName} -- '
                        '${row.isAccepted ? 'accepts' : 'rejects'}',
                      ),
                      subtitle: row.notes.isEmpty ? null : Text(row.notes),
                    ),
                ],
              ),
            ),
          const SizedBox(height: 12),
          // --- capacity / availability ---
          Text(
            'Capacity',
            style: theme.textTheme.titleMedium,
          ),
          if (!plant.hasCapacityData)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(
                'No capacity snapshot recorded -- availability is '
                'unknown and is not shown as a number.',
                key: const Key('noCapacityData'),
                style: theme.textTheme.bodySmall?.copyWith(
                  fontStyle: FontStyle.italic,
                  color: scheme.outline,
                ),
              ),
            )
          else if (plant.latestCapacity != null)
            Card(
              margin: const EdgeInsets.only(top: 4),
              child: ListTile(
                key: const Key('latestCapacity'),
                leading: const Icon(Icons.inventory_2_outlined),
                title: Text(plant.availabilityLabel),
                subtitle: Text(
                  'Snapshot ${plant.latestCapacity!.snapshotDate} · '
                  'provenance: ${plant.latestCapacity!.provenance}',
                ),
              ),
            ),
          const SizedBox(height: 12),
          Text('Snapshot history', style: theme.textTheme.titleMedium),
          snapshotsAsync.when(
            loading: () => const Padding(
              padding: EdgeInsets.all(12),
              child: Center(child: CircularProgressIndicator()),
            ),
            error: (error, _) => Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'History unavailable: ${error is ApiException ? error.message : 'unknown error'}',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: scheme.error,
                ),
              ),
            ),
            data: (rows) => rows.isEmpty
                ? Padding(
                    padding: const EdgeInsets.symmetric(vertical: 8),
                    child: Text(
                      'No snapshots yet.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        fontStyle: FontStyle.italic,
                        color: scheme.outline,
                      ),
                    ),
                  )
                : Card(
                    margin: const EdgeInsets.only(top: 4),
                    child: Column(
                      children: [
                        for (final snap in rows)
                          ListTile(
                            dense: true,
                            key: Key('snapshot_${snap.snapshotDate}_${snap.id}'),
                            title: Text(
                              '${snap.availableKg} kg available',
                            ),
                            subtitle: Text(
                              '${snap.snapshotDate} · '
                              '${snap.provenance.replaceAll('_', ' ')}'
                              '${snap.note.isEmpty ? '' : ' · ${snap.note}'}',
                            ),
                          ),
                      ],
                    ),
                  ),
          ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }
}
