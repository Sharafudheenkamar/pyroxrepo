import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/location/location_picker_dialog.dart';
import '../../core/location/location_service.dart';
import '../../core/media/media_picker.dart';
import 'report_models.dart';
import 'reports_controller.dart';
import 'reports_repository.dart';

/// Waste report submission form (Phase 3).
///
/// * photo from camera or gallery with preview (required),
/// * description, optional category/condition/contamination,
/// * weight with unit + explicit source (provenance),
/// * location only behind an explicit consent switch: coordinates are
///   captured on a separate button press and sent only with consent.
class ReportFormScreen extends ConsumerStatefulWidget {
  const ReportFormScreen({super.key});

  @override
  ConsumerState<ReportFormScreen> createState() => _ReportFormScreenState();
}

class _ReportFormScreenState extends ConsumerState<ReportFormScreen> {
  final _formKey = GlobalKey<FormState>();
  final _descriptionController = TextEditingController();
  final _weightController = TextEditingController();

  WasteCategory? _category;
  String _condition = 'unknown';
  String _contamination = 'unknown';
  String _weightUnit = 'kg';
  String _weightSource = 'user_entered';

  PickedMedia? _image;
  String? _photoError;

  bool _locationConsent = false;
  LocationCapture? _capture;
  bool _locating = false;
  String? _locationError;

  bool _submitting = false;
  String? _submitError;

  @override
  void dispose() {
    _descriptionController.dispose();
    _weightController.dispose();
    super.dispose();
  }

