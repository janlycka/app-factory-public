// M57 P1-P3 (docs/milestones/M57.criteria.md, Jan, 14 December): an app's page as a run's
// view. P1: one window, a glass pane on the left with the back arrow and the app's name,
// the Details / Runs switcher and every interactive element of the page; the single white
// sheet on the right. P2: Details shows the title, the icon, the description and up to a
// few screenshots (none: no gallery). P3: Runs is the Runs tab's sortable table; a row
// opens the run. Measured as in the app: 1854 × 1168, Linux, AppTheme.light, the shell.
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/icon_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_icon.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/ribbon.dart' show FactoryRail;
import 'package:app_factory_desktop/ui/run_view.dart' show RunViewScreen;
import 'package:app_factory_desktop/ui/runs_screen.dart' show RunsTable;
import 'package:app_factory_desktop/ui/segmented_pill.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show tinyPng;
import 'm48_runs_test.dart' show expectOneWindow;
import 'm52_tables_test.dart' show pumpAt, tapKey;

const overview = SpecOverview(
  summary: 'Shows how fast you go, in big digits, and keeps your top speed.',
  nodes: [
    OverviewNode(id: 'open', label: 'Open the app', kind: OverviewKind.screen),
    OverviewNode(id: 'speed', label: 'See the speed', kind: OverviewKind.screen),
  ],
  edges: [OverviewEdge(from: 'open', to: 'speed')],
  happyPath: ['open', 'speed'],
);

final redShot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC',
);
final greenShot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNg+M8AAAICAQB7CYF4AAAAAElFTkSuQmCC',
);
final blueShot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYPgPAAEDAQAIicLsAAAAAElFTkSuQmCC',
);

FakeEngineClient speedometer({bool shots = true}) {
  final fake = FakeEngineClient()
    ..icons['r-2'] = tinyPng
    ..appList = [appSummary('a-0', title: 'Speedometer', runs: 3, iconRun: 'r-2')];
  fake.appViews['a-0'] = appView(
    'a-0',
    title: 'Speedometer',
    iconRun: 'r-2',
    target: 'flutter-android',
    deliveredRun: 'r-2',
    overview: overview,
    run: const AppRun.phone('r-2'),
    outstanding: [item('approve_result', appId: 'a-0', runId: 'r-3')],
    runs: [
      summary(
        'r-1',
        status: 'stopped',
        appId: 'a-0',
        idea: 'original speedometer prototype',
        cost: 0.3,
        createdAt: DateTime.utc(2026, 12, 10, 9),
      ),
      summary(
        'r-2',
        status: 'delivered',
        appId: 'a-0',
        idea: 'a speedometer',
        cost: 0.5,
        createdAt: DateTime.utc(2026, 12, 11, 9),
      ),
      summary(
        'r-3',
        status: 'waiting',
        appId: 'a-0',
        kind: 'feature',
        request: 'top speed',
        cost: 0.1,
        createdAt: DateTime.utc(2026, 12, 12, 9),
      ),
    ],
  );
  for (final run in fake.appViews['a-0']!.runs) {
    fake.views[run.runId] = RunView(summary: run, stages: const []);
  }
  if (shots) {
    fake.screenshots['r-2/1'] = redShot;
    fake.screenshots['r-2/3'] = greenShot;
    fake.screenshots['r-1/0'] = blueShot;
  }
  return fake;
}

Future<void> openApp(WidgetTester tester, FakeEngineClient fake) async {
  await pumpAt(tester, fake, 'nav-apps');
  await tapKey(tester, 'app-a-0');
}

final pane = find.byKey(const Key('app-pane'));
final sheet = find.byKey(const Key('app-sheet'));
Finder inPane(String k) => find.descendant(of: pane, matching: find.byKey(Key(k)));
Finder inSheet(String k) => find.descendant(of: sheet, matching: find.byKey(Key(k)));

Uint8List shotAt(WidgetTester tester, int index) =>
    (tester.widget<Image>(inSheet('app-screenshot-$index')).image as MemoryImage).bytes;

