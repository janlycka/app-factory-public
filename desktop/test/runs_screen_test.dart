// D3: the Runs screen lists runs with status, current stage and cost (unknown cost shown
// as "unknown", never 0); a row opens its Run view. M48 N1: "New run" is gone.
// D14 (ADR-007 section 6): ideas from the phone on the Runs screen.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<FakeEngineClient> pumpRuns(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: RunsScreen(client: fake)));
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  testWidgets('lists runs with status, stage and cost; unknown cost is "unknown"', (tester) async {
    final fake = FakeEngineClient(runList: [
      summary('r-a', status: 'running', stage: 'build', cost: 0.1234),
      summary('r-b', status: 'waiting', stage: 'shape', cost: 0, unknown: 1),
      summary('r-c', status: 'delivered', stage: 'deliver', cost: 0),
    ]);
    await pumpRuns(tester, fake);

    // M37 N1: the run list shows the title too; this counts the row's.
    expect(find.descendant(of: find.byKey(const Key('run-r-a')), matching: find.text('r-a')), findsOneWidget);
    // M48 T1: a table row per run: the state, stage and cost each in their own column.
    String cell(String key) => tester.widget<Text>(find.byKey(Key(key))).data!;
    expect(cell('run-state-r-a'), 'running');
    expect(cell('run-stage-r-a'), 'build');
    expect(cell('run-cost-r-a'), '\$0.12');

    final b = find.descendant(of: find.byKey(const Key('run-r-b')), matching: find.byType(Text));
    final bText = tester.widgetList<Text>(b).map((t) => t.data).join(' ');
    expect(cell('run-state-r-b'), 'waiting for your answer');
    expect(cell('run-stage-r-b'), 'shape');
    expect(cell('run-cost-r-b'), 'unknown');
    expect(bText, isNot(contains('\$0')));

    expect(cell('run-cost-r-c'), '\$0.00');
  });

  // M48 N1: "New run" is gone; a run starts from New idea, and the empty list says so.
  testWidgets('no "New run": the empty list points to New idea', (tester) async {
    final fake = await pumpRuns(tester, FakeEngineClient());
    expect(find.textContaining('No runs yet'), findsOneWidget);
    expect(find.textContaining('New idea'), findsOneWidget);
    expect(find.byKey(const Key('new-run')), findsNothing);
    expect(find.text('New run'), findsNothing);
    expect(fake.started, isEmpty);
  });

  testWidgets("a run's row opens its Run view", (tester) async {
    final fake = FakeEngineClient(
      runList: [summary('r-x', status: 'waiting', stage: 'shape')],
      views: {
        'r-x': RunView(summary: summary('r-x', status: 'waiting', stage: 'shape'), stages: const []),
      },
    );
    await pumpRuns(tester, fake);
    await tester.tap(find.byKey(const Key('run-r-x')));
    await tester.pumpAndSettle();
    expect(find.byType(RunViewScreen), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('run-title'))).data, 'Run');
  });

  group('ideas from the phone (D14)', () {
    String hhmm(DateTime t) {
      final l = t.toLocal();
      return '${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
    }

    String lineText(WidgetTester tester) =>
        tester.widget<Text>(find.byKey(const Key('ideas-line'))).data!;

    testWidgets('the line shows on, the last check time and auto-start', (tester) async {
      final polled = DateTime.utc(2026, 12, 4, 12, 4);
      await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus(lastPollAt: polled));
      expect(lineText(tester), 'Ideas from the phone: on, last checked ${hhmm(polled)}');
      expect(find.byKey(const Key('check-now')), findsOneWidget);
    });

    testWidgets('auto-start adds "starts runs by itself"', (tester) async {
      await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus(autostart: true));
      expect(lineText(tester), contains('starts runs by itself'));
    });

    testWidgets('the last error is shown in the line', (tester) async {
      await pumpRuns(tester,
          FakeEngineClient()..ideasValue = ideasStatus(lastError: '401 bad credentials'));
      expect(lineText(tester), contains('on'));
      expect(lineText(tester), contains('the last check failed'));
      expect(lineText(tester), contains('401 bad credentials'));
    });

    testWidgets('switched off: the line says off', (tester) async {
      await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus(enabled: false));
      expect(lineText(tester), 'Ideas from the phone: off');
    });

    testWidgets('an engine without /ideas: "off" and nothing else', (tester) async {
      await pumpRuns(tester, FakeEngineClient(runList: [summary('r-a')]));
      expect(lineText(tester), 'Ideas from the phone: off');
      expect(find.byKey(const Key('check-now')), findsNothing);
      expect(find.text('New ideas from the phone'), findsNothing);
      expect(find.textContaining('from phone'), findsNothing);
      expect(find.descendant(of: find.byKey(const Key('run-r-a')), matching: find.text('r-a')), findsOneWidget);
    });

    testWidgets('lists pulled ideas without a run; skipped and started are not listed',
        (tester) async {
      await pumpRuns(
          tester,
          FakeEngineClient()
            ..ideasValue = ideasStatus(ideas: [
              phoneIdea('idea-007', 'a todo app'),
              phoneIdea('idea-006', 'skipped one', state: 'skipped'),
              phoneIdea('idea-005', 'started one', state: 'started', runId: 'r-5'),
            ]));
      expect(find.text('New ideas from the phone'), findsOneWidget);
      expect(find.byKey(const Key('idea-idea-007')), findsOneWidget);
      expect(find.text('a todo app'), findsOneWidget);
      expect(find.textContaining('idea-007'), findsWidgets);
      expect(find.textContaining('received'), findsOneWidget);
      expect(find.text('skipped one'), findsNothing);
      expect(find.text('started one'), findsNothing);
    });

    testWidgets('no new ideas: no section', (tester) async {
      await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus());
      expect(find.text('New ideas from the phone'), findsNothing);
    });

    testWidgets('Start starts the idea, refreshes, and the run shows "from phone"',
        (tester) async {
      final fake = await pumpRuns(
          tester, FakeEngineClient()..ideasValue = ideasStatus(ideas: [phoneIdea('idea-007', 'a todo app')]));
      await tester.tap(find.byKey(const Key('start-idea-idea-007')));
      await tester.pumpAndSettle();
      expect(fake.startedIdeas, ['idea-007']);
      expect(find.byKey(const Key('idea-idea-007')), findsNothing);
      final label = find.byKey(const Key('from-phone-r-phone-1'));
      expect(label, findsOneWidget);
      final text = tester.widget<Text>(label).data!;
      expect(text, contains('from phone'));
      expect(text, contains('idea-007'));
      expect(text, contains('a todo app'));
    });

    testWidgets('Start on an idea that already started (409): refresh and say so',
        (tester) async {
      final fake = FakeEngineClient()
        ..ideasValue = ideasStatus(ideas: [phoneIdea('idea-007', 'a todo app')]);
      await pumpRuns(tester, fake);
      fake.startIdeaError = const EngineRefused(409, 'idea started');
      // Meanwhile the engine started it by itself.
      fake.ideasValue = ideasStatus(
          ideas: [phoneIdea('idea-007', 'a todo app', state: 'started', runId: 'r-auto')]);
      final callsBefore = fake.ideasCalls;
      await tester.tap(find.byKey(const Key('start-idea-idea-007')));
      await tester.pumpAndSettle();
      expect(fake.ideasCalls, greaterThan(callsBefore));
      expect(find.byKey(const Key('idea-idea-007')), findsNothing);
      expect(find.textContaining('already started'), findsOneWidget);
    });

    testWidgets('Check now calls POST /ideas/poll; 409 says a check is already running',
        (tester) async {
      final fake = await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus());
      await tester.tap(find.byKey(const Key('check-now')));
      await tester.pumpAndSettle();
      expect(fake.pollCalls, 1);
      expect(find.textContaining('already running'), findsNothing);

      fake.pollError = const EngineRefused(409, 'busy');
      await tester.tap(find.byKey(const Key('check-now')));
      await tester.pumpAndSettle();
      expect(fake.pollCalls, 2);
      expect(find.textContaining('a check is already running'), findsOneWidget);
    });

    testWidgets('Check now shows what the check pulled', (tester) async {
      final fake = await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus());
      fake.ideasValue = ideasStatus(ideas: [phoneIdea('idea-008', 'a timer')]);
      await tester.tap(find.byKey(const Key('check-now')));
      await tester.pumpAndSettle();
      expect(find.text('a timer'), findsOneWidget);
    });

    testWidgets('refreshes on idea_received and run_started', (tester) async {
      final fake = await pumpRuns(tester, FakeEngineClient()..ideasValue = ideasStatus());
      fake.ideasValue = ideasStatus(ideas: [phoneIdea('idea-008', 'a timer')]);
      fake.eventsController.add(ev('idea_received', data: {'idea_id': 'idea-008', 'title': 'a timer'}));
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.text('a timer'), findsOneWidget);

      fake.ideasValue = ideasStatus(
          ideas: [phoneIdea('idea-008', 'a timer', state: 'started', runId: 'r-8')]);
      fake.runList = [summary('r-8', source: const RunSource.phone('idea-008', 'a timer'))];
      fake.eventsController.add(ev('run_started', runId: 'r-8'));
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('idea-idea-008')), findsNothing);
      expect(find.byKey(const Key('from-phone-r-8')), findsOneWidget);
    });

    testWidgets('a typed run (or one without source) has no "from phone" label', (tester) async {
      await pumpRuns(
          tester,
          FakeEngineClient(runList: [summary('r-t'), summary('r-p', source: const RunSource.phone('idea-1', 'x'))])
            ..ideasValue = ideasStatus());
      expect(find.byKey(const Key('from-phone-r-t')), findsNothing);
      expect(find.byKey(const Key('from-phone-r-p')), findsOneWidget);
    });

    testWidgets('long titles from voice are plain text, cut with an ellipsis', (tester) async {
      final long = 'so I was thinking ${'and then a very long rambling bit ' * 40}<b>bold</b>';
      await pumpRuns(
          tester,
          FakeEngineClient(runList: [summary('r-p', source: RunSource.phone('idea-9', long))])
            ..ideasValue = ideasStatus(ideas: [phoneIdea('idea-9', long)]));
      expect(tester.takeException(), isNull);
      final title = tester.widget<Text>(find.byKey(const Key('idea-title-idea-9')));
      expect(title.data, long);
      expect(title.maxLines, 1);
      expect(title.overflow, TextOverflow.ellipsis);
      final label = tester.widget<Text>(find.byKey(const Key('from-phone-r-p')));
      expect(label.maxLines, 1);
      expect(label.overflow, TextOverflow.ellipsis);
    });
  });
}
