import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

const setupBody = {
  'items': [
    {
      'id': 'model',
      'ok': false,
      'optional': false,
      'label': 'A model answers',
      'todo': 'Open Settings, check the model server and press Check.',
      'where': 'settings-model',
    },
    {
      'id': 'ideas',
      'ok': true,
      'optional': false,
      'label': 'The ideas repository can be read',
      'todo': null,
      'where': null,
    },
    {
      'id': 'token',
      'ok': null,
      'optional': false,
      'label': 'The GitHub token works',
      'todo': null,
      'where': null,
    },
    {
      'id': 'browser',
      'ok': false,
      'optional': false,
      'label': 'The browser check runs',
      'todo': 'Install Chromium, then press Refresh.',
      'where': null,
    },
    {
      'id': 'phone',
      'ok': true,
      'optional': false,
      'label': 'The phone has sent an idea',
      'todo': null,
      'where': null,
    },
    {
      'id': 'outside',
      'ok': true,
      'optional': true,
      'label': 'An outside builder was found',
      'todo': null,
      'where': null,
    },
    {
      'id': 'flutter',
      'ok': null,
      'optional': true,
      'label': 'Phone apps can be built',
      'todo': null,
      'where': null,
    },
  ],
  'complete': false,
};

const settings = ConnectionSettings(
  baseUrl: defaultBaseUrl,
  token: 't',
  tokenSource: 'test',
);

Future<void> pumpApp(
  WidgetTester tester,
  FakeEngineClient fake, {
  String? preferencesPath,
  Size size = const Size(1200, 1000),
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: preferencesPath,
    ),
  );
  await tester.pumpAndSettle();
}

Finder inRow(String id, Finder child) =>
    find.descendant(of: find.byKey(Key('setup-$id')), matching: child);

