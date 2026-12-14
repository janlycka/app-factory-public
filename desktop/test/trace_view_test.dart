// D2 (M14, ADR-018 section 1.4): the trace table, one row per item with time, stage, what,
// model, tokens in/out, time taken, cost and outcome; "unknown" for an unknown cost, never
// $0; "$0 (own server)", "$0 (scripted)", "–" for tools; the totals line; "and N more not
// shown"; no overflow at 800 px wide.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/trace_view.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261207-abcdef';

List<TraceItem> items() => [
      traceModel(
          start: DateTime.utc(2026, 12, 7, 1, 2, 3),
          stage: 'shape',
          what: 'shape',
          model: 'claude-haiku',
          inputTokens: 5120,
          outputTokens: 812,
          durationMs: 4210,
          costUsd: 0.0123,
          costStatus: 'reported'),
      traceModel(start: DateTime.utc(2026, 12, 7, 1, 2, 9), costUsd: null, costStatus: 'unknown'),
      traceTool(start: DateTime.utc(2026, 12, 7, 1, 2, 10), what: 'write_file', durationMs: 12),
      traceModel(
          start: DateTime.utc(2026, 12, 7, 1, 2, 20),
          stage: 'review',
          what: 'reviewer:taste',
          model: 'qwen3:8b',
          costUsd: 0,
          costStatus: 'local'),
      traceModel(
          start: DateTime.utc(2026, 12, 7, 1, 2, 30),
          stage: 'learn',
          what: 'learner',
          model: 'scripted-light',
          inputTokens: null,
          outputTokens: null,
          costUsd: 0,
          costStatus: 'scripted',
          outcome: 'error',
          error: 'TimeoutError'),
      traceModel(
          start: DateTime.utc(2026, 12, 7, 1, 2, 40),
          what: 'builder:outside',
          model: 'opencode',
          server: 'outside',
          costUsd: null,
          costStatus: 'unknown'),
      traceModel(
          start: DateTime.utc(2026, 12, 7, 1, 2, 50),
          what: 'builder:r1',
          costUsd: 0.004,
          costStatus: 'estimate'),
    ];

Future<FakeEngineClient> pumpTrace(WidgetTester tester, {double width = 1400, RunTrace? trace}) async {
  tester.view.physicalSize = Size(width, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {
    runId: RunView(summary: summary(runId, status: 'delivered'), stages: const []),
  });
  fake.traces[runId] = trace ?? runTrace(runId, items());
  await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: runId)));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('show-trace'))); // M27 N3: the run page's Trace button
  await tester.pumpAndSettle();
  return fake;
}

String cell(WidgetTester tester, int row, int col) =>
    tester.widget<Text>(find.byKey(Key('trace-$row-$col'))).data!;

List<String> rowCells(WidgetTester tester, int row) => [for (var c = 0; c < 8; c++) cell(tester, row, c)];

String hms(DateTime t) => clockWords(t);

