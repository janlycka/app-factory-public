// M29 D3, D4: the step dialog opened from a label in the Stages diagram shows "What this
// step did" with the engine's summary, above the existing fields, when there is one. The
// summary is data (rule 6): shown as plain text, never as markup.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/document_dialog.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'run_pane_host.dart';

final sequence = find.byKey(const Key('sequence'));
final dialog = find.byType(DocumentDialog);

DateTime at(int seconds) => DateTime.utc(2026, 12, 12, 1, 0, seconds);

StageRow row(String stage, int seconds, {int round = 0, String? summary}) =>
    StageRow(
      stage: stage,
      round: round,
      attempt: 1,
      startedAt: at(seconds),
      endedAt: at(seconds + 1),
      durationMs: 1000,
      cost: const Cost(0, 0),
      outcome: 'ok',
      summary: summary,
    );

Future<void> open(WidgetTester tester, List<StageRow> stages) async {
  tester.view.physicalSize = const Size(1000, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(
    graph: engineGraph(),
    views: {'r1': RunView(summary: summary('r1'), stages: stages)},
  );
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData(platform: TargetPlatform.linux),
      home: RunPaneHost(client: fake, runId: 'r1'),
    ),
  );
  await tester.pumpAndSettle();
  // M54 S1: the sequence shows when chosen on the Chart / Sequence pill.
  await tester.tap(find.byKey(const Key('show-sequence')));
  await tester.pumpAndSettle();
}

Future<void> tapStep(WidgetTester tester, int seconds) async {
  final labels = tester
      .widget<CustomPaint>(sequence)
      .painter!
      .semanticsBuilder!(tester.getSize(sequence));
  final label = labels.singleWhere(
    (s) => s.properties.label!.startsWith(clockWords(at(seconds))),
  );
  final box = tester.renderObject<RenderBox>(sequence);
  await tester.tapAt(box.localToGlobal(label.rect.center));
  await tester.pumpAndSettle();
}

const fixed =
    "Fix round 1 for: the app starts on the emulator. Now passing: 'The list "
    "keeps the last five'. 2 of 2 criteria pass. Changed lib/main.dart.";

void main() {
  test('a stage row reads its summary, and an older engine sends none', () {
    final base = {
      'stage': 'build',
      'round': 1,
      'attempt': 1,
      'started_at': '2026-12-12T01:00:00Z',
    };
    expect(StageRow.fromJson({...base, 'summary': fixed}).summary, fixed);
    expect(StageRow.fromJson(base).summary, isNull);
    expect(StageRow.fromJson({...base, 'summary': 7}).summary, isNull);
  });

  testWidgets('D3 the step dialog shows what the step did above its fields', (
    tester,
  ) async {
    await open(tester, [
      row('intake', 0),
      row('build', 2, round: 1, summary: fixed),
    ]);
    await tapStep(tester, 2);
    expect(dialog, findsOneWidget);
    final heading = find.descendant(
      of: dialog,
      matching: find.text('What this step did'),
    );
    final text = find.descendant(of: dialog, matching: find.text(fixed));
    expect(heading, findsOneWidget);
    expect(text, findsOneWidget);
    final stage = find.descendant(of: dialog, matching: find.text('Stage'));
    expect(tester.getTopLeft(heading).dy, lessThan(tester.getTopLeft(text).dy));
    expect(tester.getTopLeft(text).dy, lessThan(tester.getTopLeft(stage).dy));
  });

  testWidgets('D3 a step without a summary shows no such heading', (
    tester,
  ) async {
    await open(tester, [row('intake', 0), row('build', 2)]);
    await tapStep(tester, 2);
    expect(dialog, findsOneWidget);
    expect(find.text('What this step did'), findsNothing);
    expect(
      find.descendant(of: dialog, matching: find.text('Stage')),
      findsOneWidget,
    );
  });

  testWidgets('D4 markup in a summary is shown as plain text', (tester) async {
    const marked =
        "Added the feature: '<b>bold</b> **star** [link](http://x) \${x}'. "
        'Changed <script>a</script>.dart.';
    await open(tester, [row('build', 2, summary: marked)]);
    await tapStep(tester, 2);
    final shown = tester.widget<Text>(
      find.descendant(of: dialog, matching: find.text(marked)),
    );
    expect(shown.data, marked);
    expect(shown.textSpan, isNull);
    expect(
      find
          .descendant(of: dialog, matching: find.byType(RichText))
          .evaluate()
          .where(
            (e) =>
                (e.widget as RichText).text.toPlainText().contains('bold</b>'),
          ),
      hasLength(1),
    );
  });
}
