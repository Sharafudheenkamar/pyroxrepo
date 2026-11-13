import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'plant_controller.dart';
import 'plant_models.dart';
import 'plant_repository.dart';

/// Plant profile: location, contact, operating status, receiving
/// constraints, EXPLICIT accepted-material decisions and capacity
/// snapshots (with provenance). Availability text comes straight from
/// the served snapshot -- when none exists the screen says so instead
/// of guessing a number.
class PlantDetailScreen extends ConsumerWidget {
  const PlantDetailScreen({super.key, required this.plantId});

  final int plantId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final isAdmin = auth.user?.role == 'administrator';
    final canRecordCapacity =
        isAdmin || auth.user?.role == 'plant_manager';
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
        canRecordCapacity: canRecordCapacity,
      );
    }

    return Scaffold(
      appBar: AppBar(
        title: const Text('Plant'),
        actions: [
          if (isAdmin)
            TextButton(
              key: const Key('editPlantButton'),
              onPressed: () => context.push('/plants/$plantId/edit'),
              child: const Text('Edit'),
            ),
        ],
      ),
      body: body,
    );
  }
}

class _PlantBody extends ConsumerWidget {
  const _PlantBody({
    required this.plant,
    required this.plantId,
    required this.canRecordCapacity,
  });

  final Plant plant;
  final int plantId;
  final bool canRecordCapacity;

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
          Row(
            children: [
              Expanded(
                child: Text(
                  'Capacity',
                  style: theme.textTheme.titleMedium,
                ),
              ),
              if (canRecordCapacity)
                TextButton(
                  key: const Key('recordCapacityButton'),
                  onPressed: () => _showRecordDialog(context, ref),
                  child: const Text('Record capacity'),
                ),
            ],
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

  void _showRecordDialog(BuildContext context, WidgetRef ref) {
    final availableController = TextEditingController();
    final totalController = TextEditingController();
    final noteController = TextEditingController();
    var provenance = 'user_entered';
    final error = ValueNotifier<String?>(null);
    final busy = ValueNotifier<bool>(false);

    showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (dialogContext, setState) {
            Future<void> submit() async {
              final available =
                  double.tryParse(availableController.text.trim());
              if (available == null || available < 0) {
                error.value = 'Enter a valid available kg (>= 0).';
                return;
              }
              busy.value = true;
              error.value = null;
              try {
                await ref.read(plantRepositoryProvider).createSnapshot(
                      plantId,
                      {
                        'available_kg': availableController.text.trim(),
                        if (totalController.text.trim().isNotEmpty)
                          'total_kg': totalController.text.trim(),
                        'provenance': provenance,
                        'note': noteController.text.trim(),
                      },
                    );
                ref.invalidate(plantSnapshotsProvider(plantId));
                ref.invalidate(plantDetailProvider(plantId));
                if (dialogContext.mounted) {
                  Navigator.of(dialogContext).pop();
                }
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(
                      content: Text('Capacity snapshot recorded.'),
                    ),
                  );
                }
              } on ApiException catch (e) {
                error.value = e.message;
              } finally {
                busy.value = false;
              }
            }

            return AlertDialog(
              title: const Text('Record capacity'),
              content: SizedBox(
                width: 360,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    TextField(
                      key: const Key('snapshotAvailableField'),
                      controller: availableController,
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      decoration: const InputDecoration(
                        labelText: 'Available kg *',
                      ),
                    ),
                    TextField(
                      key: const Key('snapshotTotalField'),
                      controller: totalController,
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      decoration: const InputDecoration(
                        labelText: 'Total kg (optional)',
                      ),
                    ),
                    const SizedBox(height: 8),
                    DropdownButtonFormField<String>(
                      key: const Key('snapshotProvenanceField'),
                      initialValue: provenance,
                      items: const [
                        DropdownMenuItem(
                          value: 'user_entered',
                          child: Text('User-entered'),
                        ),
                        DropdownMenuItem(
                          value: 'measured',
                          child: Text('Measured'),
                        ),
                        DropdownMenuItem(
                          value: 'rule_derived',
                          child: Text('Rule-derived'),
                        ),
                      ],
                      onChanged: (value) {
                        provenance = value ?? 'user_entered';
                      },
                      decoration: const InputDecoration(
                        labelText: 'Provenance',
                      ),
                    ),
                    TextField(
                      key: const Key('snapshotNoteField'),
                      controller: noteController,
                      decoration: const InputDecoration(
                        labelText: 'Note (optional)',
                      ),
                    ),
                    ValueListenableBuilder<String?>(
                      valueListenable: error,
                      builder: (_, message, _) => message == null
                          ? const SizedBox.shrink()
                          : Padding(
                              padding: const EdgeInsets.only(top: 8),
                              child: Text(
                                message,
                                style: TextStyle(
                                  color: Theme.of(dialogContext).colorScheme.error,
                                ),
                              ),
                            ),
                    ),
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed:
                      busy.value ? null : () => Navigator.of(dialogContext).pop(),
                  child: const Text('Cancel'),
                ),
                ValueListenableBuilder<bool>(
                  valueListenable: busy,
                  builder: (_, isBusy, _) => FilledButton(
                    key: const Key('submitSnapshot'),
                    onPressed: isBusy ? null : submit,
                    child: Text(isBusy ? 'Saving…' : 'Save'),
                  ),
                ),
              ],
            );
          },
        );
      },
    ).whenComplete(() {
      availableController.dispose();
      totalController.dispose();
      noteController.dispose();
      error.dispose();
      busy.dispose();
    });
  }
}
