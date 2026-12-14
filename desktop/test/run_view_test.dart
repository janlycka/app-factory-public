// D4: the Run view's diagram is drawn from the engine's /graph (flow edges only), the
// current stage is highlighted, finished stages show duration, cost and outcome, live
// events move the highlight; a stage log lists the stage events.
// D16 (ADR-009): a guard stop (`loop:` or `stall:`) is shown as a cap stop is, with its
// reason.
// M14 (ADR-018 section 1.2): the diagram and the stage log moved to the run's Details
// screen, so those tests pump it; the status line stays on the Run view.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/run_progress.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

DiagramPainter painterOf(WidgetTester tester) =>
    tester.widget<CustomPaint>(find.byKey(const Key('diagram'))).painter! as DiagramPainter;

Future<FakeEngineClient> pumpView(WidgetTester tester, {RunView? view, bool details = true}) async {
  tester.view.physicalSize = const Size(1800, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {
    'r1': view ?? RunView(summary: summary('r1', stage: 'intake'), stages: const []),
  });
  await tester.pumpWidget(MaterialApp(
      home: details
          ? RunViewScreen(client: fake, runId: 'r1')
          : RunViewScreen(client: fake, runId: 'r1')));
  await tester.pumpAndSettle();
  return fake;
}

Map<String, dynamic> finished(int ms, {double? cost = 0, int unknown = 0, String outcome = 'ok', int round = 0}) => {
      'round': round,
      'attempt': 1,
      'duration_ms': ms,
      'outcome': outcome,
      'cost_usd': cost,
      'unknown_calls': unknown,
    };

