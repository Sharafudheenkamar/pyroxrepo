import 'package:material_ui/material_ui.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import 'collection_controller.dart';
import 'collection_models.dart';

/// Route detail (Phase 8): OpenStreetMap stop map (no Google Maps key),
/// feasibility with the server's honest violation list, the recorded
/// assumptions behind every derived number, ordered stops with arrival
/// estimates and the immutable audit trail. Read-only in the app
/// (D-025): stop reordering is a dashboard action, so no override
/// controls exist here -- the audit section still shows what was
/// recorded.
class RouteDetailScreen extends ConsumerWidget {
  const RouteDetailScreen({super.key, required this.routeId});

  final int routeId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final routeAsync = ref.watch(routeDetailProvider(routeId));

    Future<void> retry() async => ref.invalidate(routeDetailProvider(routeId));

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as the dashboard).
    if (routeAsync.hasError) {
      final error = routeAsync.error;
      body = ErrorView(
        title: error is ApiException && error.statusCode == 404
            ? 'Route not found'
            : 'Route unavailable',
        message: error is ApiException
            ? error.message
            : 'Something went wrong while loading this route.',
        onRetry: retry,
      );
    } else if (routeAsync.isLoading) {
      body = const LoadingView(label: 'Loading route…');
    } else {
      body = _RouteBody(route: routeAsync.value!, onChanged: retry);
    }

    return Scaffold(
      appBar: AppBar(title: Text('Route #$routeId')),
      body: body,
    );
  }
}

class _RouteBody extends StatelessWidget {
  const _RouteBody({required this.route, required this.onChanged});

  final PlannedRoute route;

  /// Re-reads `GET /routes/{id}/` (pull-to-refresh).
  final Future<void> Function() onChanged;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final route = this.route;
    final distanceKm = route.totalDistanceM / 1000;
    final travelMin = (route.travelTimeS / 60).round();
    final serviceMin = (route.serviceTimeS / 60).round();

    return RefreshIndicator(
      onRefresh: onChanged,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // --- real map (flutter_map + OpenStreetMap, no API key) ----
          _RouteMapCard(route: route),
          const SizedBox(height: 16),

          // --- feasibility ------------------------------------------
          Card(
            margin: EdgeInsets.zero,
            color: route.feasible
                ? scheme.primaryContainer
                : scheme.errorContainer,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(
                        route.feasible
                            ? Icons.verified_outlined
                            : Icons.warning_amber,
                        color: route.feasible ? scheme.primary : scheme.error,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          route.feasible
                              ? 'Feasible under the recorded assumptions'
                              : 'Constraint violations found',
                          key: const Key('feasibilityLabel'),
                          style: theme.textTheme.titleMedium,
                        ),
                      ),
                    ],
                  ),
                  for (final violation in route.violations)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        '[${violation.type}] ${violation.detail}',
                        key: Key('violation_${violation.type}'),
                        style: theme.textTheme.bodyMedium,
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // --- stats --------------------------------------------------
          Row(
            children: [
              _stat(theme, 'Distance', '${distanceKm.toStringAsFixed(1)} km'),
              _stat(theme, 'Travel', '$travelMin min'),
              _stat(theme, 'Service', '$serviceMin min'),
            ],
          ),
          const SizedBox(height: 16),

          // --- assumptions --------------------------------------------
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Solver assumptions',
                    style: theme.textTheme.titleMedium,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    route.solverLabel,
                    key: const Key('solverLabel'),
                    style: theme.textTheme.bodyMedium?.copyWith(
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                  const SizedBox(height: 8),
                  _assumptionRow(
                    theme,
                    'Distance metric',
                    '${route.assumptions['distance_metric'] ?? 'haversine'}',
                  ),
                  _assumptionRow(
                    theme,
                    'Average speed',
                    '${route.assumptions['speed_kmh'] ?? '—'} km/h',
                  ),
                  _assumptionRow(
                    theme,
                    'Service per stop',
                    '${route.assumptions['service_seconds_per_stop'] ?? '—'} s',
                  ),
                  _assumptionRow(
                    theme,
                    'Start hour',
                    '${route.assumptions['start_hour'] ?? '—'}:00',
                  ),
                  _assumptionRow(
                    theme,
                    'Capacity basis',
                    '${route.assumptions['capacity_basis'] ?? '—'}',
                  ),
                  if (route.vehiclePlate != null)
                    _assumptionRow(theme, 'Vehicle', route.vehiclePlate!),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // --- stops ----------------------------------------------------
          Text('Stops', style: theme.textTheme.titleMedium),
          const SizedBox(height: 4),
          for (final stop in route.stops)
            Card(
              margin: const EdgeInsets.only(bottom: 8),
              child: ListTile(
                key: Key('stop${stop.sequence}'),
                leading: CircleAvatar(
                  radius: 14,
                  backgroundColor: stop.windowOk
                      ? scheme.primaryContainer
                      : scheme.errorContainer,
                  child: Text(
                    '${stop.sequence}',
                    style: theme.textTheme.labelMedium,
                  ),
                ),
                title: Text('Request #${stop.requestId}'),
                subtitle: Text(
                  [
                    'Arrival ~${stop.arrivalLabel(route.startHour)}',
                    if (stop.distanceFromPreviousM != null)
                      '${(stop.distanceFromPreviousM! / 1000).toStringAsFixed(2)} km from previous',
                    if (!stop.windowOk) 'TIME WINDOW MISSED',
                    if (stop.request.estimatedWeightKg != null)
                      '~${stop.request.estimatedWeightKg!.toStringAsFixed(1)} kg est.',
                  ].join(' · '),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: stop.windowOk ? null : scheme.error,
                  ),
                ),
              ),
            ),
          const SizedBox(height: 8),

          // --- audit trail ----------------------------------------------
          if (route.auditEvents.isNotEmpty) ...[
            Text('Override audit trail', style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            for (final audit in route.auditEvents)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.history_edu_outlined, size: 20),
                title: Text(
                  '${audit.action.replaceAll('_', ' ')}: '
                  '${audit.beforeOrder} -> ${audit.afterOrder}',
                ),
                subtitle: Text(
                  [
                    if (audit.actorName.isNotEmpty) audit.actorName,
                    if (audit.note.isNotEmpty) audit.note,
                    audit.createdAt,
                  ].join(' · '),
                  style: theme.textTheme.bodySmall,
                ),
              ),
          ],
          const SizedBox(height: 32),
        ],
      ),
    );
  }

  Widget _stat(ThemeData theme, String label, String value) {
    return Expanded(
      child: Card(
        margin: const EdgeInsets.only(right: 8),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(
                  value,
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              Text(label, style: theme.textTheme.bodySmall),
            ],
          ),
        ),
      ),
    );
  }

  Widget _assumptionRow(ThemeData theme, String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 130,
            child: Text(label, style: theme.textTheme.bodySmall),
          ),
          Expanded(child: Text(value, style: theme.textTheme.bodyMedium)),
        ],
      ),
    );
  }
}

