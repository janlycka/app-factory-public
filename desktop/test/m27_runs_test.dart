// M27 N1, N2 (docs/milestones/M27.criteria.md Part 2): Runs with the search bar of Apps
// (filtered here, word-prefix, over title, idea, request, status words and id), the runs as
// equal cards in columns in their state colour, each with its date as dd.MM.yy HH:mm; one
// helper (shortDate) for the dates of Runs and the dashboard, and no ISO date left on them.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/dates.dart';
import 'package:app_factory_desktop/ui/glass.dart' show PearlCard, StateDot;
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';

const window = Size(1920, 1200);

final iso = RegExp(r'\d{4}-\d{2}-\d{2}');

Future<void> pumpRuns(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = window;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: RunsScreen(client: fake)));
  await tester.pumpAndSettle();
}

FakeEngineClient fiveRuns() => FakeEngineClient(runList: [
      summary('r-1', status: 'running', idea: 'a kitchen timer', createdAt: DateTime(2026, 12, 11, 14, 5)),
      summary('r-2', status: 'waiting', request: 'add a dark mode', createdAt: DateTime(2026, 12, 10, 9, 30)),
      summary('r-3', status: 'delivered', idea: 'a shopping list', createdAt: DateTime(2026, 1, 2, 3, 4)),
      summary('r-4', status: 'stopped', stopReason: 'cap:cost', idea: 'timetable', createdAt: DateTime(2025, 12, 31, 23, 59)),
      summary('r-5', status: 'interrupted', source: const RunSource.phone('idea-007', 'Plant watering')),
    ]);

/// Every text on screen.
List<String> texts(WidgetTester tester) => [
      for (final t in tester.widgetList<Text>(find.byType(Text))) t.data ?? t.textSpan?.toPlainText() ?? '',
    ];

Future<void> search(WidgetTester tester, String q) async {
  await tester.enterText(find.byKey(const Key('search')), q);
  await tester.pump(const Duration(milliseconds: 310));
  await tester.pumpAndSettle();
}

Set<String> shownRuns(WidgetTester tester) => {
      // M48 T1: the runs are the table's rows (an InkWell keyed by the run).
      for (final e in find.byWidgetPredicate((w) => w is InkWell && '${w.key}'.startsWith("[<'run-")).evaluate())
        (e.widget.key! as ValueKey<String>).value.substring(4),
    };

