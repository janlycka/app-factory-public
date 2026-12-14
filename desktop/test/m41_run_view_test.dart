// M41 V1 (docs/milestones/M41.criteria.md): in an opened run, the left column (its stages
// and events, beside the content) is glass, and its timepoints (each stage's start, its
// approvals, its stop or finish) are joined vertically like a metro line map: a dot per
// timepoint in that stage's or event's colour, a line between consecutive dots, the time
// beside each dot, the current one ringed.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/run_timeline.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261213-metro1';
const documentKey = Key('run-document');

int _seq = 0;

EngineEvent at(int minute, String type, {String? stage, Map<String, dynamic> data = const {}}) => EngineEvent(
      seq: ++_seq,
      runId: runId,
      at: DateTime(2026, 12, 13, 9, minute, 7),
      type: type,
      stage: stage,
      data: data,
    );

/// A run so far: intake, shape, the spec approval, plan, build twice (a fix round) with a
/// guard stop, then the result waits.
List<EngineEvent> journey() => [
      at(0, 'run_started'),
      at(0, 'stage_started', stage: 'intake', data: {'round': 0}),
      at(1, 'stage_finished', stage: 'intake', data: {'round': 0, 'duration_ms': 900, 'outcome': 'ok', 'cost_usd': 0.01}),
      at(2, 'stage_started', stage: 'shape', data: {'round': 0}),
      at(4, 'stage_finished', stage: 'shape', data: {'round': 0, 'duration_ms': 120000, 'outcome': 'ok', 'cost_usd': 0.25}),
      at(5, 'waiting_for_approval', stage: 'approve_spec', data: {'kind': 'spec'}),
      at(9, 'approval_given', data: {'kind': 'spec', 'decision': 'approve'}),
      at(10, 'stage_started', stage: 'plan', data: {'round': 0}),
      at(12, 'stage_started', stage: 'build', data: {'round': 0}),
      at(20, 'stage_finished', stage: 'build', data: {'round': 0, 'duration_ms': 480000, 'outcome': 'ok', 'cost_usd': 0.4}),
      at(21, 'stage_started', stage: 'build', data: {'round': 1}),
      at(25, 'guard_stop', stage: 'build', data: {'kind': 'stall'}),
      at(26, 'waiting_for_approval', stage: 'approve_result', data: {'kind': 'result'}),
    ];

Future<FakeEngineClient> pumpRun(WidgetTester tester, {double width = 1920, List<EngineEvent>? events}) async {
  tester.view.physicalSize = Size(width, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  resetSeq();
  _seq = 0;
  final fake = FakeEngineClient(views: {
    runId: RunView(
      summary: summary(runId, status: 'waiting', stage: 'approve_result', idea: 'a gym log'),
      stages: const [],
    ),
  });
  await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: runId)));
  await tester.pumpAndSettle();
  for (final e in events ?? journey()) {
    fake.eventsController.add(e);
  }
  await tester.pumpAndSettle();
  return fake;
}

List<TimelineStop> stops(WidgetTester tester) =>
    tester.widgetList<TimelineStop>(find.byType(TimelineStop)).toList();

