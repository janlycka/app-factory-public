// M49 L1–L4 (docs/milestones/M49.criteria.md): "waiting" leaves the production line's
// summary for the sidebar's first tile. The line says only how many build; the Waiting
// tile, still, above the four carousels (first in the narrow row), counts the held runs on
// the line: each app's latest run that waits for an answer or was interrupted.
// R1–R7: the running pills in rows at the bottom (four under each card, one under the
// sidebar), the cards and the sidebar down to the bottom margin; a third card "Running" when
// the screen is wide enough; one column as in M48.

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart' show RunningItems;
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/document_page.dart' show DocumentPage, DocumentSheet;
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/indicator_carousel.dart';
import 'package:app_factory_desktop/ui/notifications.dart';
import 'package:app_factory_desktop/ui/production_line.dart' show heldCounts;
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm34_board_test.dart' show boardJson;
import 'm34_dashboard_test.dart' as m34 show pumpDashboard;
import 'm37_dashboard_test.dart' show withBoard, work;
import 'm40_sidebar_test.dart' show ids, shownIn;
import 'm46_top_test.dart' as m46 show pumpAt;

const wide = Size(1920, 1200);

/// The Dashboard alone, as m34_dashboard_test's pumpDashboard, but a building run glows
/// for ever, so it pumps two seconds instead of settling.
Future<OutstandingFeed> pumpDashboard(WidgetTester tester, FakeEngineClient fake, {Size size = wide}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final feed = OutstandingFeed(client: fake);
  addTearDown(feed.dispose);
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    home: DashboardScreen(client: fake, feed: feed),
  ));
  await feed.refresh();
  await settle(tester);
  return feed;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

final line = find.byKey(const Key('production-line'));
final sidebar = find.byKey(const Key('dashboard-sidebar'));
final tile = find.byKey(const Key('indicator-waiting'));

/// Three apps, each with the latest run of [statuses] (older runs delivered).
FakeEngineClient onLine(List<String> statuses) {
  final fake = FakeEngineClient()..metricsValue = metrics;
  fake.appList = [
    for (var i = 0; i < statuses.length; i++)
      appSummary('a-$i', title: 'App $i', updatedAt: DateTime.utc(2026, 12, 10, i)),
  ];
  fake.runList = [
    for (var i = 0; i < statuses.length; i++) ...[
      // An older run of the same app: the line shows only the latest.
      summary('old-$i', status: 'waiting', stage: 'approve_spec', appId: 'a-$i',
          createdAt: DateTime.utc(2026, 12, 9, i)),
      summary('r-$i', status: statuses[i], stage: 'build', appId: 'a-$i',
          createdAt: DateTime.utc(2026, 12, 10, i)),
    ],
  ];
  return fake;
}

/// The texts under [of].
List<String> textsIn(Finder of) => [
  for (final t in find.descendant(of: of, matching: find.byType(Text)).evaluate().map((e) => e.widget as Text))
    ?t.data ?? t.textSpan?.toPlainText(),
];

