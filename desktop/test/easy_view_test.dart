import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const settings = ConnectionSettings(
  baseUrl: defaultBaseUrl,
  token: 't',
  tokenSource: 'test',
);
const fullSwitch = 'Show everything (the full view)';
const pending = {
  'kind': 'result',
  'target': 'flutter-android',
  'build': {'summary': 'Built a shopping list'},
  'checks': {
    'passed': true,
    'items': [
      {'name': 'launches', 'passed': true},
    ],
  },
  'assumptions': ['One list is enough'],
  'cost': {'known_usd': 0.25, 'unknown_calls': 0},
};

FakeEngineClient withApp() {
  final review = summary(
    'review',
    status: 'waiting',
    stage: 'approve_result',
    appId: 'list',
    idea: 'A shopping list',
    cost: 0.25,
  );
  final stopped = summary(
    'stopped',
    status: 'stopped',
    stage: 'build',
    appId: 'list',
    stopReason: 'cap:steps', // M24 B3: a real engine reason
    cost: 0.12,
  );
  return FakeEngineClient(
      runList: [review, stopped],
      views: {
        'review': RunView(
          summary: review,
          stages: const [],
          waitingFor: 'result',
          pending: pending,
        ),
        'stopped': RunView(summary: stopped, stages: const []),
      },
    )
    ..appList = [appSummary('list', title: 'Shopping list')]
    ..appViews['list'] = appView('list', runs: [review, stopped])
    ..stageModelsValue = stageModelsOf()
    ..devicesValue = const DeviceList(devices: [], adb: true)
    ..ideasValue = ideasStatus(ideas: [phoneIdea('idea-1', 'A timer')]);
}

File newPreferencesFile() {
  final directory = Directory.systemTemp.createTempSync('app-factory-view-');
  addTearDown(() => directory.deleteSync(recursive: true));
  return File('${directory.path}/desktop.json');
}

