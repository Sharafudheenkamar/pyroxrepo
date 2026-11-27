import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../features/auth/auth_controller.dart';
import '../features/auth/change_password_screen.dart';
import '../features/auth/forgot_password_screen.dart';
import '../features/auth/login_screen.dart';
import '../features/auth/profile_screen.dart';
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
import '../features/plants/plant_list_screen.dart';
import '../features/plants/recommend_screen.dart';
import '../features/reports/report_detail_screen.dart';
import '../features/reports/report_form_screen.dart';
import '../features/reports/report_list_screen.dart';
import '../features/reports/report_manage_screen.dart';

/// Auth + role-scope redirect (D-025: the app serves citizen and
/// collector only; manager/admin work lives in the web dashboard).
///
/// Pure function so the role matrix is unit-testable without
/// pumping a whole app. This is UI scoping, NOT a security boundary
/// -- the backend enforces the same rules on every API call.
String? appRedirect({
  required bool initialized,
  required bool isAuthenticated,
  required String role,
  required String location,
}) {
  // Public screens reachable without a session (sign-in, sign-up and
  // the password-reset request opened from the login screen).
  const publicScreens = {'/login', '/register', '/forgot-password'};
  final isAuthScreen = publicScreens.contains(location);

  // Still restoring the session -> only splash is allowed.
  if (!initialized) {
    return location == '/splash' ? null : '/splash';
  }
  // Signed out -> sign-in screens only.
  if (!isAuthenticated) {
    return isAuthScreen ? null : '/login';
  }
  // Signed in -> never sit on the sign-in screens.
  if (isAuthScreen || location == '/splash') {
    return '/home';
  }

  // Role scope: routes + report review are collector territory;
  // report creation, "my reports", statistics, EcoCredits and the
  // request form are citizen territory.
  final isCollector = role == 'collector';
  if (isCollector) {
    const citizenOnly = {
      '/reports',
      '/reports/new',
      '/collection/new',
      '/credits',
      '/dashboard',
    };
    if (citizenOnly.contains(location)) return '/home';
  } else {
    if (location == '/routes' || location.startsWith('/routes/')) {
      return '/home';
    }
    if (location == '/reports/manage') return '/home';
  }
  return null;
}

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
      // Password-reset request (Phase D): public, opened from login.
      GoRoute(
        path: '/forgot-password',
        builder: (context, state) => const ForgotPasswordScreen(),
      ),
      GoRoute(path: '/home', builder: (context, state) => const HomeScreen()),
      // Account management (Phase C): profile edit + password change.
      GoRoute(
        path: '/profile',
        builder: (context, state) => const ProfileScreen(),
      ),
      GoRoute(
        path: '/change-password',
        builder: (context, state) => const ChangePasswordScreen(),
      ),
      // Statistics dashboard (Phase 7): live database aggregates only.
      GoRoute(
        path: '/dashboard',
        builder: (context, state) => const DashboardScreen(),
      ),
      // Waste reporting (Phase 3). `/reports/new` and
      // `/reports/manage` must be registered before `/reports/:id`
      // so the literals win the match.
      GoRoute(
        path: '/reports',
        builder: (context, state) => const ReportListScreen(),
      ),
      GoRoute(
        path: '/reports/new',
        builder: (context, state) => const ReportFormScreen(),
      ),
      // Collector report review (D-025): status transitions only.
      GoRoute(
        path: '/reports/manage',
        builder: (context, state) => const ReportManageScreen(),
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
      // Plants + recommendation (Phase 9). Read-only in the app:
      // create/edit/capacity/materials live in the dashboard (D-025).
      // Literals are registered before the `:id` variants so they
      // win the match.
      GoRoute(
        path: '/plants',
        builder: (context, state) => const PlantListScreen(),
      ),
      GoRoute(
        path: '/plants/recommend',
        builder: (context, state) => const RecommendScreen(),
      ),
      GoRoute(
        path: '/plants/:id',
        builder: (context, state) => PlantDetailScreen(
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
      return appRedirect(
        initialized: auth.initialized,
        isAuthenticated: auth.isAuthenticated,
        role: auth.user?.role ?? '',
        location: state.matchedLocation,
      );
    },
  );
});
