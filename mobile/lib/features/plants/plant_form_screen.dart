import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import '../reports/report_models.dart';
import '../reports/reports_controller.dart';
import 'plant_controller.dart';
import 'plant_models.dart';
import 'plant_repository.dart';

/// Create (admin) / edit (admin) a plant profile. Material decisions
/// are tri-state per category: Accept / Reject / Unset -- Unset means
/// NO row exists on the server, i.e. compatibility stays unspecified
/// (never assumed). The backend re-validates everything; a 403 here
/// simply means the account is not an administrator.
class PlantFormScreen extends ConsumerWidget {
  const PlantFormScreen({super.key, this.plantId});

  final int? plantId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final isAdmin =
        ref.watch(authControllerProvider).user?.role == 'administrator';

    if (!isAdmin) {
      return Scaffold(
        appBar: AppBar(title: const Text('Plant')),
        body: const ErrorView(
          title: 'Administrator only',
          message: 'Plant profiles can only be managed by an '
              'administrator.',
        ),
      );
    }

    // Create mode: empty form immediately.
    if (plantId == null) {
      return const _FormScaffold(title: 'New plant', plant: null);
    }

    // Edit mode: prefill from the served profile.
    final plantAsync = ref.watch(plantDetailProvider(plantId!));
    if (plantAsync.hasError) {
      final error = plantAsync.error;
      return Scaffold(
        appBar: AppBar(title: const Text('Edit plant')),
        body: ErrorView(
          title: 'Plant unavailable',
          message: error is ApiException
              ? error.message
              : 'Something went wrong while loading this plant.',
          onRetry: () => ref.invalidate(plantDetailProvider(plantId!)),
        ),
      );
    }
    if (plantAsync.isLoading) {
      return Scaffold(
        appBar: AppBar(title: const Text('Edit plant')),
        body: const LoadingView(label: 'Loading plant…'),
      );
    }
    return _FormScaffold(title: 'Edit plant', plant: plantAsync.value!);
  }
}

class _FormScaffold extends StatelessWidget {
  const _FormScaffold({required this.title, required this.plant});

  final String title;
  final Plant? plant;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: _PlantForm(plant: plant),
    );
  }
}

class _PlantForm extends ConsumerStatefulWidget {
  const _PlantForm({required this.plant});

  final Plant? plant;

  @override
  ConsumerState<_PlantForm> createState() => _PlantFormState();
}