void main() {
  group('L1 the line says only what builds', () {
    for (final (statuses, expected) in [
      (['running', 'waiting', 'interrupted'], '1 building'),
      (['running', 'running', 'waiting'], '2 building'),
      (['waiting', 'interrupted'], 'Nothing building'),
      (['delivered', 'stopped'], 'Nothing on the line'),
    ]) {
      testWidgets('$statuses: "$expected"', (tester) async {
        await pumpDashboard(tester, onLine(statuses), size: wide);
        final texts = textsIn(line);
        expect(texts, contains(expected));
        expect(texts.where((t) => t.toLowerCase().contains('waiting')), isEmpty, reason: 'no "waiting" on the line');
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('L2 the Waiting tile', () {
    testWidgets('wide: first from the top, above the four carousels; number, label, (i), line', (tester) async {
      await pumpDashboard(tester, onLine(['running', 'waiting', 'waiting', 'interrupted']), size: wide);
      expect(find.descendant(of: sidebar, matching: tile), findsOneWidget);
      final top = tester.getRect(tile);
      for (final id in ids) {
        expect(top.bottom, lessThan(tester.getRect(find.byKey(Key(id))).top), reason: 'above $id');
      }
      expect(find.descendant(of: find.byType(IndicatorCarousel), matching: tile), findsNothing, reason: 'not a carousel');
      final texts = textsIn(tile);
      expect(texts, containsAll(['3', 'Waiting', '2 for you · 1 interrupted']));
      final label = find.byKey(const Key('indicator-waiting-label'));
      expect(tester.widget<HelpTip>(find.descendant(of: label, matching: find.byType(HelpTip))).topic,
          HelpTopic.dashboardWaiting);
      expect(helpText(HelpTopic.dashboardWaiting).body, isNotEmpty);
      expect(tester.takeException(), isNull);
    });

    testWidgets('only the parts that are not 0; "none" at 0', (tester) async {
      await pumpDashboard(tester, onLine(['interrupted', 'running']), size: wide);
      expect(textsIn(tile), containsAll(['1', '1 interrupted']));
      expect(textsIn(tile).where((t) => t.contains('for you')), isEmpty);
      await pumpDashboard(tester, onLine(['running', 'delivered']), size: wide);
      expect(textsIn(tile), containsAll(['0', 'none']));
    });

    testWidgets('narrow: the first in the row', (tester) async {
      await pumpDashboard(tester, onLine(['waiting']), size: const Size(1300, 1000));
      final first = tester.getRect(tile);
      for (final id in ids) {
        final r = tester.getRect(find.byKey(Key(id)));
        expect(first.top < r.top - 1 || (first.top - r.top).abs() <= 1 && first.left < r.left, isTrue,
            reason: 'before $id');
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('it does not turn; it shows with no metrics yet', (tester) async {
      await pumpDashboard(tester, onLine(['waiting'])..metricsValue = null, size: wide);
      expect(textsIn(tile), containsAll(['1', 'Waiting', '1 for you']));
      await tester.pump(const Duration(seconds: 80));
      expect(tile, findsOneWidget);
    });
  });

  group('L3 the carousels below it', () {
    // M51 D2 (was M40 C2's even shares): the tile and the four spaced around the sidebar.
    testWidgets('four, in their order, one at a time, every 18 s, spaced around under the tile', (tester) async {
      IndicatorCarousel.order = (_) => [0, 1, 2, 3];
      addTearDown(() => IndicatorCarousel.order = IndicatorCarousel.randomOrder);
      await pumpDashboard(tester, onLine(['waiting']), size: const Size(1920, 1500));
      final carousels = tester.widgetList<IndicatorCarousel>(find.byType(IndicatorCarousel)).toList();
      expect([for (final c in carousels) c.id], ids);
      expect([for (final c in carousels) c.slot], [0, 1, 2, 3]);
      for (final c in carousels) {
        expect(c.every, const Duration(seconds: 18));
      }
      final rects = [tester.getRect(tile), for (final id in ids) tester.getRect(find.byKey(Key(id)))];
      final gaps = [for (var i = 1; i < rects.length; i++) rects[i].top - rects[i - 1].bottom];
      for (final g in gaps) {
        expect(g, moreOrLessEquals(gaps.first, epsilon: 1), reason: 'equal gaps: $gaps');
      }
      // One turning at a time, the Waiting tile never.
      final start = {for (final id in ids) id: shownIn(id).join()};
      final turned = <String>[];
      for (var t = 0; t < 400 && turned.length < ids.length; t++) {
        await tester.pump(const Duration(milliseconds: 100));
        final moving = [for (final id in ids) if (shownIn(id).length > 1) id];
        expect(moving.length, lessThanOrEqualTo(1));
        for (final id in ids) {
          if (!turned.contains(id) && shownIn(id).join() != start[id]) turned.add(id);
        }
        expect(tile, findsOneWidget);
      }
      expect(turned, ids);
    });
  });

  testWidgets('L4 a new read of the runs updates the tile as it updates the line', (tester) async {
    final fake = onLine(['running', 'waiting']);
    final feed = await pumpDashboard(tester, fake, size: wide);
    expect(textsIn(tile), contains('1'));
    expect(textsIn(line), contains('1 building'));
    fake.runList = [
      ...fake.runList,
      summary('r-new', status: 'interrupted', stage: 'build', appId: 'a-0', createdAt: DateTime.utc(2026, 12, 11)),
    ];
    await feed.refresh();
    await settle(tester);
    expect(textsIn(tile), containsAll(['2', '1 for you · 1 interrupted']));
    expect(textsIn(line), contains('Nothing building'));
  });

  test('the count is the line\'s: each listed app\'s latest run on the line', () {
    final apps = [appSummary('a'), appSummary('b'), appSummary('c')];
    RunSummary r(String id, String app, String status, int day) =>
        summary(id, status: status, appId: app, createdAt: DateTime.utc(2026, 12, day));
    final runs = [
      r('1', 'a', 'waiting', 1), r('2', 'a', 'delivered', 2), // a: delivered now
      r('3', 'b', 'interrupted', 3),
      r('4', 'c', 'waiting', 4),
      r('5', 'x', 'waiting', 5), // no such app listed
    ];
    expect(heldCounts(apps, runs), (forYou: 1, interrupted: 1));
  });

  group('R1–R7 the running pills', () {
    final left = find.byKey(const Key('dashboard-left'));
    final right = find.byKey(const Key('dashboard-right'));
    final third = find.byKey(const Key('dashboard-running'));
    const gap = RunningItems.gap;
    // R8: the cards end as far above the first row as the band ends above them.
    final above = DocumentPage.outerMargin(1000);

    /// [n] processes and no runner; [items] to-dos, apps and runs, few enough for the To do
    /// card to fit above a row of pills at 1920×1200.
    FakeEngineClient pills(int n, {int items = 1}) => withBoard(apps: items, runs: items, todo: items)
      ..metricsValue = metrics
      ..boardValue = BoardView.fromResponse({
        'board': {...boardJson, 'running': [for (var i = 0; i < n; i++) work(i)], 'runners': []},
        'read_at': '2026-12-12T22:00:01+01:00',
      });
    Rect pill(WidgetTester tester, int i) => tester.getRect(find.byKey(Key('process-$i')));
    double scrolls(WidgetTester tester) => tester
        .state<ScrollableState>(
            find.descendant(of: find.byKey(const Key('dashboard-scroll')), matching: find.byType(Scrollable)).first)
        .position
        .maxScrollExtent;
    // The navy above the production line, from the window's top (the title bar; M46 T1).
    double topMargin(WidgetTester tester) => tester.getRect(line).top;

    for (final size in [wide, const Size(1850, 1170)]) {
      testWidgets('R1 none at ${size.width.toInt()}: the cards and the sidebar to the bottom margin; no "Nothing running" '
          '(M51 P1: the right card\'s Processes block instead)',
          (tester) async {
        await m46.pumpAt(tester, pills(0, items: 3), size);
        final top = topMargin(tester);
        expect(top, greaterThan(0));
        for (final f in [left, right, sidebar]) {
          expect(size.height - tester.getRect(f).bottom, moreOrLessEquals(top, epsilon: 1));
        }
        expect(find.text('Nothing running'), findsNothing);
        expect(find.descendant(of: right, matching: find.byKey(const Key('processes-none'))), findsOneWidget);
        expect(find.byKey(const Key('process-0')), findsNothing);
        expect(scrolls(tester), 0);
        expect(tester.takeException(), isNull);
      });
    }

    for (final n in [1, 3, 4]) {
      testWidgets('R1, R2 $n: a quarter of the To do card each, under it; both cards shorter (M51 P2)', (tester) async {
        await m46.pumpAt(tester, pills(n), wide);
        final l = tester.getRect(left), r = tester.getRect(right), s = tester.getRect(sidebar);
        final bottom = wide.height - topMargin(tester);
        final p0 = pill(tester, 0);
        final slot = (l.width - 3 * gap) / 4;
        expect(p0.width, moreOrLessEquals(slot, epsilon: 0.5));
        expect(p0.width / p0.height, moreOrLessEquals(2, epsilon: 0.01));
        for (var i = 0; i < n; i++) {
          final p = pill(tester, i);
          expect(p.left, moreOrLessEquals(l.left + i * (slot + gap), epsilon: 0.5), reason: 'pill $i');
          expect(p.top, moreOrLessEquals(l.bottom + above, epsilon: 0.5), reason: 'pill $i one page margin under the card');
          expect(p.bottom, moreOrLessEquals(bottom, epsilon: 1), reason: 'pill $i at the bottom margin');
        }
        if (n == 4) expect(pill(tester, 3).right, moreOrLessEquals(l.right, epsilon: 0.5), reason: 'four fill the width');
        // M51 P2 (Jan: "shrink to match the first column"): Trends ends where To do ends.
        expect(r.bottom, moreOrLessEquals(l.bottom, epsilon: 0.5), reason: 'Trends as short as To do');
        expect(s.bottom, moreOrLessEquals(bottom, epsilon: 1), reason: 'the sidebar to the bottom');
        expect(scrolls(tester), 0);
        expect(tester.takeException(), isNull);
      });
    }

    for (final n in [5, 8]) {
      testWidgets('R3 $n: four under To do, the rest under Trends; both shorter alike', (tester) async {
        await m46.pumpAt(tester, pills(n), wide);
        final l = tester.getRect(left), r = tester.getRect(right), s = tester.getRect(sidebar);
        final bottom = wide.height - topMargin(tester);
        final p0 = pill(tester, 0);
        for (var i = 4; i < n; i++) {
          final p = pill(tester, i);
          expect(p.left, moreOrLessEquals(r.left + (i - 4) * (p0.width + gap), epsilon: 0.5), reason: 'pill $i');
          expect(p.top, moreOrLessEquals(p0.top, epsilon: 0.5), reason: 'pill $i in the row');
          expect(p.width, moreOrLessEquals(p0.width, epsilon: 0.5));
        }
        expect(pill(tester, 3).right, lessThanOrEqualTo(l.right + 0.5));
        expect(l.bottom, moreOrLessEquals(r.bottom, epsilon: 0.5));
        expect(r.bottom, moreOrLessEquals(bottom - p0.height - above, epsilon: 1));
        expect(s.bottom, moreOrLessEquals(bottom, epsilon: 1), reason: 'the sidebar to the bottom');
        expect(scrolls(tester), 0);
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('R4 9: the ninth under the sidebar, as wide; the sidebar shorter; nothing scrolls', (tester) async {
      await m46.pumpAt(tester, pills(9), wide);
      final l = tester.getRect(left), r = tester.getRect(right), s = tester.getRect(sidebar);
      final p0 = pill(tester, 0), p8 = pill(tester, 8);
      expect(p8.left, moreOrLessEquals(s.left, epsilon: 0.5));
      expect(p8.width, moreOrLessEquals(s.width, epsilon: 0.5));
      expect(p8.top, moreOrLessEquals(p0.top, epsilon: 0.5));
      expect(p8.height, moreOrLessEquals(p0.height, epsilon: 0.5));
      expect(p8.top - s.bottom, moreOrLessEquals(above, epsilon: 0.5));
      for (final b in [l.bottom, r.bottom]) {
        expect(b, moreOrLessEquals(s.bottom, epsilon: 0.5));
      }
      expect(p8.bottom, moreOrLessEquals(wide.height - topMargin(tester), epsilon: 1));
      expect(scrolls(tester), 0);
      // The Waiting tile and the four carousels still show in the shorter sidebar.
      expect(find.descendant(of: sidebar, matching: tile), findsOneWidget);
      for (final id in ids) {
        expect(tester.getRect(find.byKey(Key(id))).bottom, lessThanOrEqualTo(s.bottom + 0.5), reason: id);
      }
      expect(tester.takeException(), isNull);
    });

    for (final n in [10, 12, 19]) {
      testWidgets('R5 $n: more rows from the left; the cards as at 9; only now it scrolls; no "+N more"',
          (tester) async {
        await m46.pumpAt(tester, pills(9), wide);
        final at9 = [for (final f in [left, right, sidebar]) tester.getRect(f).bottom];
        final p0 = pill(tester, 0);
        await m46.pumpAt(tester, pills(n), wide);
        expect([for (final f in [left, right, sidebar]) tester.getRect(f).bottom], at9);
        for (var i = 0; i < n; i++) {
          expect(find.byKey(Key('process-$i')), findsOneWidget, reason: 'pill $i shown');
          final p = pill(tester, i);
          final (row, slot) = (i ~/ 9, i % 9);
          expect(p.top, moreOrLessEquals(p0.top + row * (p0.height + gap), epsilon: 0.5), reason: 'pill $i');
          expect(p.left, moreOrLessEquals(pill(tester, slot).left, epsilon: 0.5), reason: 'pill $i under $slot');
        }
        expect(find.byKey(const Key('running-more')), findsNothing);
        final rows = (n + 8) ~/ 9;
        expect(scrolls(tester), moreOrLessEquals((rows - 1) * (p0.height + gap), epsilon: 1));
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('a To do card taller than the room pushes the row down; nothing overlaps', (tester) async {
      await m46.pumpAt(tester, pills(3, items: 3), const Size(1850, 1170));
      final l = tester.getRect(left);
      expect(pill(tester, 0).top, moreOrLessEquals(l.bottom + above, epsilon: 0.5));
      expect(scrolls(tester), greaterThan(0));
      expect(tester.takeException(), isNull);
    });

    testWidgets('R6 wide enough for a third card: "Running", the pills stacked in it', (tester) async {
      const huge = Size(2800, 1200);
      await m46.pumpAt(tester, pills(3), huge);
      expect(third, findsOneWidget);
      final l = tester.getRect(left), r = tester.getRect(right), t = tester.getRect(third), s = tester.getRect(sidebar);
      expect(t.left, greaterThan(r.right));
      expect(s.left, greaterThan(t.right));
      expect(t.width, moreOrLessEquals(l.width, epsilon: 0.5));
      expect(l.width, greaterThanOrEqualTo(DocumentPage.maxSheet), reason: 'as wide as the two at 1920');
      expect(t.top, moreOrLessEquals(l.top, epsilon: 0.5));
      final bottom = huge.height - topMargin(tester);
      for (final f in [left, right, third, sidebar]) {
        expect(tester.getRect(f).bottom, moreOrLessEquals(bottom, epsilon: 1));
      }
      expect(find.descendant(of: third, matching: find.text('Running')), findsOneWidget);
      expect(
        tester.widget<HelpTip>(find.descendant(of: third, matching: find.byType(HelpTip)).first).topic,
        HelpTopic.dashboardRunning,
      );
      for (var i = 0; i < 3; i++) {
        final item = find.byKey(Key('process-$i'));
        expect(find.descendant(of: third, matching: item), findsOneWidget, reason: 'process $i in the card');
        if (i > 0) {
          expect(pill(tester, i).top, greaterThan(pill(tester, i - 1).bottom), reason: 'one under another');
          expect(pill(tester, i).left, moreOrLessEquals(pill(tester, 0).left, epsilon: 0.5));
        }
      }
      expect(scrolls(tester), 0);
      expect(tester.takeException(), isNull);
    });

    testWidgets('R6 not at 1920: two cards', (tester) async {
      await m46.pumpAt(tester, pills(3), wide);
      expect(third, findsNothing);
      expect(find.byKey(const Key('process-0')), findsOneWidget);
    });

    testWidgets('R7 one column: as in M48, the items under the one sheet; none running: the sheet says so (M51 P1)',
        (tester) async {
      await m34.pumpDashboard(tester, withBoard(running: [work(0), work(1)]), size: const Size(1100, 1000));
      final single = tester.getRect(find.byKey(const Key('dashboard-single')));
      final below = tester.getRect(find.byKey(const Key('dashboard-below-left')));
      expect(below.left, moreOrLessEquals(single.left, epsilon: 0.5));
      expect(below.width, moreOrLessEquals(single.width, epsilon: 0.5));
      expect(below.top, greaterThan(single.bottom));
      expect(find.byType(DashboardGrid), findsNothing);
      await m34.pumpDashboard(tester, pills(0), size: const Size(1100, 1000));
      expect(find.text('Nothing running'), findsNothing);
      expect(
        find.descendant(of: find.byKey(const Key('dashboard-single')), matching: find.text('Nothing is running right now.')),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  });
  group('R8 the cards fitted to Jan\'s screen', () {
    for (final n in [3, 8]) {
      testWidgets('$n pills: 40 px inside the cards; a page margin above the pills; 3 of each fit without scrolling',
          (tester) async {
        debugDefaultTargetPlatformOverride = TargetPlatform.linux;
        addTearDown(() => debugDefaultTargetPlatformOverride = null);
        await m46.pumpAt(tester, withBoard(running: [for (var i = 0; i < n - 1; i++) work(i)]), const Size(1854, 1168));
        expect(cardPaddingMax, 40);
        for (final k in ['dashboard-left', 'dashboard-right']) {
          expect(tester.widget<DocumentSheet>(find.byKey(Key(k))).padding, 40, reason: k);
        }
        // Three of each: the to-dos, the recent apps, the recent runs.
        expect(find.text('3 of 7 items'), findsOneWidget);
        expect(find.text('3 of 6 apps'), findsOneWidget);
        expect(find.text('3 of 6 runs'), findsOneWidget);
        final l = tester.getRect(find.byKey(const Key('dashboard-left')));
        final band = tester.getRect(find.byKey(const Key('production-line')));
        final p0 = tester.getRect(find.byKey(const Key('process-0')));
        expect(p0.top - l.bottom, moreOrLessEquals(l.top - band.bottom, epsilon: 1), reason: 'as far as the band above');
        final runs = tester.getRect(find.byKey(const Key('show-all-runs')));
        expect(runs.bottom, lessThanOrEqualTo(l.bottom - 40 + 0.5), reason: 'the To do card holds its content');
        final scroll = tester
            .state<ScrollableState>(
                find.descendant(of: find.byKey(const Key('dashboard-scroll')), matching: find.byType(Scrollable)).first)
            .position
            .maxScrollExtent;
        // The test font's lines are a little taller than Ubuntu Sans's: the sidebar overshoots
        // by about a pixel here, not in the app.
        expect(scroll, lessThan(2), reason: 'nothing scrolls');
        expect(tester.takeException(), isNull);
      });
    }
  });
}
