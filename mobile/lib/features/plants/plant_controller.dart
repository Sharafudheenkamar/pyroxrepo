import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'plant_models.dart';
import 'plant_repository.dart';

/// Plant directory (backend filters are optional; list is ordered by
/// the server).
final plantsProvider = FutureProvider.autoDispose<List<Plant>>(
  (ref) => ref.watch(plantRepositoryProvider).fetchPlants(),
);

/// One plant with accepted materials + latest capacity snapshot.
final plantDetailProvider = FutureProvider.autoDispose.family<Plant, int>(
  (ref, id) => ref.watch(plantRepositoryProvider).fetchPlant(id),
);

/// Capacity history for a plant (newest first).
final plantSnapshotsProvider = FutureProvider.autoDispose
    .family<List<CapacitySnapshot>, int>(
  (ref, id) => ref.watch(plantRepositoryProvider).fetchSnapshots(id),
);

/// Recommendation query -- equatable record keeps identical queries
/// cached and distinct ones separate.
typedef RecommendQuery = ({
  String material,
  double? latitude,
  double? longitude,
  double? weightKg,
});

final recommendProvider = FutureProvider.autoDispose
    .family<Recommendation, RecommendQuery>(
  (ref, query) => ref.watch(plantRepositoryProvider).recommend(
        material: query.material,
        latitude: query.latitude,
        longitude: query.longitude,
        weightKg: query.weightKg,
      ),
);
