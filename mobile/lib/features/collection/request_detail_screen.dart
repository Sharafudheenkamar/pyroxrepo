import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';
import 'collection_controller.dart';
import 'collection_models.dart';
import 'collection_repository.dart';

/// Request detail: immutable status timeline, provenance-honest
/// metadata, and role-aware transition actions.
///
/// Which buttons appear is purely cosmetic -- every transition is
/// re-validated server-side (state machine + ownership + role), so a
/// tampered request still gets the proper 400/403/404.
class RequestDetailScreen extends ConsumerWidget {
  const RequestDetailScreen({super.key, required this.requestId});

  final int requestId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detailAsync = ref.watch(requestDetailProvider(requestId));
    final eventsAsync = ref.watch(requestEventsProvider(requestId));
    final auth = ref.watch(authControllerProvider);
    final user = auth.user;

    Future<void> retry() async {
      ref.invalidate(requestDetailProvider(requestId));
      ref.invalidate(requestEventsProvider(requestId));
    }

    final Widget body;
    // Error BEFORE loading: Riverpod 3 auto-retries keep hasError
    // true while a retry is in flight (same pattern as the dashboard).
    if (detailAsync.hasError) {
      final error = detailAsync.error;
      body = ErrorView(
        title: error is ApiException && error.statusCode == 404
            ? 'Request not found'
            : 'Request unavailable',
        message: error is ApiException
            ? error.message
            : 'Something went wrong while loading this request.',
        onRetry: retry,
      );
    } else if (detailAsync.isLoading && eventsAsync.isLoading) {
      body = const LoadingView(label: 'Loading request…');
    } else {
      body = _DetailBody(
        request: detailAsync.value!,
        events: eventsAsync.value ?? const [],
        userId: user?.id,
        role: user?.role ?? '',
        onChanged: retry,
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text('Request #$requestId')),
      body: body,
    );
  }
}

class _DetailBody extends ConsumerWidget {
  const _DetailBody({
    required this.request,
    required this.events,
    required this.userId,
    required this.role,
    required this.onChanged,
  });

  final CollectionRequest request;
  final List<StatusEvent> events;
  final int? userId;
  final String role;
  final Future<void> Function() onChanged;

  bool get _isDispatcher =>
      role == 'administrator' || role == 'plant_manager';
  bool get _isOwner => userId != null && request.requestedBy == userId;
  bool get _isActiveCollector =>
      role == 'collector' &&
      request.activeCollector?.id == userId;

  /// Next states this caller may attempt (server re-validates).
  List<String> get _allowedTargets {
    if (_isDispatcher) {
      return RequestStatus.transitions[request.status]!.toList();
    }
    if (_isOwner && request.status == RequestStatus.requested) {
      return const [RequestStatus.cancelled];
    }
    if (_isActiveCollector) {
      if (request.status == RequestStatus.assigned) {
        return const [RequestStatus.inProgress];
      }
      if (request.status == RequestStatus.inProgress) {
        return const [RequestStatus.completed];
      }
    }
    return const [];
  }

