// M40 R1, R2 (docs/milestones/M40.criteria.md): the running processes without a card. Their
// items (M43 F3: under the To do card, each a glass tile; M49 R1–R5: pills a quarter of it
// wide, four under each card, every one shown) in rows from the left; in one column (M49 R7)
// a "+N more" item opening the board in a dialog when they do not fit and "Nothing running"
// without any; M48 P1: no "Running" heading, an (i) on each item. Each item about
// twice as wide as tall: agent and project, branch and elapsed, the vendor dot; the last line
// of output in its tooltip.
import 'package:app_factory_desktop/ui/document_page.dart' show DocumentPage;
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_dashboard_test.dart' show sectionText;
import 'm34_board_test.dart' show boardJson;
import 'm34_dashboard_test.dart' show pumpDashboard;
import 'm37_dashboard_test.dart' show boardWith, withBoard, work;

const wide = Size(1920, 1200);

/// M49 R7: one column, where "+N more" and "Nothing running" stay.
const oneColumn = Size(1100, 1000);

/// Every process item on the page, by its index.
List<int> shownProcesses() => [
  for (var i = 0; i < 200; i++)
    if (find.byKey(Key('process-$i')).evaluate().isNotEmpty) i,
];

List<int> shownRunners() => [
  for (var i = 0; i < 20; i++)
    if (find.byKey(Key('runner-$i')).evaluate().isNotEmpty) i,
];

