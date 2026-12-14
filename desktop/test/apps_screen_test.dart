// M7 D1 (ADR-013 section 3): Apps is the first rail entry and the start screen, with the
// connection button and connection errors; one row per app, newest first, with title,
// state, number of runs, "N waiting" and the last run's cost; "Add idea" starts a run from
// the typed text; a row opens the app page; an `app_changed` event or a run event reloads.
import 'dart:async';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/composer_kit.dart' show GlassCircleButton;
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'm53_new_idea_test.dart' show tapShape, waitingView;
import 'full_app.dart';

Future<FakeEngineClient> pumpApps(WidgetTester tester, FakeEngineClient fake) async {
  // M26 P3: one column of cards at this width, so "newest first" reads top to bottom.
  tester.view.physicalSize = const Size(1000, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: AppsScreen(client: fake)));
  await tester.pumpAndSettle();
  return fake;
}

String rowText(WidgetTester tester, String appId) => tester
    .widgetList<Text>(find.descendant(of: find.byKey(Key('app-$appId')), matching: find.byType(Text)))
    .map((t) => t.data)
    .join(' ');

FakeEngineClient threeApps() => FakeEngineClient()
  ..appList = [
    appSummary('a-old', title: 'Old notes', state: 'stopped', runs: 1, cost: 0.05,
        updatedAt: DateTime.utc(2026, 12, 3)),
    appSummary('a-new', title: 'Todo', state: 'delivered', runs: 3, waiting: 2, cost: 0.12,
        updatedAt: DateTime.utc(2026, 12, 5)),
    appSummary('a-mid', title: 'Timer', state: 'building', runs: 1, cost: 0, unknown: 1,
        updatedAt: DateTime.utc(2026, 12, 4)),
  ];

