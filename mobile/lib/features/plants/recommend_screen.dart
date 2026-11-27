import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/location/location_service.dart';
import '../reports/reports_controller.dart';
import 'plant_controller.dart';
import 'plant_models.dart';

/// Explainable plant recommendation (Phase 9): the form submits the
/// material (+ optional origin/weight) and the screen renders EXACTLY
/// what `GET /plants/recommend/` returned -- ranked results with
/// their reasons, excluded plants with their reasons, and the honest
/// method/FAISS metadata. No ranking or distance is computed here.
class RecommendScreen extends ConsumerStatefulWidget {
  const RecommendScreen({super.key});

  @override
  ConsumerState<RecommendScreen> createState() => _RecommendScreenState();
}

class _RecommendScreenState extends ConsumerState<RecommendScreen> {
  String? _material;
  double? _latitude;
  double? _longitude;
  final _weight = TextEditingController();
  RecommendQuery? _query;
  String? _formError;

  @override
  void dispose() {
    _weight.dispose();
    super.dispose();
  }

  Future<void> _captureLocation() async {
    try {
      final fix = await ref.read(locationServiceProvider).capture();
      setState(() {
        _latitude = fix.latitude;
        _longitude = fix.longitude;
      });
    } on Exception catch (e) {
      setState(() {
        _formError = e is ApiException
            ? e.message
            : 'Could not capture a GPS fix. You can still search '
                'without an origin.';
      });
    }
  }

  void _submit() {
    if (_material == null) {
      setState(() => _formError = 'Choose a material first.');
      return;
    }
    final weightText = _weight.text.trim();
    double? weight;
    if (weightText.isNotEmpty) {
      weight = double.tryParse(weightText);
      if (weight == null || weight <= 0) {
        setState(
          () => _formError = 'Weight must be a positive number.',
        );
        return;
      }
    }
    setState(() {
      _formError = null;
      _query = (
        material: _material!,
        latitude: _latitude,
        longitude: _longitude,
        weightKg: weight,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    final categoriesAsync = ref.watch(categoriesProvider);
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Recommend a plant')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // --- query form ---
          categoriesAsync.when(
            loading: () => const Padding(
              padding: EdgeInsets.all(12),
              child: Center(child: CircularProgressIndicator()),
            ),
            error: (error, _) => Text(
              'Material categories unavailable: '
              '${error is ApiException ? error.message : 'unknown error'}',
              style: TextStyle(color: theme.colorScheme.error),
            ),
            data: (rows) => DropdownButtonFormField<String>(
              key: const Key('materialField'),
              initialValue: _material,
              items: [
                for (final row in rows)
                  DropdownMenuItem(value: row.slug, child: Text(row.name)),
              ],
              onChanged: (value) => setState(() => _material = value),
              decoration: const InputDecoration(
                labelText: 'Material *',
              ),
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              OutlinedButton.icon(
                key: const Key('captureOrigin'),
                onPressed: _captureLocation,
                icon: const Icon(Icons.my_location),
                label: const Text('Use current location'),
              ),
              const SizedBox(width: 8),
              if (_latitude != null && _longitude != null)
                Expanded(
                  child: Text(
                    'Origin: $_latitude, $_longitude',
                    key: const Key('capturedOrigin'),
                    style: theme.textTheme.bodySmall,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          TextField(
            key: const Key('weightField'),
            controller: _weight,
            keyboardType: const TextInputType.numberWithOptions(
              decimal: true,
            ),
            decoration: const InputDecoration(
              labelText: 'Requested weight kg (optional)',
              helperText: 'Filters plants whose latest capacity '
                  'snapshot cannot cover this weight.',
            ),
          ),
          if (_formError != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _formError!,
                key: const Key('formError'),
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ),
          const SizedBox(height: 12),
          FilledButton(
            key: const Key('recommendSubmit'),
            onPressed: _submit,
            child: const Text('Find plants'),
          ),
          const SizedBox(height: 16),
          if (_query != null) ...[
            const Divider(),
            _ResultsSection(query: _query!),
          ],
          const SizedBox(height: 24),
        ],
      ),
    );
  }
}

class _ResultsSection extends ConsumerWidget {
  const _ResultsSection({required this.query});

  final RecommendQuery query;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final recommendation = ref.watch(recommendProvider(query));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    // Error BEFORE loading (Riverpod 3 auto-retries keep hasError).
    if (recommendation.hasError) {
      final error = recommendation.error;
      return Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Recommendation unavailable',
                style: theme.textTheme.titleSmall,
              ),
              const SizedBox(height: 4),
              Text(
                error is ApiException
                    ? error.message
                    : 'Something went wrong while searching.',
                style: theme.textTheme.bodySmall,
              ),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  key: const Key('retryRecommend'),
                  onPressed: () => ref.invalidate(
                    recommendProvider(query),
                  ),
                  child: const Text('Retry'),
                ),
              ),
            ],
          ),
        ),
      );
    }
    if (recommendation.isLoading) {
      return const Padding(
        padding: EdgeInsets.all(16),
        child: Center(child: CircularProgressIndicator()),
      );
    }

    final rec = recommendation.value!;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // Honest method/FAISS/stages footer -- served by the API.
        Card(
          margin: EdgeInsets.zero,
          color: scheme.surfaceContainerHighest,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Method: ${rec.method} · '
                  '${rec.considered} considered · '
                  '${rec.recommendedCount} recommended · '
                  '${rec.excludedCount} excluded',
                  key: const Key('methodLabel'),
                  style: theme.textTheme.bodySmall,
                ),
                Text(
                  'Ranking: ${rec.ranking}',
                  key: const Key('rankingLabel'),
                  style: theme.textTheme.bodySmall,
                ),
                Text(
                  'FAISS used: ${rec.faissUsed} -- ${rec.faissReason}',
                  key: const Key('faissNote'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    fontStyle: FontStyle.italic,
                    color: scheme.outline,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (rec.results.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(
              'No plant matched every filter. See the excluded list '
              'for the exact reasons.',
              key: const Key('noResults'),
              style: theme.textTheme.bodyMedium?.copyWith(
                fontStyle: FontStyle.italic,
              ),
            ),
          ),
        for (final entry in rec.results)
          _ResultCard(entry: entry),
        if (rec.excluded.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text(
            'Excluded plants',
            key: const Key('excludedHeader'),
            style: theme.textTheme.titleMedium,
          ),
          for (final entry in rec.excluded)
            Card(
              margin: const EdgeInsets.only(top: 8),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      entry.plant.name,
                      key: Key('excluded_${entry.plant.id}'),
                      style: theme.textTheme.titleSmall,
                    ),
                    const SizedBox(height: 4),
                    for (final reason in entry.reasons)
                      Padding(
                        padding: const EdgeInsets.only(top: 2),
                        child: Text(
                          '• ${reason.message}',
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: scheme.outline,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
        ],
      ],
    );
  }
}