void main() {
  setUp(resetSeq);

  test('N2 shortDate: dd.MM.yy HH:mm in local time', () {
    expect(shortDate(DateTime(2026, 12, 11, 14, 5)), '11.12.26 14:05');
    expect(shortDate(DateTime(2027, 1, 2, 3, 4)), '02.01.27 03:04');
    final utc = DateTime.utc(2026, 12, 11, 12);
    expect(shortDate(utc), shortDate(utc.toLocal()));
    expect(shortDay(DateTime(2026, 12, 4)), '04.12.26');
  });

  test('N1 word-prefix: every word starts a word of the text', () {
    expect(prefixMatches('kit tim', 'a kitchen timer'), isTrue);
    expect(prefixMatches('itchen', 'a kitchen timer'), isFalse, reason: 'not inside a word');
    expect(prefixMatches('KITCHEN', 'a kitchen timer'), isTrue);
    expect(prefixMatches('', 'anything'), isTrue);
  });

  testWidgets('N1 equal rows, in their colour, each with its short date', (tester) async {
    final fake = fiveRuns();
    await pumpRuns(tester, fake);
    final rects = [for (final r in fake.runList) tester.getRect(find.byKey(Key('run-${r.runId}')))];
    for (final r in rects) {
      expect(r.size, rects.first.size);
    }
    // M48 T1: a table, one row per run (no columns of cards).
    expect({for (final r in rects) r.left}.length, 1, reason: 'one row per run');
    for (final r in fake.runList) {
      // M48 T1: the state's colour is the row's dot.
      final dot = find.descendant(of: find.byKey(Key('run-${r.runId}')), matching: find.byType(StateDot));
      expect(tester.widget<StateDot>(dot).color, PearlCard.dotColor(runColor(r.status).stripe));
      final date = tester.widget<Text>(find.byKey(Key('run-date-${r.runId}'))).data!;
      expect(date, contains(shortDate(r.createdAt)), reason: r.runId);
    }
    expect(find.byKey(const Key('legend')), findsOneWidget);
  });

  testWidgets('N1 the search filters here over title, idea, request, status words and id',
      (tester) async {
    await pumpRuns(tester, fiveRuns());
    await search(tester, 'kitch');
    expect(shownRuns(tester), {'r-1'});
    await search(tester, 'dark');
    expect(shownRuns(tester), {'r-2'}, reason: 'the request');
    await search(tester, 'waiting for');
    expect(shownRuns(tester), {'r-2'}, reason: 'status words');
    await search(tester, 'plant');
    expect(shownRuns(tester), {'r-5'}, reason: 'the phone idea');
    await search(tester, 'r-4');
    expect(shownRuns(tester), {'r-4'}, reason: 'the id');
    await search(tester, 'time');
    expect(shownRuns(tester), {'r-1', 'r-4'}, reason: 'timer and timetable');
    await search(tester, 'nothing here');
    expect(shownRuns(tester), isEmpty);
    expect(find.byKey(const Key('no-match')), findsOneWidget);
    await tester.tap(find.byKey(const Key('search-clear')));
    await tester.pumpAndSettle();
    expect(shownRuns(tester), hasLength(5));
  });

  testWidgets('N2 no ISO date on Runs', (tester) async {
    await pumpRuns(tester, fiveRuns());
    expect(texts(tester).where(iso.hasMatch), isEmpty);
  });

  testWidgets('N2 no ISO date on the dashboard (To do, Recent apps, Recent runs)', (tester) async {
    final fake = fiveRuns()
      ..appList = [appSummary('a-1', title: 'Timer', outstanding: [item('spec', runId: 'r-1')])]
      ..outstandingList = [item('spec', runId: 'r-1', since: DateTime(2026, 12, 11, 14, 5))];
    await pumpShell(tester, fake, size: window);
    final all = texts(tester);
    expect(all.where(iso.hasMatch), isEmpty, reason: all.where(iso.hasMatch).join('\n'));
    expect(all.where((t) => t.contains('11.12.26 14:05')), isNotEmpty, reason: 'the dates as shortDate');
  });
  group('N2 no ISO date on Inbox and Rulebook', () {
    const history = [
      {'at': '2026-12-04T23:10:00Z', 'status': 'approved', 'decision': 'approve', 'by': 'jan', 'reason': 'fine'},
    ];
    FakeEngineClient rules() => FakeEngineClient()
      ..ruleList = [
        makeRule('demo-001', status: 'approved', history: history),
        makeRule('learned-001', history: history),
      ];

    Future<void> pumpScreen(WidgetTester tester, Widget screen) async {
      tester.view.physicalSize = window;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: screen)));
      await tester.pumpAndSettle();
    }

    void expectNoIso(WidgetTester tester) {
      final all = texts(tester);
      expect(all.where(iso.hasMatch), isEmpty, reason: all.where(iso.hasMatch).join('\n'));
    }

    testWidgets('the Inbox', (tester) async {
      await pumpScreen(tester, InboxScreen(client: rules()));
      expect(texts(tester).where((t) => t.contains('04.12.26')), isNotEmpty, reason: 'the date as shortDay');
      expectNoIso(tester);
    });

    testWidgets('the Rulebook and a rule dialog', (tester) async {
      await pumpScreen(tester, RulebookScreen(client: rules()));
      expectNoIso(tester);
      await tester.tap(find.byKey(const Key('rule-demo-001')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('rule-dialog')), findsOneWidget);
      expect(texts(tester).where((t) => t.contains('04.12.26')), isNotEmpty, reason: 'the source date');
      expectNoIso(tester);
    });
  });
}