void main() {
  setUp(resetSeq);

  testWidgets('Apps is the first rail entry and the start screen; the connection is in Settings',
      (tester) async {
    await pumpFullApp(tester, threeApps(), d7.settings);
    await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
    await tester.pumpAndSettle();
    expect(find.byType(AppsScreen), findsOneWidget);
    expect(find.byType(RunsScreen), findsNothing);
    // M26: the connection settings moved from a ribbon button on Apps and Runs into
    // Settings' Connection section (m26_settings_test checks that it works).
    expect(find.byKey(const Key('settings')), findsNothing, reason: 'no connection button on Apps');
    final rail = tester.widget<FactoryRail>(find.byType(FactoryRail));
    // M23 S2: Dashboard and New idea come first now (m23_shell_test checks the order);
    // Apps is still followed by Runs.
    final labels = [for (final d in rail.destinations) (d.label as Text).data];
    expect(labels[labels.indexOf('Apps') + 1], 'Runs');
    d7.expectPlainWords(tester, 'Apps');

    await tester.tap(find.byKey(const Key('nav-runs')));
    await tester.pumpAndSettle();
    expect(find.byType(RunsScreen), findsOneWidget);
    expect(find.byKey(const Key('settings')), findsNothing, reason: 'nor on Runs');

    await tester.tap(find.byKey(const Key('nav-settings')));
    await tester.pumpAndSettle();
    // M63: behind the Engine connection drawer.
    await tester.tap(find.byKey(const Key('settings-drawer-connection')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('connection-section')), findsOneWidget,
        reason: 'connection settings in Settings');
  });

  testWidgets('a connection error shows on the Apps screen', (tester) async {
    await pumpApps(tester, FakeEngineClient()..appsError = const EngineUnreachable('http://127.0.0.1:8765'));
    expect(find.byKey(const Key('error')), findsOneWidget);
    expect(find.textContaining('Cannot reach the engine'), findsOneWidget);
  });

  testWidgets('an error from the live events shows too', (tester) async {
    final fake = await pumpApps(tester, threeApps());
    fake.eventsController.addError(const EngineAuthError());
    await tester.pump();
    await tester.pump();
    expect(find.textContaining('refused the token'), findsOneWidget);
  });

  // M52 A2: the card is the Dashboard's Recent apps row: title, state, runs and the things
  // to do; no "N waiting" and no last cost any more (the app's page has them).
  testWidgets('one card per app, newest first: title, state, runs',
      (tester) async {
    await pumpApps(tester, threeApps());
    final tops = [
      for (final id in ['a-new', 'a-mid', 'a-old']) tester.getTopLeft(find.byKey(Key('app-$id'))).dy,
    ];
    expect(tops[0] < tops[1] && tops[1] < tops[2], isTrue, reason: 'newest updated first');

    final todo = rowText(tester, 'a-new');
    expect(todo, contains('Todo'));
    expect(todo, contains('delivered'));
    expect(todo, contains('3 runs'));
    expect(todo, isNot(contains(r'$0.12')));

    final timer = rowText(tester, 'a-mid');
    expect(timer, contains('building'));
    expect(timer, contains('1 run'));
    expect(timer, isNot(contains('waiting')), reason: 'no "0 waiting"');
    expect(timer, isNot(contains('to do')), reason: 'no "0 things to do"');
    expect(rowText(tester, 'a-old'), contains('stopped'));
  });

  testWidgets('"Add idea" starts a run with the typed text and opens it', (tester) async {
    final fake = await pumpApps(tester, FakeEngineClient());
    expect(find.textContaining('No apps yet'), findsOneWidget);
    // M23 S5: the field moved to the New idea page; M33: opened here on top, as the rail
    // would, since Apps has no button for it any more. M53: Shape starts the run, Send
    // approves its spec and opens it.
    unawaited(Navigator.of(tester.element(find.byType(AppsScreen)))
        .push(MaterialPageRoute<void>(builder: (_) => NewIdeaScreen(client: fake))));
    await tester.pumpAndSettle();
    final shape = find.byKey(NewIdeaScreen.shapeKey);
    expect(tester.widget<GlassCircleButton>(shape).onPressed, isNull, reason: 'nothing typed yet');

    final field = tester.widget<TextField>(find.byKey(const Key('idea-text')));
    expect(field.maxLines, isNot(1), reason: 'a multi-line field');
    await tester.enterText(find.byKey(const Key('idea-text')), 'a todo app\nwith due dates');
    await tester.pump();
    await tapShape(tester);
    expect(fake.started, ['a todo app\nwith due dates']);
    final runId = fake.runList.first.runId;
    fake.views[runId] = waitingView(runId);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(NewIdeaScreen.sendKey));
    await tester.pumpAndSettle();
    expect(find.byType(RunViewScreen), findsOneWidget);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('idea-text'))).controller!.text, isEmpty);
    // M33: Apps no longer opens the New idea page itself, so it no longer reloads when that
    // page closes; in the shell the Apps tab is built afresh when chosen, and an
    // `app_changed` event reloads it (the next test).
  });

  testWidgets('an app_changed event or a run event reloads the list', (tester) async {
    final fake = await pumpApps(tester, threeApps());
    fake.appList = [...fake.appList, appSummary('a-phone', title: 'From phone')];
    fake.eventsController.add(ev('app_changed', runId: 'apps', data: {'app_id': 'a-phone'}));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-a-phone')), findsOneWidget);

    fake.appList = [appSummary('a-new', title: 'Todo', state: 'building', runs: 4)];
    fake.eventsController.add(ev('run_started', runId: 'r-9'));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-a-phone')), findsNothing);
    expect(rowText(tester, 'a-new'), contains('4 runs'));
  });

  testWidgets('tapping a row opens the app page', (tester) async {
    final fake = threeApps();
    fake.appViews['a-new'] = appView('a-new');
    await pumpApps(tester, fake);
    await tester.tap(find.byKey(const Key('app-a-new')));
    await tester.pumpAndSettle();
    expect(find.byType(AppViewScreen), findsOneWidget);
    expect(fake.appCalls, contains('a-new'));
  });
}