Future<void> pumpApp(
  WidgetTester tester,
  FakeEngineClient fake,
  File file,
) async {
  tester.view.physicalSize = const Size(1200, 1100);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: file.path,
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Future<void> openAppRun(WidgetTester tester, String id) async {
  await tapKey(tester, 'app-list');
  await tapKey(tester, 'show-runs'); // M57 P3: the runs are the app page's Runs view
  await tapKey(tester, 'app-run-$id');
}

Future<void> goBack(WidgetTester tester) async {
  await tester.pageBack();
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('V4 easy is the default across the real root and pushed routes', (
    tester,
  ) async {
    await pumpApp(tester, withApp(), newPreferencesFile());
    expect(find.byKey(const Key('nav-runs')), findsNothing);
    await tapKey(tester, 'nav-settings');
    // M63: the model's settings and the view switch are behind their drawers.
    await tapKey(tester, 'settings-drawer-model');
    expect(find.text('Mode'), findsNothing);
    expect(find.byType(StageModelsSection), findsNothing);
    await tapKey(tester, 'settings-back');
    await tapKey(tester, 'settings-drawer-app');
    expect(
      tester
          .widget<SwitchListTile>(
            find.widgetWithText(SwitchListTile, fullSwitch),
          )
          .value,
      isFalse,
    );

    await tapKey(tester, 'nav-apps');
    await openAppRun(tester, 'review');
    expect(find.byType(RunViewScreen), findsOneWidget);
    expect(find.byKey(const Key('details')), findsNothing);
    await tapKey(tester, 'answer');
    expect(find.byType(ApproveResultScreen), findsOneWidget);
    expect(
      find.byKey(const Key('open-run-details'), skipOffstage: false),
      findsNothing,
    );
    expect(find.byKey(const Key('result-details')), findsNothing);
  });

  testWidgets('V4 a screen outside the root defaults to full', (tester) async {
    final fake = withApp();
    await tester.pumpWidget(
      MaterialApp(
        home: RunViewScreen(client: fake, runId: 'review'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('show-stages')), findsOneWidget); // M27 N3: Details on the page
    await tapKey(tester, 'answer');
    await tapKey(tester, 'result-details');
    expect(find.byKey(const Key('open-run-details')), findsOneWidget);
    expect(find.text('✓ launches'), findsOneWidget);
  });

  testWidgets(
    'V5 the Settings switch restores full view and persists both choices',
    (tester) async {
      final file = newPreferencesFile();
      final fake = withApp();
      await pumpApp(tester, fake, file);
      await tapKey(tester, 'nav-settings');
      await tapKey(tester, 'settings-drawer-app');
      await tester.tap(find.text(fullSwitch));
      await tester.pumpAndSettle();
      expect(file.existsSync(), isTrue);
      expect(find.byKey(const Key('nav-runs')), findsOneWidget);
      await tapKey(tester, 'settings-back');
      await tapKey(tester, 'settings-drawer-model');
      expect(find.text('Mode'), findsOneWidget);
      expect(find.text('Model per stage'), findsOneWidget);

      await tapKey(tester, 'nav-apps');
      // M37 P1: Apps has no phone ideas' line and no Check now; the new ideas stay.
      expect(find.byKey(const Key('ideas-line')), findsNothing);
      expect(find.byKey(const Key('check-now')), findsNothing);
      expect(find.byKey(const Key('start-idea-idea-1')), findsOneWidget);
      await tapKey(tester, 'nav-runs');
      expect(find.byKey(const Key('ideas-line')), findsOneWidget);
      expect(find.byKey(const Key('check-now')), findsOneWidget);
      expect(find.byKey(const Key('start-idea-idea-1')), findsOneWidget);
      await tapKey(tester, 'run-review');
      expect(find.byKey(const Key('show-stages')), findsOneWidget); // M27 N3: Details on the page
      await tapKey(tester, 'answer');
      await tapKey(tester, 'result-details');
      expect(find.byKey(const Key('open-run-details')), findsOneWidget);
      expect(find.text('✓ launches'), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await pumpApp(tester, withApp(), file);
      expect(find.byKey(const Key('nav-runs')), findsOneWidget);
      await tapKey(tester, 'nav-settings');
      await tapKey(tester, 'settings-drawer-app');
      final toggle = find.widgetWithText(SwitchListTile, fullSwitch);
      expect(tester.widget<SwitchListTile>(toggle).value, isTrue);
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('nav-runs')), findsNothing);
      await tapKey(tester, 'settings-back');
      await tapKey(tester, 'settings-drawer-model');
      expect(find.text('Mode'), findsNothing);
      expect(find.byType(StageModelsSection), findsNothing);

      await tester.pumpWidget(const SizedBox.shrink());
      await pumpApp(tester, withApp(), file);
      expect(find.byKey(const Key('nav-runs')), findsNothing);
    },
  );

  for (final broken in ['{', '[]', '{"viewLevel":"other"}']) {
    testWidgets('V5 a broken preferences file ($broken) means easy', (
      tester,
    ) async {
      final file = newPreferencesFile()..writeAsStringSync(broken);
      await pumpApp(tester, withApp(), file);
      expect(find.byKey(const Key('nav-runs')), findsNothing);
      await tapKey(tester, 'nav-settings');
      await tapKey(tester, 'settings-drawer-app');
      expect(find.text(fullSwitch), findsOneWidget);
    });
  }

  testWidgets(
    'V6 easy keeps phone ideas, navigation, decisions and exceptions',
    (tester) async {
      final fake = withApp();
      await pumpApp(tester, fake, newPreferencesFile());
      await tapKey(tester, 'nav-apps'); // M23: the desktop opens on the Dashboard
      // M37 P1: no line and no Check now on Apps; the phone's new ideas still arrive.
      expect(find.textContaining('Ideas from the phone'), findsNothing);
      await tapKey(tester, 'start-idea-idea-1');
      expect(fake.startedIdeas, ['idea-1']);
      expect(find.byKey(const Key('start-idea-idea-1')), findsNothing);

      await tapKey(tester, 'nav-inbox');
      expect(find.byType(InboxScreen), findsOneWidget);
      await tapKey(tester, 'nav-rulebook');
      expect(find.byType(RulebookScreen), findsOneWidget);
      await tapKey(tester, 'nav-settings');
      // M63: the setup checklist is in the pane; the model server behind its drawer.
      expect(find.byKey(const Key('setup-pane')), findsOneWidget);
      await tapKey(tester, 'settings-drawer-model');
      expect(find.text('Model server'), findsOneWidget);
      await tapKey(tester, 'nav-apps');

      await openAppRun(tester, 'stopped');
      // M48 S1: the status as rows (Now, Cost, Stopped), each its own text.
      String fact(String k) => tester.widget<Text>(find.byKey(Key(k))).data!;
      expect(fact('status-stopped'), 'the run reached its limit on steps');
      expect(fact('status-cost'), '\$0.12');
      await goBack(tester);
      await tapKey(tester, 'app-run-review');
      await tapKey(tester, 'answer');
      expect(find.text('Accept'), findsOneWidget);
      expect(find.text('Correct'), findsOneWidget);
      expect(find.text('• One list is enough'), findsOneWidget);
      expect(find.text('Cost so far: \$0.25'), findsOneWidget);
      expect(find.text('Try it on a device'), findsOneWidget);
    },
  );
}
