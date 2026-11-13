import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';

/// A captured GPS fix with its reported accuracy (provenance).
class LocationCapture {
  const LocationCapture({
    required this.latitude,
    required this.longitude,
    this.accuracyMeters,
  });

  final double latitude;
  final double longitude;
  final double? accuracyMeters;

  String get label {
    final accuracy = accuracyMeters;
    return '${latitude.toStringAsFixed(5)}, '
        '${longitude.toStringAsFixed(5)}'
        '${accuracy != null ? ' (+/-${accuracy.round()} m)' : ''}';
  }
}

/// Typed location failure so the UI can show an honest, specific
/// message instead of a raw exception.
class LocationException implements Exception {
  const LocationException(this.code, this.message);

  /// `service_disabled` | `permission_denied` |
  /// `permission_denied_forever` | `unavailable`
  final String code;
  final String message;

  @override
  String toString() => 'LocationException($code): $message';
}

/// Location capture behind an overridable provider (widget tests
/// substitute a fake; permission dialogs never run in tests).
abstract class LocationService {
  /// Always throws [LocationException] on failure -- never invents a
  /// location.
  Future<LocationCapture> capture();
}

final locationServiceProvider = Provider<LocationService>((ref) {
  return GeolocatorLocationService();
});

class GeolocatorLocationService implements LocationService {
  @override
  Future<LocationCapture> capture() async {
    try {
      if (!await Geolocator.isLocationServiceEnabled()) {
        throw const LocationException(
          'service_disabled',
          'Location services are turned off on this device.',
        );
      }
      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied) {
        throw const LocationException(
          'permission_denied',
          'Location permission was denied.',
        );
      }
      if (permission == LocationPermission.deniedForever) {
        throw const LocationException(
          'permission_denied_forever',
          'Location permission is blocked. Enable it in the system '
              'settings to share a location with your report.',
        );
      }
      final position = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.high,
          timeLimit: Duration(seconds: 20),
        ),
      );
      return LocationCapture(
        latitude: position.latitude,
        longitude: position.longitude,
        accuracyMeters: position.accuracy.isFinite ? position.accuracy : null,
      );
    } on LocationException {
      rethrow;
    } catch (_) {
      // Timeout, platform errors, etc. -- never a fabricated fix.
      throw const LocationException(
        'unavailable',
        'Could not determine the current location. Try again.',
      );
    }
  }
}
