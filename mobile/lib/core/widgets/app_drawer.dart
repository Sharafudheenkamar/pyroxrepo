import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/auth/auth_controller.dart';

/// Shared navigation drawer for every top-level screen (Phase C).
///
/// Header shows the signed-in profile (real `GET /me/` data); entries:
/// Profile (edit name/phone), Change password, and Sign out behind a
/// confirmation dialog so a stray tap never kills a session.
class AppDrawer extends ConsumerWidget {
  const AppDrawer({super.key});

  /// Shows the sign-out confirmation, then signs out.
  ///
  /// The caller closes the drawer FIRST (a stray tap on the drawer must
  /// not leave it open behind the dialog), which disposes this widget --
  /// so [auth] is captured up front: `ref`/`context` are unusable after
  /// dispose, and gating on `context.mounted` would silently skip the
  /// logout (found on-device: the dialog confirmed but the session
  /// survived).
  Future<void> _confirmSignOut(BuildContext context, AuthController auth) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Sign out?'),
        content: const Text('You will need your email and password '
            'to sign in again.'),
        actions: [
          TextButton(
            key: const Key('cancelSignOut'),
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Stay signed in'),
          ),
          FilledButton(
            key: const Key('confirmSignOut'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Sign out'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    await auth.logout();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final user = auth.user;
    final theme = Theme.of(context);

    return Drawer(
      child: ListView(
        padding: EdgeInsets.zero,
        children: [
          DrawerHeader(
            key: const Key('drawerHeader'),
            decoration: BoxDecoration(
              gradient: LinearGradient(
                colors: [
                  theme.colorScheme.primary,
                  theme.colorScheme.primary.withValues(alpha: 0.7),
                ],
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                Text(
                  user?.displayName ?? 'Signed out',
                  style: theme.textTheme.titleLarge?.copyWith(
                    color: theme.colorScheme.onPrimary,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  user?.email ?? '',
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: theme.colorScheme.onPrimary.withValues(alpha: 0.85),
                  ),
                ),
                if (user != null) ...[
                  const SizedBox(height: 2),
                  Text(
                    user.role == 'collector' ? 'Collector' : 'Citizen',
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: theme.colorScheme.onPrimary.withValues(alpha: 0.7),
                    ),
                  ),
                ],
              ],
            ),
          ),
          ListTile(
            key: const Key('profileEntry'),
            leading: const Icon(Icons.person_outline),
            title: const Text('Profile'),
            onTap: () {
              Navigator.of(context).pop();
              context.push('/profile');
            },
          ),
          ListTile(
            key: const Key('changePasswordEntry'),
            leading: const Icon(Icons.lock_outline),
            title: const Text('Change password'),
            onTap: () {
              Navigator.of(context).pop();
              context.push('/change-password');
            },
          ),
          const Divider(),
          ListTile(
            key: const Key('signOutEntry'),
            leading: const Icon(Icons.logout),
            title: const Text('Sign out'),
            onTap: () {
              // Grab the controller BEFORE the drawer is disposed.
              final auth = ref.read(authControllerProvider.notifier);
              Navigator.of(context).pop();
              _confirmSignOut(context, auth);
            },
          ),
        ],
      ),
    );
  }
}