/// Real OpenStreetMap view (flutter_map, no Google Maps key) of the
/// route's stored stop coordinates, numbered in visit order.
///
/// Honesty rules: the background map is real, but the drawn line joins
/// consecutive stored coordinates with straight segments -- the backend
/// stores no road geometry, so this is NOT a road route. Stops without
/// coordinates are skipped and counted in the caption. The recorded
/// origin is only pinned when it is near the stops and not already one
/// of them; a far-away origin is described instead of zooming the whole
/// globe out.
class _RouteMapCard extends StatelessWidget {
  const _RouteMapCard({required this.route});

  final PlannedRoute route;

  static const _tileUrlTemplate =
      'https://tile.openstreetmap.de/{z}/{x}/{y}.png';

  /// An origin farther than this from every stop is left out of the
  /// camera fit; otherwise one far-away depot would zoom the globe.
  static const _maxOriginDistanceM = 50000.0;

  /// Below this the origin is considered to be at a stop (the seeded
  /// routes record the first stop as their origin), so no duplicate pin.
  static const _duplicateOriginDistanceM = 50.0;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final mapped = <({RouteStop stop, LatLng point})>[
      for (final stop in route.stops)
        if (stop.request.latitude != null && stop.request.longitude != null)
          (
            stop: stop,
            point: LatLng(stop.request.latitude!, stop.request.longitude!),
          ),
    ];

    final origin = _originPoint(route.assumptions);
    final originSource = route.assumptions['origin'] is Map
        ? (route.assumptions['origin'] as Map)['source']?.toString()
        : null;

    var showOrigin = false;
    String? originNote;
    if (origin != null && mapped.isNotEmpty) {
      const distance = Distance();
      final nearestM = mapped
          .map((entry) => distance(origin, entry.point))
          .reduce((a, b) => a < b ? a : b);
      ({RouteStop stop, LatLng point})? originStop;
      for (final entry in mapped) {
        if (distance(origin, entry.point) < _duplicateOriginDistanceM) {
          originStop = entry;
          break;
        }
      }
      if (originStop != null) {
        originNote =
            'Recorded start point is at stop ${originStop.stop.sequence}'
            '${originSource == null ? '' : ' ($originSource)'}.';
      } else if (nearestM > _maxOriginDistanceM) {
        originNote =
            'Recorded start point is ${(nearestM / 1000).round()} km from '
            'the nearest stop, so it is not shown on this map.';
      } else {
        showOrigin = true;
      }
    }

