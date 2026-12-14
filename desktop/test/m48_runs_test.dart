// M48 (docs/milestones/M48.criteria.md, Jan, 13 December): Runs as one window (the glass
// pane left, the white sheet right, one shadow, 0 px between) right under the title bar;
// the runs as a table ordered by any column; no "New run"; an opened run as the same window
// with a narrower pane, its back arrow and "title > run" at the pane's top and Details above
// What happened; the rail's tabs at the white cards' radius, its glass edged only on the right.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/app_thumb.dart';
import 'package:app_factory_desktop/ui/card_grid.dart' show GlassCard;
import 'package:app_factory_desktop/ui/dates.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help_texts.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart' show PitchPresentScreen;
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/usage_chart.dart' show UsageSection;
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm29_run_page_test.dart' as m29 show pumpRun;
import 'm44_milky_everywhere_test.dart' as m44 show pumpTabs;
import 'm23_helpers.dart' as h23 show everyKind;

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart' as m23;
import 'm34_board_test.dart' show board;
import 'm41_run_view_test.dart' show pumpRun;

const size = Size(1920, 1200);

RunSummary run(
  String id, {
  required String status,
  required String title,
  required DateTime started,
  required DateTime changed,
  Cost cost = const Cost(0.12, 0),
  String? stage,
  String? appId,
}) => RunSummary(
  runId: id,
  createdAt: started,
  updatedAt: changed,
  status: status,
  currentStage: stage,
  cost: cost,
  appId: appId,
  idea: title,
);

/// Six runs in different states, stages, dates and costs (one unknown, one partly unknown).
List<RunSummary> sixRuns() => [
  run(
    'r-a',
    status: 'running',
    title: 'kitchen timer',
    stage: 'build',
    appId: 'a-1',
    started: DateTime(2026, 12, 11, 14, 5),
    changed: DateTime(2026, 12, 13, 9, 0),
    cost: const Cost(0.40, 0),
  ),
  run(
    'r-b',
    status: 'waiting',
    title: 'dark mode',
    stage: 'approve_spec',
    started: DateTime(2026, 12, 12, 9, 30),
    changed: DateTime(2026, 12, 12, 10, 0),
    cost: const Cost(0, 2),
  ),
  run(
    'r-c',
    status: 'delivered',
    title: 'shopping list',
    stage: 'deliver',
    started: DateTime(2026, 1, 2, 3, 4),
    changed: DateTime(2026, 12, 1, 8, 0),
    cost: const Cost(1.25, 0),
  ),
  run(
    'r-d',
    status: 'stopped',
    title: 'all timetables',
    stage: 'checks',
    started: DateTime(2025, 12, 31, 23, 59),
    changed: DateTime(2026, 1, 1, 0, 30),
    cost: const Cost(0.05, 1),
  ),
  run(
    'r-e',
    status: 'interrupted',
    title: 'plant watering',
    stage: 'plan',
    started: DateTime(2026, 12, 13, 7, 0),
    changed: DateTime(2026, 12, 13, 7, 30),
    cost: const Cost(0.02, 0),
  ),
  run(
    'r-f',
    status: 'delivered',
    title: 'budget sheet',
    stage: 'deliver',
    started: DateTime(2026, 6, 6, 6, 6),
    changed: DateTime(2026, 6, 7, 6, 6),
    cost: const Cost(0.90, 0),
  ),
];

FakeEngineClient sixFake() {
  final runs = sixRuns();
  return FakeEngineClient(
    runList: runs,
    views: {for (final r in runs) r.runId: RunView(summary: r, stages: const [])},
  );
}

