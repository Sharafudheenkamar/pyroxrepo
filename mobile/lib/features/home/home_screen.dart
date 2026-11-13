import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';

/// Home dashboard (Phase 2 scope): shows the REAL signed-in profile
/// fetched from `GET /api/v1/me/`.
///
/// Statistics/charts live behind "Statistics dashboard" (Phase 7) and
/// consume the real database aggregates from `/analytics/` -- no
/// placeholder numbers are shown here by design.
class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);

    final Widget body;
    if (auth.user == null) {
      body = ErrorView(
        title: 'Session expired',
        message: 'We could not load your profile.',
        onRetry: () =>
            ref.read(authControllerProvider.notifier).refreshProfile(),
      );
    } else {
      body = _ProfileView(
        name: auth.user!.displayName,
        email: auth.user!.email,
        role: auth.user!.role,
        privacyConsent: auth.user!.privacyConsent,
      );
    }

    return Scaffold(
      appBar: AppBar(
        title: const Text('PyroX'),
        actions: [
          IconButton(
            tooltip: 'Refresh profile',
            icon: const Icon(Icons.refresh),
            onPressed: () =>
                ref.read(authControllerProvider.notifier).refreshProfile(),
          ),
          IconButton(
            tooltip: 'Sign out',
            icon: const Icon(Icons.logout),
            onPressed: () => ref.read(authControllerProvider.notifier).logout(),
          ),
        ],
      ),
      body: body,
    );
  }
}

class _ProfileView extends StatelessWidget {
  const _ProfileView({
    required this.name,
    required this.email,
    required this.role,
    required this.privacyConsent,
  });

  final String name;
  final String email;
  final String role;
  final bool privacyConsent;

  String get _roleLabel => switch (role) {
    'administrator' => 'Administrator',
    'collector' => 'Collector',
    'plant_manager' => 'Plant manager',
    _ => 'Citizen',
  };

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              CircleAvatar(
                radius: 40,
                backgroundColor: scheme.primaryContainer,
                child: Icon(
                  Icons.person,
                  size: 40,
                  color: scheme.onPrimaryContainer,
                ),
              ),
              const SizedBox(height: 16),
              Text(
                'Welcome, $name',
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.headlineSmall
                    ?.copyWith(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 4),
              Text(
                email,
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              const SizedBox(height: 16),
              Center(
                child: Chip(
                  avatar: const Icon(Icons.verified_user, size: 18),
                  label: Text(_roleLabel),
                ),
              ),
              const SizedBox(height: 24),
              FilledButton.icon(
                onPressed: () => context.push('/reports/new'),
                icon: const Icon(Icons.add_a_photo),
                label: const Text('Report waste'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () => context.push('/reports'),
                icon: const Icon(Icons.list_alt),
                label: const Text('My reports'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () => context.push('/dashboard'),
                icon: const Icon(Icons.bar_chart),
                label: const Text('Statistics dashboard'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('collectionEntry'),
                onPressed: () => context.push('/collection'),
                icon: const Icon(Icons.recycling_outlined),
                label: const Text('Collection requests'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('routesEntry'),
                onPressed: () => context.push('/routes'),
                icon: const Icon(Icons.route_outlined),
                label: const Text('Routes'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('plantsEntry'),
                onPressed: () => context.push('/plants'),
                icon: const Icon(Icons.factory_outlined),
                label: const Text('Plants'),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('creditsEntry'),
                onPressed: () => context.push('/credits'),
                icon: const Icon(Icons.eco_outlined),
                label: const Text('EcoCredits'),
              ),
              const SizedBox(height: 24),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'What happens next',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Waste reporting is live: submit a photo report '
                        'with optional weight and location, then track '
                        'its status from "My reports". AI classification '
                        'results arrive in the next phase and will be '
                        'clearly labelled with their model version.',
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                      const Divider(height: 24),
                      Row(
                        children: [
                          Icon(
                            privacyConsent
                                ? Icons.check_circle
                                : Icons.radio_button_unchecked,
                            size: 18,
                            color: privacyConsent
                                ? scheme.primary
                                : scheme.outline,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              privacyConsent
                                  ? 'Privacy consent granted'
                                  : 'Privacy consent not granted yet',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
