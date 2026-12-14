// P2 (ADR-022 section 2): the app page uses the delivered phone run for its icon and
// device installs, including while a follow-up is building.
import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_icon.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_icon_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const appId = 'a-20261209-abc123';
const deliveredRun = 'r-20261209-def456';
const appTitle = 'Tea timer';
const phone = Device(
  id: 'usb-phone',
  kind: 'usb',
  model: 'Pixel 7',
  state: 'device',
);

FakeEngineClient withApp(Map<String, dynamic> fields) => FakeEngineClient()
  ..appViews[appId] = AppView.fromJson({
    'app_id': appId,
    'title': appTitle,
    'state': 'delivered',
    'head': '0123456789abcdef',
    ...fields,
  });

Future<void> pumpApp(WidgetTester tester, FakeEngineClient fake) async {
  await tester.pumpWidget(
    MaterialApp(
      home: AppViewScreen(client: fake, appId: appId),
    ),
  );
  await tester.pumpAndSettle();
}

/// A6: the device panel opens with "Install on your phone".
Future<void> openDevices(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('install-phone')));
  await tester.tap(find.byKey(const Key('install-phone')));
  await tester.pumpAndSettle();
}

void main() {
  const phoneFields = {
    'delivered_run': deliveredRun,
    'target': 'flutter-android',
  };

  testWidgets(
    'P2: the delivered phone run supplies the 96 px icon and device section',
    (tester) async {
      final fake = withApp(phoneFields)..icons[deliveredRun] = png;
      await pumpApp(tester, fake);
      await settleImages(tester);
      await openDevices(tester);

      final icon = find.byKey(const Key('app-icon-image'));
      // M57 P2: the icon and the title head the white sheet's Details.
      final title = find.descendant(
        of: find.byKey(const Key('app-sheet')),
        matching: find.text(appTitle),
      );
      expect(tester.getSize(icon), const Size(96, 96));
      expect(
        tester.getTopRight(icon).dx,
        lessThan(tester.getTopLeft(title).dx),
      );
      expect(tester.getCenter(icon).dy, tester.getCenter(title).dy);
      expect(fake.iconCalls, [deliveredRun]);
      expect(find.text('Draw a new icon'), findsNothing);
      expect(find.text('Try it on a device'), findsOneWidget);
      expect(
        tester.widget<TryOnDevice>(find.byType(TryOnDevice)).runId,
        deliveredRun,
      );
    },
  );

  testWidgets(
    'P2: a missing icon leaves a zero-size widget while device installs stay available',
    (tester) async {
      final fake = withApp(phoneFields);
      await pumpApp(tester, fake);
      await openDevices(tester);

      expect(fake.iconCalls, [deliveredRun]);
      expect(tester.getSize(find.byType(AppIcon)), Size.zero);
      expect(find.byKey(const Key('app-icon-empty')), findsNothing);
      expect(find.text('Draw a new icon'), findsNothing);
      expect(find.text('Try it on a device'), findsOneWidget);
    },
  );

  for (final (label, fields) in [
    (
      'a delivered web app',
      {'delivered_run': deliveredRun, 'target': 'web-small'},
    ),
    (
      'an undelivered phone app',
      {'state': 'building', 'head': null, 'target': 'flutter-android'},
    ),
    ('an older app response', <String, dynamic>{}),
  ]) {
    testWidgets('P2: $label shows neither the icon nor device installs', (
      tester,
    ) async {
      final fake = withApp(fields);
      await pumpApp(tester, fake);

      expect(find.text(appTitle), findsWidgets);
      expect(find.byType(AppIcon), findsNothing);
      expect(find.byType(TryOnDevice), findsNothing);
      expect(fake.iconCalls, isEmpty);
      expect(fake.devicesCalls, 0);
    });
  }

  testWidgets(
    'P2: an install refused during a follow-up shows the engine reason verbatim',
    (tester) async {
      const reason = 'the app changed since delivery';
      final fake = withApp(phoneFields)
        ..devicesValue = const DeviceList(devices: [phone], adb: true)
        ..installResults = [
          const InstallResult(status: 'refused', reason: reason),
        ];
      await fake.startFollowUp(appId, 'Add a second timer', 'feature');
      await pumpApp(tester, fake);
      await openDevices(tester);

      final install = find.byKey(const Key('install-usb-phone'));
      await tester.tap(install);
      await tester.pumpAndSettle();

      expect(fake.installCalls, [(deliveredRun, phone.id, false)]);
      final result = tester.widget<Text>(
        find.byKey(const Key('install-result')),
      );
      expect(result.data, 'Not installed on Pixel 7: $reason.');
    },
  );
}
