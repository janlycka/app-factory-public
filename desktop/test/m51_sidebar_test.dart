// M51 D1–D3, T1, P1, P2 (docs/milestones/M51.criteria.md): no page dots on the carousels;
// the sidebar's five widgets spaced around its height (CSS's space-around), each line in the
// middle of its gap; the To do list as long as its card allows; "Processes" under Usage when
// nothing runs, gone (and the cards shrunk to the pills) when something does.
//
// Measured as in the app: the whole shell at Jan's window (1854 x 1168), Linux, the app's
// theme and Ubuntu Sans (the system font the app gets) loaded for the theme's families.
import 'dart:io';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/indicator_carousel.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/scripted_banner.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:app_factory_desktop/ui/usage_chart.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm34_board_test.dart' show boardJson;
import 'm34_dashboard_test.dart' show filled;
import 'm37_dashboard_test.dart' show work;
import 'm40_sidebar_test.dart' show shownIn;
import 'm42_titlebar_test.dart' show FakeWindowControls;

const jan = Size(1854, 1168);

/// Jan's data: 7 to-dos, 6 apps, 6 runs; on the board [running] processes and no series
/// runner still going (the shared board has one).
FakeEngineClient withBoard({List<Map<String, Object?>> running = const [], int todo = 7}) =>
    filled(apps: 6, runs: 6, todo: todo)
      ..boardValue = BoardView.fromResponse({
        'board': {...boardJson, 'running': running, 'runners': const []},
        'read_at': '2026-12-12T22:00:01+01:00',
      });

/// Ubuntu Sans, the font the app gets on Jan's Ubuntu, under the families the theme asks
/// for. Without it the tests' own font is wider and taller.
Future<void> loadUbuntuSans() async {
  const path = '/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf';
  final file = File(path);
  if (!file.existsSync()) return;
  final bytes = file.readAsBytesSync();
  for (final family in ['Roboto', 'Ubuntu', 'Ubuntu Sans', '.AppleSystemUIFont']) {
    final loader = FontLoader(family)..addFont(Future.value(ByteData.sublistView(bytes)));
    await loader.load();
  }
}

/// The whole shell at [size], as the app draws it on Linux.
Future<void> pumpShell(WidgetTester tester, FakeEngineClient fake, {Size size = jan}) async {
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) =>
        AppWindow(controls: FakeWindowControls(), child: EngineModeScope(client: fake, child: child!)),
    home: HomeShell(client: fake),
  ));
  await tester.pumpAndSettle();
}

final sidebar = find.byKey(const Key('dashboard-sidebar'));
final shares = find.byWidgetPredicate((w) => w.runtimeType.toString() == '_EvenShares');
final left = find.byKey(const Key('dashboard-left'));
final right = find.byKey(const Key('dashboard-right'));

/// The sidebar's widgets top to bottom (Waiting, then the four carousels), in global y.
List<Rect> widgetsIn(WidgetTester tester) => [
  tester.getRect(find.byKey(const Key('indicator-waiting'))),
  for (final (id, _) in DashboardSidebar.carousels) tester.getRect(find.byKey(Key(id))),
];

/// The end gap, the inner gaps and the lines' offsets from their gap's middle.
({double end1, double end2, List<double> inner, List<double> offCentre}) gapsIn(WidgetTester tester) {
  final box = tester.getRect(shares);
  final ws = widgetsIn(tester);
  final lines = tester.renderObject<RenderEvenShares>(shares).lines;
  return (
    end1: ws.first.top - box.top,
    end2: box.bottom - ws.last.bottom,
    inner: [for (var i = 1; i < ws.length; i++) ws[i].top - ws[i - 1].bottom],
    offCentre: [
      for (var i = 1; i < ws.length; i++) (box.top + lines[i - 1]) - (ws[i - 1].bottom + ws[i].top) / 2,
    ],
  );
}

/// The to-do rows shown in the To do list.
int todoRows(WidgetTester tester) =>
    find.descendant(of: find.byKey(const Key('todo')), matching: find.byType(ListTile)).evaluate().length;

double scrollExtent(WidgetTester tester) => tester
    .state<ScrollableState>(
        find.descendant(of: find.byKey(const Key('dashboard-scroll')), matching: find.byType(Scrollable)).first)
    .position
    .maxScrollExtent;