class _PlantFormState extends ConsumerState<_PlantForm> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _name;
  late final TextEditingController _lat;
  late final TextEditingController _lon;
  late final TextEditingController _address;
  late final TextEditingController _email;
  late final TextEditingController _phone;
  late final TextEditingController _capacity;
  late final TextEditingController _constraints;
  late String _status;
  late final Map<String, String?> _materialStates;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    final plant = widget.plant;
    _name = TextEditingController(text: plant?.name ?? '');
    _lat = TextEditingController(
      text: plant == null ? '' : plant.latitude.toString(),
    );
    _lon = TextEditingController(
      text: plant == null ? '' : plant.longitude.toString(),
    );
    _address = TextEditingController(text: plant?.address ?? '');
    _email = TextEditingController(text: plant?.contactEmail ?? '');
    _phone = TextEditingController(text: plant?.contactPhone ?? '');
    _capacity = TextEditingController(
      text: plant?.dailyCapacityKg?.toString() ?? '',
    );
    _constraints = TextEditingController(
      text: plant?.receivingConstraints ?? '',
    );
    _status = plant?.operatingStatus ?? 'active';
    _materialStates = {
      for (final row in plant?.acceptedMaterials ?? const <PlantMaterial>[])
        row.category: row.isAccepted ? 'accept' : 'reject',
    };
  }

  @override
  void dispose() {
    _name.dispose();
    _lat.dispose();
    _lon.dispose();
    _address.dispose();
    _email.dispose();
    _phone.dispose();
    _capacity.dispose();
    _constraints.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final form = _formKey.currentState;
    if (form == null || !form.validate()) return;
    setState(() => _busy = true);

    final capacity = _capacity.text.trim();
    final payload = <String, Object?>{
      'name': _name.text.trim(),
      'latitude': _lat.text.trim(),
      'longitude': _lon.text.trim(),
      'address': _address.text.trim(),
      'contact_email': _email.text.trim(),
      'contact_phone': _phone.text.trim(),
      'operating_status': _status,
      if (capacity.isNotEmpty) 'daily_capacity_kg': capacity,
      'receiving_constraints': _constraints.text.trim(),
    };

    try {
      final repository = ref.read(plantRepositoryProvider);
      final plant = widget.plant == null
          ? await repository.createPlant(payload)
          : await repository.updatePlant(widget.plant!.id, payload);

      // Replace the material set exactly as presented (Unset rows
      // are omitted -> no row -> compatibility stays unspecified).
      final materials = [
        for (final entry in _materialStates.entries)
          if (entry.value != null)
            {
              'category': entry.key,
              'is_accepted': entry.value == 'accept',
            },
      ];
      if (materials.isNotEmpty || widget.plant != null) {
        await repository.replaceMaterials(plant.id, materials);
      }

      ref.invalidate(plantsProvider);
      if (widget.plant != null) {
        ref.invalidate(plantDetailProvider(widget.plant!.id));
        ref.invalidate(plantSnapshotsProvider(widget.plant!.id));
      }
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            widget.plant == null
                ? 'Plant created.'
                : 'Plant updated.',
          ),
        ),
      );
      context.pop();
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message)),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final categoriesAsync = ref.watch(categoriesProvider);
    final theme = Theme.of(context);

    return Form(
      key: _formKey,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextFormField(
            key: const Key('plantNameField'),
            controller: _name,
            decoration: const InputDecoration(labelText: 'Name *'),
            validator: (value) =>
                (value == null || value.trim().isEmpty)
                    ? 'Name is required.'
                    : null,
          ),
          TextFormField(
            key: const Key('plantLatField'),
            controller: _lat,
            keyboardType: const TextInputType.numberWithOptions(
              decimal: true,
              signed: true,
            ),
            decoration: const InputDecoration(
              labelText: 'Latitude * (decimal degrees)',
            ),
            validator: (value) {
              final v = double.tryParse((value ?? '').trim());
              if (v == null) return 'Latitude must be a number.';
              if (v < -90 || v > 90) return 'Latitude must be -90..90.';
              return null;
            },
          ),
          TextFormField(
            key: const Key('plantLonField'),
            controller: _lon,
            keyboardType: const TextInputType.numberWithOptions(
              decimal: true,
              signed: true,
            ),
            decoration: const InputDecoration(
              labelText: 'Longitude * (decimal degrees)',
            ),
            validator: (value) {
              final v = double.tryParse((value ?? '').trim());
              if (v == null) return 'Longitude must be a number.';
              if (v < -180 || v > 180) {
                return 'Longitude must be -180..180.';
              }
              return null;
            },
          ),
          TextFormField(
            key: const Key('plantAddressField'),
            controller: _address,
            decoration: const InputDecoration(labelText: 'Address'),
          ),
          TextFormField(
            key: const Key('plantEmailField'),
            controller: _email,
            keyboardType: TextInputType.emailAddress,
            decoration: const InputDecoration(
              labelText: 'Contact email',
            ),
            validator: (value) {
              final v = (value ?? '').trim();
              if (v.isEmpty) return null;
              return v.contains('@')
                  ? null
                  : 'Enter a valid email or leave it empty.';
            },
          ),
          TextFormField(
            key: const Key('plantPhoneField'),
            controller: _phone,
            decoration: const InputDecoration(labelText: 'Phone'),
          ),
          DropdownButtonFormField<String>(
            key: const Key('plantStatusField'),
            initialValue: _status,
            items: const [
              DropdownMenuItem(value: 'active', child: Text('Active')),
              DropdownMenuItem(
                value: 'maintenance',
                child: Text('Under maintenance'),
              ),
              DropdownMenuItem(value: 'paused', child: Text('Paused')),
              DropdownMenuItem(value: 'closed', child: Text('Closed')),
            ],
            onChanged: (value) => _status = value ?? 'active',
            decoration: const InputDecoration(
              labelText: 'Operating status',
            ),
          ),
          TextFormField(
            key: const Key('plantCapacityField'),
            controller: _capacity,
            keyboardType: const TextInputType.numberWithOptions(
              decimal: true,
            ),
            decoration: const InputDecoration(
              labelText: 'Nameplate daily capacity kg (reference)',
            ),
            validator: (value) {
              final v = (value ?? '').trim();
              if (v.isEmpty) return null;
              final n = double.tryParse(v);
              if (n == null || n <= 0) {
                return 'Capacity must be a positive number.';
              }
              return null;
            },
          ),
          TextFormField(
            key: const Key('plantConstraintsField'),
            controller: _constraints,
            maxLines: 3,
            decoration: const InputDecoration(
              labelText: 'Receiving constraints',
            ),
          ),
          const SizedBox(height: 16),
          Text('Material decisions', style: theme.textTheme.titleMedium),
          Text(
            'Unset = unspecified (the plant is never assumed to accept '
            'a material).',
            style: theme.textTheme.bodySmall?.copyWith(
              fontStyle: FontStyle.italic,
              color: theme.colorScheme.outline,
            ),
          ),
          const SizedBox(height: 8),
          categoriesAsync.when(
            loading: () => const Center(
              child: Padding(
                padding: EdgeInsets.all(12),
                child: CircularProgressIndicator(),
              ),
            ),
            error: (error, _) => Text(
              'Material categories unavailable: '
              '${error is ApiException ? error.message : 'unknown error'}',
              style: TextStyle(color: theme.colorScheme.error),
            ),
            data: (rows) => Column(
              children: [
                for (final category in rows)
                  _MaterialTriState(
                    category: category,
                    value: _materialStates[category.slug],
                    onChanged: (value) => setState(() {
                      if (value == null) {
                        _materialStates.remove(category.slug);
                      } else {
                        _materialStates[category.slug] = value;
                      }
                    }),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 24),
          FilledButton(
            key: const Key('submitPlant'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? 'Saving…' : 'Save plant'),
          ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }
}

class _MaterialTriState extends StatelessWidget {
  const _MaterialTriState({
    required this.category,
    required this.value,
    required this.onChanged,
  });

  final WasteCategory category;
  final String? value;
  final ValueChanged<String?> onChanged;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          Expanded(child: Text(category.name)),
          SegmentedButton<String>(
            key: Key('matState_${category.slug}'),
            showSelectedIcon: false,
            emptySelectionAllowed: true,
            segments: const [
              ButtonSegment(value: 'accept', label: Text('Accept')),
              ButtonSegment(value: 'reject', label: Text('Reject')),
            ],
            selected: {?value},
            onSelectionChanged: (selection) {
              // Empty selection = back to Unset.
              onChanged(selection.isEmpty ? null : selection.first);
            },
          ),
          IconButton(
            key: Key('matClear_${category.slug}'),
            tooltip: 'Unset',
            onPressed: value == null ? null : () => onChanged(null),
            icon: const Icon(Icons.block, size: 18),
          ),
        ],
      ),
    );
  }
}
