import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'collection_controller.dart';
import 'collection_models.dart';
import 'collection_repository.dart';

/// Route detail (Phase 8): schematic stop map, feasibility with the
/// server's honest violation list, the recorded assumptions behind
/// every derived number, ordered stops with arrival estimates, the
/// immutable audit trail, and a dispatcher-only manual override.
class RouteDetailScreen extends ConsumerWidget {
  const RouteDetailScreen({super.key, required this.routeId});

  final int routeId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final routeAsync = ref.watch(routeDetailProvider(routeId));
    final auth = ref.watch(authControllerProvider);
    final isDispatcher = auth.user?.role == 'administrator' ||
        auth.user?.role == 'plant_manager';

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
      body = _RouteBody(
        route: routeAsync.value!,
        isDispatcher: isDispatcher,
        onChanged: retry,
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text('Route #$routeId')),
      body: body,
    );
  }
}

class _RouteBody extends ConsumerStatefulWidget {
  const _RouteBody({
    required this.route,
    required this.isDispatcher,
    required this.onChanged,
  });

  final PlannedRoute route;
  final bool isDispatcher;
  final Future<void> Function() onChanged;

  @override
  ConsumerState<_RouteBody> createState() => _RouteBodyState();
}

class _RouteBodyState extends ConsumerState<_RouteBody> {
  bool _reordering = false;
  late List<int> _order;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _order = widget.route.stops.map((s) => s.requestId).toList();
  }

  Future<void> _saveOrder() async {
    setState(() => _busy = true);
    try {
      await ref.read(collectionRepositoryProvider).overrideRoute(
            widget.route.id,
            stopRequestIds: _order,
            note: 'manual reorder from app',
          );
      await widget.onChanged();
      if (!mounted) return;
      setState(() {
        _reordering = false;
        _busy = false;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Route reordered; geometry recomputed and '
              'audited.'),
        ),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message)),
      );
    }
  }

  void _move(int requestId, int delta) {
    final index = _order.indexOf(requestId);
    final target = index + delta;
    if (index < 0 || target < 0 || target >= _order.length) return;
    setState(() {
      final tmp = _order[index];
      _order[index] = _order[target];
      _order[target] = tmp;
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final route = widget.route;
    final distanceKm = route.totalDistanceM / 1000;
    final travelMin = (route.travelTimeS / 60).round();
    final serviceMin = (route.serviceTimeS / 60).round();

    return RefreshIndicator(
      onRefresh: widget.onChanged,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // --- schematic map (zero dependencies) --------------------
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Stop sequence (schematic)',
                      style: theme.textTheme.titleMedium),
                  const SizedBox(height: 8),
                  SizedBox(
                    key: const Key('routeMap'),
                    height: 220,
                    width: double.infinity,
                    child: CustomPaint(
                      painter: _RouteMapPainter(
                        stops: route.stops,
                        origin: route.assumptions['origin'] is Map
                            ? Map<String, dynamic>.from(
                                route.assumptions['origin'] as Map,
                              )
                            : const {},
                        primary: scheme.primary,
                        outline: scheme.outline,
                      ),
                    ),
                  ),
                  Text(
                    'Relative positions only (not to road scale); the '
                    'backend stores coordinates, not map tiles.',
                    style: theme.textTheme.labelSmall
                        ?.copyWith(color: scheme.outline),
                  ),
                ],
              ),
            ),
          ),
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
                        route.feasible ? Icons.verified_outlined
                            : Icons.warning_amber,
                        color: route.feasible ? scheme.primary
                            : scheme.error,
                      ),
                      const SizedBox(width: 8),
                      Text(
                        route.feasible
                            ? 'Feasible under the recorded assumptions'
                            : 'Constraint violations found',
                        key: const Key('feasibilityLabel'),
                        style: theme.textTheme.titleMedium,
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
              _stat(theme, 'Distance',
                  '${distanceKm.toStringAsFixed(1)} km'),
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
                  Text('Solver assumptions',
                      style: theme.textTheme.titleMedium),
                  const SizedBox(height: 8),
                  Text(
                    route.solverLabel,
                    key: const Key('solverLabel'),
                    style: theme.textTheme.bodyMedium
                        ?.copyWith(fontStyle: FontStyle.italic),
                  ),
                  const SizedBox(height: 8),
                  _assumptionRow(theme, 'Distance metric',
                      '${route.assumptions['distance_metric'] ?? 'haversine'}'),
                  _assumptionRow(theme, 'Average speed',
                      '${route.assumptions['speed_kmh'] ?? '—'} km/h'),
                  _assumptionRow(
                      theme,
                      'Service per stop',
                      '${route.assumptions['service_seconds_per_stop'] ?? '—'} s'),
                  _assumptionRow(theme, 'Start hour',
                      '${route.assumptions['start_hour'] ?? '—'}:00'),
                  _assumptionRow(
                      theme,
                      'Capacity basis',
                      '${route.assumptions['capacity_basis'] ?? '—'}'),
                  if (route.vehiclePlate != null)
                    _assumptionRow(
                        theme, 'Vehicle', route.vehiclePlate!),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // --- stops ----------------------------------------------------
          Row(
            children: [
              Expanded(
                child: Text('Stops', style: theme.textTheme.titleMedium),
              ),
              if (widget.isDispatcher && route.status == 'planned')
                TextButton(
                  key: const Key('toggleReorder'),
                  onPressed: () => setState(() {
                    _reordering = !_reordering;
                    _order = route.stops
                        .map((s) => s.requestId)
                        .toList();
                  }),
                  child: Text(_reordering ? 'Discard' : 'Reorder'),
                ),
            ],
          ),
          const SizedBox(height: 4),
          if (_reordering) ...[
            for (final requestId in _order)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.drag_indicator),
                title: Text('Request #$requestId'),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      key: Key('up_$requestId'),
                      icon: const Icon(Icons.arrow_upward),
                      onPressed: () => _move(requestId, -1),
                    ),
                    IconButton(
                      key: Key('down_$requestId'),
                      icon: const Icon(Icons.arrow_downward),
                      onPressed: () => _move(requestId, 1),
                    ),
                  ],
                ),
              ),
            const SizedBox(height: 8),
            FilledButton(
              key: const Key('saveOrder'),
              onPressed: _busy ? null : _saveOrder,
              child: _busy
                  ? const SizedBox(
                      height: 18,
                      width: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Save new order'),
            ),
          ] else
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
            Text('Override audit trail',
                style: theme.textTheme.titleMedium),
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
              Text(value,
                  style: theme.textTheme.titleLarge
                      ?.copyWith(fontWeight: FontWeight.bold)),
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

