// M26 D1 (docs/milestones/M26.criteria.md; the table left Usage in M35 U2): the dashboard's Usage as a two-column table
// (label left, value right, the values in one aligned column, unknown costs in words) and
// "Recent runs" under it in the right column: the 8 latest, newest first, each with its
// app or idea, its status in words and its time, a click opening the run.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';

/// Ten runs, started an hour apart and given in no order: r-0 is the oldest, r-9 the newest.
FakeEngineClient withRuns() {
  final fake = FakeEngineClient()
    ..metricsValue = metrics
    ..appList = [appSummary('a-todo', title: 'Todo', state: 'delivered')];
  final order = [3, 9, 0, 7, 1, 8, 2, 6, 4, 5];
  fake.runList = [
    for (final i in order)
      summary(
        'r-$i',
        status: switch (i) {
          9 => 'stopped',
          8 => 'waiting',
          _ => 'delivered',
        },
        stopReason: i == 9 ? 'cap:cost' : null,
        appId: i == 7 ? 'a-todo' : null,
        idea: 'idea number $i',
        createdAt: DateTime.utc(2026, 12, 10, i),
      ),
  ];
  for (final r in fake.runList) {
    fake.views[r.runId] = RunView(summary: r, stages: const []);
  }
  return fake;
}

Rect rectOf(WidgetTester tester, Finder f) => tester.getRect(f);

void main() {
  // M35 U2: the Usage table left the Usage section; its metrics are the sidebar's
  // indicators (desktop/test/m35_sidebar_test.dart).
  testWidgets('D1 (M35 U2) Usage has no table any more; the metrics are in the sidebar', (tester) async {
    await pumpShell(tester, withRuns(), size: const Size(1920, 1200));
    expect(find.byKey(const Key('usage-table')), findsNothing);
    expect(find.byKey(const Key('dashboard-sidebar')), findsOneWidget);
  });

  testWidgets('D1 an unknown cost is said in words, never \$0 (M35: in the sidebar)', (tester) async {
    final fake = withRuns()
      ..metricsValue = const Metrics(costTodayUsd: null, cost7dUsd: null, cost30dUsd: null, unknownCostCalls30d: 1);
    await pumpShell(tester, fake, size: const Size(1920, 1200));
    final cost = [
      for (final e in find
          .descendant(of: find.byKey(const Key('indicator-cost')), matching: find.byType(Text))
          .evaluate())
        (e.widget as Text).data ?? (e.widget as Text).textSpan!.toPlainText(),
    ].join('\n');
    expect(cost, contains('unknown'));
    expect(cost, contains('today unknown · week unknown'));
    expect(cost, contains('1 call without a cost'));
    expect(cost, isNot(contains('0.00')));
  });

  // M34 D2, D3: the 3 latest (was 8), beside Recent apps (was under Usage).
  testWidgets('D1 Recent runs: beside Recent apps, the 3 latest newest first, in words', (tester) async {
    await pumpShell(tester, withRuns(), size: const Size(1920, 1200));
    final apps = rectOf(tester, find.byKey(const Key('recent-apps')));
    final recent = rectOf(tester, find.byKey(const Key('recent-runs')));
    expect(recent.top, moreOrLessEquals(apps.top), reason: 'beside Recent apps');
    expect(recent.left, greaterThan(apps.right));

    final rows = find.byWidgetPredicate((w) => w is ListTile && '${w.key}'.contains('recent-run-'));
    final ids = [
      for (final e in rows.evaluate()) (e.widget.key! as ValueKey<String>).value.substring('recent-run-'.length),
    ];
    expect(ids, ['r-9', 'r-8', 'r-7']);
    final tops = [for (final id in ids) tester.getTopLeft(find.byKey(Key('recent-run-$id'))).dy];
    expect([...tops]..sort(), tops, reason: 'shown newest first, top to bottom');

    String rowText(String id) => tester
        .widgetList<Text>(find.descendant(of: find.byKey(Key('recent-run-$id')), matching: find.byType(Text)))
        .map((t) => t.data)
        .join('\n');
    expect(rowText('r-9'), contains('idea number 9'));
    expect(rowText('r-9'), contains('Stopped: '));
    expect(rowText('r-9'), isNot(contains('cap:')));
    expect(rowText('r-8'), contains('Waiting for your answer'));
    expect(rowText('r-7'), contains('Todo'), reason: "the app's title when the run has an app");
    expect(rowText('r-7'), contains('Delivered'));
    final t = DateTime.utc(2026, 12, 10, 7).toLocal();
    expect(rowText('r-7'), contains('${t.hour.toString().padLeft(2, '0')}:00'), reason: 'its time');
  });

  testWidgets('D1 a click on a recent run opens that run', (tester) async {
    await pumpShell(tester, withRuns(), size: const Size(1920, 1200));
    await tapKey(tester, 'recent-run-r-8');
    expect(find.byType(RunViewScreen), findsOneWidget);
    expect(tester.widget<RunViewScreen>(find.byType(RunViewScreen)).runId, 'r-8');
  });

  testWidgets('D1 no runs yet: Recent runs says so in words', (tester) async {
    await pumpShell(tester, FakeEngineClient()..metricsValue = metrics, size: const Size(1920, 1200));
    final texts = tester
        .widgetList<Text>(find.descendant(of: find.byKey(const Key('recent-runs')), matching: find.byType(Text)))
        .map((t) => t.data ?? '')
        .join('\n');
    expect(texts, contains('No runs yet'));
  });
}
