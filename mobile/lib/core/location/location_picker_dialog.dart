import 'package:material_ui/material_ui.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import 'location_service.dart';

Future<LocationCapture?> showLocationPickerDialog(
  BuildContext context, {
  required LocationService locationService,
  LocationCapture? initialLocation,
}) {
  return showDialog<LocationCapture>(
    context: context,
    builder: (context) => LocationPickerDialog(
      locationService: locationService,
      initialLocation: initialLocation,
    ),
  );
}

class LocationPickerDialog extends StatefulWidget {
  const LocationPickerDialog({
    required this.locationService,
    this.initialLocation,
    super.key,
  });

  final LocationService locationService;
  final LocationCapture? initialLocation;

  @override
  State<LocationPickerDialog> createState() => _LocationPickerDialogState();
}

class _LocationPickerDialogState extends State<LocationPickerDialog> {
  late final MapController _mapController;
  late LocationCapture? _selection = widget.initialLocation;
  bool _locating = false;
  String? _locationError;

  LatLng get _initialCenter {
    final selection = _selection;
    if (selection != null) {
      return LatLng(selection.latitude, selection.longitude);
    }
    return const LatLng(0, 0);
  }

  @override
  void initState() {
    super.initState();
    _mapController = MapController();
  }

  @override
  void dispose() {
    _mapController.dispose();
    super.dispose();
  }

  void _selectMapPoint(LatLng point) {
    setState(() {
      _selection = LocationCapture(
        latitude: point.latitude,
        longitude: point.longitude,
      );
      _locationError = null;
    });
  }

  Future<void> _useCurrentLocation() async {
    setState(() {
      _locating = true;
      _locationError = null;
    });
    try {
      final location = await widget.locationService.capture();
      if (!mounted) return;
      setState(() {
        _selection = location;
        _locating = false;
      });
      _mapController.move(LatLng(location.latitude, location.longitude), 15);
    } on LocationException catch (error) {
      if (!mounted) return;
      setState(() {
        _locating = false;
        _locationError = error.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final selection = _selection;
    return AlertDialog(
      title: const Text('Choose location'),
      content: SizedBox(
        width: 560,
        height: MediaQuery.sizeOf(context).height * 0.55,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Use your current position or tap the map to choose another '
              'point.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: const Key('mapUseCurrentLocation'),
                onPressed: _locating ? null : _useCurrentLocation,
                icon: _locating
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.my_location),
                label: Text(_locating ? 'Locating…' : 'Use current location'),
              ),
            ),
            if (_locationError != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  _locationError!,
                  key: const Key('mapLocationError'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            Expanded(
              child: ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: FlutterMap(
                  key: const Key('locationPickerMap'),
                  mapController: _mapController,
                  options: MapOptions(
                    initialCenter: _initialCenter,
                    initialZoom: selection == null ? 2 : 14,
                    onTap: (_, point) => _selectMapPoint(point),
                  ),
                  children: [
                    TileLayer(
                      urlTemplate:
                          'https://tile.openstreetmap.de/{z}/{x}/{y}.png',
                      userAgentPackageName: 'com.pyrox.pyrox',
                    ),
                    if (selection != null)
                      MarkerLayer(
                        markers: [
                          Marker(
                            point: LatLng(
                              selection.latitude,
                              selection.longitude,
                            ),
                            width: 44,
                            height: 52,
                            child: const Icon(
                              Icons.location_pin,
                              color: Colors.red,
                              size: 44,
                            ),
                          ),
                        ],
                      ),
                    RichAttributionWidget(
                      attributions: [
                        TextSourceAttribution('OpenStreetMap contributors'),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            if (selection != null) ...[
              const SizedBox(height: 8),
              Text(
                selection.label,
                key: const Key('mapSelectedLocation'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const Key('confirmMapLocation'),
          onPressed: selection == null
              ? null
              : () => Navigator.of(context).pop(selection),
          child: const Text('Use this location'),
        ),
      ],
    );
  }
}
