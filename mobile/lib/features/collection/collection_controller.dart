import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'collection_models.dart';
import 'collection_repository.dart';

/// Role-aware request list:
/// * `mine=1` for collectors (their active assignments),
/// * no filter for citizens (backend scopes to own) and dispatchers
///   (backend returns everything operational roles may see).
final collectionRequestsProvider = FutureProvider.autoDispose
    .family<List<CollectionRequest>, String?>((ref, mine) {
  return ref.watch(collectionRepositoryProvider).fetchRequests(mine: mine);
});

/// One request + its immutable status timeline.
final requestDetailProvider = FutureProvider.autoDispose
    .family<CollectionRequest, int>(
  (ref, id) => ref.watch(collectionRepositoryProvider).fetchRequest(id),
);

final requestEventsProvider = FutureProvider.autoDispose
    .family<List<StatusEvent>, int>(
  (ref, id) => ref.watch(collectionRepositoryProvider).fetchEvents(id),
);

/// Collector directory (dispatcher assign UI).
final collectorsProvider = FutureProvider.autoDispose<List<Collector>>(
  (ref) => ref.watch(collectionRepositoryProvider).fetchCollectors(),
);

/// Vehicles (dispatcher plan UI).
final vehiclesProvider = FutureProvider.autoDispose<List<Vehicle>>(
  (ref) => ref.watch(collectionRepositoryProvider).fetchVehicles(),
);

/// Route list (backend scopes: collectors see their own only).
final routesListProvider = FutureProvider.autoDispose<List<PlannedRoute>>(
  (ref) => ref.watch(collectionRepositoryProvider).fetchRoutes(),
);

/// Single route with stops, assumptions, violations and audit trail.
final routeDetailProvider = FutureProvider.autoDispose
    .family<PlannedRoute, int>(
  (ref, id) => ref.watch(collectionRepositoryProvider).fetchRoute(id),
);