void main() {
  test('a stage without a diagram node is capitalised like the labels (library)', () {
    expect(traceStageWords('library', null), 'Library');
    expect(traceStageWords('approve_result', null), 'Approve result');
    expect(traceStageWords(null, null), '-');
  });

  testWidgets('one row per item with every column in plain words', (tester) async {
    final fake = await pumpTrace(tester);
    expect(fake.traceCalls, [runId], reason: 'loaded once on opening');
    await tester.tap(find.text('Stages'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Trace'));
    await tester.pumpAndSettle();
    expect(fake.traceCalls, [runId], reason: 'not again on coming back to the tab');
    expect(find.byKey(const Key('trace-table')), findsOneWidget);
    for (var i = 0; i < items().length; i++) {
      expect(find.byKey(Key('trace-row-$i')), findsOneWidget);
    }
    // In the table (M48 S1: the run's own Cost row is beside it).
    for (final h in ['Time', 'Stage', 'What', 'Model', 'Tokens in / out', 'Time taken', 'Cost', 'Outcome']) {
      expect(find.descendant(of: find.byKey(const Key('trace-scroll')), matching: find.text(h)), findsOneWidget, reason: h);
    }

    expect(rowCells(tester, 0), [
      hms(DateTime.utc(2026, 12, 7, 1, 2, 3)),
      'Shape',
      'shape',
      'claude-haiku',
      '5,120 / 812',
      '4.2 s',
      '\$0.01',
      'ok',
    ]);
    // Unknown cost: "unknown", never $0.
    expect(cell(tester, 1, 6), 'unknown');
    expect((cell(tester, 1, 1), cell(tester, 1, 2)), ('Build', 'builder:r0'));
    // A tool row: no model, no tokens, no cost.
    expect(rowCells(tester, 2).sublist(1), ['Build', 'write_file', '–', '–', '12 ms', '–', 'ok']);
    expect(cell(tester, 3, 6), '\$0 (own server)');
    expect(cell(tester, 4, 6), '\$0 (scripted)');
    expect(cell(tester, 4, 4), '– / –');
    expect(cell(tester, 4, 7), 'error (TimeoutError)');
    final failed = tester.widget<Text>(find.byKey(const Key('trace-4-7')));
    final colors = Theme.of(tester.element(find.byKey(const Key('trace-4-7')))).colorScheme;
    expect(failed.style?.color, colors.error);
    expect(tester.widget<Text>(find.byKey(const Key('trace-0-7'))).style?.color, isNot(colors.error));
    // An outside builder's totals row.
    expect((cell(tester, 5, 3), cell(tester, 5, 6)), ('outside builder', 'unknown'));
    expect(cell(tester, 6, 6), '\$0.0040');

    for (var r = 0; r < items().length; r++) {
      expect(cell(tester, r, 6), isNot(anyOf('\$0', '\$0.00')), reason: 'row $r');
    }
  });

  testWidgets('the totals line, and how many were left out', (tester) async {
    final trace = RunTrace(
      runId: runId,
      items: items(),
      totals: const TraceTotals(
          modelCalls: 14,
          toolCalls: 31,
          inputTokens: 50210,
          outputTokens: 6120,
          tokensMissing: 0,
          cost: Cost(0.12, 3)),
      truncated: 12,
    );
    await pumpTrace(tester, trace: trace);
    expect(tester.widget<Text>(find.byKey(const Key('trace-totals'))).data,
        '14 model calls, 31 tool calls, 50,210 tokens in, 6,120 out, cost \$0.12 + unknown');
    expect(find.text('and 12 more not shown'), findsOneWidget);
  });

  testWidgets('all unknown totals read "unknown"; nothing left out shows no line', (tester) async {
    final trace = RunTrace(
      runId: runId,
      items: [traceModel(costUsd: null)],
      totals: const TraceTotals(
          modelCalls: 1, toolCalls: 0, inputTokens: 5120, outputTokens: 812, tokensMissing: 1, cost: Cost(0, 1)),
    );
    await pumpTrace(tester, trace: trace);
    expect(tester.widget<Text>(find.byKey(const Key('trace-totals'))).data,
        '1 model call, 0 tool calls, 5,120 tokens in, 812 out (1 call without token counts), cost unknown');
    expect(find.byKey(const Key('trace-truncated')), findsNothing);
  });

  testWidgets('no overflow at 800 px wide; the table scrolls sideways', (tester) async {
    await pumpTrace(tester, width: 800);
    expect(tester.takeException(), isNull);
    expect(find.byKey(const Key('trace-scroll')), findsOneWidget);
    await tester.drag(find.byKey(const Key('trace-scroll')), const Offset(-600, 0));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('Outcome'), findsOneWidget);
  });

  testWidgets('Reload asks again; an engine without the route says so', (tester) async {
    final fake = await pumpTrace(tester);
    fake.traces[runId] = runTrace(runId, [traceTool()]);
    await tester.tap(find.byKey(const Key('trace-reload')));
    await tester.pumpAndSettle();
    expect(fake.traceCalls, [runId, runId]);
    expect(find.byKey(const Key('trace-row-1')), findsNothing);
    expect(find.byKey(const Key('trace-row-0')), findsOneWidget);

    fake.traceMissing = true;
    await tester.tap(find.byKey(const Key('trace-reload')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('trace-table')), findsNothing);
    expect(find.byKey(const Key('trace-missing')), findsOneWidget);
  });

  test('cost words', () {
    expect(traceCostWords(traceModel(costUsd: null, costStatus: 'reported')), 'unknown');
    expect(traceCostWords(traceModel(costUsd: 1.5, costStatus: 'reported')), '\$1.50');
    expect(traceCostWords(traceModel(costUsd: null, costStatus: 'something new')), 'unknown');
    expect(groupDigits(1234567), '1,234,567');
    expect(groupDigits(999), '999');
  });
}
