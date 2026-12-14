// M41 L1, L2 (docs/milestones/M41.criteria.md): the Runs tab keeps a glass column on the
// left, now holding what Apps' control panel holds for runs: the search with its (i), and
// the "Ideas from the phone" line with Check now; the "Runs by time" chain is gone. The
// runs, in the white container (kept), look like the apps in Apps' list mode: the same
// card widget and layout (icon, title, state, a line of detail, chevron), one run per
// card, in its state's look.
import 'package:app_factory_desktop/ui/app_thumb.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/card_grid.dart';
import 'package:app_factory_desktop/ui/dates.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm27_runs_test.dart' show fiveRuns, pumpRuns, search;

final panel = find.byKey(const Key('runs-panel'));
final sheet = find.byKey(const Key('page-sheet'));

Finder inPanel(Finder f) => find.descendant(of: panel, matching: f);

// M48 T1: the runs are the table's rows (an InkWell keyed by the run), not cards.
Set<String> shownRuns(WidgetTester tester) => {
      for (final e in find.byWidgetPredicate((w) => w is InkWell && '${w.key}'.startsWith("[<'run-")).evaluate())
        (e.widget.key! as ValueKey<String>).value.substring(4),
    };

void main() {
  setUp(resetSeq);

  testWidgets('L1 a glass column on the navy page, left of the white container, as tall', (tester) async {
    await pumpRuns(tester, fiveRuns());
    expect(panel, findsOneWidget);
    expect(tester.widget(panel), isA<GlassPanel>());
    final p = tester.getRect(panel), s = tester.getRect(sheet);
    // M48 W1: the pane and the sheet are one window, 0 px between them.
    expect(p.right, s.left);
    expect(p.width, controlPanelWidth, reason: "Apps' control panel's width");
    expect(p.top, s.top);
    expect(p.bottom, s.bottom);
    expect(find.descendant(of: sheet, matching: panel), findsNothing, reason: 'not inside the sheet');
  });

  testWidgets('L1 the column holds the search with its (i), and the phone line with Check now',
      (tester) async {
    await pumpRuns(tester, fiveRuns()..ideasValue = ideasStatus());
    expect(inPanel(find.byKey(const Key('search'))), findsOneWidget);
    expect(inPanel(find.byWidgetPredicate((w) => w is HelpTip && w.topic == HelpTopic.search)), findsOneWidget);
    expect(inPanel(find.byKey(const Key('ideas-line'))), findsOneWidget);
    expect(inPanel(find.byKey(const Key('check-now'))), findsOneWidget);
    expect(inPanel(find.byWidgetPredicate((w) => w is HelpTip && w.topic == HelpTopic.checkNow)), findsOneWidget);
    // Only there: not in the ribbon, not in the sheet.
    expect(find.byKey(const Key('ideas-line')), findsOneWidget);
    expect(find.byKey(const Key('check-now')), findsOneWidget);
    expect(find.descendant(of: sheet, matching: find.byKey(const Key('search'))), findsNothing);
    // The phone line wraps in the column rather than being cut.
    final line = tester.widget<Text>(find.byKey(const Key('ideas-line')));
    expect(line.maxLines, isNot(1));
  });

  testWidgets('L1 the search in the column filters the cards in the sheet', (tester) async {
    await pumpRuns(tester, fiveRuns());
    expect(shownRuns(tester), hasLength(5));
    await search(tester, 'kitch');
    expect(shownRuns(tester), {'r-1'});
    await search(tester, 'nothing here');
    expect(find.byKey(const Key('no-match')), findsOneWidget);
  });

  testWidgets('L1 the "Runs by time" chain is gone', (tester) async {
    await pumpRuns(tester, fiveRuns());
    expect(find.text('Runs by time'), findsNothing);
    expect(find.byKey(const Key('runs-list')), findsNothing);
    for (final id in ['r-1', 'r-2', 'r-3', 'r-4', 'r-5']) {
      expect(find.byKey(Key('runs-list-$id')), findsNothing);
      expect(find.byKey(Key('metro-$id')), findsNothing);
    }
  });

  // M48 T1: one table row per run in the sheet (no cards), its state's colour as a dot.
  testWidgets("L2 one row per run in the sheet, in its state's colour", (tester) async {
    final fake = fiveRuns();
    await pumpRuns(tester, fake);
    expect(shownRuns(tester), {for (final r in fake.runList) r.runId});
    expect(find.byType(StatusCard), findsNothing, reason: 'no pastel cards any more');
    expect(find.byType(GlassCard), findsNothing, reason: 'M48 T1: no cards');
    for (final r in fake.runList) {
      final row = find.byKey(Key('run-${r.runId}'));
      expect(find.descendant(of: sheet, matching: row), findsOneWidget);
      final dot = find.descendant(of: row, matching: find.byType(StateDot));
      expect(tester.widget<StateDot>(dot).color, PearlCard.dotColor(runColor(r.status).stripe), reason: r.runId);
    }
  });

  // M48 T1: a table row: its app's icon, the title, then the state and the date in their
  // own columns to the right, in one line; no chevron.
  testWidgets("L2 the row's layout: icon, title, state, date", (tester) async {
    final fake = fiveRuns()
      ..runList = [
        summary('r-1', status: 'running', stage: 'build', idea: 'a kitchen timer', appId: 'a-1', cost: 0.12,
            createdAt: DateTime(2026, 12, 11, 14, 5)),
      ]
      ..appList = [appSummary('a-1', title: 'Kitchen timer', iconRun: 'r-icon')];
    await pumpRuns(tester, fake);
    final card = find.byKey(const Key('run-r-1'));
    Finder inCard(Finder f) => find.descendant(of: card, matching: f);
    final icon = inCard(find.byType(AppThumb));
    expect(icon, findsOneWidget);
    expect(tester.widget<AppThumb>(icon).iconRun, 'r-icon', reason: "its app's icon");
    final title = inCard(find.text('a kitchen timer'));
    final state = inCard(find.text('running'));
    final detail = find.byKey(const Key('run-date-r-1'));
    expect(inCard(find.byIcon(Icons.chevron_right)), findsNothing);
    expect(tester.widget<Text>(detail).data, contains(shortDate(DateTime(2026, 12, 11, 14, 5))));
    final i = tester.getRect(icon), t = tester.getRect(title), st = tester.getRect(state);
    final d = tester.getRect(detail);
    expect(i.right, lessThan(t.left), reason: 'the icon first');
    expect(t.right, lessThanOrEqualTo(st.left), reason: 'the state right of the title');
    expect(st.right, lessThanOrEqualTo(d.left), reason: 'the date right of the state');
    expect(st.center.dy, closeTo(t.center.dy, 1), reason: 'one line');
  });

  // M48 T1, T3: a row, not a card of an app's height; it still opens on a tap.
  testWidgets("L2 a run's row opens on a tap", (tester) async {
    final fake = fiveRuns()..appList = [appSummary('a-1', title: 'Timer')];
    await pumpRuns(tester, fake);
    final run = find.byKey(const Key('run-r-1'));
    await tester.tap(run);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('run-title')), findsOneWidget, reason: 'the run opened');
  });

  // M48 T1: a row lies flat on the white sheet: no glass of its own.
  testWidgets('L2 the row lies flat on the light sheet', (tester) async {
    await pumpRuns(tester, fiveRuns());
    expect(find.descendant(of: sheet, matching: find.byKey(const Key('run-r-1'))), findsOneWidget);
    expect(
      find.descendant(of: find.byKey(const Key('run-r-1')), matching: find.byType(GlassPanel)),
      findsNothing,
    );
  });
}
