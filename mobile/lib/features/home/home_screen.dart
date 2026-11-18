import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/models/user_model.dart';
import '../../core/widgets/state_views.dart';
import '../auth/auth_controller.dart';

/// Role-aware home dashboard.
///
/// Every role can reach the same seven modules -- the backend is the
/// real security boundary (hiding a button is not security) -- but each
/// role gets its own visual identity: hero gradient, icon, tagline,
/// promoted "primary" actions, operations hint and section order.
/// No numbers are invented on this screen: it renders the signed-in
/// profile served by `GET /api/v1/me/` and links out to the live
/// module screens.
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
      body = _RoleDashboard(
        user: auth.user!,
        onRefresh: () =>
            ref.read(authControllerProvider.notifier).refreshProfile(),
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

// ---------------------------------------------------------------------
// Module entries (labels are exact: widget tests navigate by text).

class _Module {
  const _Module({
    required this.label,
    required this.icon,
    required this.route,
    this.entryKey,
  });

  final String label;
  final IconData icon;
  final String route;
  final Key? entryKey;
}

const _reportWaste = _Module(
  label: 'Report waste',
  icon: Icons.add_a_photo,
  route: '/reports/new',
  entryKey: Key('reportWasteEntry'),
);
const _myReports = _Module(
  label: 'My reports',
  icon: Icons.list_alt,
  route: '/reports',
  entryKey: Key('myReportsEntry'),
);
const _dashboard = _Module(
  label: 'Statistics dashboard',
  icon: Icons.bar_chart,
  route: '/dashboard',
  entryKey: Key('dashboardEntry'),
);
const _collection = _Module(
  label: 'Collection requests',
  icon: Icons.recycling_outlined,
  route: '/collection',
  entryKey: Key('collectionEntry'),
);
const _routes = _Module(
  label: 'Routes',
  icon: Icons.route_outlined,
  route: '/routes',
  entryKey: Key('routesEntry'),
);
const _plants = _Module(
  label: 'Plants',
  icon: Icons.factory_outlined,
  route: '/plants',
  entryKey: Key('plantsEntry'),
);
const _credits = _Module(
  label: 'EcoCredits',
  icon: Icons.eco_outlined,
  route: '/credits',
  entryKey: Key('creditsEntry'),
);

// ---------------------------------------------------------------------
// Per-role visual identity.

class _RoleStyle {
  const _RoleStyle({
    required this.primaryHeader,
    required this.tagline,
    required this.icon,
    required this.from,
    required this.to,
    required this.primary,
    required this.hint,
  });

  /// Header above the two promoted action cards.
  final String primaryHeader;

  /// Short line under the role chip in the hero.
  final String tagline;

  final IconData icon;
  final Color from;
  final Color to;

  /// The two modules promoted to big cards for this role.
  final List<_Module> primary;

  /// Role-specific operations note in the footer card.
  final String hint;

  LinearGradient get gradient => LinearGradient(
    colors: [from, to],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );
}

_RoleStyle _styleFor(String role) {
  switch (role) {
    case 'administrator':
      return const _RoleStyle(
        primaryHeader: 'Oversight',
        tagline: 'Control panel',
        icon: Icons.admin_panel_settings_outlined,
        from: Color(0xFF4527A0),
        to: Color(0xFF7E57C2),
        primary: [_dashboard, _collection],
        hint:
            'Analytics are live database aggregates and every approval '
            'action is enforced by the API, not by this screen.',
      );
    case 'plant_manager':
      return const _RoleStyle(
        primaryHeader: 'Operations',
        tagline: 'Plant operations',
        icon: Icons.factory_outlined,
        from: Color(0xFF00695C),
        to: Color(0xFF26A69A),
        primary: [_plants, _dashboard],
        hint:
            'Capacity snapshots are recorded from a plant page; route '
            'planning and forecasts are manager or administrator actions.',
      );
    case 'collector':
      return const _RoleStyle(
        primaryHeader: 'Field tasks',
        tagline: 'Collection operations',
        icon: Icons.local_shipping_outlined,
        from: Color(0xFF1565C0),
        to: Color(0xFF42A5F5),
        primary: [_collection, _routes],
        hint:
            'The backend decides which requests are assigned to you; '
            'Routes shows the planning output you can review.',
      );
    default:
      return const _RoleStyle(
        primaryHeader: 'Your impact',
        tagline: 'Report waste, earn EcoCredits',
        icon: Icons.park_outlined,
        from: Color(0xFF2E7D32),
        to: Color(0xFF66BB6A),
        primary: [_reportWaste, _credits],
        hint:
            'Submit a photo report, track its status, and earn '
            'EcoCredits from approved rules. Classification results '
            'always show their honest model status.',
      );
  }
}

String _roleLabel(String role) => switch (role) {
  'administrator' => 'Administrator',
  'collector' => 'Collector',
  'plant_manager' => 'Plant manager',
  _ => 'Citizen',
};

// ---------------------------------------------------------------------

class _RoleDashboard extends StatelessWidget {
  const _RoleDashboard({required this.user, required this.onRefresh});

  final User user;

  /// Re-reads `GET /me/` through the auth controller (pull-to-refresh).
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = _styleFor(user.role);
    final secondary = [
      _reportWaste,
      _myReports,
      _dashboard,
      _collection,
      _routes,
      _plants,
      _credits,
    ].where((m) => !style.primary.contains(m)).toList();

    return Column(
      children: [
        // Fixed profile banner: stays in the tree at any scroll offset
        // (widget tests and users both expect the signed-in identity to
        // remain visible while browsing the module list).
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: _Hero(style: style, user: user),
        ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: onRefresh,
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(
                  style.primaryHeader,
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 10),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: _PrimaryCard(
                        module: style.primary[0],
                        style: style,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _PrimaryCard(
                        module: style.primary[1],
                        style: style,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 20),
                Text(
                  'All modules',
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 10),
                GridView.count(
                  crossAxisCount: 2,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  mainAxisSpacing: 10,
                  crossAxisSpacing: 10,
                  childAspectRatio: 1.7,
                  children: [
                    for (final module in secondary)
                      _SecondaryTile(module: module, style: style),
                  ],
                ),
                const SizedBox(height: 20),
                _RoleInfoCard(style: style, user: user),
                const SizedBox(height: 24),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------

class _Hero extends StatelessWidget {
  const _Hero({required this.style, required this.user});

  final _RoleStyle style;
  final User user;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        gradient: style.gradient,
        borderRadius: BorderRadius.circular(20),
        boxShadow: [
          BoxShadow(
            color: style.from.withValues(alpha: 0.35),
            blurRadius: 14,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.20),
                  shape: BoxShape.circle,
                ),
                child: Icon(style.icon, color: Colors.white, size: 28),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Welcome, ${user.displayName}',
                      style: theme.textTheme.titleLarge?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      user.email,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: Colors.white.withValues(alpha: 0.85),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.20),
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(
                      Icons.verified_user,
                      size: 14,
                      color: Colors.white,
                    ),
                    const SizedBox(width: 6),
                    Text(
                      _roleLabel(user.role),
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  style.tagline,
                  textAlign: TextAlign.end,
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: Colors.white.withValues(alpha: 0.85),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _PrimaryCard extends StatelessWidget {
  const _PrimaryCard({required this.module, required this.style});

  final _Module module;
  final _RoleStyle style;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return GestureDetector(
      key: module.entryKey,
      onTap: () => context.push(module.route),
      child: Container(
        height: 108,
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          gradient: LinearGradient(
            colors: [style.from, style.to],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(module.icon, color: Colors.white, size: 26),
            const Spacer(),
            Text(
              module.label,
              style: theme.textTheme.titleSmall?.copyWith(
                color: Colors.white,
                fontWeight: FontWeight.bold,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------

class _SecondaryTile extends StatelessWidget {
  const _SecondaryTile({required this.module, required this.style});

  final _Module module;
  final _RoleStyle style;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Card(
      key: module.entryKey,
      margin: EdgeInsets.zero,
      elevation: 1,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => context.push(module.route),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(module.icon, color: style.from, size: 24),
              const SizedBox(height: 6),
              // Flexible so a 2-line label (or a larger system font
              // scale) can never overflow the fixed grid cell height
              // (observed: 1.4 px RenderFlex overflow on device).
              Flexible(
                child: Text(
                  module.label,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelLarge?.copyWith(
                    fontWeight: FontWeight.w600,
                    color: scheme.onSurface,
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

// ---------------------------------------------------------------------

class _RoleInfoCard extends StatelessWidget {
  const _RoleInfoCard({required this.style, required this.user});

  final _RoleStyle style;
  final User user;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.info_outline, size: 18, color: scheme.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    _roleLabel(user.role),
                    style: theme.textTheme.titleSmall
                        ?.copyWith(fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(style.hint, style: theme.textTheme.bodySmall),
            const Divider(height: 24),
            Row(
              children: [
                Icon(
                  user.privacyConsent
                      ? Icons.check_circle
                      : Icons.radio_button_unchecked,
                  size: 18,
                  color: user.privacyConsent
                      ? scheme.primary
                      : scheme.outline,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    user.privacyConsent
                        ? 'Privacy consent granted'
                        : 'Privacy consent not granted yet',
                    style: theme.textTheme.bodySmall,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
