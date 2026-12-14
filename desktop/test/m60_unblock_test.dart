// M60 (docs/milestones/M60.criteria.md, Jan 14 December): a stuck run can be fixed and
// restarted, or deleted. B2 the line's red badge lists its stopped runs, each with Fix &
// restart (opens the run) and Delete (a confirmation naming the run, then discard); B3 a
// stopped run's page has the reason and both actions in its glass pane; B4 after discard
// the badge drops at once, after resume the run is back on the line at its stage.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/production_line.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

DateTime at(int hour) => DateTime.utc(2026, 12, 14, hour);

Finder byKey(String k) => find.byKey(Key(k));

/// Diary stopped at Shape (as Jan's red "1" under Shape); Weather delivered; Timer builds.
FakeEngineClient floor() => FakeEngineClient()
  ..appList = [
    appSummary('a-1', title: 'Diary', state: 'stopped'),
    appSummary('a-2', title: 'Weather', state: 'delivered'),
    appSummary('a-3', title: 'Timer', state: 'building'),
  ]
  ..runList = [
    summary('r-1', status: 'stopped', stage: 'shape', stopReason: 'cap:steps', appId: 'a-1',
        idea: 'a diary with a mood per day', createdAt: at(9)),
    summary('r-2', status: 'delivered', stage: 'deliver', appId: 'a-2', createdAt: at(8)),
    summary('r-3', status: 'running', stage: 'build', appId: 'a-3', createdAt: at(7)),
  ];

/// The line as the Dashboard holds it: it reads the runs again when told they changed.
Future<List<String>> pumpLine(WidgetTester tester, FakeEngineClient fake, {List<int>? changed}) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final opened = <String>[];
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => MediaQuery(
        data: MediaQuery.of(context).copyWith(disableAnimations: true),
        child: Scaffold(
          body: Align(
            alignment: Alignment.topCenter,
            child: ProductionLine(
              client: fake,
              apps: fake.appList,
              runs: fake.runList,
              onOpenRun: opened.add,
              onRunsChanged: () => changed?.add(1),
            ),
          ),
        ),
      ),
    ),
  ));
  await tester.pump();
  await tester.pump();
  return opened;
}

RunView stoppedView({String reason = 'cap:steps', String stage = 'shape', String status = 'stopped'}) => RunView(
      summary: summary('r-1', status: status, stage: stage, stopReason: reason, appId: 'a-1',
          idea: 'a diary with a mood per day'),
      stages: const [],
    );

Future<FakeEngineClient> pumpRun(WidgetTester tester, RunView view, {bool pushed = false}) async {
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {'r-1': view})..appList = [appSummary('a-1', title: 'Diary')];
  final screen = RunViewScreen(client: fake, runId: 'r-1');
  await tester.pumpWidget(MaterialApp(
    home: pushed
        ? Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                key: const Key('open'),
                onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen)),
                child: const Text('open'),
              ),
            ),
          )
        : screen,
  ));
  await tester.pumpAndSettle();
  if (pushed) {
    await tester.tap(byKey('open'));
    await tester.pumpAndSettle();
  }
  return fake;
}