void main() {
  test(
    'V1 reads the setup body and treats either kind of 404 as an older engine',
    () async {
      final transport = FakeTransport(
        (_, index) => switch (index) {
          0 => jsonResponse(setupBody),
          1 => jsonResponse({'detail': 'Not Found'}, status: 404),
          2 => jsonResponse({'detail': 'setup not found'}, status: 404),
          _ => jsonResponse({'detail': 'bad token'}, status: 401),
        },
      );
      final client = HttpEngineClient(
        Uri.parse(defaultBaseUrl),
        't',
        transport: transport,
      );
      addTearDown(client.close);

      final setup = (await client.setup())!;
      expect(setup.complete, isFalse);
      expect(setup.items.map((row) => row.id), [
        'model',
        'ideas',
        'token',
        'browser',
        'phone',
        'outside',
        'flutter',
      ]);
      expect(setup.items.map((row) => row.ok), [
        false,
        true,
        null,
        false,
        true,
        true,
        null,
      ]);
      expect(setup.items.first.label, 'A model answers');
      expect(
        setup.items.first.todo,
        'Open Settings, check the model server and press Check.',
      );
      expect(setup.items.first.where, 'settings-model');
      expect(setup.items.last.optional, isTrue);
      expect(setup.items.last.todo, isNull);
      expect(setup.items.last.where, isNull);
      expect(transport.sent.single.method, 'GET');
      expect(transport.sent.single.url.path, '/setup');
      expect(transport.sent.single.headers['authorization'], 'Bearer t');

      expect(await client.setup(), isNull);
      expect(await client.setup(), isNull);
      await expectLater(client.setup(), throwsA(isA<EngineAuthError>()));
    },
  );

  testWidgets(
    'V1 the real root opens on the checklist and can refresh or continue',
    (tester) async {
      final fake = FakeEngineClient()
        ..setupValue = SetupStatus.fromJson(setupBody);
      await pumpApp(tester, fake);
      expect(find.byType(SetupChecklistScreen), findsOneWidget);
      expect(find.byType(AppsScreen), findsNothing);
      expect(fake.setupCalls, 1);

      for (final (id, icon, label) in [
        ('model', Icons.close, 'A model answers'),
        ('ideas', Icons.check, 'The ideas repository can be read'),
        ('token', Icons.remove, 'The GitHub token works'),
        ('browser', Icons.close, 'The browser check runs'),
        ('phone', Icons.check, 'The phone has sent an idea'),
        ('outside', Icons.check, 'An outside builder was found'),
        ('flutter', Icons.remove, 'Phone apps can be built'),
      ]) {
        expect(inRow(id, find.byIcon(icon)), findsOneWidget);
        expect(inRow(id, find.text(label)), findsOneWidget);
      }
      expect(
        inRow(
          'model',
          find.text('Open Settings, check the model server and press Check.'),
        ),
        findsOneWidget,
      );
      expect(
        inRow('browser', find.text('Install Chromium, then press Refresh.')),
        findsOneWidget,
      );
      expect(inRow('model', find.text('Open Settings')), findsOneWidget);

      fake.setupValue = const SetupStatus(
        items: [
          SetupItem(
            id: 'model',
            ok: true,
            optional: false,
            label: 'A model answers',
          ),
        ],
        complete: true,
      );
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(fake.setupCalls, 2);
      expect(inRow('model', find.byIcon(Icons.check)), findsOneWidget);
      expect(find.text('The browser check runs'), findsNothing);

      await tester.tap(find.text('Continue to App Factory'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
    },
  );

  testWidgets(
    'V2 an existing app takes priority and Settings shows the checklist in its pane',
    (tester) async {
      final fake = FakeEngineClient()
        ..appList = [appSummary('todo')]
        ..setupValue = SetupStatus.fromJson(setupBody)
        ..loadError = const EngineRefused(422, 'settings file');
      await pumpApp(tester, fake);
      await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
      expect(find.byType(SetupChecklistScreen), findsNothing);

      await tester.tap(find.byKey(const Key('nav-settings')));
      await tester.pumpAndSettle();
      // M63 T1: the checklist is in Settings' glass pane, not a page of its own.
      expect(find.byType(SetupChecklistScreen), findsNothing);
      expect(
        find.descendant(of: find.byKey(SettingsScreen.paneKey), matching: find.text('A model answers')),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
    },
  );

  for (final (name, setup) in [
    ('a complete checklist', const SetupStatus(items: [], complete: true)),
    ('an older engine', null),
  ]) {
    testWidgets('V2 $name opens on Apps', (tester) async {
      await pumpApp(tester, FakeEngineClient()..setupValue = setup);
      await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
      expect(find.byType(SetupChecklistScreen), findsNothing);
    });
  }

  testWidgets(
    'An optional row that does not apply says Not needed (close-out fix 1)',
    (tester) async {
      final fake = FakeEngineClient()
        ..setupValue = const SetupStatus(
          items: [
            SetupItem(
              id: 'token',
              ok: null,
              optional: true,
              label: 'The GitHub token works',
            ),
            SetupItem(
              id: 'browser',
              ok: null,
              optional: false,
              label: 'The browser check runs',
            ),
            SetupItem(
              id: 'flutter',
              ok: null,
              optional: true,
              label: 'Phone apps can be built',
            ),
          ],
          complete: false,
        );
      await pumpApp(tester, fake);
      expect(inRow('token', find.text('Not needed')), findsOneWidget);
      String? iconLabel(String id) =>
          tester.widget<Icon>(inRow(id, find.byType(Icon)).first).semanticLabel;
      expect(iconLabel('token'), 'Not needed');
      // a required row, and a probe row still running, wait for a result
      expect(inRow('browser', find.text('Not needed')), findsNothing);
      expect(inRow('flutter', find.text('Not needed')), findsNothing);
      expect(iconLabel('flutter'), 'Waiting for a result');
    },
  );

  SetupStatus probing({bool? browser, bool? flutter = true}) => SetupStatus(
    items: [
      SetupItem(
        id: 'browser',
        ok: browser,
        optional: false,
        label: 'The browser check runs',
      ),
      SetupItem(
        id: 'flutter',
        ok: flutter,
        optional: true,
        label: 'Phone apps can be built',
      ),
    ],
    complete: false,
  );

  testWidgets('Refresh polls every 3 s while a probe row is null, and stops once it is answered '
      '(close-out fix 3)', (tester) async {
    final fake = FakeEngineClient()..setupValue = probing(browser: false);
    await pumpApp(tester, fake);
    expect(fake.setupCalls, 1);
    await tester.pump(const Duration(seconds: 10));
    expect(fake.setupCalls, 1); // nothing is null: no polling before a Refresh

    fake.setupValue = probing(browser: null); // the engine re-probes
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(fake.setupCalls, 2);
    expect(inRow('browser', find.byIcon(Icons.remove)), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(fake.setupCalls, 3);

    fake.setupValue = probing(browser: true);
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(fake.setupCalls, 4);
    expect(inRow('browser', find.byIcon(Icons.check)), findsOneWidget);
    await tester.pump(const Duration(seconds: 30));
    expect(fake.setupCalls, 4); // answered: the polling stopped
  });

  testWidgets('the polling stops after 60 s, and when the screen is closed', (
    tester,
  ) async {
    final fake = FakeEngineClient()..setupValue = probing(flutter: null);
    await pumpApp(tester, fake);
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(fake.setupCalls, 2);
    for (var i = 0; i < 30; i++) {
      await tester.pump(const Duration(seconds: 3));
    }
    expect(fake.setupCalls, 2 + 20); // every 3 s for 60 s, then no more

    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(fake.setupCalls, 23);
    await tester.pump(const Duration(seconds: 3));
    expect(fake.setupCalls, 24);
    await tester.tap(find.text('Continue to App Factory'));
    await tester.pumpAndSettle();
    expect(find.byType(SetupChecklistScreen), findsNothing);
    await tester.pump(const Duration(seconds: 30));
    expect(fake.setupCalls, 24);
  });

  testWidgets(
    'A note shows under its row, also when the row passed (close-out fix 7)',
    (tester) async {
      const note = 'Phone installs need: factory flutter setup --refresh.';
      final item = SetupItem.fromJson(const {
        'id': 'flutter',
        'ok': true,
        'optional': true,
        'label': 'Phone apps can be built',
        'todo': null,
        'where': null,
        'note': note,
      });
      expect(item.note, note);
      expect(
        SetupItem.fromJson(
          (setupBody['items']! as List<Object>).first as Map<String, dynamic>,
        ).note,
        isNull,
      );
      final fake = FakeEngineClient()
        ..setupValue = SetupStatus(
          items: [
            item,
            const SetupItem(
              id: 'browser',
              ok: true,
              optional: false,
              label: 'The browser check runs',
            ),
          ],
          complete: false,
        );
      await pumpApp(tester, fake);
      expect(inRow('flutter', find.byIcon(Icons.check)), findsOneWidget);
      expect(inRow('flutter', find.text(note)), findsOneWidget);
      expect(find.text(note), findsOneWidget);
    },
  );

  Future<void> reloadApps(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('ribbon-refresh')));
    await tester.pumpAndSettle();
  }

  testWidgets('An engine that was not up at start: the first apps load that succeeds decides, '
      'once (close-out fix 4)', (tester) async {
    final fake = FakeEngineClient()
      ..appsError = const EngineUnreachable(defaultBaseUrl)
      ..setupValue = SetupStatus.fromJson(setupBody);
    await pumpApp(tester, fake);
    await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
    await tester.pumpAndSettle();
    expect(find.byType(AppsScreen), findsOneWidget);
    expect(find.byType(SetupChecklistScreen), findsNothing);
    expect(fake.setupCalls, 0);

    await reloadApps(tester); // still down: nothing is decided
    expect(fake.setupCalls, 0);

    fake.appsError = null; // the engine is up now
    await reloadApps(tester);
    expect(find.byType(SetupChecklistScreen), findsOneWidget);
    expect(fake.setupCalls, 1);

    await tester.tap(find.text('Continue to App Factory'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
    await tester.pumpAndSettle();
    expect(find.byType(AppsScreen), findsOneWidget);
    await reloadApps(tester);
    expect(find.byType(SetupChecklistScreen), findsNothing);
    expect(fake.setupCalls, 1); // never decided again
  });

  testWidgets('An engine that comes up with an app decides on Apps, for good', (
    tester,
  ) async {
    final fake = FakeEngineClient()
      ..appsError = const EngineUnreachable(defaultBaseUrl)
      ..setupValue = SetupStatus.fromJson(setupBody);
    await pumpApp(tester, fake);
    fake
      ..appsError = null
      ..appList = [appSummary('todo')];
    await reloadApps(tester);
    await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
    await tester.pumpAndSettle();
    expect(find.byType(AppsScreen), findsOneWidget);
    fake.appList = [];
    await reloadApps(tester);
    expect(find.byType(SetupChecklistScreen), findsNothing);
    expect(fake.setupCalls, 0);
  });

  for (final (name, error) in [
    ('a decision made at start', null),
    ('an engine that answered with an error', const EngineRefused(500, 'x')),
  ]) {
    testWidgets('$name is not made again on a later apps load', (tester) async {
      final fake = FakeEngineClient()
        ..appsError = error
        ..setupValue = const SetupStatus(items: [], complete: true);
      await pumpApp(tester, fake);
      final before = fake.setupCalls;
      fake
        ..appsError = null
        ..setupValue = SetupStatus.fromJson(setupBody);
      await reloadApps(tester);
      expect(find.byType(SetupChecklistScreen), findsNothing);
      expect(fake.setupCalls, before);
    });
  }

  testWidgets(
    'V3 Check works in every model state and shows the connection result',
    (tester) async {
      final fake = FakeEngineClient(mode: 'live');
      SetupStatus withModel(bool? ok) => SetupStatus(
        items: [
          SetupItem(
            id: 'model',
            ok: ok,
            optional: false,
            label: 'A model answers',
          ),
        ],
        complete: ok == true,
      );
      fake.setupValue = withModel(null);
      await pumpApp(tester, fake);

      final check = inRow('model', find.text('Check'));
      fake.setupValue = withModel(false);
      fake.testResult = const ConnectionTest(
        ok: false,
        error: 'APIConnectionError',
      );
      await tester.tap(check);
      await tester.pumpAndSettle();
      expect(
        inRow('model', find.textContaining('the server could not be reached')),
        findsOneWidget,
      );
      expect(inRow('model', find.byIcon(Icons.close)), findsOneWidget);

      fake.setupValue = withModel(true);
      fake.testResult = const ConnectionTest(
        ok: true,
        modelId: 'test-model',
        durationMs: 120,
      );
      await tester.tap(check);
      await tester.pumpAndSettle();
      expect(
        inRow('model', find.textContaining('test-model answered')),
        findsOneWidget,
      );
      expect(inRow('model', find.byIcon(Icons.check)), findsOneWidget);

      fake.testError = const EngineRefused(429, 'wait');
      await tester.tap(check);
      await tester.pumpAndSettle();
      expect(
        inRow('model', find.textContaining('wait a few seconds')),
        findsOneWidget,
      );
      expect(fake.settingsCalls, ['TEST', 'TEST', 'TEST']);
    },
  );

  testWidgets(
    'V3 only the model settings link opens Settings at Model server',
    (tester) async {
      final directory = Directory.systemTemp.createTempSync(
        'app-factory-setup-',
      );
      addTearDown(() => directory.deleteSync(recursive: true));
      final preferences = File('${directory.path}/desktop.json')
        ..writeAsStringSync('{"viewLevel":"full"}');
      await pumpApp(
        tester,
        FakeEngineClient()..setupValue = SetupStatus.fromJson(setupBody),
        preferencesPath: preferences.path,
        size: const Size(1200, 600),
      );
      expect(inRow('browser', find.byType(ButtonStyleButton)), findsNothing);
      expect(inRow('token', find.byType(ButtonStyleButton)), findsNothing);
      await tester.tap(inRow('model', find.text('Open Settings')));
      await tester.pumpAndSettle();
      // M63 C1: Settings opens with the Model drawer open.
      expect(
        tester.widget<Text>(find.byKey(SettingsScreen.categoryTitleKey)).data,
        'Model',
      );
      final heading = find.text('Model server');
      expect(heading.hitTestable(), findsOneWidget);
      expect(
        find.byKey(const Key('server-openrouter')).hitTestable(),
        findsOneWidget,
      );
    },
  );
}
