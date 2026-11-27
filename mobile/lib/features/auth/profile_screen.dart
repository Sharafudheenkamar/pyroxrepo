import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/widgets/app_widgets.dart';
import 'auth_controller.dart';

/// Edit the signed-in profile: first name, last name, phone.
///
/// Only fields the API accepts on `PATCH /me/` are editable; email and
/// role are read-only (role changes are an administrator workflow).
class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});

  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _firstName;
  late final TextEditingController _lastName;
  late final TextEditingController _phone;
  var _busy = false;

  @override
  void initState() {
    super.initState();
    final user = ref.read(authControllerProvider).user;
    _firstName = TextEditingController(text: user?.firstName ?? '');
    _lastName = TextEditingController(text: user?.lastName ?? '');
    _phone = TextEditingController(text: user?.phone ?? '');
  }

  @override
  void dispose() {
    _firstName.dispose();
    _lastName.dispose();
    _phone.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    final ok = await ref.read(authControllerProvider.notifier).updateProfile(
          firstName: _firstName.text.trim(),
          lastName: _lastName.text.trim(),
          phone: _phone.text.trim(),
        );
    if (!mounted) return;
    setState(() => _busy = false);
    if (ok) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Profile saved.')),
      );
      context.pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authControllerProvider);
    final user = auth.user;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: user == null
          ? const Center(child: Text('No profile loaded.'))
          : Form(
              key: _formKey,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  if (auth.errorMessage != null) ...[
                    ErrorBanner(message: auth.errorMessage!),
                    const SizedBox(height: 12),
                  ],
                  AppTextField(
                    key: const Key('profileFirstName'),
                    label: 'First name',
                    controller: _firstName,
                    validator: (v) => (v == null || v.trim().isEmpty)
                        ? 'First name is required.'
                        : null,
                  ),
                  const SizedBox(height: 12),
                  AppTextField(
                    key: const Key('profileLastName'),
                    label: 'Last name',
                    controller: _lastName,
                    validator: (v) => (v == null || v.trim().isEmpty)
                        ? 'Last name is required.'
                        : null,
                  ),
                  const SizedBox(height: 12),
                  AppTextField(
                    key: const Key('profilePhone'),
                    label: 'Phone (optional)',
                    controller: _phone,
                    keyboardType: TextInputType.phone,
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    key: const Key('profileEmail'),
                    initialValue: user.email,
                    enabled: false,
                    decoration: const InputDecoration(
                      labelText: 'Email (cannot be changed here)',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 20),
                  AppButton(
                    key: const Key('saveProfile'),
                    label: 'Save profile',
                    loading: _busy,
                    onPressed: _save,
                  ),
                ],
              ),
            ),
    );
  }
}
