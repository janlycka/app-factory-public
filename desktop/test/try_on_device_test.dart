// T9 (ADR-021 section 1): the section "Try it on a device" lists the devices, with
// Refresh, "Connect over Wi-Fi" (one `address:port` field), Install per device, the
// replace question, progress and the result line. It shows the engine's reasons as sent.
// Web apps show no section. Also the HTTP client's three device calls.
import 'dart:async';
import 'dart:convert';

import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

const runId = 'r-20261208-abc123';

const emulator = Device(
    id: 'factory-test', kind: 'emulator', model: 'factory-test', state: 'device', factory: true);
const phone = Device(id: 'R5CT1234ABC', kind: 'usb', model: 'SM F731B', state: 'device');
const wifi = Device(id: '192.168.1.20:5555', kind: 'wifi', model: 'Pixel 7', state: 'device');
const locked = Device(id: 'XYZ987', kind: 'usb', model: '', state: 'unauthorized');

Future<FakeEngineClient> pump(WidgetTester tester,
    {bool isPhone = true, List<Device> devices = const [emulator, phone], bool adb = true}) async {
  final client = FakeEngineClient()..devicesValue = DeviceList(devices: devices, adb: adb);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: TryOnDevice(runId: runId, isPhone: isPhone, client: client),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  return client;
}