void main() {
  setUpAll(loadUbuntuSans);
  tearDown(() => debugDefaultTargetPlatformOverride = null);

  group('D1 no page dots; the carousels still turn', () {
    testWidgets('no dot anywhere', (tester) async {
      await pumpShell(tester, withBoard());
      expect(find.byType(IndicatorCarousel), findsNWidgets(4));
      expect(
        find.byWidgetPredicate((w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.contains('-dot-')),
        findsNothing,
      );
      expect(find.byWidgetPredicate((w) => w.runtimeType.toString() == '_Dots'), findsNothing);
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('on the timer, by a drag and by a sideways wheel turn', (tester) async {
      final saved = IndicatorCarousel.order;
      addTearDown(() => IndicatorCarousel.order = saved);
      IndicatorCarousel.order = (_) => const [0, 1, 2, 3];
      await pumpShell(tester, withBoard());
      const id = 'doughnut-carousel';
      final carousel = find.byKey(const Key(id));
      expect(shownIn(id), ['indicator-delivered']);
      // The timer: the first period passes, then slot 0's beat turns it.
      await tester.pump(const Duration(seconds: 18));
      await tester.pump(const Duration(milliseconds: 900));
      await tester.pumpAndSettle();
      expect(shownIn(id), ['indicator-local'], reason: 'the timer turns it');
      // A drag to the left turns to the next.
      await tester.drag(carousel, const Offset(-150, 0));
      await tester.pumpAndSettle();
      expect(shownIn(id), ['indicator-vendors'], reason: 'a drag turns it');
      // A sideways wheel turn (a touchpad's swipe) turns it on, the other way back.
      final at = tester.getCenter(carousel);
      final pointer = TestPointer(1, PointerDeviceKind.mouse);
      await tester.sendEventToBinding(pointer.hover(at));
      await tester.sendEventToBinding(pointer.scroll(const Offset(-40, 0)));
      await tester.pumpAndSettle();
      expect(shownIn(id), ['indicator-local'], reason: 'the wheel turns it back');
      await tester.sendEventToBinding(pointer.scroll(const Offset(40, 0)));
      await tester.pumpAndSettle();
      expect(shownIn(id), ['indicator-vendors'], reason: 'and on');
      // The upright wheel is the page's: it does not turn the carousel.
      await tester.sendEventToBinding(pointer.scroll(const Offset(0, 40)));
      await tester.pumpAndSettle();
      expect(shownIn(id), ['indicator-vendors']);
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });
  });

  group('D2, D3 spaced around, each line in the middle of its gap', () {
    for (final size in [jan, const Size(1920, 1200), const Size(1600, 1000)]) {
      testWidgets('at ${size.width.round()} x ${size.height.round()}', (tester) async {
        await pumpShell(tester, withBoard(), size: size);
        final g = gapsIn(tester);
        debugPrint('M51 D2 at $size: end ${g.end1.toStringAsFixed(1)}, ${g.end2.toStringAsFixed(1)}; '
            'inner ${g.inner.map((v) => v.toStringAsFixed(1)).join(', ')}');
        expect(g.end1, greaterThan(0));
        expect(g.end2, moreOrLessEquals(g.end1, epsilon: 1));
        for (final inner in g.inner) {
          expect(inner, moreOrLessEquals(2 * g.end1, epsilon: 1), reason: 'an inner gap twice an end gap');
        }
        for (final off in g.offCentre) {
          expect(off.abs(), lessThanOrEqualTo(1), reason: 'the line in the middle of its gap');
        }
        expect(tester.takeException(), isNull);
        debugDefaultTargetPlatformOverride = null;
      });
    }

    // The grid never makes the sidebar shorter than its content with 28 px gaps (the page
    // scrolls instead), so a low window keeps the rule; nothing overlaps or overflows.
    testWidgets('a low window: still spaced around, nothing overflows', (tester) async {
      await pumpShell(tester, withBoard(), size: const Size(1500, 640));
      final g = gapsIn(tester);
      expect(g.end1, greaterThan(0));
      for (final inner in g.inner) {
        expect(inner, moreOrLessEquals(2 * g.end1, epsilon: 1));
      }
      final box = tester.getRect(shares);
      expect(widgetsIn(tester).last.bottom, lessThanOrEqualTo(box.bottom + 0.5));
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('1366 x 768: the sidebar is the row under the band, as before', (tester) async {
      await pumpShell(tester, withBoard(), size: const Size(1366, 768));
      expect(shares, findsNothing);
      expect(find.byKey(const Key('indicator-waiting')), findsOneWidget);
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });
  });

  group('T1 To do fills its card', () {
    // The criterion guessed 5 from Jan's screenshot; measured, the card has 130 px under
    // Recent runs there and a row is 85 px tall: one more fits whole, so 4.
    testWidgets('nothing running, 7 to-dos: 4 shown (all that fit whole), none cut, no scroll', (tester) async {
      await pumpShell(tester, withBoard());
      expect(todoRows(tester), 4);
      expect(find.text('4 of 7 items'), findsOneWidget);
      expect(find.text('3 of 6 apps'), findsOneWidget, reason: 'Recent apps keep 3');
      expect(find.text('3 of 6 runs'), findsOneWidget, reason: 'Recent runs keep 3');
      final card = tester.getRect(left);
      final runs = tester.getRect(find.byKey(const Key('show-all-runs')));
      expect(runs.bottom, lessThanOrEqualTo(card.bottom - 40 + 0.5), reason: 'all of it inside the card');
      final todoRect = tester.getRect(find.byKey(const Key('todo')));
      final more = tester.getRect(find.byKey(const Key('show-all-todo')));
      final rows = find.descendant(of: find.byKey(const Key('todo')), matching: find.byType(ListTile));
      for (var i = 0; i < rows.evaluate().length; i++) {
        final r = tester.getRect(rows.at(i));
        expect(r.bottom, lessThanOrEqualTo(more.top + 0.5), reason: 'no to-do cut off');
        expect(r.top, greaterThanOrEqualTo(todoRect.top - 0.5));
      }
      // A sixth would not have fitted: less room left than a row.
      final tiles = find.descendant(of: find.byKey(const Key('todo')), matching: find.byType(ListTile));
      final rowPitch = tester.getRect(tiles.at(1)).top - tester.getRect(tiles.at(0)).top;
      expect(card.bottom - 40 - runs.bottom, lessThan(rowPitch), reason: 'one more would not fit');
      expect(scrollExtent(tester), lessThan(1), reason: 'the card does not scroll');
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    }, skip: !File('/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf').existsSync());

    testWidgets('with pills under it: fewer, never below 3, still all inside', (tester) async {
      await pumpShell(tester, withBoard(running: [work(0), work(1)]));
      final n = todoRows(tester);
      expect(n, greaterThanOrEqualTo(3));
      expect(n, lessThan(5));
      expect(find.text('$n of 7 items'), findsOneWidget);
      final card = tester.getRect(left);
      final runs = tester.getRect(find.byKey(const Key('show-all-runs')));
      expect(runs.bottom, lessThanOrEqualTo(card.bottom - 40 + 0.5));
      expect(scrollExtent(tester), lessThan(1));
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('a short window: 3 at least, the page scrolls instead', (tester) async {
      await pumpShell(tester, withBoard(running: [work(0)]), size: const Size(1854, 760));
      expect(todoRows(tester), 3);
      expect(find.text('3 of 7 items'), findsOneWidget);
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('fewer to-dos than fit: all of them, no "of" line', (tester) async {
      await pumpShell(tester, withBoard(todo: 4));
      expect(todoRows(tester), 4);
      expect(find.textContaining('of 4 items'), findsNothing);
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });
  });

  group('P1, P2 Processes under Usage', () {
    testWidgets('P1 nothing running: the heading, its (i), the sentence; both cards to the bottom margin',
        (tester) async {
      await pumpShell(tester, withBoard());
      final block = find.byKey(const Key('processes-none'));
      expect(find.descendant(of: right, matching: block), findsOneWidget);
      expect(find.descendant(of: block, matching: find.text('Processes')), findsOneWidget);
      expect(find.descendant(of: block, matching: find.text('Nothing is running right now.')), findsOneWidget);
      final tip = tester.widget<HelpTip>(find.descendant(of: block, matching: find.byType(HelpTip)));
      expect(tip.topic, HelpTopic.dashboardProcesses);
      final help = helpText(HelpTopic.dashboardProcesses);
      expect(help.body, contains('pill'));
      // Under Usage, as a heading like Usage's.
      final usage = tester.getRect(find.byKey(const Key('board')));
      expect(tester.getRect(block).top, greaterThanOrEqualTo(usage.bottom - 0.5));
      final usageHeading = tester.widget<Text>(find.text('Usage'));
      final processesHeading = tester.widget<Text>(find.text('Processes'));
      expect(processesHeading.style, usageHeading.style, reason: 'the same heading style');
      // M59 (Jan): "Processes" as far below the Usage cards as "Usage" is below the Trends tiles.
      final tiles = tester.getRect(find.byType(UsageSection)).bottom;
      var cards = 0.0;
      for (final e in find.byWidgetPredicate((w) => '${w.key}'.contains("'board-card-")).evaluate()) {
        final r = tester.getRect(find.byWidget(e.widget));
        if (r.bottom > cards) cards = r.bottom;
      }
      expect(tester.getRect(find.text('Processes')).top - cards,
          moreOrLessEquals(tester.getRect(find.text('Usage')).top - tiles, epsilon: 0.5));
      expect(find.text('Nothing running'), findsNothing);
      final floor = jan.height - FactoryTitleBar.height;
      expect(tester.getRect(left).bottom, moreOrLessEquals(floor, epsilon: 1));
      expect(tester.getRect(right).bottom, moreOrLessEquals(floor, epsilon: 1));
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('P2 one running: the block goes; both cards end at the same y above the pill', (tester) async {
      await pumpShell(tester, withBoard(running: [work(0)]));
      expect(find.byKey(const Key('processes-none')), findsNothing);
      expect(find.text('Nothing is running right now.'), findsNothing);
      final l = tester.getRect(left);
      final r = tester.getRect(right);
      final p0 = tester.getRect(find.byKey(const Key('process-0')));
      expect(r.bottom, moreOrLessEquals(l.bottom, epsilon: 0.5), reason: 'the right card shrinks to match');
      expect(p0.top, greaterThan(l.bottom));
      expect(p0.left, moreOrLessEquals(l.left, epsilon: 0.5), reason: 'under the To do card');
      // The sidebar still runs to the bottom margin (R2).
      expect(tester.getRect(sidebar).bottom, moreOrLessEquals(jan.height - FactoryTitleBar.height, epsilon: 1));
      expect(tester.takeException(), isNull);
      debugDefaultTargetPlatformOverride = null;
    });
  });
}
