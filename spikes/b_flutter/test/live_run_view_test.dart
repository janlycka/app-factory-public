import 'dart:async';

import 'package:b_live_events/engine_event.dart';
import 'package:b_live_events/graph_painter.dart';
import 'package:b_live_events/live_run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

const graph = GraphSpec([
  GraphNode('shape', 'Shape', 'stage'),
  GraphNode('approve_spec', 'Approve spec', 'approval'),
  GraphNode('plan', 'Plan', 'stage'),
  GraphNode('build', 'Build', 'stage'),
  GraphNode('checks', 'Checks', 'stage'),
  GraphNode('review', 'Review', 'stage'),
], [
  GraphEdge('shape', 'approve_spec', 'next'),
  GraphEdge('approve_spec', 'plan', 'next'),
  GraphEdge('plan', 'build', 'next'),
  GraphEdge('build', 'checks', 'next'),
  GraphEdge('checks', 'review', 'next'),
  GraphEdge('review', 'build', 'fix'),
]);

int _seq = 0;
EngineEvent ev(String type, String stage, [double cost = 0]) => EngineEvent(
      seq: ++_seq,
      runId: 'r1',
      type: type,
      stage: stage,
      at: DateTime.utc(2026, 12, 4, 20, 0, _seq),
      costUsd: cost,
    );

GraphPainter painterOf(WidgetTester tester) => tester
    .widget<CustomPaint>(find.byKey(const Key('graph')))
    .painter! as GraphPainter;

void main() {
  setUp(() => _seq = 0);

  testWidgets('fake events move the highlight and fill the log',
      (tester) async {
    final events = StreamController<EngineEvent>();
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: LiveRunView(graph: graph, events: events.stream)),
    ));
    expect(painterOf(tester).current, isNull);

    for (final s in ['shape', 'approve_spec', 'plan', 'build', 'checks', 'review']) {
      events.add(ev('stage_started', s));
      events.add(ev('stage_finished', s, s == 'build' ? 0.4 : 0));
    }
    // Fix round: back to build, still running.
    events.add(ev('stage_started', 'build'));
    await tester.pump();

    final p = painterOf(tester);
    expect(p.current, 'build');
    expect(p.finished, containsAll(['shape', 'plan', 'checks', 'review']));
    expect(p.finished, isNot(contains('build'))); // re-running
    expect(find.textContaining('Now: build'), findsOneWidget);
    expect(find.textContaining('cost \$0.40'), findsOneWidget);
    // Log is newest first.
    expect(find.text('#13 stage_started build'), findsOneWidget);
    expect(find.text('#1 stage_started shape'), findsNothing); // scrolled off
    await tester.dragUntilVisible(find.text('#1 stage_started shape'),
        find.byKey(const Key('log')), const Offset(0, -300));
    expect(find.text('#1 stage_started shape'), findsOneWidget);

    events.add(ev('stage_finished', 'build'));
    await events.close();
    await tester.pump();
    expect(painterOf(tester).current, isNull);
    expect(find.textContaining('Run finished'), findsOneWidget);
  });

  testWidgets('a duplicate seq after reconnect is ignored', (tester) async {
    final first = ev('stage_started', 'shape');
    final events = Stream<EngineEvent>.fromIterable(
        [first, first, ev('stage_finished', 'shape')]);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: LiveRunView(graph: graph, events: events)),
    ));
    await tester.pump();
    expect(find.text('#1 stage_started shape'), findsOneWidget);
    expect(find.textContaining('stage_'), findsNWidgets(2));
  });
}