Future<void> pumpShell(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
      home: ViewLevel(
        level: DesktopView.full,
        child: HomeShell(client: fake),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> openRuns(WidgetTester tester, FakeEngineClient fake) async {
  await pumpShell(tester, fake);
  await tester.tap(find.byKey(const Key('nav-runs')));
  await tester.pumpAndSettle();
}

/// The run ids in the table, top to bottom.
List<String> rowOrder(WidgetTester tester) {
  final rows = [
    for (final e in find.byWidgetPredicate((w) => w is InkWell && '${w.key}'.startsWith("[<'run-")).evaluate())
      ((e.widget.key! as ValueKey<String>).value.substring(4), tester.getRect(find.byWidget(e.widget)).top),
  ]..sort((a, b) => a.$2.compareTo(b.$2));
  return [for (final r in rows) r.$1];
}

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

/// W1, V1: [pane] and [sheet] form one window: adjacent at 0 px, as tall, the pane's left
/// corners and the sheet's right ones rounded, no shadow of their own, one round the whole.
void expectOneWindow(WidgetTester tester, Finder pane, Finder sheet) {
  final p = tester.getRect(pane), s = tester.getRect(sheet);
  expect(p.right, s.left, reason: '0 px between the pane and the sheet');
  expect(p.top, s.top);
  expect(p.bottom, s.bottom);
  final glass = tester.widget<GlassPanel>(pane);
  expect(glass.borderRadius, GlassWindow.paneCorners);
  expect(glass.borderRadius.topRight, Radius.zero, reason: 'inner corners square');
  expect(glass.outerShadow.color.a, 0, reason: 'no shadow of its own');
  final milk = tester.widget<MilkyPanel>(sheet);
  expect(milk.borderRadius, GlassWindow.sheetCorners);
  expect(milk.borderRadius.topLeft, Radius.zero, reason: 'inner corners square');
  expect(milk.shadowed, isFalse);
  final window = find.ancestor(of: pane, matching: find.byType(GlassWindow));
  expect(window, findsOneWidget);
  expect(find.ancestor(of: sheet, matching: find.byType(GlassWindow)), findsOneWidget);
  // One shadow: the window's own, round the outer rounded corners.
  final shadows = [
    for (final c in tester.widgetList<CustomPaint>(find.descendant(of: window, matching: find.byType(CustomPaint))))
      if (c.painter case final OuterShadowPainter o when o.shadow.color.a > 0) o,
  ];
  expect(shadows, hasLength(1));
  expect(shadows.single.borderRadius, GlassWindow.outer);
  expect(tester.getRect(window).left, p.left);
  expect(tester.getRect(window).right, s.right);
}

void main() {
  setUp(resetSeq);

  group('Runs', () {
    final panel = find.byKey(const Key('runs-panel'));
    final sheet = find.byKey(const Key('page-sheet'));

    testWidgets('W1 the glass pane and the white sheet are one window', (tester) async {
      await openRuns(tester, sixFake()..ideasValue = ideasStatus());
      expectOneWindow(tester, panel, sheet);
      // The pane holds the search and the phone ideas' line.
      expect(find.descendant(of: panel, matching: find.byKey(const Key('search'))), findsOneWidget);
      expect(find.descendant(of: panel, matching: find.byKey(const Key('ideas-line'))), findsOneWidget);
    });

    testWidgets("W2 the window's top is the title bar's bottom; the side and bottom margins stay", (tester) async {
      await openRuns(tester, sixFake());
      final bar = tester.getRect(find.byType(FactoryTitleBar));
      final window = tester.getRect(find.byType(GlassWindow));
      expect(window.top, bar.bottom);
      final main = tester.getRect(find.byKey(const Key('main-view')));
      expect(window.left - main.left, PageSheet.margin);
      expect(main.right - window.right, PageSheet.margin);
      expect(main.bottom - window.bottom, PageSheet.margin);
    });

    testWidgets('N1 no "New run": no button, no dialog; the empty text points to New idea', (tester) async {
      await openRuns(tester, FakeEngineClient());
      expect(find.byKey(const Key('new-run')), findsNothing);
      expect(find.byType(FloatingActionButton), findsNothing);
      expect(find.textContaining('New run'), findsNothing);
      final empty = tester.widget<Text>(find.byKey(const Key('no-runs')));
      expect(empty.data, contains('New idea'));
      expect(empty.data, isNot(contains('New run')));
    });

    test('N1 no help text names "New run"', () {
      for (final topic in HelpTopic.values) {
        final h = helpText(topic);
        expect('${h.title} ${h.body} ${h.example ?? ''}', isNot(contains('New run')), reason: '$topic');
      }
    });

    testWidgets('T1 a table, one row per run, with its columns', (tester) async {
      final fake = sixFake();
      await openRuns(tester, fake);
      expect(find.byKey(const Key('runs-table')), findsOneWidget);
      expect(find.byType(GlassCard), findsNothing, reason: 'no cards');
      expect(rowOrder(tester), hasLength(6));
      for (final (i, c) in RunColumn.values.indexed) {
        expect(find.byKey(Key('runs-sort-${c.name}')), findsOneWidget);
        expect(['Run', 'State', 'Stage', 'Started', 'Last change', 'Cost'][i], c.heading);
      }
      for (final r in fake.runList) {
        final row = find.byKey(Key('run-${r.runId}'));
        Finder inRow(Finder f) => find.descendant(of: row, matching: f);
        String text(String key) => tester.widget<Text>(inRow(find.byKey(Key('$key-${r.runId}')))).data!;
        expect(inRow(find.byType(AppThumb)), findsOneWidget, reason: "its app's icon");
        expect(text('run-title'), r.idea);
        final dot = tester.widget<StateDot>(inRow(find.byType(StateDot)));
        expect(dot.color, PearlCard.dotColor(runColor(r.status).stripe));
        expect(text('run-state'), statusWords(r.status));
        expect(text('run-stage'), stageWords(r.currentStage));
        expect(text('run-date'), shortDate(r.createdAt));
        expect(text('run-updated'), shortDate(r.updatedAt));
        expect(text('run-cost'), r.cost.label);
      }
      expect(tester.widget<Text>(find.byKey(const Key('run-cost-r-b'))).data, 'unknown');
      expect(tester.widget<Text>(find.byKey(const Key('run-cost-r-d'))).data, r'$0.05 + unknown');
      expect(tester.widget<Text>(find.byKey(const Key('run-cost-r-c'))).data, r'$1.25');
      // Never 0 for an unknown cost.
      expect(find.text(r'$0.00'), findsNothing);
    });

    testWidgets('T2 at first by Started, newest first, with an arrow', (tester) async {
      await openRuns(tester, sixFake());
      expect(rowOrder(tester), ['r-e', 'r-b', 'r-a', 'r-f', 'r-c', 'r-d']);
      expect(
        find.descendant(of: find.byKey(const Key('runs-sort-started')), matching: find.byIcon(Icons.arrow_downward)),
        findsOneWidget,
      );
      expect(find.byIcon(Icons.arrow_upward), findsNothing);
    });

    testWidgets('T2 a heading orders by its column; a second click reverses it', (tester) async {
      await openRuns(tester, sixFake());
      await tapKey(tester, 'runs-sort-run');
      expect(rowOrder(tester), ['r-d', 'r-f', 'r-b', 'r-a', 'r-e', 'r-c'], reason: 'A to Z');
      expect(
        find.descendant(of: find.byKey(const Key('runs-sort-run')), matching: find.byIcon(Icons.arrow_upward)),
        findsOneWidget,
      );
      expect(
        find.descendant(of: find.byKey(const Key('runs-sort-started')), matching: find.byType(Icon)),
        findsNothing,
        reason: 'one arrow, on the column ordered by',
      );
      await tapKey(tester, 'runs-sort-run');
      expect(rowOrder(tester), ['r-c', 'r-e', 'r-a', 'r-b', 'r-f', 'r-d'], reason: 'Z to A');
      expect(
        find.descendant(of: find.byKey(const Key('runs-sort-run')), matching: find.byIcon(Icons.arrow_downward)),
        findsOneWidget,
      );

      await tapKey(tester, 'runs-sort-cost');
      // Largest first; an unknown cost (whole, then partly) counts as the largest.
      expect(rowOrder(tester), ['r-d', 'r-b', 'r-c', 'r-f', 'r-a', 'r-e']);
      await tapKey(tester, 'runs-sort-cost');
      expect(rowOrder(tester), ['r-e', 'r-a', 'r-f', 'r-c', 'r-b', 'r-d']);

      await tapKey(tester, 'runs-sort-lastChange');
      expect(rowOrder(tester), ['r-a', 'r-e', 'r-b', 'r-c', 'r-f', 'r-d']);
      await tapKey(tester, 'runs-sort-lastChange');
      expect(rowOrder(tester), ['r-d', 'r-f', 'r-c', 'r-b', 'r-e', 'r-a']);

      await tapKey(tester, 'runs-sort-state');
      expect(rowOrder(tester).first, anyOf('r-c', 'r-f'), reason: 'delivered first, A to Z');
      await tapKey(tester, 'runs-sort-stage');
      expect(rowOrder(tester).first, 'r-b', reason: 'approve spec first, A to Z');
      await tapKey(tester, 'runs-sort-started');
      expect(rowOrder(tester), ['r-e', 'r-b', 'r-a', 'r-f', 'r-c', 'r-d']);
    });

    testWidgets('T2 the search still filters the rows, in the order chosen', (tester) async {
      await openRuns(tester, sixFake());
      await tapKey(tester, 'runs-sort-run');
      await tester.enterText(find.byKey(const Key('search')), 'deliv');
      await tester.pump(const Duration(milliseconds: 310));
      await tester.pumpAndSettle();
      expect(rowOrder(tester), ['r-f', 'r-c']);
      await tester.enterText(find.byKey(const Key('search')), 'nothing like it');
      await tester.pump(const Duration(milliseconds: 310));
      await tester.pumpAndSettle();
      expect(rowOrder(tester), isEmpty);
      expect(find.byKey(const Key('no-match')), findsOneWidget);
    });

    testWidgets("T3 a click on a row opens that run's view", (tester) async {
      await openRuns(tester, sixFake());
      await tapKey(tester, 'run-r-c');
      final view = tester.widget<RunViewScreen>(find.byType(RunViewScreen));
      expect(view.runId, 'r-c');
    });
  });

  group('A run', () {
    final pane = find.byKey(const Key('run-document'));
    final sheet = find.byKey(const Key('run-view-pane'));

    testWidgets('V1 one window; the pane 2/3 of its old width', (tester) async {
      await pumpRun(tester);
      expectOneWindow(tester, pane, sheet);
      // Before M48: the glass was the 560 px column less its 32 px left margin.
      const old = 560.0 - 32;
      expect(tester.getRect(pane).width, closeTo(old * 2 / 3, 0.01));
      expect(runPaneWidth(1920), closeTo(352, 0.01));
    });

    testWidgets('V2 the back arrow and "title > run" sit at the top of the glass pane; back goes back', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final fake = sixFake()
        ..appViews['a-1'] = const AppView(appId: 'a-1', title: 'Kitchen Timer', state: 'building', runs: []);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                key: const Key('go'),
                onPressed: () =>
                    Navigator.of(context).push(instantRoute<void>((_) => RunViewScreen(client: fake, runId: 'r-a'))),
                child: const Text('go'),
              ),
            ),
          ),
        ),
      );
      await tapKey(tester, 'go');
      expect(find.byKey(const Key('page-header')), findsNothing, reason: 'nothing above the window');
      for (final key in ['ribbon-back', 'run-title', 'ribbon-crumb', 'ribbon-crumb-sep']) {
        expect(
          find.descendant(of: pane, matching: find.byKey(Key(key))),
          findsOneWidget,
          reason: key,
        );
      }
      expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb'))).data, 'Kitchen Timer');
      // At the pane's top: above the status chip and everything else in it.
      final back = tester.getRect(find.byKey(const Key('ribbon-back')));
      // M54 T1: the header has two lines (app, "› run"); the arrow sits by their middle.
      expect(back.top - tester.getRect(pane).top, lessThan(32));
      expect(back.bottom, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('run-status-chip'))).top));
      await tapKey(tester, 'ribbon-back');
      expect(find.byType(RunViewScreen), findsNothing);
      expect(find.byKey(const Key('go')), findsOneWidget);
    });

    testWidgets("V3 the window's top is the title bar's bottom", (tester) async {
      await pumpRun(tester);
      final bar = tester.getRect(find.byType(FactoryTitleBar));
      expect(tester.getRect(find.byType(GlassWindow)).top, bar.bottom);
    });

    testWidgets('V4 Details (Stages, Trace) comes above What happened', (tester) async {
      await pumpRun(tester);
      double top(Finder f) => tester.getRect(f).top;
      final details = find.descendant(of: pane, matching: find.text('Details'));
      final happened = find.descendant(of: pane, matching: find.text('What happened (newest first)'));
      expect(top(details), lessThan(top(happened)));
      expect(top(find.byKey(const Key('show-stages'))), lessThan(top(happened)));
      expect(top(find.byKey(const Key('show-trace'))), lessThan(top(happened)));
      expect(top(find.byKey(const Key('what-happened'))), greaterThan(top(happened)));
    });

    testWidgets('V2 other pushed pages keep the header above their content', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              key: const Key('go'),
              onPressed: () => Navigator.of(
                context,
              ).push(instantRoute<void>((_) => const FactoryScaffold(title: 'Another page', body: SizedBox.expand()))),
              child: const Text('go'),
            ),
          ),
        ),
      );
      await tapKey(tester, 'go');
      expect(find.byKey(const Key('page-header')), findsOneWidget);
      expect(find.byKey(const Key('ribbon-back')), findsOneWidget);
    });
  });

  group('Rail', () {
    testWidgets("R1 the tabs round with the white cards' radius, taken from DocumentStyle.radius", (tester) async {
      expect(FactoryRail.radius, const Radius.circular(DocumentStyle.radius));
      expect(DocumentStyle.radius, 12);
      await openRuns(tester, sixFake());
      final tab = tester.widget<Material>(
        find.descendant(of: find.byKey(const Key('rail-tab-4')), matching: find.byType(Material)).first,
      );
      expect(
        (tab.shape! as RoundedRectangleBorder).borderRadius,
        const BorderRadius.horizontal(left: Radius.circular(DocumentStyle.radius)),
      );
      final clip = tester.widget<ClipPath>(
        find.descendant(of: find.byKey(const Key('rail')), matching: find.byType(ClipPath)).first,
      );
      expect((clip.clipper! as RailGlassClipper).radius, DocumentStyle.radius);
      final edge = tester.widget<CustomPaint>(find.byKey(const Key('rail-edge')));
      expect((edge.painter! as RailEdgePainter).radius, DocumentStyle.radius);
    });

    testWidgets("R2 the rail's glass is edged only on its right", (tester) async {
      await openRuns(tester, sixFake());
      final glass = find.descendant(of: find.byKey(const Key('rail')), matching: find.byType(GlassPanel));
      expect(tester.widget<GlassPanel>(glass).edge, GlassEdge.right);
      final box = tester.widget<DecoratedBox>(
        find
            .descendant(of: glass, matching: find.byType(DecoratedBox))
            .evaluate()
            .map((e) => find.byWidget(e.widget))
            .firstWhere((f) => (tester.widget<DecoratedBox>(f).decoration as BoxDecoration).border != null),
      );
      final border = (box.decoration as BoxDecoration).border! as Border;
      expect(border.top, BorderSide.none);
      expect(border.left, BorderSide.none);
      expect(border.bottom, BorderSide.none);
      expect(border.right.width, 1);
      expect(border.right.color, GlassColors.edge);
      // Every other glass keeps its edge all round.
      final other = tester.widget<GlassPanel>(find.byKey(const Key('runs-panel')));
      expect(other.edge, GlassEdge.all);
    });
  });

  group('Dashboard names', () {
    test('H1 "Is the factory getting better?" is "Trends": the heading and its help title', () {
      expect(UsageSection.heading, 'Trends');
      expect(helpText(HelpTopic.dashboardUsage).title, 'Trends');
      for (final t in HelpTopic.values) {
        expect(helpText(t).title, isNot('Is the factory getting better?'), reason: '$t');
      }
    });

    test('H2 "Live" is "Usage": the help titles; the live model mode keeps its name', () {
      expect(helpText(HelpTopic.dashboardLive).title, 'Usage');
      expect(helpText(HelpTopic.dashboardBoard).title, 'Usage');
      expect(helpText(HelpTopic.dashboardRunning).body, isNot(contains('as Live')));
      // The live model mode keeps its name.
      expect(helpText(HelpTopic.settingsMode).body, contains('Live makes real model calls'));
    });

    testWidgets('H2 the section heading on the Dashboard reads "Usage"', (tester) async {
      await m23.pumpShell(
        tester,
        FakeEngineClient()
          ..metricsValue = metrics
          ..boardValue = board(),
      );
      final section = find.byKey(const Key('board'));
      expect(find.descendant(of: section, matching: find.text('Usage')), findsOneWidget);
      expect(find.descendant(of: section, matching: find.text('Live')), findsNothing);
    });
  });

  testWidgets('K1 no BackdropFilter on Runs or in a run', (tester) async {
    await openRuns(tester, sixFake());
    expect(find.byType(BackdropFilter), findsNothing);
    await tapKey(tester, 'run-r-a');
    expect(find.byType(BackdropFilter), findsNothing);
  });

  testWidgets('S1 the run\'s status as calm rows under its chip', (tester) async {
    await m29.pumpRun(tester, status: 'stopped', stopReason: 'cap:steps');
    final chip = tester.getRect(find.byKey(const Key('run-status-chip')));
    final rows = ['status-cost', 'status-stopped'];
    var last = chip.bottom;
    for (final k in rows) {
      final r = tester.getRect(find.byKey(Key(k)));
      expect(r.top, greaterThanOrEqualTo(last), reason: '$k below what comes before it');
      last = r.bottom;
    }
    for (final label in ['Cost', 'Reason']) {
      final t = find.descendant(of: find.byKey(const Key('status')), matching: find.text(label));
      expect(t, findsOneWidget, reason: label);
      // M48 A2: a 16 px bullet, then the 64 px label.
      expect(tester.getSize(find.ancestor(of: t, matching: find.byType(SizedBox)).first).width, 64);
    }
    final texts = tester
        .widgetList<Text>(find.descendant(of: find.byKey(const Key('status')), matching: find.byType(Text)))
        .map((t) => t.data ?? '');
    expect(texts.where((t) => t.contains('·')), isEmpty);
  });

  testWidgets('A1 back arrow | app > run, a rule under it', (tester) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = sixFake()
      ..appViews['a-1'] = const AppView(appId: 'a-1', title: 'Kitchen Timer', state: 'building', runs: []);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              key: const Key('go'),
              onPressed: () =>
                  Navigator.of(context).push(instantRoute<void>((_) => RunViewScreen(client: fake, runId: 'r-a'))),
              child: const Text('go'),
            ),
          ),
        ),
      ),
    );
    await tapKey(tester, 'go');
    final back = tester.getRect(find.byKey(const Key('ribbon-back')));
    final sep = tester.getRect(find.byKey(const Key('run-header-sep')));
    final crumb = tester.getRect(find.byKey(const Key('ribbon-crumb')));
    final title = tester.getRect(find.byKey(const Key('run-title')));
    // M54 T1: a thin divider, the app on the first line, "› run" on the second.
    expect(sep.width, 1);
    expect(back.right, lessThanOrEqualTo(sep.left));
    expect(sep.right, lessThanOrEqualTo(crumb.left));
    expect(title.top, greaterThanOrEqualTo(crumb.bottom - 0.5));
    expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb'))).data, 'Kitchen Timer');
    expect(
      tester.widget<Text>(find.byKey(const Key('run-title'))).data,
      'Run r-a',
      reason: 'M59: "kitchen timer" only repeats the name of the app',
    );
    final rule = tester.getRect(find.byKey(const Key('run-header-rule')));
    expect(rule.top, greaterThanOrEqualTo(tester.getRect(find.byKey(const Key('run-header'))).bottom));
    expect(tester.widget<Divider>(find.byKey(const Key('run-header-rule'))).thickness, 1);
  });

  testWidgets('A2 the state is a heading as Details, with points under it', (tester) async {
    await m29.pumpRun(tester, status: 'stopped', stopReason: 'cap:steps');
    final heading = find.byKey(const Key('run-status-chip'));
    expect(tester.widget(heading), isA<DocumentHeading>());
    expect((tester.widget(heading) as DocumentHeading).text, 'Stopped');
    expect((tester.widget(heading) as DocumentHeading).help, isNotNull);
    expect(
      tester.widget(find.ancestor(of: find.text('Details'), matching: find.byType(DocumentHeading)).first),
      isA<DocumentHeading>(),
    );
    final status = find.byKey(const Key('status'));
    expect(find.descendant(of: status, matching: find.text('•')), findsNWidgets(2));
    expect(tester.getRect(heading).bottom, lessThanOrEqualTo(tester.getRect(status).top));
  });

  testWidgets('A3 waiting for an answer: a pearl card with a dark Answer button', (tester) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = FakeEngineClient(
      views: {
        'r1': RunView(
          summary: RunSummary(
            runId: 'r1',
            createdAt: DateTime(2026, 12, 13, 9),
            updatedAt: DateTime(2026, 12, 13, 9, 26),
            status: 'waiting',
            currentStage: 'approve_result',
            cost: const Cost(0.12, 0),
            idea: 'a gym log',
          ),
          stages: const [],
          waitingFor: 'result',
        ),
      },
    );
    await tester.pumpWidget(
      MaterialApp(
        home: RunViewScreen(client: fake, runId: 'r1'),
      ),
    );
    await tester.pumpAndSettle();
    final action = find.byKey(const Key('run-action'));
    expect(find.descendant(of: action, matching: find.byType(PearlCard)), findsOneWidget);
    expect(find.descendant(of: action, matching: find.text('Answer the result')), findsOneWidget);
    final button = find.byKey(const Key('answer'));
    expect(tester.widget(button), isA<GlassButton>());
    expect(find.descendant(of: button, matching: find.text('Answer')), findsOneWidget);
  });

  testWidgets('K2 Ctrl+Tab and PageDown cycle the tabs; plain Tab and a text field\'s PageDown do not', (tester) async {
    await m44.pumpTabs(tester, h23.everyKind());
    int selected() => tester.widget<FactoryRail>(find.byType(FactoryRail).first).selectedIndex!;
    final count = tester.widget<FactoryRail>(find.byType(FactoryRail).first).destinations.length;
    Future<void> chord(LogicalKeyboardKey key, {bool shift = false}) async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      if (shift) await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(key);
      if (shift) await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
    }

    expect(selected(), 0);
    await chord(LogicalKeyboardKey.tab);
    expect(selected(), 1);
    await chord(LogicalKeyboardKey.pageDown);
    expect(selected(), 2);
    await chord(LogicalKeyboardKey.pageUp);
    expect(selected(), 1);
    await chord(LogicalKeyboardKey.tab, shift: true);
    expect(selected(), 0);
    await chord(LogicalKeyboardKey.tab, shift: true);
    expect(selected(), count - 1, reason: 'round to the last');
    await chord(LogicalKeyboardKey.tab);
    expect(selected(), 0, reason: 'round to the first');
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    expect(selected(), 0, reason: 'plain Tab moves the focus, not the tab');
    // A clicker's plain PageDown and PageUp.
    await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
    await tester.pumpAndSettle();
    expect(selected(), 1, reason: 'plain PageDown');
    await tester.sendKeyEvent(LogicalKeyboardKey.pageUp);
    await tester.pumpAndSettle();
    expect(selected(), 0, reason: 'plain PageUp');
    // In a text field a plain PageDown stays the field's.
    await tester.tap(find.byKey(const Key('nav-runs')));
    await tester.pumpAndSettle();
    final runs = selected();
    await tester.tap(find.byType(TextField).first);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
    await tester.pumpAndSettle();
    expect(selected(), runs, reason: 'typing in the search: PageDown is the field\'s');
    // A slide show open: its PageDown turns its slides, not the tabs.
    FocusManager.instance.primaryFocus?.unfocus();
    PitchPresentScreen.showing = 1;
    addTearDown(() => PitchPresentScreen.showing = 0);
    await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
    await tester.pumpAndSettle();
    expect(selected(), runs, reason: 'the slide show keeps PageDown');
    PitchPresentScreen.showing = 0;
    await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
    await tester.pumpAndSettle();
    expect(selected(), runs + 1, reason: 'back to the tabs once it closed');
  });
}
