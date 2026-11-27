import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/location/location_picker_dialog.dart';
import '../../core/location/location_service.dart';
import 'collection_controller.dart';
import 'collection_repository.dart';

/// Citizen collection-request form (Phase 8).
///
/// Location follows the same consent rule as waste reports: the
/// coordinates are captured only after the explicit consent switch is
/// on, and they are only ever sent together with
/// `location_consent: true` (the backend rejects every other combo).
class RequestFormScreen extends ConsumerStatefulWidget {
  const RequestFormScreen({super.key});

  @override
  ConsumerState<RequestFormScreen> createState() => _RequestFormScreenState();
}

class _RequestFormScreenState extends ConsumerState<RequestFormScreen> {
  final _formKey = GlobalKey<FormState>();
  final _noteController = TextEditingController();
  final _weightController = TextEditingController();

  String _priority = 'normal';

  bool _locationConsent = false;
  LocationCapture? _capture;
  bool _locating = false;
  String? _locationError;

  bool _submitting = false;
  String? _submitError;

  @override
  void dispose() {
    _noteController.dispose();
    _weightController.dispose();
    super.dispose();
  }

  Future<void> _captureLocation() async {
    setState(() {
      _locating = true;
      _locationError = null;
    });
    try {
      final capture = await ref.read(locationServiceProvider).capture();
      if (!mounted) return;
      setState(() {
        _capture = capture;
        _locating = false;
      });
    } on LocationException catch (e) {
      if (!mounted) return;
      setState(() {
        _locating = false;
        _locationError = e.message;
      });
    }
  }

  Future<void> _chooseLocationOnMap() async {
    final location = await showLocationPickerDialog(
      context,
      locationService: ref.read(locationServiceProvider),
      initialLocation: _capture,
    );
    if (!mounted || location == null) return;
    setState(() {
      _capture = location;
      _locationError = null;
    });
  }

  Future<void> _submit() async {
    setState(() => _submitError = null);
    if (!(_formKey.currentState?.validate() ?? false)) return;

    setState(() => _submitting = true);
    try {
      await ref.read(collectionRepositoryProvider).createRequest(
            note: _noteController.text.trim(),
            priority: _priority,
            locationConsent: _locationConsent,
            latitude: _capture?.latitude,
            longitude: _capture?.longitude,
            accuracyMeters: _capture?.accuracyMeters,
            estimatedWeightKg:
                double.tryParse(_weightController.text.trim()),
          );
      ref.invalidate(collectionRequestsProvider(null));
      ref.invalidate(collectionRequestsProvider('1'));
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Collection request submitted.')),
      );
      context.pop();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _submitting = false;
        _submitError = _friendlyMessage(e);
      });
    }
  }

  static String _friendlyMessage(ApiException e) {
    final details = e.details;
    if (details != null) {
      for (final key in [
        'note',
        'priority',
        'location_consent',
        'latitude',
        'longitude',
        'coordinates',
        'latest_at',
        'estimated_weight_kg',
        'waste_report',
        'non_field_errors',
      ]) {
        final value = details[key];
        if (value is Map && value['message'] is String) {
          return value['message'] as String;
        }
        if (value is List && value.isNotEmpty) {
          return value.first.toString();
        }
      }
    }
    return e.message;
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Request collection')),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 560),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    TextFormField(
                      controller: _noteController,
                      decoration: const InputDecoration(
                        labelText: 'What needs collecting?',
                        hintText:
                            'e.g. Two bags of plastic bottles behind the '
                            'market gate',
                        border: OutlineInputBorder(),
                      ),
                      maxLength: 2000,
                      maxLines: 3,
                      validator: (value) {
                        if (value == null || value.trim().isEmpty) {
                          return 'Please describe what should be collected.';
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: DropdownButtonFormField<String>(
                            initialValue: _priority,
                            decoration: const InputDecoration(
                              labelText: 'Priority',
                              border: OutlineInputBorder(),
                            ),
                            items: const [
                              DropdownMenuItem(
                                  value: 'low', child: Text('low')),
                              DropdownMenuItem(
                                  value: 'normal', child: Text('normal')),
                              DropdownMenuItem(
                                  value: 'high', child: Text('high')),
                              DropdownMenuItem(
                                  value: 'urgent', child: Text('urgent')),
                            ],
                            onChanged: (v) =>
                                setState(() => _priority = v ?? 'normal'),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: TextFormField(
                            controller: _weightController,
                            decoration: const InputDecoration(
                              labelText: 'Est. weight kg (optional)',
                              border: OutlineInputBorder(),
                            ),
                            keyboardType: const TextInputType.numberWithOptions(
                              decimal: true,
                            ),
                            validator: (value) {
                              final text = value?.trim() ?? '';
                              if (text.isEmpty) return null;
                              final parsed = double.tryParse(text);
                              if (parsed == null || parsed <= 0) {
                                return 'Enter a positive number.';
                              }
                              return null;
                            },
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Weight is a self-reported estimate, never a '
                      'measurement.',
                      style: Theme.of(context).textTheme.labelSmall
                          ?.copyWith(color: scheme.outline),
                    ),
                    const SizedBox(height: 12),
                    _buildLocationSection(context),
                    if (_submitError != null) ...[
                      const SizedBox(height: 16),
                      Text(
                        _submitError!,
                        key: const Key('submitError'),
                        style: Theme.of(context).textTheme.bodyMedium
                            ?.copyWith(color: scheme.error),
                      ),
                    ],
                    const SizedBox(height: 24),
                    FilledButton(
                      key: const Key('submitRequest'),
                      onPressed: _submitting ? null : _submit,
                      child: _submitting
                          ? const SizedBox(
                              height: 20,
                              width: 20,
                              child:
                                  CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Text('Submit request'),
                    ),
                    const SizedBox(height: 32),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildLocationSection(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final capture = _capture;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Share pickup location'),
              subtitle: const Text(
                'Without a location the request can still be created '
                'but cannot be clustered or routed automatically.',
              ),
              value: _locationConsent,
              onChanged: (value) => setState(() {
                _locationConsent = value;
                if (!value) {
                  _capture = null;
                  _locationError = null;
                }
              }),
            ),
            if (_locationConsent)
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  OutlinedButton.icon(
                    onPressed: _locating ? null : _captureLocation,
                    icon: _locating
                        ? const SizedBox(
                            height: 16,
                            width: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.my_location),
                    label: Text(
                      _locating
                          ? 'Locating…'
                          : capture == null
                          ? 'Capture current location'
                          : 'Recapture location',
                    ),
                  ),
                  OutlinedButton.icon(
                    key: const Key('chooseCollectionLocationOnMap'),
                    onPressed: _locating ? null : _chooseLocationOnMap,
                    icon: const Icon(Icons.map_outlined),
                    label: Text(
                      capture == null
                          ? 'Choose location on map'
                          : 'Change location on map',
                    ),
                  ),
                ],
              ),
            if (capture != null) ...[
              const SizedBox(height: 8),
              Text(
                capture.label,
                key: const Key('capturedLocation'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            if (_locationError != null) ...[
              const SizedBox(height: 8),
              Text(
                _locationError!,
                key: const Key('locationError'),
                style: Theme.of(context).textTheme.bodySmall
                    ?.copyWith(color: scheme.error),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
