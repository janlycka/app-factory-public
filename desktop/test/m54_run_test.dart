// M54 (docs/milestones/M54.criteria.md, Jan 13 December, design 5 "status dots"): a run's
// view at Jan's 1854 × 1168 in the whole shell, Ubuntu Sans, as the app draws it on Linux.
// T1 both names in full; C1 the whole chart in the sheet's width, a 36 px dot per stage on
// one rail; C2 names, time pills, loops above, the reject branch below, a step still opens
// its dialog; S1 the two switchers as segmented pills, each keeping its (i).
import 'dart:io';
import 'dart:ui' show Paragraph;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/run_details.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/segmented_pill.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/scripted_banner.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm42_titlebar_test.dart' show FakeWindowControls;

const jan = Size(1854, 1168);

/// Ubuntu Sans, the font the app gets on Jan's Ubuntu, under the families the theme asks
/// for (as m51_sidebar_test). Without it the tests' own font is wider and taller.
Future<void> loadUbuntuSans() async {
  const path = '/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf';
  final file = File(path);
  if (!file.existsSync()) return;
  final bytes = file.readAsBytesSync();
  for (final family in ['Roboto', 'Ubuntu', 'Ubuntu Sans', '.AppleSystemUIFont']) {
    final loader = FontLoader(family)..addFont(Future.value(ByteData.sublistView(bytes)));
    await loader.load();
  }
}

DateTime t(int minutes) => DateTime.utc(2026, 12, 11, 12).add(Duration(minutes: minutes));

StageRow stage(String id, int minute, int ms, {int round = 0, String outcome = 'ok'}) => StageRow(
      stage: id,
      round: round,
      attempt: 1,
      startedAt: t(minute),
      endedAt: t(minute).add(Duration(milliseconds: ms)),
      durationMs: ms,
      cost: const Cost(0, 0),
      outcome: outcome,
    );

/// A delivered run like Jan's screenshot: every stage but Layouts and Learn, a fix round.
List<StageRow> delivered() => [
      stage('intake', 0, 2),
      stage('shape', 1, 18500),
      stage('approve_spec', 2, 1),
      stage('plan', 3, 922),
      stage('criteria_tests', 4, 7800),
      stage('build', 5, 763000),
      stage('checks', 18, 74000),
      stage('review', 20, 5900),
      stage('build', 21, 352000, round: 1),
      stage('checks', 27, 59200, round: 1),
      stage('icon', 28, 63000),
      stage('review', 30, 5200, round: 1),
      stage('approve_result', 31, 1),
      stage('deliver', 32, 60),
    ];

FakeEngineClient fakeRun({
  String app = 'Speedometer',
  String idea = 'Speedometer, run 1',
  String status = 'delivered',
  String? current,
  List<StageRow>? stages,
}) {
  final run = summary('r-20261211-e456a3', status: status, stage: current, appId: 'a-1', idea: idea);
  final fake = FakeEngineClient(
    graph: realGraph(),
    runList: [run],
    views: {run.runId: RunView(summary: run, stages: stages ?? delivered())},
  );
  fake.appList = [appSummary('a-1', title: app)];
  fake.appViews['a-1'] = AppView(appId: 'a-1', title: app, state: 'delivered', runs: [run]);
  return fake;
}

/// The whole shell at Jan's size, the run's view pushed from the Dashboard as the Runs
/// table does.
Future<FakeEngineClient> openRun(WidgetTester tester, FakeEngineClient fake) async {
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
  tester.view.physicalSize = jan;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) =>
        AppWindow(controls: FakeWindowControls(), child: EngineModeScope(client: fake, child: child!)),
    home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake)),
  ));
  await settle(tester);
  final runId = fake.runList.single.runId;
  Navigator.of(tester.element(find.byType(DashboardScreen)))
      .push(instantRoute<void>((_) => RunViewScreen(client: fake, runId: runId)));
  await settle(tester);
  return fake;
}

/// A building run glows for ever: pump two seconds instead of settling (as m49).
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

final diagram = find.byKey(const Key('diagram'));
final sheet = find.byKey(const Key('run-view-pane'));

DiagramPainter painterOf(WidgetTester tester) => tester.widget<CustomPaint>(diagram).painter! as DiagramPainter;