void main() {
  setUp(() => timeDilation = 1);

  testWidgets('B2 the red badge lists its stopped runs; Fix & restart opens the run', (tester) async {
    final fake = floor();
    final opened = await pumpLine(tester, fake);
    expect(byKey('stopped-tray-shape'), findsOneWidget, reason: "Jan's red 1 under Shape");
    await tester.tap(byKey('stopped-tray-shape'));
    await tester.pumpAndSettle();
    expect(find.text('Stopped at Shape'), findsOneWidget);
    expect(byKey('blocked-r-1'), findsOneWidget);
    expect(find.descendant(of: byKey('blocked-r-1'), matching: find.text('Diary')), findsOneWidget);
    expect(find.text('a diary with a mood per day'), findsOneWidget, reason: 'the run is named');
    expect(tester.widget<Text>(byKey('blocked-reason-r-1')).data, contains('Stopped at Shape'));
    expect(byKey('blocked-r-2'), findsNothing, reason: 'a delivered run is not blocked');
    expect(byKey('blocked-r-3'), findsNothing, reason: 'a running run is not blocked');
    await tester.tap(byKey('fix-r-1'));
    await tester.pumpAndSettle();
    expect(opened, ['r-1'], reason: 'opens the run at its stopped stage');
    expect(byKey('blocked-r-1'), findsNothing, reason: 'the list closed');
  });

  testWidgets('B2, B4 Delete asks, naming the run, then discards it; the badge drops at once', (tester) async {
    final fake = floor();
    final changed = <int>[];
    await pumpLine(tester, fake, changed: changed);
    await tester.tap(byKey('stopped-tray-shape'));
    await tester.pumpAndSettle();
    await tester.tap(byKey('delete-r-1'));
    await tester.pumpAndSettle();
    expect(find.text('Delete this run?'), findsOneWidget);
    expect(tester.widget<Text>(byKey('delete-run-name')).data, 'a diary with a mood per day');
    // Cancel first: nothing happens.
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(fake.discarded, isEmpty);
    expect(byKey('blocked-r-1'), findsOneWidget);
    await tester.tap(byKey('delete-r-1'));
    await tester.pumpAndSettle();
    await tester.tap(byKey('confirm-delete'));
    await tester.pumpAndSettle();
    expect(fake.discarded, ['r-1']);
    expect(changed, [1], reason: 'the Dashboard reads the runs again');
    expect(byKey('blocked-r-1'), findsNothing, reason: 'the last one gone, the list closes');
    expect(byKey('stopped-tray-shape'), findsNothing, reason: 'the badge drops at once');
    expect(find.byKey(const Key('delivered-count')), findsOneWidget);
    expect(tester.widget<Text>(byKey('delivered-count')).data, '1', reason: 'the other counts stay');
  });

  testWidgets('B4 after resume the run is back on the line at its stage', (tester) async {
    final fake = floor();
    fake.runList = [
      for (final r in fake.runList)
        r.runId == 'r-1'
            ? summary('r-1', status: 'running', stage: 'shape', appId: 'a-1', createdAt: at(9))
            : r,
    ];
    await pumpLine(tester, fake);
    expect(byKey('stopped-tray-shape'), findsNothing);
    expect(byKey('marker-a-1'), findsOneWidget, reason: 'its marker is on the line again');
    final marker = tester.getCenter(byKey('marker-a-1'));
    final shape = tester.getCenter(find.text('Shape'));
    expect((marker.dx - shape.dx).abs(), lessThan(4), reason: 'above Shape');
  });

  testWidgets('B3 a stopped run shows the reason and both actions in its glass pane', (tester) async {
    final fake = await pumpRun(tester, stoppedView());
    final pane = byKey('run-document');
    expect(find.descendant(of: pane, matching: byKey('run-unblock')), findsOneWidget);
    expect(tester.widget<Text>(byKey('run-unblock-title')).data, 'Stopped at Shape');
    expect(find.descendant(of: pane, matching: byKey('status-stopped')), findsOneWidget, reason: 'the reason');
    expect(find.descendant(of: pane, matching: byKey('run-restart')), findsOneWidget);
    expect(find.descendant(of: pane, matching: byKey('run-delete')), findsOneWidget);
    // Fix & restart: where, why, what restart does; a cap stop offers to raise the cap.
    await tester.tap(byKey('run-restart'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(byKey('restart-stage')).data, 'Shape');
    expect(byKey('restart-reason'), findsOneWidget);
    expect(tester.widget<Text>(byKey('restart-words')).data, contains('raises that limit'));
    expect(tester.widget<CheckboxListTile>(byKey('raise-cap')).value, isTrue);
    await tester.tap(byKey('confirm-restart'));
    await tester.pumpAndSettle();
    expect(fake.resumed, ['r-1']);
    expect(fake.raisedCaps, ['r-1']);
    // review F5: the raise names the cap and the stop it was shown (its stage count)
    expect(fake.raiseConfirms, [(cap: 'cap:steps', stageRows: 0)]);
  });

  testWidgets('B3 a rejected spec restarts without raising a cap', (tester) async {
    final fake = await pumpRun(tester, stoppedView(reason: 'spec-rejected', stage: 'approve_spec'));
    await tester.tap(byKey('run-restart'));
    await tester.pumpAndSettle();
    expect(byKey('raise-cap'), findsNothing);
    expect(tester.widget<Text>(byKey('restart-words')).data, contains('opens the spec again'));
    await tester.tap(byKey('confirm-restart'));
    await tester.pumpAndSettle();
    expect(fake.resumed, ['r-1']);
    expect(fake.raisedCaps, isEmpty);
  });

  testWidgets('B3 Delete on the run page asks, discards and goes back', (tester) async {
    final fake = await pumpRun(tester, stoppedView(), pushed: true);
    await tester.tap(byKey('run-delete'));
    await tester.pumpAndSettle();
    expect(find.text('Delete this run?'), findsOneWidget);
    await tester.tap(byKey('confirm-delete'));
    await tester.pumpAndSettle();
    expect(fake.discarded, ['r-1']);
    expect(byKey('run-unblock'), findsNothing);
    expect(byKey('open'), findsOneWidget, reason: 'back where it was opened from');
  });

  testWidgets('B3 a waiting or delivered run has no such card', (tester) async {
    await pumpRun(tester, RunView(summary: summary('r-1', status: 'delivered', stage: 'deliver'), stages: const []));
    expect(byKey('run-unblock'), findsNothing);
  });
}
