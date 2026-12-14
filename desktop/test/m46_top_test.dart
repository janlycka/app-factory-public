// M46 C1, P1, P2, T1–T3 (docs/milestones/M46.criteria.md): the carousels turn every 18 s;
// the production line has no name, its (i) and summary float over the floor, so the card
// is one line shorter; the band, the sidebar and the Dashboard tab start right under the
// title bar, with the bar's height of navy under the sidebar.
import 'package:app_factory_desktop/ui/scripted_banner.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart' show DashboardGrid;
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/indicator_carousel.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_dashboard_test.dart' show metrics;
import 'm27_shell_test.dart' show fakeWithEverything;
import 'm40_sidebar_test.dart' show shownIn;
import 'm42_titlebar_test.dart' show FakeWindowControls;
import 'fake_engine_client.dart';

Future<void> pumpAt(WidgetTester tester, FakeEngineClient fake, Size size) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) =>
        AppWindow(controls: FakeWindowControls(), child: EngineModeScope(client: fake, child: child!)),
    home: HomeShell(client: fake),
  ));
  await tester.pumpAndSettle();
}

final line = find.byKey(const Key('production-line'));
final bar = find.byKey(const Key('title-bar'));
final sidebar = find.byKey(const Key('dashboard-sidebar'));

void main() {
  testWidgets('C1 the carousels turn every 18 s', (tester) async {
    await pumpAt(tester, fakeWithEverything()..metricsValue = metrics, const Size(1920, 1200));
    final carousels = tester.widgetList<IndicatorCarousel>(find.byType(IndicatorCarousel));
    expect(carousels, isNotEmpty);
    for (final c in carousels) {
      expect(c.every, const Duration(seconds: 18));
    }
  });

  group('C2 one carousel at a time, in a random order', () {
    test('each period is a shuffle of the four slots, and the first one varies', () {
      final firsts = <int>{};
      for (var p = 0; p < 60; p++) {
        final o = IndicatorCarousel.randomOrder(p);
        expect(o.toSet(), {0, 1, 2, 3}, reason: 'period $p');
        expect(o, hasLength(IndicatorCarousel.slots));
        firsts.add(o.first);
      }
      expect(firsts.length, greaterThan(1));
    });

    testWidgets('the carousels turn in the period\'s order, one per beat', (tester) async {
      final saved = IndicatorCarousel.order;
      addTearDown(() => IndicatorCarousel.order = saved);
      IndicatorCarousel.order = (_) => const [3, 1, 0, 2];
      await pumpAt(tester, fakeWithEverything()..metricsValue = metrics, const Size(1920, 1200));
      final ids = [for (final (id, _) in DashboardSidebar.carousels) id];
      final start = {for (final id in ids) id: shownIn(id).join()};
      final turned = <String>[];
      for (var t = 0; t < 400 && turned.length < ids.length; t++) {
        await tester.pump(const Duration(milliseconds: 100));
        for (final id in ids) {
          if (!turned.contains(id) && shownIn(id).join() != start[id]) turned.add(id);
        }
      }
      expect(turned, [ids[3], ids[1], ids[0], ids[2]]);
    });
  });

  group('P1, P2 the production line', () {
    testWidgets('no name; the (i) top-left and the summary top-right, over the floor', (tester) async {
      await pumpAt(tester, fakeWithEverything(), const Size(1920, 1200));
      expect(find.descendant(of: line, matching: find.text('Production line')), findsNothing);
      final card = tester.getRect(line);
      final floor = tester.getRect(find.byKey(const Key('line-floor')));
      final help = tester.getRect(find.descendant(of: line, matching: find.byType(HelpTip)));
      final summary = find.descendant(
          of: line, matching: find.byWidgetPredicate((w) => w.key == const Key('line-summary') || w.key == const Key('line-empty')));
      expect(summary, findsOneWidget);
      final s = tester.getRect(summary);
      expect(help.topLeft, floor.topLeft);
      expect(s.top, floor.top);
      expect(s.right, floor.right);
      // P2: the floor starts at the card's top padding (16 px), no header row above it.
      expect(floor.top - card.top, 16);
      expect(card.bottom - floor.bottom, 12);
    });
  });

  group('T1–T3 everything right under the title bar', () {
    testWidgets('wide: the band and the sidebar at the bar\'s bottom; 40 px under the sidebar; the tab level',
        (tester) async {
      await pumpAt(tester, fakeWithEverything(), const Size(1920, 1200));
      final b = tester.getRect(bar);
      final side = tester.getRect(sidebar);
      expect(side.left, greaterThan(tester.getRect(line).right), reason: 'the wide layout');
      expect(tester.getRect(line).top, b.bottom);
      expect(side.top, b.bottom);
      // M49 R1: the Dashboard's grid (it replaced SideBySide there) ends the bar's height under it.
      expect(tester.getRect(find.byType(DashboardGrid)).bottom - side.bottom, FactoryTitleBar.height);
      expect(side.bottom, lessThanOrEqualTo(1200 - FactoryTitleBar.height));
      expect(tester.getRect(find.byKey(const Key('rail-tab-0'))).top, side.top);
    });

    testWidgets('narrow: the band at the bar\'s bottom; the tab level with it', (tester) async {
      await pumpAt(tester, fakeWithEverything(), const Size(1100, 900));
      final b = tester.getRect(bar);
      expect(find.byType(SideBySide), findsNothing, reason: 'the narrow layout');
      expect(tester.getRect(line).top, b.bottom);
      expect(tester.getRect(find.byKey(const Key('rail-tab-0'))).top, b.bottom);
    });
  });
}
