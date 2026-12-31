import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api/api_exception.dart';
import '../../core/location/location_picker_dialog.dart';
import '../../core/location/location_service.dart';
import '../../core/media/media_picker.dart';
import 'classification_models.dart';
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

  /// Backend photo analysis for the current image (null = none yet).
  ClassificationResult? _classification;
  bool _classifying = false;
  String? _classificationError;

  /// Category id that was pre-filled from the photo analysis (so a
  /// manual choice is never silently overwritten or cleared).
  int? _autoSelectedCategoryId;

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
    final previousAuto = _autoSelectedCategoryId;
    setState(() {
      _image = media;
      _photoError = null;
      _classification = null;
      _classifying = false;
      _classificationError = null;
      _autoSelectedCategoryId = null;
      if (previousAuto != null && _category?.id == previousAuto) {
        _category = null;
      }
    });
    await _classifyImage(media);
  }

  /// Run the backend YOLO + OCR pipeline for [media].
  ///
  /// A failure never blocks the report: the photo and manual category
  /// remain usable, and the error is shown with a retry action.
  Future<void> _classifyImage(PickedMedia media) async {
    setState(() {
      _classifying = true;
      _classificationError = null;
    });
    try {
      final result = await ref
          .read(reportsRepositoryProvider)
          .classifyImage(media);
      if (!mounted || !identical(_image, media)) return;
      setState(() {
        _classification = result;
        _classifying = false;
      });
      await _applyCategorySuggestion(result);
    } on ApiException catch (e) {
      if (!mounted || !identical(_image, media)) return;
      setState(() {
        _classifying = false;
        _classificationError = _friendlyMessage(e);
      });
    } on Exception {
      if (!mounted || !identical(_image, media)) return;
      setState(() {
        _classifying = false;
        _classificationError = 'Could not analyse the photo. Please try again.';
      });
    }
  }

  /// Pre-fill the category only when the backend result is confident
  /// enough. Low-confidence/conflicting results are shown as a
  /// suggestion the user must explicitly accept.
  Future<void> _applyCategorySuggestion(
    ClassificationResult result, {
    bool force = false,
  }) async {
    if (!force && !result.canAutoSelect) return;
    final code = result.bestPolymerCode;
    if (code == null) return;
    try {
      final categories = await ref.read(categoriesProvider.future);
      if (!mounted || _classification != result) return;
      // Never overwrite a category the user picked while the analysis
      // was still running.
      if (!force && _category != null) return;
      final category = _categoryForPolymer(categories, code);
      if (category == null) return;
      setState(() {
        _category = category;
        _autoSelectedCategoryId = force ? null : category.id;
      });
    } on Exception {
      // Categories unavailable: keep the analysis visible and let the
      // user pick a category manually.
    }
  }

  /// Map a resin code to the seeded WasteCategory slug.
  static WasteCategory? _categoryForPolymer(
    List<WasteCategory> categories,
    String code,
  ) {
    final slug = switch (code) {
      'PET' => 'pet',
      'HDPE' => 'hdpe',
      'PVC' => 'pvc',
      'LDPE' => 'ldpe',
      'LLDPE' => 'lldpe',
      'PP' => 'pp',
      'PS' => 'ps',
      'OTHER' => 'other',
      _ => null,
    };
    if (slug == null) return null;
    for (final category in categories) {
      if (category.slug == slug) return category;
    }
    for (final category in categories) {
      if (category.name.toUpperCase() == code) return category;
    }
    return null;
  }

  void _removePhoto() {
    final auto = _autoSelectedCategoryId;
    setState(() {
      _image = null;
      _classification = null;
      _classificationError = null;
      _classifying = false;
      _autoSelectedCategoryId = null;
      if (auto != null && _category?.id == auto) {
        _category = null;
      }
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
                    if (_image != null) ...[
                      const SizedBox(height: 12),
                      _buildClassificationSection(context),
                    ],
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
                            isExpanded: true,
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
                            isExpanded: true,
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

  Widget _buildClassificationSection(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    if (_classifying) {
      return Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              const SizedBox(
                height: 20,
                width: 20,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  'Identifying the plastic type…',
                  key: const Key('classificationLoading'),
                ),
              ),
            ],
          ),
        ),
      );
    }

    final error = _classificationError;
    if (error != null) {
      return Card(
        margin: EdgeInsets.zero,
        color: scheme.errorContainer,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Photo analysis unavailable',
                style: theme.textTheme.titleSmall,
              ),
              const SizedBox(height: 4),
              Text(
                error,
                key: const Key('classificationError'),
                style: theme.textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('retryClassification'),
                onPressed: _image == null
                    ? null
                    : () => _classifyImage(_image!),
                icon: const Icon(Icons.refresh),
                label: const Text('Try again'),
              ),
            ],
          ),
        ),
      );
    }

    final result = _classification;
    if (result == null) return const SizedBox.shrink();

    final best = result.bestPolymerCode;
    final detections = result.polymerDetections;
    final confidence = best == null ? null : result.confidencePercent;
    final autoSelected =
        _autoSelectedCategoryId != null &&
        _category?.id == _autoSelectedCategoryId;
    final showUseSuggestion = best != null && !result.canAutoSelect;
    final modelName = result.detectionModel ?? result.modelVersion;

    return Card(
      margin: EdgeInsets.zero,
      key: const Key('classificationResult'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.auto_awesome, color: scheme.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Photo analysis',
                    style: theme.textTheme.titleSmall,
                  ),
                ),
                if (confidence != null)
                  Chip(
                    label: Text('$confidence%'),
                    visualDensity: VisualDensity.compact,
                  ),
              ],
            ),
            const SizedBox(height: 8),
            if (!result.detectionAvailable) ...[
              Text(
                'The plastic detector is not available on the server. '
                'Choose the category yourself.',
                key: const Key('classificationUnavailable'),
                style: theme.textTheme.bodySmall,
              ),
              if (result.yoloDetail != null) ...[
                const SizedBox(height: 4),
                Text(
                  result.yoloDetail!,
                  key: const Key('classificationYoloDetail'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.error,
                  ),
                ),
              ],
            ] else ...[
              Row(
                children: [
                  Icon(
                    Icons.check_circle_outline,
                    size: 16,
                    color: scheme.primary,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      modelName == null
                          ? 'AI plastic detection available'
                          : 'AI plastic detection available · $modelName',
                      key: const Key('classificationDetectorReady'),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.primary,
                      ),
                    ),
                  ),
                ],
              ),
              if (!result.ocrAvailable) ...[
                const SizedBox(height: 4),
                Text(
                  'Text recognition (OCR) is unavailable. Plastic detection '
                  'still works; printed resin codes are not read.',
                  key: const Key('classificationOcrUnavailable'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                  ),
                ),
              ],
              const SizedBox(height: 6),
              Text(
                best == null
                    ? (result.detections.isEmpty
                          ? 'No plastic object detected'
                          : 'No supported plastic category')
                    : result.polymerDisplayName,
                key: const Key('classificationPolymer'),
                style: theme.textTheme.headlineSmall?.copyWith(
                  color: scheme.primary,
                ),
              ),
              if (detections.isNotEmpty) ...[
                const SizedBox(height: 4),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  children: detections
                      .take(3)
                      .map(
                        (detection) => Chip(
                          label: Text(
                            '${detection.polymerCode ?? detection.label} '
                            '${(detection.confidence * 100).round()}%',
                          ),
                          visualDensity: VisualDensity.compact,
                        ),
                      )
                      .toList(),
                ),
              ],
              if (result.ocrResinCode != null) ...[
                const SizedBox(height: 4),
                Text(
                  'Printed resin code read by OCR: ${result.ocrResinCode}',
                  key: const Key('classificationOcrCode'),
                  style: theme.textTheme.bodySmall,
                ),
              ],
              const SizedBox(height: 6),
              Text(result.evidenceLabel, style: theme.textTheme.bodySmall),
              if (result.isUnknown) ...[
                const SizedBox(height: 6),
                Text(
                  result.unknownReason == 'low_confidence'
                      ? 'Low confidence — the model is not sure enough to '
                            'choose a category for you.'
                      : 'The model could not confirm a plastic type. '
                            'Please choose the category yourself.',
                  key: const Key('classificationUnknown'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.error,
                  ),
                ),
              ],
              if (autoSelected) ...[
                const SizedBox(height: 6),
                Text(
                  'Category auto-selected from this photo. You can change it.',
                  key: const Key('classificationAutoSelected'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.primary,
                  ),
                ),
              ] else if (showUseSuggestion) ...[
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  key: const Key('useClassificationSuggestion'),
                  onPressed: () =>
                      _applyCategorySuggestion(result, force: true),
                  icon: const Icon(Icons.check),
                  label: Text(
                    'Use suggested category: ${result.polymerDisplayName}',
                  ),
                ),
              ],
              if (result.needsHumanReview) ...[
                const SizedBox(height: 4),
                Text(
                  'Flagged for human review.',
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ],
            const SizedBox(height: 8),
            Text(
              'AI result is a model prediction, not a laboratory '
              'identification. Confirm it before submitting.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onSurfaceVariant,
              ),
            ),
            if (modelName != null) ...[
              const SizedBox(height: 4),
              Text(
                'Detector model: $modelName',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: scheme.onSurfaceVariant,
                ),
              ),
            ],
          ],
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
              // Camera captures get long UUID filenames; the name must
              // shrink instead of pushing "Remove photo" off-screen.
              Expanded(
                child: Text(
                  image.fileName,
                  maxLines: 1,
                  style: Theme.of(context).textTheme.bodySmall,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              TextButton(
                key: const Key('removeReportPhoto'),
                onPressed: _removePhoto,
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
    final autoSelected =
        _autoSelectedCategoryId != null &&
        _category?.id == _autoSelectedCategoryId;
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
        // The FormField keeps its own value; recreate it when the
        // auto-selected category changes so the visible selection
        // follows the photo analysis.
        key: ValueKey('reportCategory-${_category?.id ?? 0}'),
        isExpanded: true,
        initialValue: _category,
        decoration: InputDecoration(
          labelText: 'Category (optional)',
          helperText: autoSelected
              ? 'Auto-selected from the photo. Change it if needed.'
              : 'The photo analysis suggests a category when evidence '
                    'supports it.',
          border: const OutlineInputBorder(),
        ),
        items: rows
            .map((c) => DropdownMenuItem(value: c, child: Text(c.name)))
            .toList(),
        onChanged: (value) => setState(() {
          _category = value;
          _autoSelectedCategoryId = null;
        }),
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
                isExpanded: true,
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
          isExpanded: true,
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