  Future<void> _pickImage(
    Future<PickedMedia?> Function(MediaPicker picker) action,
  ) async {
    final media = await action(ref.read(mediaPickerProvider));
    if (media == null) return; // user cancelled
    setState(() {
      _image = media;
      _photoError = null;
    });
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
    final formValid = _formKey.currentState?.validate() ?? false;
    if (_image == null) {
      setState(() => _photoError = 'A photo is required for every report.');
    }
    if (!formValid || _image == null) return;

    setState(() => _submitting = true);
    try {
      await ref
          .read(reportsRepositoryProvider)
          .submitReport(
            description: _descriptionController.text.trim(),
            image: _image!,
            categoryId: _category?.id,
            condition: _condition,
            contamination: _contamination,
            weightValue: double.tryParse(_weightController.text.trim()),
            weightUnit: _weightController.text.trim().isEmpty
                ? null
                : _weightUnit,
            weightSource: _weightController.text.trim().isEmpty
                ? null
                : _weightSource,
            locationConsent: _locationConsent,
            latitude: _capture?.latitude,
            longitude: _capture?.longitude,
            accuracyMeters: _capture?.accuracyMeters,
          );
      ref.invalidate(reportsListProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Report submitted.')));
      context.pop();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        // Re-enable the button: without this a failed submit would
        // leave the spinner up and the form unusable forever.
        _submitting = false;
        _submitError = _friendlyMessage(e);
      });
    }
  }

  /// Human-readable message from the structured error payload.
  static String _friendlyMessage(ApiException e) {
    final details = e.details;
    if (details != null) {
      for (final key in [
        'image',
        'weight_source',
        'weight_unit',
        'weight_value',
        'location_consent',
        'latitude',
        'longitude',
        'description',
        'status',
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
    final categories = ref.watch(categoriesProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Report waste')),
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
                    _buildPhotoSection(context),
                    const SizedBox(height: 16),
                    TextFormField(
                      controller: _descriptionController,
                      decoration: const InputDecoration(
                        labelText: 'Description',
                        hintText: 'What did you find and where?',
                        border: OutlineInputBorder(),
                      ),
                      maxLength: 2000,
                      maxLines: 3,
                      validator: (value) {
                        if (value == null || value.trim().isEmpty) {
                          return 'Please describe the waste.';
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: 16),
                    _buildCategoryField(categories),
                    const SizedBox(height: 16),
                    _buildWeightSection(),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: DropdownButtonFormField<String>(
                            initialValue: _condition,
                            decoration: const InputDecoration(
                              labelText: 'Condition',
                              border: OutlineInputBorder(),
                            ),
                            items: const ['unknown', 'good', 'fair', 'poor']
                                .map(
                                  (v) => DropdownMenuItem(
                                    value: v,
                                    child: Text(v),
                                  ),
                                )
                                .toList(),
                            onChanged: (v) =>
                                setState(() => _condition = v ?? 'unknown'),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: DropdownButtonFormField<String>(
                            initialValue: _contamination,
                            decoration: const InputDecoration(
                              labelText: 'Contamination',
                              border: OutlineInputBorder(),
                            ),
                            items:
                                const [
                                      'unknown',
                                      'none',
                                      'low',
                                      'medium',
                                      'high',
                                    ]
                                    .map(
                                      (v) => DropdownMenuItem(
                                        value: v,
                                        child: Text(v),
                                      ),
                                    )
                                    .toList(),
                            onChanged: (v) =>
                                setState(() => _contamination = v ?? 'unknown'),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    _buildLocationSection(context),
                    if (_submitError != null) ...[
                      const SizedBox(height: 16),
                      Text(
                        _submitError!,
                        key: const Key('submitError'),
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ],
                    const SizedBox(height: 24),
                    FilledButton(
                      onPressed: _submitting ? null : _submit,
                      child: _submitting
                          ? const SizedBox(
                              height: 20,
                              width: 20,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Text('Submit report'),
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

  Widget _buildPhotoSection(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final image = _image;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Photo', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        if (image != null) ...[
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: Image.memory(
              image.bytes,
              height: 200,
              fit: BoxFit.cover,
              errorBuilder: (context, error, stack) => Container(
                height: 200,
                color: scheme.errorContainer,
                alignment: Alignment.center,
                child: const Text('Preview unavailable'),
              ),
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Text(
                image.fileName,
                style: Theme.of(context).textTheme.bodySmall,
                overflow: TextOverflow.ellipsis,
              ),
              const Spacer(),
              TextButton(
                onPressed: () => setState(() => _image = null),
                child: const Text('Remove photo'),
              ),
            ],
          ),
        ] else ...[
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => _pickImage((p) => p.pickFromCamera()),
                  icon: const Icon(Icons.photo_camera),
                  label: const Text('Take photo'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => _pickImage((p) => p.pickFromGallery()),
                  icon: const Icon(Icons.photo_library),
                  label: const Text('Choose from gallery'),
                ),
              ),
            ],
          ),
        ],
        if (_photoError != null) ...[
          const SizedBox(height: 8),
          Text(
            _photoError!,
            key: const Key('photoError'),
            style: Theme.of(context).textTheme.bodySmall
                ?.copyWith(color: scheme.error),
          ),
        ],
      ],
    );
  }

  Widget _buildCategoryField(AsyncValue<List<WasteCategory>> categories) {
    return categories.when(
      loading: () => const LinearProgressIndicator(),
      error: (error, _) => DropdownButtonFormField<WasteCategory>(
        decoration: const InputDecoration(
          labelText: 'Category (categories unavailable)',
          border: OutlineInputBorder(),
        ),
        items: const [],
        onChanged: null,
      ),
      data: (rows) => DropdownButtonFormField<WasteCategory>(
        initialValue: _category,
        decoration: const InputDecoration(
          labelText: 'Category (optional)',
          border: OutlineInputBorder(),
        ),
        items: rows
            .map((c) => DropdownMenuItem(value: c, child: Text(c.name)))
            .toList(),
        onChanged: (value) => setState(() => _category = value),
      ),
    );
  }

  Widget _buildWeightSection() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: TextFormField(
                controller: _weightController,
                decoration: const InputDecoration(
                  labelText: 'Weight (optional)',
                  hintText: 'e.g. 500',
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
            const SizedBox(width: 12),
            SizedBox(
              width: 110,
              child: DropdownButtonFormField<String>(
                initialValue: _weightUnit,
                decoration: const InputDecoration(
                  labelText: 'Unit',
                  border: OutlineInputBorder(),
                ),
                items: const ['kg', 'g', 'lb', 'oz']
                    .map((v) => DropdownMenuItem(value: v, child: Text(v)))
                    .toList(),
                onChanged: (v) => setState(() => _weightUnit = v ?? 'kg'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          initialValue: _weightSource,
          decoration: const InputDecoration(
            labelText: 'Weight source',
            helperText: 'Provenance is stored with every weight.',
            border: OutlineInputBorder(),
          ),
          items: const [
            DropdownMenuItem(
              value: 'user_entered',
              child: Text('Entered by me'),
            ),
            DropdownMenuItem(
              value: 'scale_measured',
              child: Text('Measured on a scale'),
            ),
          ],
          onChanged: (v) => setState(() => _weightSource = v ?? 'user_entered'),
        ),
      ],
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
              title: const Text('Share my location'),
              subtitle: const Text(
                'Coordinates are stored with this report only when you '
                'turn this on.',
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
            if (_locationConsent) ...[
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
                key: const Key('chooseReportLocationOnMap'),
                onPressed: _locating ? null : _chooseLocationOnMap,
                icon: const Icon(Icons.map_outlined),
                label: Text(
                  capture == null
                      ? 'Choose location on map'
                      : 'Change location on map',
                ),
              ),
            ],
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