AppView checkingApp({required bool finished}) => appView(
  'a-0',
  title: 'Speedometer',
  state: 'building',
  runs: [
    RunSummary(
      runId: 'r-3',
      createdAt: DateTime.utc(2026, 12, 12, 9),
      updatedAt: DateTime.utc(2026, 12, 12, 9, finished ? 2 : 1),
      status: 'running',
      currentStage: finished ? 'review' : 'checks',
      cost: const Cost(0, 0),
    ),
  ],
);

class DelayedScreenshotClient extends FakeEngineClient {
  final firstShot = Completer<Uint8List?>();
  bool _requestedFirst = false;

  @override
  Future<Uint8List?> screenshot(String runId, int round) {
    if (runId == 'r-3' && round == 1 && !_requestedFirst) {
      _requestedFirst = true;
      return firstShot.future;
    }
    return super.screenshot(runId, round);
  }
}

FakeEngineClient withoutIcon() {
  final fake = speedometer(shots: false);
  fake.appList = [appSummary('a-0', title: 'Speedometer')];
  fake.appViews['a-0'] = appView(
    'a-0',
    title: 'Speedometer',
    target: 'flutter-android',
    deliveredRun: 'r-2',
    run: const AppRun.phone('r-2'),
    runs: [summary('r-2', status: 'delivered', appId: 'a-0')],
  );
  fake.icons.clear();
  return fake;
}

