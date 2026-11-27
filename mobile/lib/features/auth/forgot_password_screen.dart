import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_exception.dart';
import '../../core/widgets/app_widgets.dart';
import 'auth_repository.dart';

/// Request a password-reset link (`POST /auth/password-reset/`).
///
/// Public (reachable from the login screen). The backend answers with
/// the same generic message whether or not the address exists -- no
/// account enumeration. The emailed link opens the dashboard's reset
/// page, which is also where collectors/citizens set the new password.
class ForgotPasswordScreen extends ConsumerStatefulWidget {
  const ForgotPasswordScreen({super.key});

  @override
  ConsumerState<ForgotPasswordScreen> createState() =>
      _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends ConsumerState<ForgotPasswordScreen> {
  final _formKey = GlobalKey<FormState>();
  final _email = TextEditingController();
  var _busy = false;
  var _sent = false;
  String? _error;

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(authRepositoryProvider)
          .requestPasswordReset(email: _email.text.trim());
      if (mounted) {
        setState(() {
          _busy = false;
          _sent = true;
        });
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Reset password')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (_sent) ...[
              const Card(
                key: Key('resetLinkSent'),
                child: Padding(
                  padding: EdgeInsets.all(16),
                  child: Text(
                    'If that address has an account, a reset link has '
                    'been sent. Open it on the device that receives '
                    'the email to choose a new password.',
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Text(
                'The link expires after a few days and can only be '
                'used once.',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ] else ...[
              if (_error != null) ...[
                ErrorBanner(message: _error!),
                const SizedBox(height: 12),
              ],
              Text(
                'Enter the address on your account and we will email '
                'a reset link.',
                style: Theme.of(context).textTheme.bodyMedium,
              ),
              const SizedBox(height: 16),
              AppTextField(
                key: const Key('resetEmail'),
                label: 'Email',
                controller: _email,
                keyboardType: TextInputType.emailAddress,
                autofillHints: const [AutofillHints.email],
                validator: (v) {
                  if (v == null || v.trim().isEmpty) return 'Email required.';
                  if (!v.contains('@')) return 'Enter a valid email.';
                  return null;
                },
              ),
              const SizedBox(height: 20),
              AppButton(
                key: const Key('sendResetLink'),
                label: 'Send reset link',
                loading: _busy,
                onPressed: _submit,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
