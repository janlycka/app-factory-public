// M40 C1, C2 (docs/milestones/M40.criteria.md): the sidebar as four carousels of one shared
// [IndicatorCarousel]: the doughnuts; Cost and Tokens; Runs, Median run and Working hours;
// Apps and Rules. One slide at a time with its label, (i) and line; to the right on its own
// every 6 s, the four offset so they never turn together; held while the pointer is over
// it; a swipe or drag (M51 D1: a sideways wheel turn, no page dots); reduced motion
// respected. Stacked, spaced around the sidebar's height (M51 D2, was even shares); in the
// narrow row each carousel is one item.
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/indicator_carousel.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_dashboard_test.dart' show metrics, sectionText;
import 'm34_dashboard_test.dart' show filled, pumpDashboard;

const wide = Size(1920, 1200);

/// The carousel an indicator is on, and its place in it.
(String, int) placeOf(String indicator) {
  for (final (id, slides) in DashboardSidebar.carousels) {
    final at = slides.indexOf(indicator);
    if (at >= 0) return (id, at);
  }
  throw ArgumentError('no carousel holds $indicator');
}

/// Shows [indicator]: its carousel turned by sideways wheel turns (M51 D1: no page dots).
Future<void> showIndicator(WidgetTester tester, String indicator) async {
  final (id, at) = placeOf(indicator);
  await turnTo(tester, id, at);
}

/// Turns carousel [id] to its slide [at] with sideways wheel turns, one slide each.
Future<void> turnTo(WidgetTester tester, String id, int at) async {
  final slides = DashboardSidebar.carousels.firstWhere((c) => c.$1 == id).$2;
  final carousel = find.byKey(Key(id));
  for (var i = 0; i <= slides.length && find.descendant(of: carousel, matching: find.byKey(Key(slides[at]))).evaluate().isEmpty; i++) {
    await tester.ensureVisible(carousel); // the page scrolls when the window is short
    await tester.pumpAndSettle();
    final pointer = TestPointer(1, PointerDeviceKind.mouse);
    await tester.sendEventToBinding(pointer.hover(tester.getCenter(carousel)));
    await tester.sendEventToBinding(pointer.scroll(const Offset(40, 0)));
    await tester.pumpAndSettle();
  }
}

/// The indicators a carousel shows now (two during a turn).
List<String> shownIn(String id) => [
  for (final k in DashboardSidebar.carousels.firstWhere((c) => c.$1 == id).$2)
    if (find.descendant(of: find.byKey(Key(id)), matching: find.byKey(Key(k))).evaluate().isNotEmpty) k,
];

const ids = ['doughnut-carousel', 'cost-carousel', 'runs-carousel', 'apps-carousel'];

