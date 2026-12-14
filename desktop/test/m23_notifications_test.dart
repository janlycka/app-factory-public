// M23 S4 (docs/milestones/M23.criteria.md, ADR-026 section 2): a bell in the shell's top bar
// with the count of outstanding items; a panel lists them, one click each. The list
// refreshes on the engine's events and at least every 15 s. A new item (an id not seen in
// this session) also shows a system notification through `notify-send` when it is
// installed and "System notifications" is on (default on); none when it is missing.
import 'dart:convert';
import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/notifications.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';

const settings = ConnectionSettings(baseUrl: defaultBaseUrl, token: 't', tokenSource: 'test');

String bellCount(WidgetTester tester) {
  final badge = tester.widget<Badge>(find.byKey(const Key('bell-count')));
  return badge.isLabelVisible ? (badge.label as Text).data! : '';
}

void main() {
  testWidgets('the bell shows the count; its panel opens an item in one click', (tester) async {
    await pumpShell(tester, everyKind());
    expect(bellCount(tester), '7');
    await tapKey(tester, 'bell');
    expect(find.byKey(const Key('bell-panel')), findsOneWidget);
    expect(
      find.descendant(of: find.byKey(const Key('bell-panel')), matching: find.text('Answer the spec')),
      findsOneWidget,
    );
    await tapKey(tester, 'bell-item-spec:r-spec');
    expect(find.byType(ApproveSpecScreen), findsOneWidget);
    expect(find.byKey(const Key('bell-panel')), findsNothing, reason: 'the panel closed');
  });

  testWidgets('no items: no number on the bell, and the panel says so', (tester) async {
    await pumpShell(tester, FakeEngineClient());
    expect(bellCount(tester), '');
    await tapKey(tester, 'bell');
    expect(find.descendant(of: find.byKey(const Key('bell-panel')), matching: find.textContaining('Nothing to do')),
        findsOneWidget);
    await tapKey(tester, 'bell');
    expect(find.byKey(const Key('bell-panel')), findsNothing, reason: 'the bell closes it again');
  });

  testWidgets('an engine event refreshes the list', (tester) async {
    final fake = everyKind();
    await pumpShell(tester, fake);
    fake.outstandingList = fake.outstandingList.sublist(0, 2);
    fake.eventsController.add(ev('approval_given', runId: 'r-result'));
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(bellCount(tester), '2');
  });

  testWidgets('the list refreshes every 15 s without events', (tester) async {
    final fake = everyKind();
    await pumpShell(tester, fake);
    final before = fake.outstandingCalls;
    fake.outstandingList = [fake.outstandingList.first];
    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(fake.outstandingCalls, greaterThan(before));
    expect(bellCount(tester), '1');
  });

  testWidgets('a failed refresh keeps the last list and says so in the panel', (tester) async {
    final fake = everyKind();
    await pumpShell(tester, fake);
    fake.outstandingError = const EngineUnreachable('http://127.0.0.1:8765');
    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(bellCount(tester), '7');
    await tapKey(tester, 'bell');
    expect(find.byKey(const Key('bell-error')), findsOneWidget);
  });

  group('system notifications', () {
    testWidgets('each new item once, with the app name and the title', (tester) async {
      final fake = everyKind()..outstandingList = everyKind().outstandingList.sublist(0, 2);
      final processes = FakeProcesses();
      await pumpShell(tester, fake, processes: processes);
      expect(processes.notifications, [
        ['notify-send', '-a', 'App Factory', 'Answer the spec', 'Speedometer'],
        ['notify-send', '-a', 'App Factory', 'Approve the result', 'Timer'],
      ]);
      // The same items again: nothing new.
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(processes.notifications, hasLength(2));
      // One new item: one more.
      fake.outstandingList = [
        item('resume', runId: 'r-stopped', appId: 'a-3', detail: 'Notes',
            since: DateTime.utc(2026, 12, 11, 13)),
        ...fake.outstandingList,
      ];
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(processes.notifications.last,
          ['notify-send', '-a', 'App Factory', 'Resume the run', 'Notes']);
      expect(processes.notifications, hasLength(3));
      // An item that left and came back is not new in this session.
      final all = fake.outstandingList;
      fake.outstandingList = [];
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      fake.outstandingList = all;
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(processes.notifications, hasLength(3));
    });

    testWidgets('many new at once: one notification that counts them', (tester) async {
      final processes = FakeProcesses();
      await pumpShell(tester, everyKind(), processes: processes);
      expect(processes.notifications, [
        ['notify-send', '-a', 'App Factory', '7 things to do', 'Open App Factory to see them.'],
      ]);
    });

    testWidgets('none when notify-send is missing', (tester) async {
      final processes = FakeProcesses(installed: false);
      await pumpShell(tester, everyKind(), processes: processes);
      expect(processes.calls.where((c) => c.first == 'which'), isNotEmpty);
      expect(processes.notifications, isEmpty);
    });

    testWidgets('none when the setting is off', (tester) async {
      final processes = FakeProcesses();
      await pumpShell(tester, everyKind(), processes: processes, systemNotifications: false);
      expect(processes.notifications, isEmpty);
    });

    test('a failing notify-send is swallowed', () async {
      final notifier = SystemNotifier(run: (exe, args) async {
        if (exe == 'which') return ProcessResult(0, 0, '/usr/bin/notify-send', '');
        throw const ProcessException('notify-send', []);
      });
      await notifier.show('Answer the spec', 'Speedometer');
    });
  });

  testWidgets('Settings: "System notifications" is on by default, stored, and turns them off', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final dir = Directory.systemTemp.createTempSync('app-factory-m23-');
    addTearDown(() => dir.deleteSync(recursive: true));
    final path = '${dir.path}/desktop.json';
    File(path).writeAsStringSync('{"viewLevel":"full"}');
    final processes = FakeProcesses();
    final fake = everyKind()..outstandingList = [];
    await tester.pumpWidget(AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: path,
      systemNotifier: SystemNotifier(run: processes.run),
    ));
    await tester.pumpAndSettle();
    await tapKey(tester, 'nav-settings');
    await tapKey(tester, 'settings-drawer-app'); // M63: behind the This app drawer
    final tile = find.byKey(const Key('system-notifications'));
    expect(find.descendant(of: tile, matching: find.text('System notifications')), findsOneWidget);
    expect(tester.widget<SwitchListTile>(tile).value, isTrue);
    await tester.tap(find.descendant(of: tile, matching: find.byType(Switch)));
    await tester.pumpAndSettle();
    expect(tester.widget<SwitchListTile>(tile).value, isFalse);
    final stored = jsonDecode(File(path).readAsStringSync()) as Map;
    expect(stored['systemNotifications'], false);
    expect(stored['viewLevel'], 'full', reason: 'the other setting is kept');
    expect(ViewPreferences(path).readSystemNotifications(), isFalse);

    fake.outstandingList = everyKind().outstandingList.sublist(0, 1);
    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(processes.notifications, isEmpty, reason: 'off');

    // Switching the view keeps the notifications setting.
    await tester.tap(find.widgetWithText(SwitchListTile, 'Show everything (the full view)'));
    await tester.pumpAndSettle();
    expect(ViewPreferences(path).readSystemNotifications(), isFalse);
  });
}
