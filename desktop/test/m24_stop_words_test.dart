// M24 B3: every stop reason the engine can give a run has plain words on the desktop, and
// no code ("cap:…") is shown for any of them. `stopReasons` is the engine's
// `caps.STOP_REASONS`, copied; engine/tests/test_m24_busy_server.py keeps the two the same.
// M24 B1/B2: a stage's log line says when the engine waited before a retry, and a timeout
// in the engine's fixed words.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

/// A reason as the engine sends it: each `{…}` filled in.
String filled(String template) => template.replaceAll(RegExp(r'\{[^}]*\}'), '7');

const unknownWords = "a reason this version does not know (see the run's details)";

StageRow row(String stage, int attempt, String outcome) => StageRow(
      stage: stage,
      round: 0,
      attempt: attempt,
      startedAt: DateTime.utc(2026, 12, 11, 12, attempt),
      endedAt: DateTime.utc(2026, 12, 11, 12, attempt, 30),
      outcome: outcome,
      error: outcome == 'failed' ? serverTimedOut : null,
      cost: const Cost(0, 0),
    );

void main() {
  test('the list is not empty and holds the caps', () {
    expect(stopReasons, containsAll(['cap:retries', 'cap:steps', 'cap:time', 'cap:cost']));
  });

  for (final template in stopReasons) {
    test('"$template" has plain words, no code', () {
      final reason = filled(template);
      final why = stopWhy(reason);
      expect(why, isNot(unknownWords));
      expect(why, isNot('no reason given'));
      expect(why.trim(), isNotEmpty);
      expect(why, isNot(contains('cap:')));
      expect(why, isNot(contains('refused:')));
      expect(RegExp(r'^[a-z][a-z_-]*:').hasMatch(why), isFalse, reason: why);
      expect(why, isNot(contains(r'$1')));
      if (template.contains('{')) expect(why, contains('7'));
      expect(stopWords(reason), startsWith('Stopped: '));
    });
  }

  test('cap:retries names how many times the step failed', () {
    expect(stopWords('cap:retries', failures: 3),
        "Stopped: a step failed 3 times in a row (see the run's details)");
    expect(stopWhy('cap:retries'), contains('several times in a row'));
    // FACTORY_MAX_RETRIES=0: one failure stops the run.
    expect(stopWhy('cap:retries', failures: 1),
        "a step failed (retries are off, see the run's details)");
    expect(retryFailures([row('intake', 1, 'ok'), row('shape', 1, 'failed')]), 1);
    expect(retryFailures([row('intake', 1, 'ok'), for (var i = 1; i <= 3; i++) row('shape', i, 'failed')]), 3);
    expect(retryFailures([row('intake', 1, 'ok')]), isNull);
  });

  test('an unknown code is never shown; an unknown sentence is', () {
    expect(stopWhy('cap:something-new'), unknownWords);
    expect(stopWhy('Paused by request'), 'Paused by request');
    expect(stopWhy(null), 'no reason given');
  });

  test('the run_stopped log line uses the words', () {
    final e = EngineEvent(
      seq: 1,
      runId: 'r1',
      at: DateTime.utc(2026, 12, 11),
      type: 'run_stopped',
      data: const {'reason': 'cap:time'},
    );
    expect(eventLine(e), 'Run stopped: the run reached its time limit');
  });

  test('B1/B2: a stage log line shows the wait and the timeout', () {
    EngineEvent finished(Map<String, dynamic> extra) => EngineEvent(
          seq: 1,
          runId: 'r1',
          at: DateTime.utc(2026, 12, 11),
          type: 'stage_finished',
          stage: 'shape',
          data: {'outcome': 'failed', 'duration_ms': 1000, 'cost_usd': 0.0, ...extra},
        );
    final waited = eventLine(finished({
      'error': serverTimedOut,
      'wait': {'seconds': 5, 'why': 'the model server failed (HTTP 504)'},
    }));
    expect(waited, contains('(the model server timed out)'));
    expect(waited, contains('then waited 5 s (the model server failed (HTTP 504))'));
    final capped = eventLine(finished({
      'error': 'ModelTransientError',
      'wait': {'seconds': 0, 'needed': 15, 'why': 'the model server is busy (HTTP 429)'},
    }));
    expect(capped, contains('no time left to wait 15 s'));
    expect(eventLine(finished({})), isNot(contains('wait')));
  });

  for (final template in stopReasons) {
    testWidgets('the Run view shows no code for "$template"', (tester) async {
      tester.view.physicalSize = const Size(1800, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final fake = FakeEngineClient(views: {
        'r1': RunView(
          summary: summary('r1', status: 'stopped', stage: 'shape', stopReason: filled(template)),
          stages: [row('intake', 1, 'ok'), for (var i = 1; i <= 3; i++) row('shape', i, 'failed')],
        ),
      });
      await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
      await tester.pumpAndSettle();
      final texts = tester
          .widgetList<Text>(find.byType(Text))
          .map((t) => t.data ?? t.textSpan?.toPlainText() ?? '')
          .join('\n');
      expect(texts, isNot(contains('cap:')));
      expect(texts, isNot(contains('refused:')));
      expect(texts, contains(stopWhy(filled(template), failures: 3)));
      if (template == 'cap:retries') expect(texts, contains('failed 3 times in a row'));
    });
  }
}