void main() {
  group('C1 the doughnut carousel', () {
    testWidgets('holds Delivered, Own server and Vendors, one at a time, with label, (i) and line', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      final carousel = find.byKey(const Key('doughnut-carousel'));
      expect(find.descendant(of: find.byKey(const Key('dashboard-sidebar')), matching: carousel), findsOneWidget);
      expect(DashboardSidebar.carousels.first.$1, 'doughnut-carousel');
      expect(DashboardSidebar.carousels.first.$2, ['indicator-delivered', 'indicator-local', 'indicator-vendors']);
      expect(shownIn('doughnut-carousel'), ['indicator-delivered']);
      for (final (i, k) in const ['indicator-delivered', 'indicator-local', 'indicator-vendors'].indexed) {
        await turnTo(tester, 'doughnut-carousel', i);
        expect(shownIn('doughnut-carousel'), [k]);
        final label = find.byKey(Key('$k-label'));
        expect(
          find.descendant(of: label, matching: find.byType(HelpTip)),
          findsOneWidget,
          reason: k,
        );
        expect(tester.getRect(label).top, greaterThanOrEqualTo(tester.getRect(find.byKey(Key('$k-picture'))).bottom));
        // M51 D1: no page dots.
        expect(find.byKey(Key('doughnut-carousel-dot-$i')), findsNothing);
      }
      expect(tester.takeException(), isNull);
    });

    // M46 C1: every 18 s (was 6 s).
    testWidgets('turns to the right on its own every 18 s, the next coming in from the right', (tester) async {
      // M46 C2: the carousels' order is random; here the fixed one, carousel n on beat n.
      IndicatorCarousel.order = (_) => [0, 1, 2, 3];
      addTearDown(() => IndicatorCarousel.order = IndicatorCarousel.randomOrder);
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      await tester.pump(const Duration(milliseconds: 17800));
      expect(shownIn('doughnut-carousel'), ['indicator-delivered'], reason: 'not before 18 s');
      await tester.pump(const Duration(milliseconds: 400)); // the beat at 18 s
      await tester.pump(const Duration(milliseconds: 300)); // mid-turn
      expect(shownIn('doughnut-carousel'), ['indicator-delivered', 'indicator-local']);
      final out = tester.getRect(find.byKey(const Key('indicator-delivered')));
      final into = tester.getRect(find.byKey(const Key('indicator-local')));
      expect(into.left, greaterThan(out.left), reason: 'the next comes in from the right');
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-local']);
      await tester.pump(const Duration(seconds: 18));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-vendors']);
      await tester.pump(const Duration(seconds: 18));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-delivered'], reason: 'round again');
    });

    testWidgets('the pointer over it holds it', (tester) async {
      // M46 C2: the carousels' order is random; here the fixed one, carousel n on beat n.
      IndicatorCarousel.order = (_) => [0, 1, 2, 3];
      addTearDown(() => IndicatorCarousel.order = IndicatorCarousel.randomOrder);
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: tester.getCenter(find.byKey(const Key('doughnut-carousel'))));
      addTearDown(mouse.removePointer);
      await tester.pump(const Duration(seconds: 39));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-delivered'], reason: 'held');
      await mouse.moveTo(const Offset(5, 5));
      await tester.pump(const Duration(seconds: 21));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-local'], reason: 'turns again once the pointer left');
    });

    testWidgets('a drag or swipe turns it; a short one springs back', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      final slides = find.byKey(const Key('indicator-delivered'));
      await tester.drag(slides, const Offset(-20, 0));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-delivered'], reason: 'too short: back');
      await tester.drag(slides, const Offset(-120, 0));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-local'], reason: 'drag left: the next');
      await tester.fling(find.byKey(const Key('indicator-local')), const Offset(60, 0), 800);
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-delivered'], reason: 'swipe right: the one before');
      await tester.drag(find.byKey(const Key('indicator-delivered')), const Offset(120, 0));
      await tester.pumpAndSettle();
      expect(shownIn('doughnut-carousel'), ['indicator-vendors'], reason: 'round from the first to the last');
    });

    testWidgets('reduced motion: no turning on its own, a wheel turn still works (M51: no dots)', (tester) async {
      tester.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(
        disableAnimations: true,
      );
      addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      for (var s = 0; s < 4; s++) {
        await tester.pump(const Duration(seconds: 6));
      }
      for (final id in ids) {
        expect(shownIn(id).length, 1);
      }
      expect(shownIn('doughnut-carousel'), ['indicator-delivered']);
      final pointer = TestPointer(1, PointerDeviceKind.mouse);
      await tester.sendEventToBinding(pointer.hover(tester.getCenter(find.byKey(const Key('doughnut-carousel')))));
      await tester.sendEventToBinding(pointer.scroll(const Offset(-40, 0)));
      await tester.pump();
      expect(shownIn('doughnut-carousel'), ['indicator-vendors'], reason: 'back one, at once');
    });

    testWidgets('the other doughnuts left the sidebar\'s list: three carousels below it', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      expect(find.byType(IndicatorCarousel), findsNWidgets(4));
      expect(find.byKey(const Key('indicator-local-doughnut')), findsNothing, reason: 'only on its slide');
    });
  });

  group('C2 four carousels', () {
    testWidgets('their slides, each with its label, (i) and line', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      expect([for (final c in DashboardSidebar.carousels) c.$1], ids);
      expect(
        [for (final c in DashboardSidebar.carousels) c.$2],
        [
          ['indicator-delivered', 'indicator-local', 'indicator-vendors'],
          ['indicator-cost', 'indicator-tokens'],
          ['indicator-runs', 'indicator-median', 'indicator-hours'],
          ['indicator-apps', 'indicator-rules'],
        ],
      );
      const topics = {
        'indicator-delivered': HelpTopic.metricDelivered,
        'indicator-local': HelpTopic.metricLocalCalls,
        'indicator-vendors': HelpTopic.metricVendors,
        'indicator-cost': HelpTopic.metricCostEuro,
        'indicator-tokens': HelpTopic.metricTokens,
        'indicator-runs': HelpTopic.metricRuns,
        'indicator-median': HelpTopic.metricMedian,
        'indicator-hours': HelpTopic.metricWorkingHours,
        'indicator-apps': HelpTopic.metricApps,
        'indicator-rules': HelpTopic.metricRules,
      };
      for (final MapEntry(:key, :value) in topics.entries) {
        await showIndicator(tester, key);
        final (id, _) = placeOf(key);
        expect(shownIn(id), [key]);
        final label = find.byKey(Key('$key-label'));
        expect(tester.widget<HelpTip>(find.descendant(of: label, matching: find.byType(HelpTip))).topic, value);
      }
      // Apps and Rules are no longer one unit.
      expect(find.byKey(const Key('indicator-apps-rules')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    // M51 D2 (replaces M40 C2's even shares): spaced around, the Waiting tile included.
    testWidgets('stacked, the four spaced around the sidebar\'s height under the Waiting tile', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      final side = tester.getRect(find.byKey(const Key('dashboard-sidebar')));
      final rects = [for (final id in ids) tester.getRect(find.byKey(Key(id)))];
      for (var i = 1; i < 4; i++) {
        expect(rects[i].top, greaterThan(rects[i - 1].bottom), reason: '${ids[i]} below');
      }
      final gaps = [for (var i = 1; i < 4; i++) rects[i].top - rects[i - 1].bottom];
      for (final g in gaps) {
        expect(g, moreOrLessEquals(gaps.first, epsilon: 1), reason: 'equal inner gaps $gaps');
      }
      expect(rects.last.bottom, lessThanOrEqualTo(side.bottom));
      expect(side.bottom - rects.last.bottom, lessThan(side.height / 6), reason: 'spread to the foot');
    });

    testWidgets('offset: never two turning at once, each turning every 18 s', (tester) async {
      // M46 C2: the carousels' order is random; here the fixed one, carousel n on beat n.
      IndicatorCarousel.order = (_) => [0, 1, 2, 3];
      addTearDown(() => IndicatorCarousel.order = IndicatorCarousel.randomOrder);
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      final turns = {for (final id in ids) id: 0};
      final was = {for (final id in ids) id: false};
      for (var t = 0; t < 900; t++) {
        await tester.pump(const Duration(milliseconds: 100));
        final moving = [
          for (final id in ids)
            if (shownIn(id).length > 1) id,
        ];
        expect(moving.length, lessThanOrEqualTo(1), reason: 'at ${t / 10} s: $moving');
        for (final id in ids) {
          final now = moving.contains(id);
          if (now && !was[id]!) turns[id] = turns[id]! + 1;
          was[id] = now;
        }
      }
      // 90 s: each turned once in each 18 s period from 18 s on (and the first maybe at 90).
      for (final id in ids) {
        expect(turns[id], inInclusiveRange(4, 5), reason: id);
      }
    });

    testWidgets('the timers end with the page', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: wide);
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 20));
      expect(tester.takeException(), isNull);
    });

    for (final size in [const Size(1399, 1000), const Size(1000, 900)]) {
      testWidgets('narrow (${size.width.toInt()}): each carousel one item in the row, nothing overflows', (
        tester,
      ) async {
        await pumpDashboard(tester, filled()..metricsValue = metrics, size: size);
        final side = tester.getRect(find.byKey(const Key('dashboard-sidebar')));
        final band = tester.getRect(find.byKey(const Key('production-line')));
        expect(side.top, greaterThanOrEqualTo(band.bottom));
        final rects = [for (final id in ids) tester.getRect(find.byKey(Key(id)))];
        for (final r in rects) {
          expect(r.width, moreOrLessEquals(DashboardSidebar.tileWidth), reason: 'one item');
          expect(side.contains(r.center), isTrue);
        }
        if (size.width >= 1399) {
          for (var i = 1; i < 4; i++) {
            expect(rects[i].top, moreOrLessEquals(rects[0].top), reason: 'one row');
            expect(rects[i].left, greaterThan(rects[i - 1].right));
          }
        }
        await tester.pump(const Duration(seconds: 12));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      });
    }
  });
}

/// Every slide's text in the sidebar, each carousel turned through by wheel turns.
Future<String> allSidebarText(WidgetTester tester) async {
  final parts = <String>[];
  for (final (id, slides) in DashboardSidebar.carousels) {
    for (var i = 0; i < slides.length; i++) {
      await turnTo(tester, id, i);
      parts.add(sectionText(tester, slides[i]));
    }
  }
  return parts.join('\n');
}
