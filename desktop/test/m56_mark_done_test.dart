// M56 D1, E5 (docs/milestones/M56.criteria.md, ADR-033): the question "Mark the idea done in
// the ideas repo" is a To do like the others (its own wording, Approve / Not now), and its
// result shows on the run's page.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/mark_done_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/mark_done.dart';
import 'package:app_factory_desktop/ui/outstanding_actions.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261214-abc123';
const item = Outstanding(
  id: 'mark_done:$runId',
  kind: 'mark_done',
  title: 'Mark the idea done in the ideas repo',
  detail: 'Speedometer',
  appId: 'a-20261214-abc123',
  runId: runId,
);

FakeEngineClient asked() => FakeEngineClient()
  ..markDoneStatus[runId] = const MarkDoneStatus(state: 'asked', ideaId: 'idea-033', repo: 'someone/ideas');

/// A page with one button that opens [item] as every To do list does; the refusal it
/// returns is shown under it.
Future<void> pumpOpener(WidgetTester tester, FakeEngineClient fake) async {
  String? said;
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: StatefulBuilder(
        builder: (context, setState) => Column(children: [
          OutstandingButton(
            key: const Key('open-item'),
            item: item,
            onPressed: () async {
              final s = await openOutstanding(context, fake, item);
              setState(() => said = s);
            },
          ),
          if (said != null) Text(said!, key: const Key('said')),
        ]),
      ),
    ),
  ));
}