/// Zero-dependency schematic: projects stop coordinates (and the
/// recorded origin) onto a padded bounding box and draws the visit
/// order. Explicitly NOT a road map -- positions are relative only.
class _RouteMapPainter extends CustomPainter {
  const _RouteMapPainter({
    required this.stops,
    required this.origin,
    required this.primary,
    required this.outline,
  });

  final List<RouteStop> stops;
  final Map<String, dynamic> origin;
  final Color primary;
  final Color outline;

  @override
  void paint(Canvas canvas, Size size) {
    final originLat = (origin['latitude'] as num?)?.toDouble();
    final originLon = (origin['longitude'] as num?)?.toDouble();

    final coords = <({double lat, double lon})>[
      for (final stop in stops)
        if (stop.request.latitude != null && stop.request.longitude != null)
          (lat: stop.request.latitude!, lon: stop.request.longitude!),
    ];
    if (coords.isEmpty) return;

    var minLat = coords.first.lat, maxLat = coords.first.lat;
    var minLon = coords.first.lon, maxLon = coords.first.lon;
    for (final c in coords) {
      if (originLat != null && originLon != null) {
        minLat = minLat < originLat ? minLat : originLat;
        maxLat = maxLat > originLat ? maxLat : originLat;
        minLon = minLon < originLon ? minLon : originLon;
        maxLon = maxLon > originLon ? maxLon : originLon;
      }
      if (c.lat < minLat) minLat = c.lat;
      if (c.lat > maxLat) maxLat = c.lat;
      if (c.lon < minLon) minLon = c.lon;
      if (c.lon > maxLon) maxLon = c.lon;
    }
    final spanLat = (maxLat - minLat).abs() < 1e-9
        ? 1e-9
        : (maxLat - minLat).abs();
    final spanLon = (maxLon - minLon).abs() < 1e-9
        ? 1e-9
        : (maxLon - minLon).abs();
    const padding = 28.0;

    Offset project(double lat, double lon) {
      final x = padding +
          (lon - minLon) / spanLon * (size.width - 2 * padding);
      // Invert Y so north is up.
      final y = padding +
          (1 - (lat - minLat) / spanLat) * (size.height - 2 * padding);
      return Offset(x, y);
    }

    final linePaint = Paint()
      ..color = primary
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    final ordered = [
      for (final stop in stops)
        if (stop.request.latitude != null && stop.request.longitude != null)
          project(stop.request.latitude!, stop.request.longitude!),
    ];
    if (ordered.length > 1) {
      final path = Path()..moveTo(ordered.first.dx, ordered.first.dy);
      for (final point in ordered.skip(1)) {
        path.lineTo(point.dx, point.dy);
      }
      canvas.drawPath(path, linePaint);
    }

    // Origin marker (recorded start point).
    if (originLat != null && originLon != null) {
      final originOffset = project(originLat, originLon);
      canvas.drawRect(
        Rect.fromCircle(center: originOffset, radius: 5),
        Paint()..color = outline,
      );
    }

    // Numbered stop markers in visit order.
    for (var i = 0; i < ordered.length; i++) {
      final center = ordered[i];
      canvas.drawCircle(center, 11, Paint()..color = primary);
      final textPainter = TextPainter(
        text: TextSpan(
          text: '${i + 1}',
          style: const TextStyle(
            color: Colors.white,
            fontSize: 12,
            fontWeight: FontWeight.bold,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      textPainter.paint(
        canvas,
        center - Offset(textPainter.width / 2, textPainter.height / 2),
      );
    }
  }

  @override
  bool shouldRepaint(covariant _RouteMapPainter oldDelegate) =>
      oldDelegate.stops != stops || oldDelegate.origin != origin;
}