  Future<void> _transition(
    BuildContext context,
    WidgetRef ref,
    String target,
  ) async {
    try {
      await ref
          .read(collectionRepositoryProvider)
          .transition(request.id, toStatus: target);
      await onChanged();
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Status -> ${target.replaceAll('_', ' ')}.')),
      );
    } on ApiException catch (e) {
      if (!context.mounted) return;
      var message = e.message;
      final Object? details = e.details;
      if (details is Map) {
        final toStatus = details['to_status'];
        if (toStatus is Map && toStatus['message'] is String) {
          message = toStatus['message'] as String;
        }
      }
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(message)),
      );
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final targets = _allowedTargets;

    return RefreshIndicator(
      onRefresh: onChanged,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Chip(
                        key: const Key('statusChip'),
                        label: Text(request.statusLabel),
                        backgroundColor: scheme.primaryContainer,
                      ),
                      const SizedBox(width: 8),
                      Chip(
                        label: Text(request.priority),
                        side: BorderSide(
                          color: scheme.outline,
                        ),
                      ),
                      const Spacer(),
                      if (request.batchId != null)
                        Tooltip(
                          message: 'Part of a DBSCAN pickup batch',
                          child: Icon(
                            Icons.group_work_outlined,
                            color: scheme.primary,
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Text(
                    request.note.isEmpty ? '(no note)' : request.note,
                    style: theme.textTheme.bodyLarge,
                  ),
                  const Divider(height: 24),
                  _metaRow(
                    theme,
                    Icons.place_outlined,
                    request.hasLocation
                        ? '${request.latitude!.toStringAsFixed(5)}, '
                            '${request.longitude!.toStringAsFixed(5)}'
                        : 'No shared location (unroutable)',
                  ),
                  _metaRow(
                    theme,
                    Icons.scale_outlined,
                    request.estimatedWeightKg == null
                        ? 'No weight estimate'
                        : '~${request.estimatedWeightKg!.toStringAsFixed(1)} kg '
                            '(self-reported estimate)',
                  ),
                  if (request.activeCollector != null)
                    _metaRow(
                      theme,
                      Icons.local_shipping_outlined,
                      'Assigned to ${request.activeCollector!.name}',
                    ),
                  if (request.earliestAt != null ||
                      request.latestAt != null)
                    _metaRow(
                      theme,
                      Icons.schedule,
                      'Window: '
                      '${request.earliestAt ?? 'earliest'}'
                      ' -> ${request.latestAt ?? 'latest'}',
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          if (targets.isNotEmpty) ...[
            Text('Actions', style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final target in targets)
                  FilledButton.tonal(
                    key: Key('transition_$target'),
                    onPressed: () => _transition(context, ref, target),
                    child: Text(
                      _labelFor(target),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 16),
          ],
          if (_isDispatcher) ...[
            _AssignCard(
              request: request,
              onAssigned: onChanged,
            ),
            const SizedBox(height: 16),
          ],
          Text('Status history', style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          if (events.isEmpty)
            Text(
              'No status events recorded yet.',
              style: theme.textTheme.bodyMedium,
            )
          else
            for (final event in events)
              _TimelineTile(event: event),
          const SizedBox(height: 32),
        ],
      ),
    );
  }

  static String _labelFor(String target) {
    switch (target) {
      case RequestStatus.cancelled:
        return 'Cancel request';
      case RequestStatus.scheduled:
        return 'Mark scheduled';
      case RequestStatus.assigned:
        return 'Mark assigned';
      case RequestStatus.inProgress:
        return 'Start collection';
      case RequestStatus.completed:
        return 'Mark completed';
      default:
        return target;
    }
  }

  Widget _metaRow(ThemeData theme, IconData icon, String text) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: theme.colorScheme.outline),
          const SizedBox(width: 8),
          Expanded(child: Text(text, style: theme.textTheme.bodyMedium)),
        ],
      ),
    );
  }
}

class _TimelineTile extends StatelessWidget {
  const _TimelineTile({required this.event});

  final StatusEvent event;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      leading: const Icon(Icons.history, size: 20),
      title: Text(
        event.fromStatus == null
            ? 'Created as ${event.toStatus.replaceAll('_', ' ')}'
            : '${event.fromStatus!.replaceAll('_', ' ')}  ->  '
                '${event.toStatus.replaceAll('_', ' ')}',
      ),
      subtitle: Text(
        [
          if (event.actorName.isNotEmpty) event.actorName,
          if (event.note.isNotEmpty) event.note,
          event.createdAt,
        ].join(' · '),
        style: theme.textTheme.bodySmall,
      ),
    );
  }
}

/// Dispatcher-only assignment card (backend enforces the role).
class _AssignCard extends ConsumerStatefulWidget {
  const _AssignCard({required this.request, required this.onAssigned});

  final CollectionRequest request;
  final Future<void> Function() onAssigned;

  @override
  ConsumerState<_AssignCard> createState() => _AssignCardState();
}

class _AssignCardState extends ConsumerState<_AssignCard> {
  int? _selectedCollectorId;
  bool _busy = false;

  Future<void> _assign() async {
    final collectorId = _selectedCollectorId;
    if (collectorId == null) return;
    setState(() => _busy = true);
    try {
      await ref
          .read(collectionRepositoryProvider)
          .assign(widget.request.id, collectorId: collectorId);
      await widget.onAssigned();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Collector assigned.')),
      );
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
    final collectors = ref.watch(collectorsProvider);
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Assign collector', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            collectors.when(
              loading: () => const LinearProgressIndicator(),
              error: (error, _) => Text(
                'Collector directory unavailable.',
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              data: (rows) => Row(
                children: [
                  Expanded(
                    child: DropdownButtonFormField<int>(
                      initialValue: _selectedCollectorId,
                      decoration: const InputDecoration(
                        labelText: 'Collector',
                        border: OutlineInputBorder(),
                      ),
                      items: rows
                          .map(
                            (c) => DropdownMenuItem(
                              value: c.id,
                              child: Text(
                                c.fullName,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                          )
                          .toList(),
                      onChanged: (v) =>
                          setState(() => _selectedCollectorId = v),
                    ),
                  ),
                  const SizedBox(width: 12),
                  FilledButton(
                    key: const Key('assignButton'),
                    onPressed:
                        _busy || _selectedCollectorId == null ? null : _assign,
                    child: _busy
                        ? const SizedBox(
                            height: 18,
                            width: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Text('Assign'),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
