import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/widgets/app_widgets.dart';
import 'auth_controller.dart';

/// Rotate the signed-in password (`POST /auth/change-password/`).
///
/// The backend verifies the current password, runs Django's validator
/// chain and revokes every refresh token, so a successful change signs
/// this device out (the controller lands on login with the message).
class ChangePasswordScreen extends ConsumerStatefulWidget {
  const ChangePasswordScreen({super.key});

  @override
  ConsumerState<ChangePasswordScreen> createState() =>
      _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends ConsumerState<ChangePasswordScreen> {
  final _formKey = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();
  var _busy = false;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    await ref.read(authControllerProvider.notifier).changePassword(
          currentPassword: _current.text,
          newPassword: _next.text,
        );
    // On success the controller cleared the session; the router
    // redirect carries us to the login screen, so no pop here.
    if (mounted) setState(() => _busy = false);
  }

  String? _passwordRule(String? value) {
    if (value == null || value.isEmpty) return 'Required.';
    if (value.length < 8) return 'At least 8 characters.';
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Change password')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (auth.errorMessage != null) ...[
              ErrorBanner(message: auth.errorMessage!),
              const SizedBox(height: 12),
            ],
            AppTextField(
              key: const Key('currentPassword'),
              label: 'Current password',
              controller: _current,
              obscureText: true,
              autofillHints: const [AutofillHints.password],
              validator: (v) =>
                  (v == null || v.isEmpty) ? 'Required.' : null,
            ),
            const SizedBox(height: 12),
            AppTextField(
              key: const Key('newPassword'),
              label: 'New password',
              controller: _next,
              obscureText: true,
              autofillHints: const [AutofillHints.newPassword],
              validator: _passwordRule,
            ),
            const SizedBox(height: 12),
            AppTextField(
              key: const Key('confirmPassword'),
              label: 'Repeat new password',
              controller: _confirm,
              obscureText: true,
              autofillHints: const [AutofillHints.newPassword],
              validator: (v) =>
                  v != _next.text ? 'Passwords do not match.' : null,
            ),
            const SizedBox(height: 20),
            AppButton(
              key: const Key('submitChangePassword'),
              label: 'Change password',
              loading: _busy,
              onPressed: _submit,
            ),
            const SizedBox(height: 12),
            Text(
              'Changing your password signs out every session on this '
              'and any other device.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}
