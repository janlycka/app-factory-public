// M23 S3 and S6 (docs/milestones/M23.criteria.md): the dashboard's "To do" (every item one
// click to its page), "Recent apps" (the 5 latest, with icons), "Usage" (unknown costs said
// as such) and "New idea"; empty states say what to do. The Apps list shows each app's own
// items as buttons, one click each.
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'm40_sidebar_test.dart' show allSidebarText;

/// A 1×1 PNG.
final tinyPng = Uint8List.fromList(const [
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44,
  0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01, 0x08, 0x06, 0x00, 0x00, 0x00, 0x1F,
  0x15, 0xC4, 0x89, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9C, 0x63, 0xF8,
  0xCF, 0xC0, 0xF0, 0x1F, 0x00, 0x05, 0x00, 0x01, 0xFF, 0x89, 0x99, 0x3D, 0x1D, 0x00, 0x00,
  0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE, 0x42, 0x60, 0x82,
]);

const metrics = Metrics(
  runs7d: 5,
  delivered7d: 3,
  stopped7d: 1,
  deliveredRate30d: 0.75,
  costTodayUsd: 0.12,
  cost7dUsd: 1.5,
  cost30dUsd: 4.49,
  unknownCostCalls30d: 2,
  modelCalls7d: 40,
  localCalls7d: 12,
  tokens7d: 1234567,
  medianRunMinutes30d: 14,
  apps: 3,
  rulesApproved: 9,
);

String sectionText(WidgetTester tester, String key) => tester
    .widgetList<Text>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(Text)))
    .map((t) => t.data ?? t.textSpan?.toPlainText() ?? '')
    .join('\n');

/// M34 D2: the Dashboard shows the newest 3 items; [id] moved to the front, so its button
/// is on the Dashboard.
FakeEngineClient first(FakeEngineClient fake, String id) {
  final list = [...fake.outstandingList];
  final at = list.indexWhere((i) => i.id == id);
  fake.outstandingList = [list.removeAt(at), ...list];
  return fake;
}