void main() {
  test('the item has its own title, icon and verb', () {
    expect(outstandingTitles['mark_done'], 'Mark the idea done in the ideas repo');
    expect(outstandingVerb('mark_done'), 'Approve');
    expect(outstandingIcon('mark_done'), Icons.task_alt);
  });

  test("the answer's line in What happened", () {
    EngineEvent given(String decision) => EngineEvent(
          seq: 1,
          runId: runId,
          at: DateTime.utc(2026, 12, 14),
          type: 'approval_given',
          data: {'kind': 'mark_done', 'decision': decision, 'by': 'person'},
        );
    expect(eventLine(given('approve')), 'Marking the idea done in the ideas repo approved');
    expect(eventLine(given('decline')), 'Marking the idea done in the ideas repo declined');
  });

  testWidgets('the To do opens the question; Approve writes and shows the result', (tester) async {
    final fake = asked();
    await pumpOpener(tester, fake);
    expect(find.text('Mark the idea done in the ideas repo — Speedometer'), findsOneWidget);
    await tester.tap(find.byKey(const Key('open-item')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mark-done-dialog')), findsOneWidget);
    final question = tester.widget<Text>(find.byKey(const Key('mark-done-question'))).data!;
    expect(question, contains('idea-033'));
    expect(question, contains('someone/ideas'));
    expect(question, contains('icons/idea-033.png'));
    expect(find.text('Approve'), findsOneWidget);
    expect(find.text('Not now'), findsOneWidget);

    await tester.tap(find.byKey(const Key('mark-done-approve')));
    await tester.pumpAndSettle();
    expect(fake.markDoneCalls, [(runId, true)]);
    expect(tester.widget<Text>(find.byKey(const Key('mark-done-result'))).data,
        'idea-033 marked done in someone/ideas (commit ccccccc).');
    await tester.tap(find.byKey(const Key('mark-done-close')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mark-done-dialog')), findsNothing);
    expect(find.byKey(const Key('said')), findsNothing);
  });

  testWidgets('Not now declines and closes; nothing is written', (tester) async {
    final fake = asked();
    await pumpOpener(tester, fake);
    await tester.tap(find.byKey(const Key('open-item')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('mark-done-not-now')));
    await tester.pumpAndSettle();
    expect(fake.markDoneCalls, [(runId, false)]);
    expect(fake.markDoneStatus[runId]!.state, 'declined');
    expect(find.byKey(const Key('mark-done-dialog')), findsNothing);
  });

  testWidgets('a failed write is shown in the dialog with its reason', (tester) async {
    final fake = asked()
      ..markDoneAnswer = (id, approve) => const MarkDoneStatus(
          state: 'failed', ideaId: 'idea-033', repo: 'someone/ideas', error: 'conflict: main moved twice');
    await pumpOpener(tester, fake);
    await tester.tap(find.byKey(const Key('open-item')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('mark-done-approve')));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('mark-done-result'))).data,
        'Marking idea-033 done in someone/ideas failed: conflict: main moved twice. You can approve it again.');
  });

  testWidgets("the engine's refusal is shown, the dialog stays", (tester) async {
    final fake = asked()..markDoneError = const EngineRefused(409, 'already answered');
    await pumpOpener(tester, fake);
    await tester.tap(find.byKey(const Key('open-item')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('mark-done-approve')));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('mark-done-error'))).data, 'Not marked: already answered.');
    expect(find.byKey(const Key('mark-done-dialog')), findsOneWidget);
  });

  testWidgets('a status that did not load offers Reload, never Approve', (tester) async {
    final fake = asked()..markDoneLoadError = const EngineRefused(500, 'engine down');
    await pumpOpener(tester, fake);
    await tester.tap(find.byKey(const Key('open-item')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mark-done-error')), findsOneWidget);
    expect(find.byKey(const Key('mark-done-approve')), findsNothing);
    expect(find.byKey(const Key('mark-done-not-now')), findsNothing);
    expect(find.byKey(const Key('mark-done-question')), findsNothing);

    fake.markDoneLoadError = null;
    await tester.tap(find.byKey(const Key('mark-done-reload')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mark-done-error')), findsNothing);
    expect(tester.widget<Text>(find.byKey(const Key('mark-done-question'))).data, contains('idea-033'));
    await tester.tap(find.byKey(const Key('mark-done-approve')));
    await tester.pumpAndSettle();
    expect(fake.markDoneCalls, [(runId, true)]);
  });

  testWidgets('no Approve without an open question naming the idea and the repo', (tester) async {
    for (final status in const [
      MarkDoneStatus(), // not from the ideas repo
      MarkDoneStatus(state: 'asked', repo: 'someone/ideas'), // no idea id
      MarkDoneStatus(state: 'asked', ideaId: 'idea-033'), // no repo
      MarkDoneStatus(state: 'declined', ideaId: 'idea-033', repo: 'someone/ideas'), // answered
    ]) {
      final fake = FakeEngineClient()..markDoneStatus[runId] = status;
      await pumpOpener(tester, fake);
      await tester.tap(find.byKey(const Key('open-item')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('mark-done-dialog')), findsOneWidget);
      expect(find.byKey(const Key('mark-done-approve')), findsNothing, reason: '${status.state}');
      expect(find.byKey(const Key('mark-done-not-now')), findsNothing, reason: '${status.state}');
      await tester.tap(find.byKey(const Key('mark-done-close')));
      await tester.pumpAndSettle();
    }
  });

  group('the line on the run page', () {
    Future<void> pumpLine(WidgetTester tester, FakeEngineClient fake) async {
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: MarkDoneLine(client: fake, runId: runId, detail: 'Speedometer')),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('done: the idea, the repo and the commit', (tester) async {
      final fake = FakeEngineClient()
        ..markDoneStatus[runId] =
            MarkDoneStatus(state: 'done', ideaId: 'idea-033', repo: 'someone/ideas', commit: 'abcdef1' * 5);
      await pumpLine(tester, fake);
      expect(tester.widget<Text>(find.byKey(const Key('mark-done-line-text'))).data,
          'idea-033 marked done in someone/ideas (commit abcdef1).');
      expect(find.byKey(const Key('mark-done-answer')), findsNothing);
    });

    testWidgets('a run not from the ideas repo shows nothing', (tester) async {
      await pumpLine(tester, FakeEngineClient()..markDoneStatus[runId] = const MarkDoneStatus());
      expect(find.byKey(const Key('mark-done-line')), findsNothing);
      await pumpLine(tester, FakeEngineClient()); // an engine without the route
      expect(find.byKey(const Key('mark-done-line')), findsNothing);
    });

    testWidgets('offered (a run delivered before M56): Answer opens the question once', (tester) async {
      final fake = FakeEngineClient()
        ..markDoneStatus[runId] = const MarkDoneStatus(state: 'offered', ideaId: 'idea-033', repo: 'someone/ideas');
      await pumpLine(tester, fake);
      expect(tester.widget<Text>(find.byKey(const Key('mark-done-line-text'))).data,
          'Waiting for your answer: mark idea-033 done in someone/ideas?');
      await tester.tap(find.byKey(const Key('mark-done-answer')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('mark-done-approve')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('mark-done-close')));
      await tester.pumpAndSettle();
      expect(tester.widget<Text>(find.byKey(const Key('mark-done-line-text'))).data,
          'idea-033 marked done in someone/ideas (commit ccccccc).');
      expect(find.byKey(const Key('mark-done-answer')), findsNothing);
    });
  });
}