void main() {
  setUp(resetSeq);

  testWidgets('the diagram is drawn from /graph, flow edges only', (tester) async {
    final fake = await pumpView(tester);
    final p = painterOf(tester);
    expect(p.graph, same(fake.graphValue));
    expect(p.graph.nodes.map((n) => n.id), contains('approve_result'));
    expect(fake.graphValue.edges.where((e) => e.kind != 'flow'), isNotEmpty);
    expect(p.edges, isNotEmpty);
    expect(p.edges.every((e) => e.kind == 'flow'), isTrue);
    expect(p.edges.length, fake.graphValue.flowEdges.length);

    // The layout is deterministic, the fix round is a back edge, and no two boxes overlap.
    final layout = DiagramLayout.of(fake.graphValue);
    expect(layout.backEdges.map((e) => '${e.source}->${e.target}'), ['review->build']);
    final rects = [for (final n in fake.graphValue.nodes) layout.rectOf(n.id)];
    for (var i = 0; i < rects.length; i++) {
      for (var j = i + 1; j < rects.length; j++) {
        expect(rects[i].overlaps(rects[j]), isFalse, reason: 'boxes $i and $j overlap');
      }
    }
    expect(layout.column['deliver'], greaterThan(layout.column['learn']!));
  });

  testWidgets('live events move the highlight; finished stages carry duration, cost, outcome',
      (tester) async {
    final fake = await pumpView(tester);
    expect(fake.eventsRequests, ['after=0 run_id=r1']);
    expect(painterOf(tester).current, isNull);

    fake.eventsController.add(ev('run_started'));
    fake.eventsController.add(ev('stage_started', stage: 'intake', data: {'round': 0, 'attempt': 1}));
    await tester.pumpAndSettle();
    expect(painterOf(tester).current, 'intake');

    fake.eventsController.add(ev('stage_finished', stage: 'intake', data: finished(12)));
    fake.eventsController.add(ev('stage_started', stage: 'shape', data: {'round': 0, 'attempt': 1}));
    await tester.pumpAndSettle();
    var p = painterOf(tester);
    expect(p.current, 'shape');
    expect(stageCaption(p.finished['intake']!), '12 ms · \$0.00\nok');

    fake.eventsController.add(ev('stage_finished', stage: 'shape', data: finished(1500, cost: null, unknown: 1)));
    fake.eventsController.add(ev('waiting_for_approval', stage: 'approve_spec', data: {'kind': 'spec'}));
    await tester.pumpAndSettle();
    p = painterOf(tester);
    expect(p.current, 'approve_spec');
    expect(stageCaption(p.finished['shape']!), '1.5 s · unknown\nok');

    // A fix round: build runs again and is no longer shown as finished.
    for (final s in ['plan', 'build', 'checks', 'review']) {
      fake.eventsController.add(ev('stage_started', stage: s));
      fake.eventsController.add(ev('stage_finished', stage: s, data: finished(100, cost: 0.02)));
    }
    fake.eventsController.add(ev('stage_started', stage: 'build', data: {'round': 1, 'attempt': 1}));
    await tester.pumpAndSettle();
    p = painterOf(tester);
    expect(p.current, 'build');
    expect(p.finished.keys, containsAll(['intake', 'shape', 'plan', 'checks', 'review']));
    expect(p.finished.keys, isNot(contains('build')));

    // A duplicate seq (after a reconnect) changes nothing.
    final logCount = tester.widgetList(find.byType(ListTile)).length;
    fake.eventsController.add(ev('stage_started', stage: 'checks', seq: 3));
    await tester.pumpAndSettle();
    expect(painterOf(tester).current, 'build');
    expect(tester.widgetList(find.byType(ListTile)).length, logCount);

    fake.eventsController.add(ev('stage_finished', stage: 'build', data: finished(80, outcome: 'failed', round: 1)));
    fake.eventsController.add(ev('run_finished', data: {'outcome': 'stopped'}));
    await tester.pumpAndSettle();
    p = painterOf(tester);
    expect(p.current, isNull);
    expect(stageCaption(p.finished['build']!), '80 ms · \$0.00\nfailed');
  });

  testWidgets('the stage log lists the stage events in plain words, newest first', (tester) async {
    final fake = await pumpView(tester);
    fake.eventsController.add(ev('run_started'));
    fake.eventsController.add(ev('stage_started', stage: 'shape'));
    fake.eventsController.add(ev('model_call', stage: 'shape', data: {'role': 'shape'}));
    fake.eventsController.add(ev('stage_finished', stage: 'shape', data: finished(812, cost: 0.25)));
    fake.eventsController.add(ev('waiting_for_approval', stage: 'approve_spec', data: {'kind': 'spec'}));
    await tester.pumpAndSettle();
    // M18 S6: the stage log is behind the "Stage log" button, in a dialog.
    await tester.tap(find.text('Stage log'));
    await tester.pumpAndSettle();

    final lines = tester
        .widgetList<ListTile>(find.descendant(of: find.byKey(const Key('log')), matching: find.byType(ListTile)))
        .map((t) => (t.title! as Text).data)
        .toList();
    expect(lines, [
      'Waiting for your answer on the spec',
      'Shape finished: ok, 812 ms, cost \$0.25',
      'Shape started',
      'Run started',
    ]);
  });

  testWidgets('before any event, the snapshot seeds the highlight and finished stages', (tester) async {
    final view = RunView(
      summary: summary('r1', status: 'waiting', stage: 'shape'),
      stages: [
        StageRow(
            stage: 'shape',
            round: 0,
            attempt: 1,
            startedAt: DateTime.utc(2026),
            outcome: 'ok',
            durationMs: 2000,
            cost: const Cost(0.5, 0)),
      ],
      waitingFor: 'spec',
      pending: const {'kind': 'spec', 'spec': {'text': 't'}, 'questions': []},
    );
    await pumpView(tester, view: view);
    final p = painterOf(tester);
    expect(p.current, 'approve_spec');
    expect(stageCaption(p.finished['shape']!), '2.0 s · \$0.50\nok');
    await pumpView(tester, view: view, details: false);
    expect(find.text('Answer the spec'), findsOneWidget);
  });

  test('RunProgress drops a seq it has seen', () {
    resetSeq();
    final a = ev('stage_started', stage: 'build');
    final p = const RunProgress().apply(a).apply(a);
    expect(p.log, hasLength(1));
  });

  // M24 B3: the reason in plain words, never the engine's code.
  for (final (reason, words) in [
    ('cap:steps', 'the run reached its limit on steps'),
    ('loop: a file went back to an earlier state twice',
        'the build went in circles: a file went back to an earlier state twice'),
    ('stall: 6 steps with no new criterion passing',
        'the build made no progress: 6 steps with no new criterion passing'),
  ]) {
    testWidgets('D16: a stopped run shows its reason "$reason"', (tester) async {
      await pumpView(tester,
          view: RunView(
            summary: summary('r1', status: 'stopped', stage: 'build', stopReason: reason),
            stages: const [],
          ),
          details: false);
      // M48 S1: why it stopped is its own row's value.
      final status = tester.widget<Text>(find.byKey(const Key('status-stopped'))).data!;
      // M29 A2: the state is on the chip; the line keeps the reason.
      expect(find.descendant(of: find.byKey(const Key('run-status-chip')), matching: find.text('Stopped')),
          findsOneWidget);
      expect(status, words);
    });
  }
}