void main() {
  setUp(resetSeq);

  testWidgets('P1 one window under the title bar: the glass pane and the single white sheet', (tester) async {
    await openApp(tester, speedometer());
    expect(find.byType(AppViewScreen), findsOneWidget);
    expectOneWindow(tester, pane, sheet);
    expect(tester.getRect(find.byType(GlassWindow)).top, tester.getRect(find.byType(FactoryTitleBar)).bottom);
    expect(find.byType(MilkyPanel), findsOneWidget, reason: 'one white sheet');
    expect(tester.takeException(), isNull);
  });

  testWidgets('P1 the pane: back arrow and name, the switch, every action of the page', (tester) async {
    await openApp(tester, speedometer());
    expect(inPane('ribbon-back'), findsOneWidget);
    expect(tester.widget<Text>(inPane('ribbon-title')).data, 'Speedometer');
    final pill = inPane('app-switch');
    expect(pill, findsOneWidget);
    final w = tester.widget<SegmentedPill<AppPaneView>>(pill);
    expect(w.onGlass, isTrue);
    expect([for (final s in w.segments) s.label], ['Details', 'Runs']);
    for (final k in ['app-state', 'app-todo-approve_result:r-3', 'feature', 'fix', 'pitch', 'run', 'install-phone']) {
      expect(inPane(k), findsOneWidget, reason: k);
      expect(inSheet(k), findsNothing, reason: '$k is not on the sheet');
    }
    // The pane's header is the page's: no ribbon title above the window.
    expect(find.byKey(const Key('ribbon-title')), findsOneWidget);
    await tapKey(tester, 'ribbon-back');
    expect(find.byType(AppViewScreen), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('P2 Details: the title, the icon, the description, the facts and the screenshots', (tester) async {
    final fake = speedometer();
    await openApp(tester, fake);
    expect(tester.widget<SegmentedPill<AppPaneView>>(inPane('app-switch')).selected, AppPaneView.details);
    expect(tester.widget<Text>(inSheet('app-title')).data, 'Speedometer');
    expect(find.descendant(of: sheet, matching: find.byType(AppIcon)), findsOneWidget);
    expect(inSheet('app-icon-image'), findsOneWidget);
    expect(tester.widget<Text>(inSheet('app-description')).data, overview.summary);
    expect(inSheet('app-target'), findsOneWidget);
    // One screenshot per run, the latest round, newest run first; none for r-3.
    expect(inSheet('app-screenshots'), findsOneWidget);
    expect(shotAt(tester, 0), orderedEquals(greenShot));
    expect(shotAt(tester, 1), orderedEquals(blueShot));
    expect(inSheet('app-screenshot-2'), findsNothing);
    expect(fake.screenshotCalls, contains(('r-2', 3)));
    expect(tester.takeException(), isNull);
  });

  testWidgets('F5 checks refresh the gallery for the same run', (tester) async {
    final fake = speedometer(shots: false)..appViews['a-0'] = checkingApp(finished: false);
    await openApp(tester, fake);
    expect(inSheet('app-screenshots'), findsNothing);

    fake
      ..appViews['a-0'] = checkingApp(finished: true)
      ..screenshots['r-3/1'] = greenShot;
    fake.eventsController.add(EngineEvent(
      seq: 1,
      runId: 'r-3',
      at: DateTime.utc(2026, 12, 12, 9, 2),
      type: 'stage_finished',
      stage: 'checks',
      data: const {'round': 1},
    ));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(inSheet('app-screenshot-0'), findsOneWidget);
    expect(shotAt(tester, 0), orderedEquals(greenShot));
  });

  testWidgets('F5 Refresh retries a failed screenshot read', (tester) async {
    final fake = speedometer()..screenshotError = Exception('read failed');
    await openApp(tester, fake);
    expect(inSheet('app-screenshots'), findsNothing);

    fake.screenshotError = null;
    await tapKey(tester, 'ribbon-refresh');
    expect(inSheet('app-screenshot-0'), findsOneWidget);
    expect(shotAt(tester, 0), orderedEquals(greenShot));
  });

  testWidgets('F5 a slow older load cannot replace a refreshed screenshot', (tester) async {
    final fake = DelayedScreenshotClient()
      ..appList = [appSummary('a-0', title: 'Speedometer')]
      ..appViews['a-0'] = checkingApp(finished: true);
    await openApp(tester, fake);
    expect(inSheet('app-screenshots'), findsNothing);

    fake.screenshots['r-3/1'] = greenShot;
    await tapKey(tester, 'ribbon-refresh');
    expect(inSheet('app-screenshot-0'), findsOneWidget);
    expect(shotAt(tester, 0), orderedEquals(greenShot));

    fake.firstShot.complete(redShot);
    await tester.pumpAndSettle();
    expect(shotAt(tester, 0), orderedEquals(greenShot));
  });

  testWidgets('P2 no screenshot: no gallery; no overview: a line says why', (tester) async {
    final fake = speedometer(shots: false);
    fake.appViews['a-0'] = appView('a-0', title: 'Speedometer');
    await openApp(tester, fake);
    expect(inSheet('app-screenshots'), findsNothing);
    expect(find.text('Screenshots'), findsNothing);
    expect(inSheet('app-no-description'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('P3 Runs: the Runs tab table, sortable; a row opens the run', (tester) async {
    await openApp(tester, speedometer());
    await tapKey(tester, 'show-runs');
    expect(find.descendant(of: sheet, matching: find.byType(RunsTable)), findsOneWidget);
    expect(inSheet('app-title'), findsNothing, reason: 'Details is hidden');
    for (final h in ['Run', 'State', 'Stage', 'Started', 'Last change', 'Cost']) {
      expect(
        find.descendant(of: inSheet('runs-headings'), matching: find.text(h)),
        findsOneWidget,
        reason: h,
      );
    }
    double top(String id) => tester.getRect(inSheet('app-run-$id')).top;
    expect(top('r-3') < top('r-2') && top('r-2') < top('r-1'), isTrue, reason: 'newest first');
    await tapKey(tester, 'runs-sort-cost');
    expect(top('r-2') < top('r-1') && top('r-1') < top('r-3'), isTrue, reason: 'largest cost first');
    await tapKey(tester, 'runs-sort-cost');
    expect(top('r-3') < top('r-1'), isTrue, reason: 'a second click reverses');
    await tapKey(tester, 'app-run-r-1');
    expect(tester.widget<RunViewScreen>(find.byType(RunViewScreen)).runId, 'r-1');
    expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, 'original speedometer prototype');
    expect(tester.takeException(), isNull);
  });

  testWidgets('F4 Details fits a delivered phone icon at 640 px beside the rail', (tester) async {
    await pumpAt(tester, speedometer(), 'nav-apps');
    tester.view.physicalSize = const Size(640, 900);
    await tester.pumpAndSettle();
    await tapKey(tester, 'app-a-0');
    expect(find.byType(FactoryRail), findsOneWidget);
    expect(tester.takeException(), isNull);
    expect(inSheet('app-icon-image'), findsOneWidget);
    expect(
      tester.getRect(inSheet('app-title')).top,
      greaterThanOrEqualTo(tester.getRect(inSheet('app-icon-image')).bottom),
    );
  });

  testWidgets('F4 Runs scrolls to the cost heading at 640 px beside the rail', (tester) async {
    await openApp(tester, speedometer());
    await tapKey(tester, 'show-runs');
    tester.view.physicalSize = const Size(640, 900);
    await tester.pumpAndSettle();
    expect(find.byType(FactoryRail), findsOneWidget);
    expect(tester.takeException(), isNull);
    final cost = inSheet('runs-sort-cost');
    expect(cost.hitTestable(), findsNothing);
    await tester.drag(inSheet('app-runs-table'), const Offset(-900, 0));
    await tester.pumpAndSettle();
    expect(cost.hitTestable(), findsOneWidget);
    await tapKey(tester, 'runs-sort-cost');
    expect(find.descendant(of: cost, matching: inSheet('runs-sort-arrow-down')), findsOneWidget);
  });

  testWidgets('P4 a delivered phone app without an icon offers Make an icon: the follow-up, written, not sent', (
    tester,
  ) async {
    final fake = withoutIcon()
      ..iconModelsValue = const IconModels(
        models: [ImageModel('local-image')], model: 'local-image', fromEnv: true, answered: false,
      );
    await openApp(tester, fake);
    expect(inPane('make-icon'), findsOneWidget);
    await tapKey(tester, 'make-icon');
    final page = tester.widget<FollowUpPage>(find.byType(FollowUpPage));
    expect(page.kind, 'feature');
    expect(page.initialText, makeIconRequest);
    expect(find.text(makeIconRequest), findsOneWidget, reason: 'the request is written in the field');
    expect(fake.followUps, isEmpty, reason: 'nothing starts until Send');
    expect(fake.iconModelsCalls, 1);
    expect(tester.widget<FilledButton>(find.byKey(const Key('send'))).onPressed, isNotNull);
    await tapKey(tester, 'send');
    expect(fake.followUps.single.request, makeIconRequest);
    expect(tester.takeException(), isNull);
  });

  testWidgets('F2 Make an icon blocks Send and shows the engine reason without an image model', (tester) async {
    const reason = 'This server only offers text models.';
    final fake = withoutIcon()..iconModelsValue = const IconModels(models: [], line: reason);
    await openApp(tester, fake);
    await tapKey(tester, 'make-icon');
    expect(tester.widget<FilledButton>(find.byKey(const Key('send'))).onPressed, isNull);
    expect(find.text(reason), findsOneWidget);
    expect(fake.followUps, isEmpty);
  });

  testWidgets('F3 a stopped follow-up cannot supply the delivered icon or hide Make an icon', (tester) async {
    final fake = withoutIcon()..icons['r-3'] = tinyPng;
    fake.appViews['a-0'] = appView(
      'a-0',
      title: 'Speedometer',
      target: 'flutter-android',
      deliveredRun: 'r-2',
      run: const AppRun.phone('r-2'),
      iconRun: 'r-3', // An older engine can still point to the stopped run's artifact.
      runs: [
        summary('r-3', status: 'stopped', appId: 'a-0', kind: 'feature'),
        summary('r-2', status: 'delivered', appId: 'a-0'),
      ],
    );
    await openApp(tester, fake);
    expect(inSheet('app-icon-image'), findsNothing);
    expect(inPane('make-icon'), findsOneWidget);
  });

  testWidgets('P4 no Make an icon with an icon, before delivery, or for a web app', (tester) async {
    await openApp(tester, speedometer());
    expect(find.byKey(const Key('make-icon')), findsNothing, reason: 'it has an icon');
    for (final view in [
      appView(
        'a-0',
        title: 'Speedometer',
        state: 'building',
        target: 'flutter-android',
        run: const AppRun.phone('r-2'),
      ),
      appView('a-0', title: 'Speedometer', target: 'web-small'),
    ]) {
      final fake = speedometer(shots: false);
      fake.appViews['a-0'] = view;
      await openApp(tester, fake);
      expect(find.byKey(const Key('make-icon')), findsNothing, reason: view.state);
    }
  });
}