    final fitPoints = [
      for (final entry in mapped) entry.point,
      if (showOrigin) origin!,
    ];
    final missing = route.stops.length - mapped.length;

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text('Route map', style: theme.textTheme.titleMedium),
                ),
                if (mapped.isNotEmpty)
                  Text(
                    '${mapped.length}/${route.stops.length} stops mapped',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: scheme.outline,
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: SizedBox(
                key: const Key('routeMap'),
                height: 240,
                width: double.infinity,
                child: mapped.isEmpty
                    ? _emptyMap(theme, scheme)
                    : FlutterMap(
                        options: MapOptions(
                          initialCenter: fitPoints.first,
                          initialZoom: 13,
                          initialCameraFit: fitPoints.length > 1
                              ? CameraFit.coordinates(
                                  coordinates: fitPoints,
                                  padding: const EdgeInsets.all(36),
                                  maxZoom: 15,
                                )
                              : null,
                          minZoom: 1,
                          maxZoom: 18,
                          interactionOptions: const InteractionOptions(
                            flags:
                                InteractiveFlag.all & ~InteractiveFlag.rotate,
                          ),
                        ),
                        children: [
                          TileLayer(
                            urlTemplate: _tileUrlTemplate,
                            userAgentPackageName: 'com.pyrox.pyrox',
                            maxNativeZoom: 19,
                          ),
                          if (mapped.length > 1)
                            PolylineLayer(
                              polylines: [
                                Polyline(
                                  points: [
                                    for (final entry in mapped) entry.point,
                                  ],
                                  strokeWidth: 4,
                                  color: scheme.primary.withValues(alpha: 0.8),
                                  borderStrokeWidth: 1.5,
                                  borderColor: Colors.white,
                                ),
                              ],
                            ),
                          MarkerLayer(
                            markers: [
                              if (showOrigin)
                                Marker(
                                  point: origin!,
                                  width: 30,
                                  height: 30,
                                  child: Tooltip(
                                    message: 'Recorded start point',
                                    child: Container(
                                      decoration: BoxDecoration(
                                        color: scheme.surface,
                                        shape: BoxShape.circle,
                                        border: Border.all(
                                          color: scheme.outline,
                                          width: 2,
                                        ),
                                      ),
                                      child: Icon(
                                        Icons.flag_outlined,
                                        size: 16,
                                        color: scheme.outline,
                                      ),
                                    ),
                                  ),
                                ),
                              for (final entry in mapped)
                                Marker(
                                  point: entry.point,
                                  width: 34,
                                  height: 34,
                                  child: Tooltip(
                                    message:
                                        'Stop ${entry.stop.sequence} - '
                                        'request #${entry.stop.requestId}',
                                    child: Container(
                                      alignment: Alignment.center,
                                      decoration: BoxDecoration(
                                        color: entry.stop.windowOk
                                            ? scheme.primary
                                            : scheme.error,
                                        shape: BoxShape.circle,
                                        border: Border.all(
                                          color: Colors.white,
                                          width: 2,
                                        ),
                                        boxShadow: const [
                                          BoxShadow(
                                            color: Colors.black26,
                                            blurRadius: 3,
                                            offset: Offset(0, 1),
                                          ),
                                        ],
                                      ),
                                      child: Text(
                                        '${entry.stop.sequence}',
                                        style: theme.textTheme.labelMedium
                                            ?.copyWith(
                                              color: entry.stop.windowOk
                                                  ? scheme.onPrimary
                                                  : scheme.onError,
                                              fontWeight: FontWeight.bold,
                                            ),
                                      ),
                                    ),
                                  ),
                                ),
                            ],
                          ),
                          RichAttributionWidget(
                            attributions: [
                              TextSourceAttribution(
                                'OpenStreetMap contributors',
                              ),
                            ],
                          ),
                        ],
                      ),
              ),
            ),
            const SizedBox(height: 8),
            Text(
              mapped.isEmpty
                  ? 'No stop coordinates are stored for this route, so no '
                        'map can be drawn.'
                  : 'Straight segments between stored stop coordinates - '
                        'not a road route. Background map (c) '
                        'OpenStreetMap contributors.',
              style: theme.textTheme.labelSmall?.copyWith(
                color: scheme.outline,
              ),
            ),
            if (missing > 0 && mapped.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  '$missing stop${missing == 1 ? '' : 's'} without '
                  'coordinates ${missing == 1 ? 'is' : 'are'} not shown.',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: scheme.error,
                  ),
                ),
              ),
            if (originNote != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  originNote,
                  key: const Key('routeOriginNote'),
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: scheme.outline,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _emptyMap(ThemeData theme, ColorScheme scheme) {
    return ColoredBox(
      color: scheme.surfaceContainerHighest,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Text(
            'No stop coordinates to map',
            style: theme.textTheme.bodyMedium?.copyWith(color: scheme.outline),
            textAlign: TextAlign.center,
          ),
        ),
      ),
    );
  }

  static LatLng? _originPoint(Map<String, dynamic> assumptions) {
    final origin = assumptions['origin'];
    if (origin is! Map) return null;
    final lat = (origin['latitude'] as num?)?.toDouble();
    final lon = (origin['longitude'] as num?)?.toDouble();
    if (lat == null || lon == null) return null;
    return LatLng(lat, lon);
  }
}
