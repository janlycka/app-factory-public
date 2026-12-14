// M27 V1 (docs/milestones/M27.criteria.md, ADR-028 section 5) put the flow diagram on the
// run page itself, in a sheet headed "The run's chart". M29 A3 (Jan, 12 December) took that
// copy out (m29_run_page_test.dart checks it is gone); the Stages view beside the document
// keeps the chart. What stays here: that chart moves with the run (finished stages carry
// their time, cost and outcome, the current stage is marked), and Details still opens the
// sequence and trace.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/sequence_view.dart';
import 'package:app_factory_desktop/ui/trace_view.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261211-flow01';
const flow = Key('diagram'); // the Stages view's chart

Map<String, dynamic> done(int ms, {double cost = 0.02}) => {
      'round': 0,
      'attempt': 1,
      'duration_ms': ms,
      'outcome': 'ok',
      'cost_usd': cost,
      'unknown_calls': 0,
    };

Future<FakeEngineClient> pumpRun(WidgetTester tester, DesktopView level, {double width = 1920}) async {
  tester.view.physicalSize = Size(width, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  resetSeq();
  final fake = FakeEngineClient(views: {
    runId: RunView(
      summary: summary(runId, status: 'running', stage: 'shape', idea: 'a gym log'),
      stages: const [],
    ),
  });
  await tester.pumpWidget(MaterialApp(
    home: ViewLevel(level: level, child: RunViewScreen(client: fake, runId: runId)),
  ));
  await tester.pumpAndSettle();
  return fake;
}

DiagramPainter painter(WidgetTester tester) =>
    tester.widget<CustomPaint>(find.byKey(flow)).painter! as DiagramPainter;

void main() {
  testWidgets('the flow moves with the run: finished stages and the current one', (tester) async {
    final fake = await pumpRun(tester, DesktopView.easy);
    expect(painter(tester).current, isNull);
    for (final s in ['intake', 'shape', 'plan']) {
      fake.eventsController.add(ev('stage_started', runId: runId, stage: s, data: {'round': 0}));
      fake.eventsController.add(ev('stage_finished', runId: runId, stage: s, data: done(1200)));
    }
    fake.eventsController.add(ev('stage_started', runId: runId, stage: 'build', data: {'round': 0}));
    await tester.pumpAndSettle();
    var p = painter(tester);
    expect(p.current, 'build');
    expect(p.finished.keys, containsAll(['intake', 'shape', 'plan']));
    expect(p.finished['plan']!.durationMs, 1200);
    expect(p.finished['plan']!.outcome, 'ok');

    fake.eventsController.add(ev('stage_finished', runId: runId, stage: 'build', data: done(4000)));
    await tester.pumpAndSettle();
    p = painter(tester);
    expect(p.finished.keys, contains('build'));
    expect(p.finished['build']!.durationMs, 4000);
  });

  // M27 N3: Details is on the run page (Stages and Trace beside the document).
  testWidgets('Details still holds the sequence and trace', (tester) async {
    await pumpRun(tester, DesktopView.full);
    // M54 S1: the sequence one click away on the Chart / Sequence pill.
    await tester.tap(find.byKey(const Key('show-sequence')));
    await tester.pumpAndSettle();
    expect(find.byType(SequenceView), findsOneWidget);
    await tester.tap(find.byKey(const Key('show-trace')));
    await tester.pumpAndSettle();
    expect(find.byType(TraceView), findsOneWidget);
  });
}
