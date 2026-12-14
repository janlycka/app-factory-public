// M43 F1–F5 (docs/milestones/M43.criteria.md), from Jan's running Linux app: the carousels
// turn in the wide layout, in the full shell with the polls running; the production line
// band fits its glass in one column; the running items under the To do card as glass tiles;
// the two cards' first headings level; each To do item on its own pearl card.
import 'package:app_factory_desktop/ui/document_page.dart' show DocumentPage;
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/usage_chart.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';
import 'm34_board_test.dart' show boardJson;
import 'm34_dashboard_test.dart' show pumpDashboard;
import 'm37_dashboard_test.dart' show boardWith, withBoard, work;
import 'm40_sidebar_test.dart' show shownIn;

const wide = Size(1920, 1200);

/// The shell without settling: with runs building, the production line animates.
Future<void> pumpBusyShell(WidgetTester tester, FakeEngineClient fake, Size size) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData(pageTransitionsTheme: noPageTransitions),
      home: HomeShell(client: fake),
    ),
  );
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Three apps building, three delivered, at Build: markers on the line.
FakeEngineClient busy() {
  final fake = withBoard(running: [work(0), work(1)])..metricsValue = metrics;
  fake.runList = [
    for (var i = 0; i < 6; i++)
      summary(
        'r-$i',
        status: i < 3 ? 'running' : 'delivered',
        stage: i < 3 ? 'build' : null,
        appId: 'a-$i',
        createdAt: DateTime.utc(2026, 12, 10, i),
      ),
  ];
  return fake;
}

Rect rectOf(Element e) {
  final box = e.renderObject! as RenderBox;
  return MatrixUtils.transformRect(box.getTransformTo(null), Offset.zero & box.size);
}

