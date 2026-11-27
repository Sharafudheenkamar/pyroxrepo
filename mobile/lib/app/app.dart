import 'package:material_ui/material_ui.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../features/auth/auth_controller.dart';
import 'router.dart';
import 'theme.dart';

class PyroxApp extends ConsumerWidget {
  const PyroxApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final router = ref.watch(routerProvider);

    // Re-run router redirects whenever auth state changes so that
    // login/logout navigate without imperative calls in forms.
    ref.listen(authControllerProvider, (_, _) => router.refresh());

    return MaterialApp.router(
      title: 'PyroX',
      debugShowCheckedModeBanner: false,
      theme: PyroxTheme.light(),
      darkTheme: PyroxTheme.dark(),
      themeMode: ThemeMode.system,
      routerConfig: router,
    );
  }
}
