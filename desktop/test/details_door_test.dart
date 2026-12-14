// D1 (M14, ADR-018 sections 1.1 and 1.2): the Run view keeps decisions and exceptions
// (status line, Answer, criteria bar, "What happened"); the diagram, the stage starts and
// finishes, fix rounds and the run id are on the Details screen, opened by `details`.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/run_progress.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/run_timeline.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261207-abcdef';

Map<String, dynamic> finished(int ms, {double? cost = 0.02, int round = 0}) => {
  'round': round,
  'attempt': 1,
  'duration_ms': ms,
  'outcome': 'ok',
  'cost_usd': cost,
  'unknown_calls': cost == null ? 1 : 0,
};

/// A whole run: shape, spec approval with a layout pick, a fix round, a guard stop, a
/// refused "done", a keyword-only note, result approval, resume, finish.
List<EngineEvent> history() => [
  ev('run_started', runId: runId),
  ev('stage_started', runId: runId, stage: 'shape', data: {'round': 0}),
  ev('stage_finished', runId: runId, stage: 'shape', data: finished(812, cost: 0.25)),
  ev('waiting_for_approval', runId: runId, stage: 'approve_spec', data: {'kind': 'spec'}),
  ev('layout_picked', runId: runId, data: {'name': 'Two columns', 'origin_rank': 1}),
  ev('approval_given', runId: runId, data: {'kind': 'spec', 'decision': 'approve'}),
  ev('precedents_keyword_only', runId: runId, stage: 'plan', data: {'reason': 'no-embeddings'}),
  ev('stage_started', runId: runId, stage: 'build', data: {'round': 0}),
  ev(
    'done_refused',
    runId: runId,
    stage: 'build',
    data: {
      'failing': ['c2'],
    },
  ),
  ev('stage_finished', runId: runId, stage: 'build', data: finished(4000)),
  ev('stage_started', runId: runId, stage: 'build', data: {'round': 1}),
  ev('guard_stop', runId: runId, stage: 'build', data: {'kind': 'stall'}),
  ev('stage_finished', runId: runId, stage: 'build', data: finished(3000, cost: null, round: 1)),
  ev('waiting_for_approval', runId: runId, stage: 'approve_result', data: {'kind': 'result'}),
  ev('run_resumed', runId: runId),
  ev('model_call', runId: runId, stage: 'build', data: {'role': 'builder:r0'}),
  ev('run_finished', runId: runId, data: {'outcome': 'delivered'}),
];

const happenedLines = [
  'Run finished: delivered',
  'Run resumed',
  'Waiting for your answer on the result',
  'Build stopped: no new criterion passed for a while',
  'Similar earlier builds found by keyword only (this server has no embeddings)',
  'Spec approved',
  'Layout picked: Two columns',
  'Waiting for your answer on the spec',
];

