import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pyrox/core/location/location_picker_dialog.dart';
import 'package:pyrox/core/location/location_service.dart';

class FakeLocationService implements LocationService {
  int calls = 0;

  @override
  Future<LocationCapture> capture() async {
    calls++;
    return const LocationCapture(
      latitude: 51.5074,
      longitude: -0.1278,
      accuracyMeters: 12.5,
    );
  }
}

void main() {
  testWidgets('map tap selects another point without GPS accuracy', (
    tester,
  ) async {
    final locationService = FakeLocationService();
    LocationCapture? selection;

    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () async {
                selection = await showLocationPickerDialog(
                  context,
                  locationService: locationService,
                );
              },
              child: const Text('Open picker'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open picker'));
    await tester.pumpAndSettle();

    final mapRect = tester.getRect(find.byKey(const Key('locationPickerMap')));
    await tester.tapAt(
      Offset(mapRect.left + mapRect.width * 0.3, mapRect.center.dy),
    );
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.byKey(const Key('mapSelectedLocation')), findsOneWidget);

    await tester.tap(find.byKey(const Key('confirmMapLocation')));
    await tester.pumpAndSettle();

    expect(selection, isNotNull);
    expect(selection!.accuracyMeters, isNull);
    expect(selection!.longitude, isNot(0));
    expect(locationService.calls, 0);
  });

  testWidgets('picker can use the current GPS fix', (tester) async {
    final locationService = FakeLocationService();
    LocationCapture? selection;

    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () async {
                selection = await showLocationPickerDialog(
                  context,
                  locationService: locationService,
                );
              },
              child: const Text('Open picker'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open picker'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('mapUseCurrentLocation')));
    await tester.pumpAndSettle();
    expect(find.text('51.50740, -0.12780 (+/-13 m)'), findsOneWidget);

    await tester.tap(find.byKey(const Key('confirmMapLocation')));
    await tester.pumpAndSettle();

    expect(selection, isNotNull);
    expect(selection!.latitude, 51.5074);
    expect(selection!.longitude, -0.1278);
    expect(selection!.accuracyMeters, 12.5);
    expect(locationService.calls, 1);
  });
}