Future<void> goBack(WidgetTester tester) async {
  await tester.pageBack();
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('S3 "To do" lists every item with its title and detail, newest first', (tester) async {
    await pumpShell(tester, everyKind()..metricsValue = metrics);
    expect(find.byType(DashboardScreen), findsOneWidget);
    final todo = sectionText(tester, 'todo');
    expect(todo, contains('Answer the spec'));
    expect(todo, contains('Speedometer'));
    // M34 D2: the newest three; the rest are one "Show all" away (the Inbox).
    final order = ['Answer the spec', 'Approve the result', 'Resume the run'];
    final at = [for (final t in order) todo.indexOf(t)];
    expect(at.every((i) => i >= 0), isTrue, reason: todo);
    expect([...at]..sort(), at, reason: 'newest first');
    expect(todo, isNot(contains('Start the request')));
  });

  group('S3 each item opens its page in one click', () {
    testWidgets('spec: the spec approval', (tester) async {
      await pumpShell(tester, everyKind());
      await tapKey(tester, 'todo-spec:r-spec');
      expect(find.byType(ApproveSpecScreen), findsOneWidget);
    });

    testWidgets('result: the result approval', (tester) async {
      await pumpShell(tester, everyKind());
      await tapKey(tester, 'todo-result:r-result');
      expect(find.byType(ApproveResultScreen), findsOneWidget);
    });

    testWidgets('resume: resumes the run and opens it', (tester) async {
      final fake = everyKind();
      await pumpShell(tester, fake);
      await tapKey(tester, 'todo-resume:r-stopped');
      expect(fake.resumed, ['r-stopped']);
      expect(find.byType(RunViewScreen), findsOneWidget);
    });

    testWidgets('request: starts it and opens the new run', (tester) async {
      final fake = everyKind();
      await pumpShell(tester, first(fake, 'request:a-2:4'));
      await tapKey(tester, 'todo-request:a-2:4');
      expect(fake.startedRequests, [('a-2', '4')]);
      expect(find.byType(RunViewScreen), findsOneWidget);
    });

    testWidgets('rule: the rule in the Inbox', (tester) async {
      await pumpShell(tester, first(everyKind(), 'rule:learned-001'));
      await tapKey(tester, 'todo-rule:learned-001');
      expect(find.byType(InboxScreen), findsOneWidget);
      expect(find.byKey(const Key('rule-learned-001')), findsOneWidget);
    });

    testWidgets("pitch: the app's pitch", (tester) async {
      await pumpShell(tester, first(everyKind(), 'pitch:a-3'));
      await tapKey(tester, 'todo-pitch:a-3');
      expect(find.byType(PitchScreen), findsOneWidget);
    });

    // M63 T1: Settings, whose glass pane holds the checklist.
    testWidgets('setup: Settings with the setup checklist in its pane', (tester) async {
      await pumpShell(tester, first(everyKind(), 'setup:model'));
      await tapKey(tester, 'todo-setup:model');
      expect(find.byType(SetupChecklistScreen), findsNothing);
      expect(find.byType(SettingsScreen), findsOneWidget);
      expect(find.byKey(const Key('setup-pane')), findsOneWidget);
    });

    testWidgets('a refusal shows in place, never a SnackBar', (tester) async {
      final fake = everyKind()..resumeError = const EngineRefused(409, 'run not resumable');
      await pumpShell(tester, fake);
      await tapKey(tester, 'todo-resume:r-stopped');
      expect(find.byType(RunViewScreen), findsNothing);
      expect(find.byKey(const Key('todo-message')), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
    });
  });

  // M34 D2: the 3 latest (was 5).
  testWidgets('S3 "Recent apps": the 3 latest, each opens the app, with its icon', (tester) async {
    final fake = everyKind()
      ..appList = [
        for (var i = 1; i <= 7; i++)
          appSummary('a-$i', title: 'App $i', updatedAt: DateTime.utc(2026, 12, i),
              iconRun: i == 7 ? 'r-icon' : null),
      ]
      ..icons['r-icon'] = tinyPng;
    for (var i = 1; i <= 7; i++) {
      fake.appViews['a-$i'] = appView('a-$i', title: 'App $i');
    }
    await pumpShell(tester, fake);
    final recent = sectionText(tester, 'recent-apps');
    expect(recent, contains('App 7'));
    expect(recent, contains('App 5'));
    expect(recent, isNot(contains('App 4')));
    expect(recent.indexOf('App 7'), lessThan(recent.indexOf('App 5')));
    expect(find.descendant(of: find.byKey(const Key('recent-a-7')), matching: find.byType(Image)),
        findsOneWidget);
    await tapKey(tester, 'recent-a-5');
    expect(find.byType(AppViewScreen), findsOneWidget);
    expect(fake.appCalls.last, 'a-5');
  });

  // M35 S1, U2: the numbers moved from the Usage table to the sidebar; the cost in euro
  // at the default 0.92.
  testWidgets('S3 "Usage" says every number in words; unknown costs as such', (tester) async {
    await pumpShell(tester, everyKind()..metricsValue = metrics);
    // M40 C2: the sidebar's indicators are slides of four carousels; read every slide.
    final usage = await allSidebarText(tester);
    expect(usage, contains('Runs this week'));
    expect(usage, contains('3 delivered · 1 stopped'));
    expect(usage, contains('75%'));
    expect(usage, contains('0.11 €'));
    expect(usage, contains('1.38 €'));
    expect(usage, contains('4.13 €'));
    expect(usage, contains('+ unknown'));
    expect(usage, contains('2 calls without a cost'));
    expect(usage, contains('12 of 40'));
    expect(usage, contains('14 min'));
  });

  testWidgets('S3 "Usage" with nothing finished and an unknown cost', (tester) async {
    await pumpShell(tester, everyKind()..metricsValue = const Metrics(runs7d: 0, cost7dUsd: null));
    final usage = await allSidebarText(tester);
    expect(usage, contains('no finished run'));
    expect(usage, contains('unknown'));
    expect(usage, isNot(contains('\$0.00')));
    expect(usage, isNot(contains('0.00 €')));
  });

  testWidgets('S3 empty states say what to do', (tester) async {
    await pumpShell(tester, FakeEngineClient());
    expect(sectionText(tester, 'todo'), contains('Nothing to do'));
    expect(sectionText(tester, 'recent-apps'), contains('New idea'));
    expect(sectionText(tester, 'usage'), contains('not available'));
  });

  // M34 D1: the Dashboard has no "New idea" button any more; the rail's tab opens the page.
  testWidgets('S3 "New idea" opens the New idea page (from the rail since M34)', (tester) async {
    await pumpShell(tester, everyKind());
    expect(find.byKey(const Key('dashboard-new-idea')), findsNothing);
    await tapKey(tester, 'nav-new-idea');
    expect(find.byType(NewIdeaScreen), findsOneWidget);
  });

  // M52 A2 (Jan, 13 December): Apps' cards are the Dashboard's Recent apps rows: no item
  // buttons; each card says how many things wait, and the items stay one click each in
  // To do (S1-S5 above).
  testWidgets('S6 the Apps list says how many things wait for each app', (tester) async {
    final fake = everyKind();
    fake.appList = [
      appSummary('a-1', title: 'Speedometer', state: 'building',
          outstanding: [fake.outstandingList.first]),
      appSummary('a-2', title: 'Timer', outstanding: [fake.outstandingList[1], fake.outstandingList[3]]),
      appSummary('a-3', title: 'Notes'),
    ];
    await pumpShell(tester, fake);
    await tapKey(tester, 'nav-apps');
    expect(find.byKey(const Key('app-item-a-1-spec:r-spec')), findsNothing);
    String line(String id) => tester.widget<Text>(find.byKey(Key('app-line-$id'))).data!;
    expect(line('a-1'), 'building   ·   1 run   ·   1 thing to do');
    expect(line('a-2'), 'delivered   ·   1 run   ·   2 things to do');
    expect(line('a-3'), 'delivered   ·   1 run');
  });
}