void main() {
  group('R1 the items without a card (M43 F3: under the To do card)', () {
    testWidgets('no card or heading box; a small "Running" heading with its (i); under the To do card', (
      tester,
    ) async {
      await pumpDashboard(
        tester,
        withBoard(
          running: [
            work(0),
            work(1),
            work(2, agent: 'gpt-6'),
          ],
        ),
        size: wide,
      );
      expect(find.byKey(const Key('processes')), findsNothing, reason: 'the white card is gone');
      for (var i = 0; i < 3; i++) {
        expect(
          find.ancestor(of: find.byKey(Key('process-$i')), matching: find.byType(MilkyGlass)),
          findsNothing,
          reason: 'no milky card around the items',
        );
        // M43 F3: no glass around the items; each is its own glass tile.
        expect(find.ancestor(of: find.byKey(Key('process-$i')), matching: find.byType(GlassPanel)), findsNothing);
      }
      // M48 P1, P2 (Jan): no "Running" line; each item carries the (i).
      expect(find.text('Running'), findsNothing);
      for (var i = 0; i < 3; i++) {
        expect(
          tester.widget<HelpTip>(find.descendant(of: find.byKey(Key('process-$i')), matching: find.byType(HelpTip))).topic,
          HelpTopic.dashboardRunning,
        );
      }
      // M43 F3: under the To do card in the left column (M40: under Live), each its own glass.
      // M49 R2, R8: a page margin under it.
      final left = tester.getRect(find.byKey(const Key('dashboard-left')));
      final right = tester.getRect(find.byKey(const Key('dashboard-right')));
      for (var i = 0; i < 3; i++) {
        final r = tester.getRect(find.byKey(Key('process-$i')));
        expect(r.top, moreOrLessEquals(left.bottom + DocumentPage.outerMargin(1000), epsilon: 0.5), reason: 'right under the To do card');
        expect(r.left >= left.left - 0.5 && r.right <= left.right + 0.5, isTrue, reason: 'process $i in the left column');
        expect(right.overlaps(r), isFalse, reason: 'not under Live');
      }
      // In rows from the left.
      final a = tester.getRect(find.byKey(const Key('process-0')));
      final b = tester.getRect(find.byKey(const Key('process-1')));
      expect(a.left - left.left, lessThan(2), reason: 'from the left');
      expect(b.top, moreOrLessEquals(a.top));
      expect(b.left, greaterThan(a.right));
      // M51 P2 (was M49 R2, only the To do card shorter): both cards end one gap above the row.
      expect(right.bottom, moreOrLessEquals(left.bottom, epsilon: 0.5));
      expect(a.top - left.bottom, moreOrLessEquals(DocumentPage.outerMargin(1000), epsilon: 0.5));
      expect(tester.takeException(), isNull);
    });

    // M49 R5: with two columns every item shows, in rows of nine (m49_waiting_test.dart);
    // "+N more" and its dialog stay in one column (R7).
    testWidgets('two columns: every item, no "+N more"', (tester) async {
      const processes = 40;
      final fake = withBoard(running: [for (var i = 0; i < processes; i++) work(i)]);
      final runners = fake.boardValue!.runners.where((r) => !r.finished).length;
      await pumpDashboard(tester, fake, size: wide);
      expect(shownProcesses().length, processes);
      expect(shownRunners().length, runners, reason: 'the runners after the processes');
      expect(find.byKey(const Key('running-more')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('one column, more than fit: two rows, then "+N more" opens the board in a dialog', (tester) async {
      const processes = 40;
      final fake = withBoard(running: [for (var i = 0; i < processes; i++) work(i)]);
      final runners = fake.boardValue!.runners.where((r) => !r.finished).length;
      final total = processes + runners;
      await pumpDashboard(tester, fake, size: oneColumn);
      final single = tester.getRect(find.byKey(const Key('dashboard-single')));
      final shown = shownProcesses();
      expect(shown.length, greaterThan(1));
      expect(shown.length, lessThan(total));
      final more = find.byKey(const Key('running-more'));
      expect(more, findsOneWidget);
      expect(shownRunners(), isEmpty, reason: 'the runners come after the processes');
      expect(sectionText(tester, 'running-more'), contains('+${total - shown.length} more'));
      final rows = {for (final i in shown) tester.getRect(find.byKey(Key('process-$i'))).top.round()};
      expect(rows.length, RunningItems.unboundedRows);
      final m = tester.getRect(more);
      expect(m.left >= single.left - 0.5 && m.right <= single.right + 0.5, isTrue, reason: 'under the one sheet');
      await tester.ensureVisible(more);
      await tester.pumpAndSettle();
      await tester.tap(more);
      await tester.pumpAndSettle();
      final dialog = find.byKey(const Key('running-dialog'));
      expect(dialog, findsOneWidget);
      for (var i = 0; i < processes; i++) {
        expect(
          find.descendant(of: dialog, matching: find.byKey(Key('board-process-$i'))),
          findsOneWidget,
          reason: '$i',
        );
      }
      for (var i = 0; i < runners; i++) {
        expect(find.descendant(of: dialog, matching: find.byKey(Key('board-runner-$i'))), findsOneWidget);
      }
      expect(sectionText(tester, 'running-dialog'), contains('last line 39'));
      expect(tester.takeException(), isNull);
    });

    // M49 R1: with two columns no line (m49_waiting_test.dart). M51 P1: in one column too,
    // the card's Processes block says it, nothing under the card.
    testWidgets('none running: "Nothing is running right now." in the card (one column)', (tester) async {
      final fake = withBoard()
        ..boardValue = BoardView.fromResponse({
          'board': {...boardJson, 'running': [], 'runners': []},
          'read_at': '2026-12-12T22:00:01+01:00',
        });
      await pumpDashboard(tester, fake, size: oneColumn);
      final line = find.byKey(const Key('running-none'));
      expect(tester.widget<Text>(line).data, 'Nothing is running right now.');
      expect(find.descendant(of: find.byKey(const Key('dashboard-single')), matching: line), findsOneWidget);
      expect(find.text('Nothing running'), findsNothing);
      expect(find.byKey(const Key('process-0')), findsNothing);
      expect(find.byKey(const Key('running-more')), findsNothing);
    });

    testWidgets('without a board (404) nothing is shown', (tester) async {
      await pumpDashboard(tester, withBoard()..boardValue = null, size: wide);
      expect(find.byKey(const Key('running')), findsNothing);
    });

    testWidgets('a new read updates the items', (tester) async {
      final fake = withBoard(running: [work(0)]);
      await pumpDashboard(tester, fake, size: wide);
      expect(find.byKey(const Key('process-1')), findsNothing);
      fake.boardValue = boardWith(running: [work(0), work(1)]);
      await tester.pump(boardEvery);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('process-1')), findsOneWidget);
    });

    for (final size in [const Size(1400, 1000), const Size(1000, 900)]) {
      testWidgets('at ${size.width.toInt()} px nothing overflows', (tester) async {
        await pumpDashboard(tester, withBoard(running: [for (var i = 0; i < 12; i++) work(i)]), size: size);
        expect(find.byKey(const Key('running')), findsOneWidget); // M48 P1: no heading
        expect(find.byKey(const Key('process-0')), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('R2 the compact item', () {
    testWidgets('2:1; agent and project, then branch and elapsed; the vendor dot; the last line in its tooltip', (
      tester,
    ) async {
      await pumpDashboard(
        tester,
        withBoard(
          running: [
            work(0),
            work(1, agent: 'gpt-6-luna'),
          ],
        ),
        size: wide,
      );
      for (final (i, vendor) in const [(0, 'claude'), (1, 'codex')]) {
        final item = find.byKey(Key('process-$i'));
        final r = tester.getRect(item);
        expect(r.width / r.height, inInclusiveRange(1.8, 2.2), reason: 'process $i: ${r.size}');
        final agent = i == 0 ? 'claude' : 'gpt-6-luna';
        final first = tester.getRect(find.descendant(of: item, matching: find.textContaining(agent)));
        final project = tester.getRect(find.descendant(of: item, matching: find.textContaining('project-$i')));
        final branch = tester.getRect(find.descendant(of: item, matching: find.textContaining('branch-$i')));
        final elapsed = tester.getRect(find.descendant(of: item, matching: find.textContaining('${i + 1} min')));
        expect(project.center.dy, moreOrLessEquals(first.center.dy, epsilon: 4), reason: 'agent and project on line 1');
        expect(
          elapsed.center.dy,
          moreOrLessEquals(branch.center.dy, epsilon: 4),
          reason: 'branch and elapsed on line 2',
        );
        expect(branch.top, greaterThan(first.bottom - 1));
        final dot = tester.widget<StateDot>(find.descendant(of: item, matching: find.byType(StateDot)));
        expect(dot.color, PearlCard.dotColor(VendorColors.of(vendor)));
        final tip = tester.widget<Tooltip>(
          find.ancestor(of: find.textContaining(agent), matching: find.byType(Tooltip)).first,
        );
        expect(tip.message, 'last line $i');
        // The last line is in the tooltip only.
        expect(find.descendant(of: item, matching: find.textContaining('last line')), findsNothing);
      }
    });
  });
}