void main() {
  group('F1 the carousels turn in the wide layout', () {
    // M46 C1: a turn every 18 s, so 60 s to see every slide.
    testWidgets('in the shell at 1920x1200, with the board and metrics polled, over 60 s', (tester) async {
      final fake = withBoard(running: [work(0)])..metricsValue = metrics;
      await pumpShell(tester, fake, size: wide);
      final sidebar = find.byKey(const Key('dashboard-sidebar'));
      expect(sidebar, findsOneWidget);
      // Beside the columns: the wide layout.
      expect(tester.getRect(sidebar).left, greaterThan(tester.getRect(find.byKey(const Key('dashboard-right'))).right));
      final ids = [for (final (id, _) in DashboardSidebar.carousels) id];
      final states = {for (final id in ids) id: <State>{}};
      final seen = {for (final id in ids) id: <String>{}};
      final polls = fake.boardCalls;
      for (var t = 0; t < 600; t++) {
        // The board changes between polls, so the page is laid out again after each.
        if (t % 50 == 0) fake.boardValue = boardWith(running: [for (var i = 0; i <= (t ~/ 50) % 3; i++) work(i)]);
        await tester.pump(const Duration(milliseconds: 100));
        for (final id in ids) {
          states[id]!.add(tester.state(find.byKey(Key(id))));
          seen[id]!.addAll(shownIn(id));
        }
      }
      expect(fake.boardCalls - polls, greaterThanOrEqualTo(5), reason: 'the board was polled');
      for (final (id, slides) in DashboardSidebar.carousels) {
        expect(states[id], hasLength(1), reason: '$id keeps one State through the polls');
        expect(seen[id], slides.toSet(), reason: '$id showed every slide');
      }
      expect(tester.takeException(), isNull);
    });
  });

  group('F2 the production line fits in one column', () {
    for (final width in const [1200.0, 1000.0, 800.0, 640.0, 520.0]) {
      testWidgets('at a ${width.toInt()} px window', (tester) async {
        final errors = <String>[];
        final old = FlutterError.onError;
        FlutterError.onError = (d) => errors.add(d.toString());
        await pumpBusyShell(tester, busy(), Size(width, 1200));
        FlutterError.onError = old;
        expect(find.byKey(const Key('dashboard-single')), findsOneWidget, reason: 'one column');
        // Below 640 the page's other rows are too narrow for their buttons; the band is not.
        final mine = width >= 640 ? errors : [for (final e in errors) if (e.contains('production_line.dart')) e];
        expect(mine, isEmpty);
        final band = find.byKey(const Key('production-line'));
        final glass = tester.getRect(band);
        expect(
          find.descendant(of: band, matching: find.byWidgetPredicate((w) => w is Scrollable)),
          findsNothing,
          reason: 'the stations fit; nothing hidden past the edge',
        );
        final parts = [
          for (final s in const ['intake', 'build', 'deliver']) find.byKey(Key('station-$s')),
          find.byKey(const Key('delivered-tray')),
          find.descendant(of: band, matching: find.byType(Text)),
        ];
        for (final part in parts) {
          for (final e in part.evaluate()) {
            final r = rectOf(e);
            expect(
              r.left >= glass.left - 0.5 && r.right <= glass.right + 0.5 && r.bottom <= glass.bottom + 0.5,
              isTrue,
              reason: '${e.widget} at $r inside the band $glass',
            );
          }
        }
      });
    }
  });

  group('F3 the running items under the To do card', () {
    // M49 R1, R2: pills one gap under the To do card, from its left edge.
    testWidgets('under the To do card from its left edge, each its own glass tile', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0), work(1), work(2, agent: 'gpt-6')]), size: wide);
      final left = tester.getRect(find.byKey(const Key('dashboard-left')));
      final right = tester.getRect(find.byKey(const Key('dashboard-right')));
      // M48 P1, P2 (Jan): no "Running" line; each tile carries the (i).
      expect(find.text('Running'), findsNothing);
      for (var i = 0; i < 3; i++) {
        final item = find.byKey(Key('process-$i'));
        final r = tester.getRect(item);
        expect(r.top, moreOrLessEquals(left.bottom + DocumentPage.outerMargin(1000), epsilon: 0.5), reason: 'under the To do card');
        expect(
          tester.widget<HelpTip>(find.descendant(of: item, matching: find.byType(HelpTip))).topic,
          HelpTopic.dashboardRunning,
        );
        expect(r.left >= left.left - 0.5 && r.right <= left.right + 0.5, isTrue, reason: 'process $i in the left column');
        expect(r.width / r.height, inInclusiveRange(1.8, 2.2), reason: 'process $i 2:1');
        expect(right.overlaps(r), isFalse, reason: 'not under the right card');
        // Its own glass tile, no card around it.
        final glass = find.descendant(of: item, matching: find.byType(GlassPanel));
        expect(glass, findsOneWidget, reason: 'process $i on its own glass');
        expect(tester.getSize(glass), tester.getSize(item));
        expect(find.ancestor(of: item, matching: find.byType(GlassPanel)), findsNothing);
        expect(find.ancestor(of: item, matching: find.byType(MilkyGlass)), findsNothing);
        expect(find.descendant(of: item, matching: find.byType(PearlCard)), findsNothing);
      }
      final a = tester.getRect(find.byKey(const Key('process-0')));
      final b = tester.getRect(find.byKey(const Key('process-1')));
      expect(b.top, moreOrLessEquals(a.top), reason: 'in a row from the left');
      expect(b.left, greaterThan(a.right));
      expect(a.left, moreOrLessEquals(left.left, epsilon: 1));
      // M51 P2 (was M49 R2, only the To do card shorter): both cards end one gap above the row.
      expect(right.bottom, moreOrLessEquals(left.bottom, epsilon: 0.5));
      expect(a.top - left.bottom, moreOrLessEquals(DocumentPage.outerMargin(1000), epsilon: 0.5));
      expect(tester.takeException(), isNull);
    });

    // M49 R5, R7: "+N more" only in one column; with two every pill shows.
    testWidgets('one column, more than two rows: "+N more" opens the board', (tester) async {
      final fake = withBoard(running: [for (var i = 0; i < 30; i++) work(i)]);
      await pumpDashboard(tester, fake, size: const Size(1000, 1200));
      final more = find.byKey(const Key('running-more'));
      expect(more, findsOneWidget);
      final rows = {
        for (var i = 0; i < 30; i++)
          if (find.byKey(Key('process-$i')).evaluate().isNotEmpty) tester.getRect(find.byKey(Key('process-$i'))).top,
      };
      expect(rows.length, RunningItems.unboundedRows);
      await tester.ensureVisible(more);
      await tester.pumpAndSettle();
      await tester.tap(more);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('running-dialog')), findsOneWidget);
    });

    // M49 R1, R7; M51 P1: in one column the sentence is the card's Processes block's, at
    // the card's foot, nothing under the card.
    testWidgets('one column, none running: "Nothing is running right now." in the card, nothing under it',
        (tester) async {
      final fake = withBoard()
        ..boardValue = BoardView.fromResponse({
          'board': {...boardJson, 'running': [], 'runners': []},
          'read_at': '2026-12-12T22:00:01+01:00',
        });
      await pumpDashboard(tester, fake, size: const Size(1000, 1200));
      final none = find.byKey(const Key('running-none'));
      expect(tester.widget<Text>(none).data, 'Nothing is running right now.');
      final single = tester.getRect(find.byKey(const Key('dashboard-single')));
      expect(tester.getRect(none).bottom, lessThan(single.bottom));
      expect(find.text('Nothing running'), findsNothing);
    });

    testWidgets('in one column: under the single card', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0)]), size: const Size(1000, 1200));
      final single = tester.getRect(find.byKey(const Key('dashboard-single')));
      final r = tester.getRect(find.byKey(const Key('process-0')));
      expect(r.top, greaterThan(single.bottom));
      expect(r.left, moreOrLessEquals(single.left, epsilon: 1));
      expect(tester.takeException(), isNull);
    });
  });

  group('F4 the two cards start level', () {
    // M48 H1: the heading is "Trends" now.
    testWidgets('"Trends" level with "To do" at 1920x1200', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0)]), size: wide);
      final todo = tester.getRect(find.text('To do'));
      final usage = tester.getRect(find.text(UsageSection.heading));
      expect(usage.top, moreOrLessEquals(todo.top, epsilon: 1));
    });
  });

  group('F5 each To do item on its own pearl card', () {
    testWidgets('icon, title, detail and its button inside one PearlCard; one click opens it', (tester) async {
      final fake = everyKind()..metricsValue = metrics;
      await pumpShell(tester, fake, size: wide);
      final items = fake.outstandingList.take(3).toList();
      final cards = <Element>{};
      for (final i in items) {
        final button = find.byKey(Key('todo-${i.id}'));
        expect(button, findsOneWidget);
        final card = find.ancestor(of: button, matching: find.byType(PearlCard));
        expect(card, findsOneWidget, reason: '${i.id} on pearl');
        cards.add(card.evaluate().single);
        expect(find.descendant(of: card, matching: find.text(i.title)), findsOneWidget);
        expect(find.descendant(of: card, matching: find.byType(ListTile)), findsOneWidget);
        // The button at the right inside the card.
        final c = tester.getRect(card);
        final b = tester.getRect(button);
        expect(c.contains(b.topLeft) && c.contains(b.bottomRight - const Offset(1, 1)), isTrue);
        expect(c.right - b.right, lessThan(40));
      }
      expect(cards, hasLength(3), reason: 'each its own card');
      await tester.tap(find.byKey(Key('todo-${items.first.id}')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('todo')), findsNothing, reason: 'one click opened the item');
    });
  });
}