List<Invocation> drawn(WidgetTester tester, Symbol op) {
  final canvas = TestRecordingCanvas();
  painterOf(tester).paint(canvas, tester.getSize(diagram));
  return [
    for (final c in canvas.invocations)
      if (c.invocation.memberName == op) c.invocation,
  ];
}

RenderParagraph para(WidgetTester tester, String key) => tester.renderObject<RenderParagraph>(find.byKey(Key(key)));

class _Exceeded extends TestRecordingCanvas {
  final exceeded = <bool>[];

  @override
  void drawParagraph(Paragraph paragraph, Offset offset) => exceeded.add(paragraph.didExceedMaxLines);
}

void main() {
  setUpAll(loadUbuntuSans);

  group('T1 the app on the first line, "› run" on the second, both in full', () {
    testWidgets('short names', (tester) async {
      await openRun(tester, fakeRun());
      expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb'))).data, 'Speedometer');
      expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb-sep'))).data, '› ');
      expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, 'Speedometer, run 1');
      final back = tester.getRect(find.byKey(const Key('ribbon-back')));
      final divider = tester.getRect(find.byKey(const Key('run-header-sep')));
      final app = tester.getRect(find.byKey(const Key('ribbon-crumb')));
      final run = tester.getRect(find.byKey(const Key('run-title')));
      final sep = tester.getRect(find.byKey(const Key('ribbon-crumb-sep')));
      expect(divider.width, 1, reason: 'a thin divider');
      expect(back.right, lessThanOrEqualTo(divider.left));
      expect(divider.right, lessThan(app.left));
      expect(run.top, greaterThanOrEqualTo(app.bottom - 0.5), reason: 'the run on the second line');
      expect(sep.left, moreOrLessEquals(app.left, epsilon: 0.5));
      expect(run.left, greaterThanOrEqualTo(sep.right));
      final pane = tester.getRect(find.byKey(const Key('run-document')));
      expect(run.right, lessThanOrEqualTo(pane.right));
      expect(tester.takeException(), isNull);
    });

    testWidgets('M59: a run named only like its app is named by its id; the app appears once', (tester) async {
      await openRun(tester, fakeRun(idea: 'Speedometer'));
      expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb'))).data, 'Speedometer');
      expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, startsWith('Run r-'));
      expect(find.text('Speedometer'), findsOneWidget);
    });

    testWidgets('long names wrap, never "…"', (tester) async {
      const app = 'Speedometer for long cycling trips with friends and a map of every stop';
      const idea = 'Speedometer, run 1: add the trip log, the export and the dark theme for night rides';
      await openRun(tester, fakeRun(app: app, idea: idea));
      expect(tester.widget<Text>(find.byKey(const Key('ribbon-crumb'))).data, app);
      expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, idea);
      for (final k in ['ribbon-crumb', 'run-title']) {
        final p = para(tester, k);
        expect(p.didExceedMaxLines, isFalse, reason: k);
        expect(p.overflow, isNot(TextOverflow.ellipsis), reason: k);
        expect(tester.getSize(find.byKey(Key(k))).height, greaterThan(30), reason: '$k wraps');
      }
      expect(tester.takeException(), isNull);
    });
  });

  group('C1 the whole chart in the sheet, a dot per stage on one rail', () {
    testWidgets('no sideways scroll at 1854 × 1168; 36 px dots; colours by state', (tester) async {
      await openRun(tester, fakeRun());
      final scroll = tester
          .state<ScrollableState>(find.ancestor(of: diagram, matching: find.byType(Scrollable)).first)
          .position;
      expect(scroll.maxScrollExtent, 0, reason: 'no sideways scroll');
      final p = painterOf(tester);
      final box = tester.getRect(diagram);
      final s = tester.getRect(sheet);
      final row0 = [
        for (final n in p.graph.nodes)
          if (!p.layout.isSide(n.id)) n.id,
      ];
      expect(row0.first, 'intake');
      expect(row0.last, 'deliver');
      expect(row0, hasLength(13));
      for (final id in row0) {
        final r = p.layout.rectOf(id).shift(box.topLeft);
        expect(r.size, const Size(36, 36), reason: id);
        expect(r.left, greaterThanOrEqualTo(s.left), reason: id);
        expect(r.right, lessThanOrEqualTo(s.right), reason: id);
        expect(r.center.dy, moreOrLessEquals(p.layout.rectOf('intake').shift(box.topLeft).center.dy), reason: 'one rail');
      }
      // The dots: filled circles, one per node, with a white production-line icon.
      final circles = drawn(tester, #drawCircle);
      expect(circles, hasLength(p.graph.nodes.length));
      for (final c in circles) {
        expect(c.positionalArguments[1], 18);
      }
      int fill(String id) =>
          (circles.singleWhere((c) => c.positionalArguments[0] == p.layout.rectOf(id).center).positionalArguments[2]
                  as Paint)
              .color
              .toARGB32();
      expect(fill('build'), DotColors.done.toARGB32());
      expect(fill('layouts'), DotColors.skipped.toARGB32(), reason: 'skipped');
      expect(fill('learn'), DotColors.skipped.toARGB32(), reason: 'skipped');
      expect(stageIcon('build'), Icons.construction, reason: "the production line's icon");
      expect(stageIcon('criteria_tests'), Icons.science_outlined);
      // The rail: green between two done stages, else grey.
      expect(p.railColor('intake', 'shape'), DotColors.done);
      expect(p.railColor('shape', 'layouts'), DotColors.skipped);
      final rails = [
        for (final l in drawn(tester, #drawLine))
          if ((l.positionalArguments[2] as Paint).strokeWidth == 4) (l.positionalArguments[2] as Paint).color.toARGB32(),
      ];
      expect(rails, hasLength(12));
      expect(rails.where((c) => c == DotColors.done.toARGB32()), hasLength(8));
      expect(tester.takeException(), isNull);
    });

    testWidgets('blue while running, red where it failed', (tester) async {
      await openRun(
        tester,
        fakeRun(status: 'running', current: 'checks', stages: [
          stage('intake', 0, 2),
          stage('shape', 1, 900),
          stage('plan', 2, 900, outcome: 'failed'),
          StageRow(stage: 'checks', round: 0, attempt: 1, startedAt: t(3), cost: const Cost(0, 0)),
        ]),
      );
      final p = painterOf(tester);
      GraphNode node(String id) => p.graph.nodes.firstWhere((n) => n.id == id);
      expect(p.dotColor(node('checks')), DotColors.waiting);
      expect(p.dotColor(node('plan')), DotColors.failed);
      expect(p.dotColor(node('shape')), DotColors.done);
      expect(p.dotColor(node('icon')), DotColors.skipped);
    });
  });

  group('C2 names, time pills, loops and the reject branch', () {
    testWidgets('names whole, 12 px w600; a green pill per stage that ran, red when it failed', (tester) async {
      await openRun(
        tester,
        fakeRun(stages: [...delivered().where((r) => r.stage != 'deliver'), stage('deliver', 32, 60, outcome: 'failed')]),
      );
      final p = painterOf(tester);
      final pills = [
        for (final r in drawn(tester, #drawRRect))
          if ((r.positionalArguments[1] as Paint).style == PaintingStyle.fill) (r.positionalArguments[1] as Paint).color.toARGB32(),
      ];
      expect(pills, hasLength(p.finished.length));
      expect(pills.where((c) => c == DotColors.failedTint.toARGB32()), hasLength(1));
      expect(pills.where((c) => c == DotColors.doneTint.toARGB32()), hasLength(p.finished.length - 1));
      // Every name whole: the widest at 12 px w600 fits its column.
      for (final n in p.graph.nodes.where((n) => !p.layout.isSide(n.id))) {
        final tp = TextPainter(
          text: TextSpan(text: n.label, style: p.font.copyWith(fontSize: 12, fontWeight: FontWeight.w600)),
          textDirection: TextDirection.ltr,
        )..layout();
        expect(tp.width, lessThanOrEqualTo(p.layout.pitch - 4), reason: n.label);
        tp.dispose();
      }
      final canvas = _Exceeded();
      p.paint(canvas, tester.getSize(diagram));
      expect(canvas.exceeded, isNotEmpty);
      expect(canvas.exceeded, everyElement(isFalse), reason: 'no "…"');
    });

    testWidgets('the loops arc above the rail in red; Stopped hangs below its stage', (tester) async {
      await openRun(tester, fakeRun());
      final p = painterOf(tester);
      expect(p.layout.backEdges.map((e) => e.label), containsAll(['adjust', 'fix round']));
      final rail = p.layout.rectOf('intake').top;
      final paths = drawn(tester, #drawPath);
      expect(paths, hasLength(p.layout.backEdges.length));
      for (final c in paths) {
        final paint = c.positionalArguments[1] as Paint;
        expect(paint.color.toARGB32(), DotColors.failed.toARGB32());
        expect((c.positionalArguments.first as Path).getBounds().bottom, lessThanOrEqualTo(rail + 0.5));
      }
      final stopped = p.layout.rectOf('stopped');
      expect(stopped.top, greaterThan(p.layout.labelsBottom), reason: 'below the labels');
      expect(stopped.center.dx, greaterThan(p.layout.rectOf('approve_spec').center.dx));
      expect(stopped.center.dx, lessThan(p.layout.rectOf('plan').center.dx));
      GraphNode node(String id) => p.graph.nodes.firstWhere((n) => n.id == id);
      expect(p.dotColor(node('stopped')), DotColors.failed);
      // The branch: a red line from under Approve spec's labels to the dot.
      final branch = drawn(tester, #drawLine).where((l) =>
          (l.positionalArguments[2] as Paint).color.toARGB32() == DotColors.failed.toARGB32() &&
          l.positionalArguments[1] == stopped.topCenter);
      expect(branch, hasLength(1));
    });

    testWidgets('a click on a step in the sequence still opens its dialog', (tester) async {
      await openRun(tester, fakeRun());
      await tester.tap(find.byKey(const Key('show-sequence')));
      await tester.pumpAndSettle();
      final seq = find.byKey(const Key('sequence'));
      expect(seq, findsOneWidget);
      final labels = tester.widget<CustomPaint>(seq).painter!.semanticsBuilder!(tester.getSize(seq));
      final box = tester.renderObject<RenderBox>(seq);
      await tester.tapAt(box.localToGlobal(labels.first.rect.center));
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsOneWidget);
    });
  });

  group('S1 the switchers are segmented pills', () {
    testWidgets('Stages / Trace on the glass: white part, navy text; Chart / Sequence on white: navy part',
        (tester) async {
      await openRun(tester, fakeRun());
      final details = tester.widget<SegmentedPill<RunPaneView>>(find.byKey(const Key('details-switch')));
      expect(details.onGlass, isTrue);
      expect(details.selected, RunPaneView.stages);
      expect(details.chosenFill, Colors.white);
      expect(details.chosenText, AppTheme.navy);
      expect(details.trackColor, GlassColors.track);
      final chart = tester.widget<SegmentedPill<bool>>(find.byKey(const Key('chart-switch')));
      expect(chart.onGlass, isFalse);
      expect(chart.selected, isTrue, reason: 'Jan, 13 Dec: the sequence under the chart, as before');
      expect(chart.chosenFill, AppTheme.navy);
      expect(chart.chosenText, Colors.white);
      // One track each, the chosen part filled.
      Color partColor(String label) =>
          tester.widget<Material>(find.byKey(ValueKey('pill-part-$label'))).color!;
      expect(partColor('Stages'), Colors.white);
      expect(partColor('Trace'), Colors.transparent);
      expect(partColor('Chart'), Colors.transparent);
      expect(partColor('Sequence'), AppTheme.navy);
      // Each keeps its (i), inside its part.
      for (final (label, topic) in [
        ('Stages', HelpTopic.detailsStages),
        ('Trace', HelpTopic.detailsTrace),
        ('Chart', HelpTopic.detailsDiagram),
        ('Sequence', HelpTopic.detailsSequence),
      ]) {
        expect(
            find.descendant(
                of: find.byKey(ValueKey('pill-part-$label')), matching: find.byKey(Key('help-${topic.name}'))),
            findsOneWidget,
            reason: label);
      }
      // The sequence shows under the chart at first (Jan); Chart alone hides
      // it, Sequence brings it back; Trace switches the sheet.
      expect(find.byKey(const Key('sequence')), findsOneWidget);
      await tester.tap(find.byKey(const Key('show-chart')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('sequence')), findsNothing);
      expect(partColor('Chart'), AppTheme.navy);
      await tester.tap(find.byKey(const Key('show-sequence')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('sequence')), findsOneWidget);
      expect(partColor('Sequence'), AppTheme.navy);
      await tester.tap(find.byKey(const Key('show-trace')));
      await tester.pumpAndSettle();
      expect(tester.widget<SegmentedPill<RunPaneView>>(find.byKey(const Key('details-switch'))).selected,
          RunPaneView.trace);
      expect(partColor('Trace'), Colors.white);
      expect(tester.takeException(), isNull);
    });
  });
}