class _ResultCard extends StatelessWidget {
  const _ResultCard({required this.entry});

  final RecommendationEntry entry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final distance = entry.distanceKm == null
        ? 'no distance (no origin supplied)'
        : '${entry.distanceKm} km (haversine)';
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    entry.plant.name,
                    key: Key('recommended_${entry.plant.id}'),
                    style: theme.textTheme.titleSmall,
                  ),
                ),
                if (entry.distanceKm != null)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 6,
                      vertical: 2,
                    ),
                    decoration: BoxDecoration(
                      color: scheme.primary.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      '${entry.distanceKm} km',
                      key: Key('distance_${entry.plant.id}'),
                      style: theme.textTheme.labelSmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
              ],
            ),
            Text(
              'Status: ${entry.plant.operatingStatusLabel} · $distance',
              style: theme.textTheme.bodySmall,
            ),
            if (entry.capacity != null)
              Text(
                'Capacity: ${entry.capacity!.availableKg} kg available '
                '(${entry.capacity!.provenance.replaceAll('_', ' ')}, '
                'snapshot ${entry.capacity!.snapshotDate})',
                key: Key('capacity_${entry.plant.id}'),
                style: theme.textTheme.bodySmall,
              ),
            const SizedBox(height: 6),
            for (final reason in entry.reasons)
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Text(
                  '• ${reason.message}',
                  key: reason.code == 'material_accepted'
                      ? Key('reason_${entry.plant.id}_${reason.code}')
                      : null,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.outline,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