Future<FakeEngineClient> pumpRun(WidgetTester tester, {RunView? view}) async {
  tester.view.physicalSize = const Size(1400, 1800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  resetSeq();
  final fake = FakeEngineClient(
    views: {
      runId:
          view ??
          RunView(
            summary: summary(runId, status: 'running', stage: 'build', idea: 'a shopping list', cost: 0.27),
            stages: const [],
          ),
    },
  );
  await tester.pumpWidget(
    MaterialApp(
      home: RunViewScreen(client: fake, runId: runId),
    ),
  );
  await tester.pumpAndSettle();
  return fake;
}

List<String?> tileTitles(WidgetTester tester, Finder list) => tester
    .widgetList<ListTile>(find.descendant(of: list, matching: find.byType(ListTile)))
    .map((t) => (t.title! as Text).data)
    .toList();

void main() {
  testWidgets('the run view keeps decisions and exceptions only', (tester) async {
    final fake = await pumpRun(tester);
    for (final e in history()) {
      fake.eventsController.add(e);
    }
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('status')), findsOneWidget);
    // M27 V1 contradicts M14's "no diagram on the run view": the flow is back on the page
    // (key `run-flow`; M29 A3 took it out again); Details keeps its own diagram (key `diagram`).
    // M27 N3: the Stages view (key `diagram`) sits beside the document now; this test
    // reads the document column only.
    expect(find.byKey(const Key('log')), findsNothing);
    // M41 V1 contradicts M14's "no stage starts" here: What happened is the run's metro
    // line, each stage's start a station (named by its stage, its finish as its detail)
    // among the decisions and exceptions.
    final stations = tester
        .widgetList<TimelineStop>(
          find.descendant(of: find.byKey(const Key('what-happened')), matching: find.byType(TimelineStop)),
        )
        .map((t) => t.label)
        .toList();
    expect(stations, [...happenedLines.take(4), 'Build · fix round 1', 'Build', ...happenedLines.skip(4), 'Shape']);
    Finder doc(Finder f) => find.descendant(of: find.byKey(const Key('run-document')), matching: f);
    expect(doc(find.textContaining('started')), findsNothing, reason: 'no stage start line');
    expect(
      doc(find.textContaining(RegExp(r'^(Shape|Plan|Build|Checks|Review) (started|finished)'))),
      findsNothing,
      reason: 'no stage start or finish line',
    );
    expect(doc(find.textContaining('said it was done')), findsNothing);
    // M62 (Jan): the run id is under the title, in the pane (it was in the Stages view).
    expect(doc(find.textContaining(runId, findRichText: true)), findsWidgets);
    expect(find.text('a shopping list'), findsOneWidget, reason: 'the title is the idea');
  });

  testWidgets('the title is the request, else the idea, else "Run"', (tester) async {
    await pumpRun(
      tester,
      view: RunView(
        summary: summary(runId, request: 'add a due date', idea: 'a todo app', kind: 'feature'),
        stages: const [],
      ),
    );
    expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, 'add a due date');
  });

  testWidgets('a run with no idea text is titled "Run"', (tester) async {
    await pumpRun(
      tester,
      view: RunView(summary: summary(runId), stages: const []),
    );
    expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, 'Run');
    expect(find.byKey(const Key('nothing-happened')), findsOneWidget);
  });

  testWidgets('Answer and the criteria bar stay on the run view', (tester) async {
    final fake = await pumpRun(
      tester,
      view: RunView(
        summary: summary(runId, status: 'waiting', stage: 'approve_result'),
        stages: const [],
        waitingFor: 'result',
        pending: const {'kind': 'result', 'checks': [], 'findings': [], 'assumptions': []},
      ),
    );
    expect(find.byKey(const Key('answer')), findsOneWidget);
    fake.eventsController.add(ev('stage_started', runId: runId, stage: 'build'));
    fake.eventsController.add(ev('build_progress', runId: runId, stage: 'build', data: {'passed': 7, 'total': 11}));
    await tester.pumpAndSettle();
    expect(find.text('Criteria: 7 of 11'), findsOneWidget);
  });

  // M27 N3 contradicts the Details button and its screen: the Stages view is beside the
  // document on the run page, shown at once; the run id is at its top.
  testWidgets('the Stages view: diagram, full log, fix rounds, run id', (tester) async {
    final fake = await pumpRun(tester);
    expect(find.byKey(const Key('details')), findsNothing);
    for (final e in history()) {
      fake.eventsController.add(e);
    }
    await tester.pumpAndSettle();
    expect(find.text('Run $runId'), findsOneWidget);
    expect(find.text('Stages'), findsOneWidget);
    expect(find.text('Trace'), findsOneWidget);
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('diagram'))).painter! as DiagramPainter;
    expect(painter.graph, same(fake.graphValue));
    expect(painter.finished.keys, containsAll(['shape', 'build']));
    // The diagram is wider than the window: its scrollbar is always shown, so the cut
    // right edge reads as "scroll", not as clipped (M14 screenshot review).
    final bar = find.ancestor(of: find.byKey(const Key('diagram')), matching: find.byType(Scrollbar));
    expect(tester.widget<Scrollbar>(bar.first).thumbVisibility, isTrue);

    await tester.tap(find.text('Stage log'));
    await tester.pumpAndSettle();
    final log = tileTitles(tester, find.byKey(const Key('log')));
    expect(log, contains('Run started'));
    expect(log, contains('Shape finished: ok, 812 ms, cost \$0.25'));
    expect(log, contains('Build started (fix round 1)'));
    expect(log, contains('Build finished (fix round 1): ok, 3.0 s, cost unknown'));
    expect(log, contains('Build said it was done; criteria still failing: c2'));
    expect(log, isNot(contains('Layout picked: Two columns')), reason: 'the stage log as it was');
    expect(log.first, 'Run finished: delivered', reason: 'newest first');
    expect(fake.eventsRequests.last, 'after=0 run_id=$runId');
  });

  test('RunProgress keeps both lists from one fold', () {
    resetSeq();
    var p = const RunProgress();
    for (final e in history()) {
      p = p.apply(e);
    }
    expect(p.whatHappened.map((e) => e.type).toSet(), whatHappenedTypes.difference({'run_stopped'}));
    expect(const RunProgress().apply(ev('run_stopped', data: {'reason': 'cap: steps'})).whatHappened, hasLength(1));
    expect(p.stageLog.map((e) => e.type), isNot(contains('layout_picked')));
    expect(p.stageLog.map((e) => e.type), containsAll(['stage_started', 'done_refused', 'run_started']));
    expect(p.log.map((e) => e.type), isNot(contains('model_call')));
  });
}
