// D16 (ADR-009): the Run view's progress bar, "Criteria: 7 of 11", from `RunView.progress`
// when the run is opened and from `build_progress` events; shown only while the current
// stage is build or checks, hidden otherwise and when there is no progress yet. The guard's
// own events (`guard_stop`, `done_refused`) and unknown events never crash the view.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/run_progress.dart';
import 'package:app_factory_desktop/ui/run_timeline.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

StageRow open(String stage) =>
    StageRow(stage: stage, round: 0, attempt: 1, startedAt: DateTime.utc(2026), cost: const Cost(0, 0));

Future<FakeEngineClient> pumpView(WidgetTester tester, RunView view) async {
  tester.view.physicalSize = const Size(1800, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {'r1': view});
  await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
  await tester.pumpAndSettle();
  return fake;
}

final bar = find.byKey(const Key('criteria-progress'));

String label(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(const Key('criteria-progress-label'))).data!;

double? barValue(WidgetTester tester) => tester
    .widget<LinearProgressIndicator>(
        find.descendant(of: bar, matching: find.byType(LinearProgressIndicator)))
    .value;

void main() {
  setUp(resetSeq);

  test('RunView.progress is read from the payload; missing or odd is null', () {
    Map<String, dynamic> j(Object? progress) => {
          'summary': {
            'run_id': 'r1',
            'created_at': '2026-12-04T20:00:00Z',
            'updated_at': '2026-12-04T20:00:00Z',
            'status': 'running',
          },
          'stages': [],
          'waiting_for': null,
          'pending': null,
          'progress': progress,
        };
    final p = RunView.fromJson(j({'passed': 7, 'total': 11, 'round': 0, 'step': 4, 'extra': 1}))
        .progress!;
    expect((p.passed, p.total, p.round, p.step), (7, 11, 0, 4));
    expect(RunView.fromJson(j(null)).progress, isNull);
    expect(RunView.fromJson(j({'passed': 'x'})).progress, isNull);
    expect(RunView.fromJson(j(null)..remove('progress')).progress, isNull);
  });

  testWidgets('opened during build: the bar shows the snapshot\'s progress', (tester) async {
    await pumpView(
        tester,
        RunView(
          summary: summary('r1', stage: 'build'),
          stages: [open('build')],
          progress: const CriteriaProgress(passed: 7, total: 11),
        ));
    expect(bar, findsOneWidget);
    expect(label(tester), 'Criteria: 7 of 11');
    expect(barValue(tester), closeTo(7 / 11, 1e-9));
  });

  testWidgets('opened during review: no bar, even with progress', (tester) async {
    await pumpView(
        tester,
        RunView(
          summary: summary('r1', stage: 'review'),
          stages: [open('review')],
          progress: const CriteriaProgress(passed: 7, total: 11),
        ));
    expect(bar, findsNothing);
  });

  testWidgets('during build with no progress yet: no bar', (tester) async {
    await pumpView(tester, RunView(summary: summary('r1', stage: 'build'), stages: [open('build')]));
    expect(bar, findsNothing);
  });

  testWidgets('build_progress events move the bar; it shows in build and checks only',
      (tester) async {
    final fake = await pumpView(
        tester, RunView(summary: summary('r1', stage: 'plan'), stages: [open('plan')]));
    fake.eventsController.add(ev('build_progress', stage: 'build', data: {'passed': 1, 'total': 4}));
    await tester.pumpAndSettle();
    expect(bar, findsNothing, reason: 'the current stage is still plan');

    fake.eventsController.add(ev('stage_started', stage: 'build'));
    await tester.pumpAndSettle();
    expect(label(tester), 'Criteria: 1 of 4');

    fake.eventsController.add(ev('build_progress',
        stage: 'build', data: {'round': 0, 'step': 4, 'passed': 3, 'total': 4, 'new': 'x'}));
    await tester.pumpAndSettle();
    expect(label(tester), 'Criteria: 3 of 4');
    expect(barValue(tester), 0.75);

    fake.eventsController.add(ev('stage_finished', stage: 'build', data: {'outcome': 'ok'}));
    await tester.pumpAndSettle();
    expect(bar, findsNothing, reason: 'between stages nothing is current');

    fake.eventsController.add(ev('stage_started', stage: 'checks'));
    await tester.pumpAndSettle();
    expect(label(tester), 'Criteria: 3 of 4');

    fake.eventsController.add(ev('stage_started', stage: 'review'));
    await tester.pumpAndSettle();
    expect(bar, findsNothing);
  });

  testWidgets('zero criteria is an empty bar, not a spinning one', (tester) async {
    await pumpView(
        tester,
        RunView(
          summary: summary('r1', stage: 'build'),
          stages: [open('build')],
          progress: const CriteriaProgress(passed: 0, total: 0),
        ));
    expect(label(tester), 'Criteria: 0 of 0');
    expect(barValue(tester), 0);
  });

  testWidgets('guard_stop, done_refused and unknown events never crash; the run stops',
      (tester) async {
    final fake = await pumpView(
        tester,
        RunView(
          summary: summary('r1', stage: 'build'),
          stages: [open('build')],
          progress: const CriteriaProgress(passed: 2, total: 3),
        ));
    fake.eventsController.add(ev('done_refused', stage: 'build', data: {'failing': ['c03']}));
    fake.eventsController.add(ev('build_progress', stage: 'build', data: {'passed': 'odd'}));
    fake.eventsController.add(ev('something_new', stage: 'build', data: {'x': [1, 2]}));
    fake.eventsController.add(
        ev('guard_stop', stage: 'build', data: {'kind': 'loop:file', 'detail': 'index.html'}));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(label(tester), 'Criteria: 2 of 3', reason: 'an odd build_progress changes nothing');

    // M41 V1: What happened is the run's metro line (TimelineStop), no ListTiles.
    final lines = tester.widgetList<TimelineStop>(find.byType(TimelineStop)).map((t) => t.label).toList();
    expect(lines, contains('Build stopped: a file went back to an earlier state (index.html)'));
    // M14 (ADR-018 section 1.1): a refused "done" is in the Details screen's stage log only.
    expect(lines, isNot(contains('Build said it was done; criteria still failing: c03')));

    fake.eventsController.add(ev('stage_finished', stage: 'build', data: {'outcome': 'failed'}));
    fake.eventsController.add(ev('run_stopped', data: {'reason': 'loop: a file went back'}));
    await tester.pumpAndSettle();
    expect(bar, findsNothing);
  });

  test('guard event words', () {
    resetSeq();
    String line(String kind) =>
        eventLine(ev('guard_stop', stage: 'build', data: {'kind': kind, 'detail': 'd'}));
    expect(line('loop:call'), 'Build stopped: the same tool call was repeated (d)');
    expect(line('loop:check'), 'Build stopped: the same check failed the same way (d)');
    expect(line('stall'), 'Build stopped: no new criterion passed for a while (d)');
    expect(line('loop:new'), 'Build stopped: the build went wrong (d)'); // M24 B3: no code shown
    expect(eventLine(ev('guard_stop')), 'Build stopped by the guard');
    expect(eventLine(ev('done_refused', data: {'failing': 'not a list'})),
        'Build said it was done; criteria still failing');
  });

  test('RunProgress keeps the latest criteria progress', () {
    resetSeq();
    final p = const RunProgress()
        .apply(ev('build_progress', data: {'passed': 1, 'total': 2}))
        .apply(ev('build_progress', data: {'passed': 2, 'total': 2}));
    expect((p.criteria!.passed, p.criteria!.total), (2, 2));
    expect(p.showsCriteria, isFalse, reason: 'no stage is current');
  });
}