void main() {
  testWidgets('V1 the left column is glass on the navy page, beside the view', (tester) async {
    await pumpRun(tester);
    final doc = find.byKey(documentKey);
    expect(doc, findsOneWidget);
    expect(tester.widget(doc), isA<GlassPanel>(), reason: 'the column itself is the glass');
    expect(find.descendant(of: doc, matching: find.byType(DocumentSheet)), findsNothing, reason: 'no white sheet');
    final pane = tester.getRect(find.byKey(const Key('run-view-pane')));
    final column = tester.getRect(doc);
    // M48 V1: the glass and the view are one window, 0 px between them.
    expect(column.right, pane.left);
    expect(column.top, pane.top, reason: 'level with the view');
    expect(column.bottom, pane.bottom, reason: 'as tall as the view');
    expect(column.width, lessThanOrEqualTo(560));
    // Its contents stay: status, What happened, Details with its two buttons.
    for (final k in ['status', 'run-status-chip', 'show-stages', 'show-trace']) {
      expect(find.descendant(of: doc, matching: find.byKey(Key(k))), findsOneWidget, reason: k);
    }
    expect(find.descendant(of: doc, matching: find.text('What happened (newest first)')), findsOneWidget);
  });

  testWidgets('V1 one dot per timepoint: stage starts, approvals, stops; newest first', (tester) async {
    await pumpRun(tester);
    final s = stops(tester);
    expect([for (final x in s) x.event.type], [
      'waiting_for_approval',
      'guard_stop',
      'stage_started', // build, fix round 1
      'stage_started', // build
      'stage_started', // plan
      'approval_given',
      'waiting_for_approval',
      'stage_started', // shape
      'stage_started', // intake
    ]);
    // No stage finish and no "run started" on the line: a stage is one station.
    expect(s.where((x) => x.event.type == 'stage_finished' || x.event.type == 'run_started'), isEmpty);
    // A stage's station names it; a fix round says so; its finish is its detail line.
    expect(find.descendant(of: find.byKey(const Key('what-happened')), matching: find.text('Shape')), findsOneWidget);
    expect(find.text('Build · fix round 1'), findsOneWidget);
    expect(find.textContaining('2 min 0 s'), findsWidgets, reason: "the shape stage's time, from its finish");
    expect(find.text('Spec approved'), findsOneWidget);
    expect(find.text('Waiting for your answer on the result'), findsOneWidget);
  });

  testWidgets('V1 each dot in its stage or event colour; stages differ', (tester) async {
    await pumpRun(tester);
    for (final x in stops(tester)) {
      expect(x.color, timepointColor(x.event), reason: x.event.type);
    }
    final stages = ['intake', 'shape', 'layouts', 'plan', 'criteria_tests', 'build', 'checks', 'icon', 'review', 'learn', 'deliver'];
    expect({for (final st in stages) stageColor(st)}.length, stages.length, reason: 'a colour per stage');
    final byStage = {for (final x in stops(tester)) if (x.event.type == 'stage_started') x.event.stage: x.color};
    expect(byStage['shape'], stageColor('shape'));
    expect(byStage['build'], stageColor('build'));
    // Events have their own colours: an approval green, a stop red, a wait blue.
    expect(timepointColor(at(0, 'approval_given', data: {'kind': 'spec', 'decision': 'approve'})), TimelineColors.approved);
    expect(timepointColor(at(0, 'run_stopped', data: {'reason': 'cap:cost'})), TimelineColors.stopped);
    expect(timepointColor(at(0, 'run_finished', data: {'outcome': 'delivered'})), TimelineColors.finished);
    expect(timepointColor(at(0, 'waiting_for_approval', data: {'kind': 'spec'})), TimelineColors.waiting);
  });

  testWidgets('V1 consecutive dots are joined by a line; none beyond the ends', (tester) async {
    await pumpRun(tester);
    final s = stops(tester);
    for (final (i, x) in s.indexed) {
      expect(x.above, i == 0 ? isNull : s[i - 1].color, reason: 'stop $i above');
      expect(x.below, i == s.length - 1 ? isNull : s[i + 1].color, reason: 'stop $i below');
    }
    // The dots stand one under the other, on one vertical line, and touch row to row.
    final dots = [for (var i = 0; i < s.length; i++) tester.getRect(find.byKey(Key('timeline-dot-$i')))];
    for (var i = 1; i < dots.length; i++) {
      expect(dots[i].center.dx, dots[0].center.dx, reason: 'one vertical line');
      expect(dots[i].top, closeTo(dots[i - 1].bottom, 0.5), reason: 'the line runs on without a gap');
    }
    // The painter draws the line from the dot to the row's edges, towards its neighbours.
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('timeline-dot-1'))).painter! as TimelinePainter;
    expect(painter.above, s[0].color);
    expect(painter.below, s[2].color);
  });

  testWidgets('V1 the time beside each dot', (tester) async {
    await pumpRun(tester);
    final s = stops(tester);
    for (var i = 0; i < s.length; i++) {
      final time = find.byKey(Key('timeline-time-$i'));
      expect(tester.widget<Text>(time).data, clockWords(s[i].event.at).substring(0, 5), reason: 'HH:MM');
      final t = tester.getRect(time), d = tester.getRect(find.byKey(Key('timeline-dot-$i')));
      expect(t.right, lessThanOrEqualTo(d.left + 1), reason: 'left of its dot');
      expect(d.left - t.right, lessThan(24), reason: 'beside it');
      final dotY = d.top + TimelineStop.dotY;
      expect(t.top, lessThan(dotY));
      expect(t.bottom, greaterThan(dotY), reason: 'level with its dot');
    }
  });

  testWidgets('V1 the current one is ringed, and only that one', (tester) async {
    await pumpRun(tester);
    final s = stops(tester);
    expect([for (final x in s) x.current], [true, for (var i = 1; i < s.length; i++) false]);
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('timeline-dot-0'))).painter! as TimelinePainter;
    expect(painter.current, isTrue);
  });

  testWidgets('V1 a finished run ends at its finish, ringed', (tester) async {
    await pumpRun(tester, events: [
      ...journey(),
      at(30, 'approval_given', data: {'kind': 'result', 'decision': 'approve'}),
      at(31, 'stage_started', stage: 'deliver', data: {'round': 0}),
      at(33, 'run_finished', data: {'outcome': 'delivered'}),
    ]);
    final s = stops(tester);
    expect(s.first.event.type, 'run_finished');
    expect(s.first.current, isTrue);
    expect(s.first.color, TimelineColors.finished);
  });

  testWidgets('V1 nothing yet: no line, the sentence instead', (tester) async {
    await pumpRun(tester, events: const []);
    expect(find.byType(TimelineStop), findsNothing);
    expect(find.byKey(const Key('nothing-happened')), findsOneWidget);
  });

  testWidgets('V1 narrow: the glass column over the view, nothing overflows', (tester) async {
    await pumpRun(tester, width: 1000);
    expect(tester.takeException(), isNull);
    expect(tester.widget(find.byKey(documentKey)), isA<GlassPanel>());
    expect(find.byType(TimelineStop), findsNWidgets(9));
  });
}
