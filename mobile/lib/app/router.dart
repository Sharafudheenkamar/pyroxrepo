import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../features/auth/auth_controller.dart';
import '../features/auth/login_screen.dart';
import '../features/auth/register_screen.dart';
import '../features/auth/splash_screen.dart';
import '../features/collection/collection_list_screen.dart';
import '../features/collection/request_detail_screen.dart';
import '../features/collection/request_form_screen.dart';
import '../features/collection/route_detail_screen.dart';
import '../features/collection/route_list_screen.dart';
import '../features/credits/credits_screen.dart';
import '../features/dashboard/dashboard_screen.dart';
import '../features/home/home_screen.dart';
import '../features/plants/plant_detail_screen.dart';
import '../features/plants/plant_form_screen.dart';
import '../features/plants/plant_list_screen.dart';
import '../features/plants/recommend_screen.dart';
import '../features/reports/report_detail_screen.dart';
import '../features/reports/report_form_screen.dart';
import '../features/reports/report_list_screen.dart';

/// Application router with auth guards.
///
/// Redirects are re-evaluated whenever [authControllerProvider]
/// changes (the app listens and calls `router.refresh()`).
final routerProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    initialLocation: '/splash',
    debugLogDiagnostics: kDebugMode,
    routes: [
      GoRoute(
        path: '/splash',
        builder: (context, state) => const SplashScreen(),
      ),
      GoRoute(path: '/login', builder: (context, state) => const LoginScreen()),
      GoRoute(
        path: '/register',
        builder: (context, state) => const RegisterScreen(),
      ),
      GoRoute(path: '/home', builder: (context, state) => const HomeScreen()),
      // Statistics dashboard (Phase 7): live database aggregates only.
      GoRoute(
        path: '/dashboard',
        builder: (context, state) => const DashboardScreen(),
      ),
      // Waste reporting (Phase 3). `/reports/new` must be registered
      // before `/reports/:id` so the literal wins the match.
      GoRoute(
        path: '/reports',
        builder: (context, state) => const ReportListScreen(),
      ),
      GoRoute(
        path: '/reports/new',
        builder: (context, state) => const ReportFormScreen(),
      ),
      GoRoute(
        path: '/reports/:id',
        builder: (context, state) => ReportDetailScreen(
          reportId: int.parse(state.pathParameters['id']!),
        ),
      ),
      // Collection requests + routes (Phase 8). Literals are
      // registered before the `:id` variants so they win the match.
      GoRoute(
        path: '/collection',
        builder: (context, state) => const CollectionListScreen(),
      ),
      GoRoute(
        path: '/collection/new',
        builder: (context, state) => const RequestFormScreen(),
      ),
      GoRoute(
        path: '/collection/:id',
        builder: (context, state) => RequestDetailScreen(
          requestId: int.parse(state.pathParameters['id']!),
        ),
      ),
      GoRoute(
        path: '/routes',
        builder: (context, state) => const RouteListScreen(),
      ),
      GoRoute(
        path: '/routes/:id',
        builder: (context, state) => RouteDetailScreen(
          routeId: int.parse(state.pathParameters['id']!),
        ),
      ),
      // Plants + recommendation (Phase 9). Literals are registered
      // before the `:id` variants so they win the match.
      GoRoute(
        path: '/plants',
        builder: (context, state) => const PlantListScreen(),
      ),
      GoRoute(
        path: '/plants/recommend',
        builder: (context, state) => const RecommendScreen(),
      ),
      GoRoute(
        path: '/plants/new',
        builder: (context, state) => const PlantFormScreen(),
      ),
      GoRoute(
        path: '/plants/:id',
        builder: (context, state) => PlantDetailScreen(
          plantId: int.parse(state.pathParameters['id']!),
        ),
      ),
      GoRoute(
        path: '/plants/:id/edit',
        builder: (context, state) => PlantFormScreen(
          plantId: int.parse(state.pathParameters['id']!),
        ),
      ),
      // EcoCredits (Phase 10): balance, ledger, explicit formulas.
      GoRoute(
        path: '/credits',
        builder: (context, state) => const CreditsScreen(),
      ),
      GoRoute(path: '/', redirect: (context, state) => '/home'),
    ],
    redirect: (context, state) {
      final auth = ref.read(authControllerProvider);
      final location = state.matchedLocation;
      final isAuthScreen = location == '/login' || location == '/register';

      // Still restoring the session -> only splash is allowed.
      if (!auth.initialized) {
        return location == '/splash' ? null : '/splash';
      }
      // Signed out -> sign-in screens only.
      if (!auth.isAuthenticated) {
        return isAuthScreen ? null : '/login';
      }
      // Signed in -> never sit on the sign-in screens.
      if (isAuthScreen || location == '/splash') {
        return '/home';
      }
      return null;
    },
  );
});