void main() {
  testWidgets('T9: a web app shows no section and asks nothing', (tester) async {
    final client = await pump(tester, isPhone: false);
    expect(find.text(tryTitle), findsNothing);
    expect(client.devicesCalls, 0);
  });

  testWidgets('T9: the devices are listed, each with Install; Refresh asks again',
      (tester) async {
    final client = await pump(tester, devices: [emulator, phone, wifi, locked]);
    expect(find.text(tryTitle), findsOneWidget);
    expect(find.text('App Factory emulator (emulator)'), findsOneWidget);
    expect(find.text('SM F731B (USB)'), findsOneWidget);
    expect(find.text('Pixel 7 (Wi-Fi)'), findsOneWidget);
    expect(find.text('XYZ987 (USB, unauthorized)'), findsOneWidget);
    for (final d in [emulator, phone, wifi, locked]) {
      expect(find.byKey(Key('install-${d.id}')), findsOneWidget);
    }
    expect(find.text(pairingNote), findsOneWidget);
    expect(client.devicesCalls, 1);
    client.devicesValue = const DeviceList(devices: [emulator], adb: false);
    await tester.tap(find.byKey(const Key('devices-refresh')));
    await tester.pumpAndSettle();
    expect(client.devicesCalls, 2);
    expect(find.byKey(const Key('device-R5CT1234ABC')), findsNothing);
    expect(find.text(noAdbNote), findsOneWidget);
  });

  testWidgets('T9: no device and an engine without the route', (tester) async {
    await pump(tester, devices: const []);
    expect(find.text(noDevicesNote), findsOneWidget);
    final client = FakeEngineClient()..devicesValue = null;
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: TryOnDevice(runId: runId, isPhone: true, client: client))));
    await tester.pumpAndSettle();
    expect(find.text(noRouteNote), findsOneWidget);
    expect(find.byKey(const Key('wifi-address')), findsNothing);
  });

  testWidgets('T9: Install shows progress, then the result line', (tester) async {
    final client = await pump(tester);
    client.installGate = Completer<void>();
    await tester.tap(find.byKey(const Key('install-R5CT1234ABC')));
    await tester.pump();
    expect(client.installCalls, [(runId, 'R5CT1234ABC', false)]);
    expect(find.byKey(const Key('install-progress')), findsOneWidget);
    expect(find.textContaining('Building the app for SM F731B'), findsOneWidget);
    // no second install while one runs
    await tester.tap(find.byKey(const Key('install-factory-test')));
    await tester.pump();
    expect(client.installCalls, hasLength(1));
    client.installGate!.complete();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('install-progress')), findsNothing);
    expect(find.text('Installed on SM F731B. The app is starting.'), findsOneWidget);
  });

  testWidgets('T9: the reasons are shown as sent', (tester) async {
    final client = await pump(tester);
    const reasons = [
      'device unauthorized: allow USB debugging on the phone',
      'device not found',
      'install failed: adb: failed to install x: Failure [INSTALL_FAILED_X]',
      'build failed',
      'emulator busy',
      'run factory flutter setup --refresh first',
    ];
    for (final reason in reasons) {
      client.installCalls.clear();
      client.installResults = [
        InstallResult(status: reason == reasons.last ? 'refused' : 'failed', reason: reason),
      ];
      await tester.tap(find.byKey(const Key('install-R5CT1234ABC')));
      await tester.pumpAndSettle();
      expect(find.text('Not installed on SM F731B: $reason.'), findsOneWidget, reason: reason);
    }
  });

  testWidgets('T9: the replace question, then Install and replace', (tester) async {
    final client = await pump(tester);
    const question = 'This replaces QR Keeper on this device (built before apps had their own ids). '
        'Press Install again to replace it.';
    client.installResults = [
      const InstallResult(status: 'replace', reason: question, replaces: 'QR Keeper'),
      const InstallResult(status: 'installed'),
    ];
    await tester.tap(find.byKey(const Key('install-factory-test')));
    await tester.pumpAndSettle();
    expect(find.text(question), findsOneWidget);
    await tester.tap(find.byKey(const Key('install-replace')));
    await tester.pumpAndSettle();
    expect(client.installCalls, [(runId, 'factory-test', false), (runId, 'factory-test', true)]);
    expect(find.text('Installed on App Factory emulator. The app is starting.'), findsOneWidget);
  });

  testWidgets('M28: an install whose start failed still says installed', (tester) async {
    final client = await pump(tester);
    client.installResults = [
      const InstallResult(status: 'installed', reason: 'installed, but the app did not start'),
    ];
    await tester.tap(find.byKey(const Key('install-factory-test')));
    await tester.pumpAndSettle();
    expect(find.text('Installed on App Factory emulator. The app did not start: open it there.'),
        findsOneWidget);
  });

  testWidgets('T9: Connect over Wi-Fi takes one address:port field', (tester) async {
    final client = await pump(tester);
    await tester.enterText(find.byKey(const Key('wifi-address')), 'phone.local');
    await tester.tap(find.byKey(const Key('wifi-connect')));
    await tester.pumpAndSettle();
    expect(client.connectCalls, isEmpty);
    expect(find.text(badAddressNote), findsOneWidget);

    client.connectResult = const ConnectResult(
        ok: false, reason: 'a private IPv4 address and a port, like 192.168.1.20:5555');
    await tester.enterText(find.byKey(const Key('wifi-address')), '8.8.8.8:5555');
    await tester.tap(find.byKey(const Key('wifi-connect')));
    await tester.pumpAndSettle();
    expect(client.connectCalls, ['8.8.8.8:5555']);
    expect(find.text('a private IPv4 address and a port, like 192.168.1.20:5555'), findsOneWidget);

    client.connectResult = const ConnectResult(ok: true, devices: [emulator, phone, wifi]);
    await tester.enterText(find.byKey(const Key('wifi-address')), ' 192.168.1.20:5555 ');
    await tester.tap(find.byKey(const Key('wifi-connect')));
    await tester.pumpAndSettle();
    expect(client.connectCalls.last, '192.168.1.20:5555');
    expect(find.text('Connected to 192.168.1.20:5555.'), findsOneWidget);
    expect(find.text('Pixel 7 (Wi-Fi)'), findsOneWidget);
  });

  test('an install approval is worded as such in the stage log', () {
    final e = EngineEvent(
        seq: 1,
        runId: runId,
        at: DateTime.utc(2026, 12, 8),
        type: 'approval_given',
        stage: null,
        data: const {'kind': 'install', 'decision': 'approve', 'by': 'api'});
    expect(eventLine(e), 'Install on a device approved');
  });

  test('parseAddress', () {
    expect(parseAddress('192.168.1.20:5555'), ('192.168.1.20', 5555));
    expect(parseAddress('192.168.1.20'), isNull);
    expect(parseAddress(':5555'), isNull);
    expect(parseAddress('192.168.1.20:'), isNull);
    expect(parseAddress('192.168.1.20:x'), isNull);
  });

  group('the HTTP client', () {
    HttpEngineClient clientOn(FakeTransport t) =>
        HttpEngineClient(Uri.parse('http://127.0.0.1:9999'), 'tok', transport: t);

    test('devices, connect and install: routes, bodies, refusals as results', () async {
      final t = FakeTransport((req, _) => switch (req.url.path) {
            '/devices' => jsonResponse({
                'devices': [
                  {
                    'id': 'factory-test',
                    'kind': 'emulator',
                    'model': 'factory-test',
                    'state': 'device',
                    'factory': true,
                  },
                ],
                'adb': false,
              }),
            '/devices/connect' => jsonResponse({
                'detail': {'error': 'a private IPv4 address and a port, like 192.168.1.20:5555'}
              }, status: 409),
            _ => jsonResponse({
                'detail': {'error': 'the app changed since delivery'}
              }, status: 409),
          });
      final c = clientOn(t);
      final list = await c.devices();
      expect(list!.devices.single.factory, isTrue);
      expect(list.adb, isFalse);
      final con = await c.connectDevice('8.8.8.8', 5555);
      expect(con.ok, isFalse);
      expect(con.reason, 'a private IPv4 address and a port, like 192.168.1.20:5555');
      final r = await c.install(runId, 'R5CT1234ABC', replace: true);
      expect((r.status, r.reason), ('refused', 'the app changed since delivery'));
      expect([for (final s in t.sent) '${s.method} ${s.url.path}'], [
        'GET /devices',
        'POST /devices/connect',
        'POST /runs/$runId/install',
      ]);
      expect([for (final s in t.sent.skip(1)) jsonDecode(s.body!)], [
        {'host': '8.8.8.8', 'port': 5555},
        {'device': 'R5CT1234ABC', 'replace': true},
      ]);
      expect(t.sent.first.headers['authorization'], 'Bearer tok');
    });

    test('the install waits longer than the engine\'s own deadline (23 minutes)', () {
      expect(HttpEngineClient.installTimeout, const Duration(minutes: 25));
    });

    test('an engine without the route lists no devices', () async {
      final t = FakeTransport((_, _) => jsonResponse({'detail': 'Not Found'}, status: 404));
      expect(await clientOn(t).devices(), isNull);
    });
  });
}
