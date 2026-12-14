// M35 S1, S2, U2 (docs/milestones/M35.criteria.md): the Dashboard's metrics leave the Usage
// table for a sidebar of indicators on frosted glass, right of the two columns under the
// production line band (a wrapping row under the band below 1400 px); the cost in euro at
// the engine's `eur_per_usd`, an unknown cost never shown as 0.

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics, sectionText;
import 'm34_dashboard_test.dart' show filled, pumpDashboard;
import 'm40_sidebar_test.dart' show showIndicator;

const indicatorKeys = [
  'indicator-delivered',
  'indicator-cost',
  'indicator-runs',
  'indicator-local',
  'indicator-tokens',
  'indicator-median',
  'indicator-apps',
  'indicator-rules',
];

final sidebar = find.byKey(const Key('dashboard-sidebar'));

String textOf(WidgetTester tester, String key) => sectionText(tester, key);

void main() {
  test('Metrics read eur_per_usd, 0.92 when the engine sends none or nonsense', () {
    expect(Metrics.fromJson({'eur_per_usd': 0.9}).eurPerUsd, 0.9);
    expect(Metrics.fromJson(const {}).eurPerUsd, 0.92);
    expect(Metrics.fromJson({'eur_per_usd': -1}).eurPerUsd, 0.92);
    expect(const Metrics().eurPerUsd, 0.92);
  });

  test('tokens in short form', () {
    expect(shortCount(950), '950');
    expect(shortCount(9840), '9.8k');
    expect(shortCount(797412), '797k');
    expect(shortCount(1234567), '1.2M');
    expect(shortCount(23456789), '23M');
  });

  // M36 G2 moved the sidebar up: its top is level with the band's (no longer under it).
  testWidgets('S1 the sidebar: right of both columns and the band, as tall as the page, 200–240 wide',
      (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1920, 1200));
    expect(sidebar, findsOneWidget);
    final side = tester.getRect(sidebar);
    final left = tester.getRect(find.byKey(const Key('dashboard-left')));
    final right = tester.getRect(find.byKey(const Key('dashboard-right')));
    final band = tester.getRect(find.byKey(const Key('production-line')));
    expect(side.width, inInclusiveRange(200, 240));
    expect(side.left, greaterThan(right.right + 16), reason: 'right of the two columns');
    expect(side.left, greaterThan(band.right + 16), reason: 'right of the band (M36 G2)');
    expect(side.top, moreOrLessEquals(band.top, epsilon: 1), reason: 'level with the band (M36 G2)');
    final pageBottom = left.bottom > right.bottom ? left.bottom : right.bottom;
    expect(side.bottom, greaterThanOrEqualTo(pageBottom - 1), reason: 'the full height of the page');
    // The band still spans exactly the two columns.
    expect(band.left, moreOrLessEquals(left.left, epsilon: 1));
    expect(band.right, moreOrLessEquals(right.right, epsilon: 1));
    expect(tester.takeException(), isNull);
  });

  testWidgets('S1 frosted opaque glass (M47: no blur): a translucent white tint, a 1 px light edge, a soft shadow',
      (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1920, 1200));
    final blur = find.descendant(of: sidebar, matching: find.byType(BackdropFilter));
    // M47 S1: no backdrop blur.
    expect(blur, findsNothing);
    final boxes = tester
        .widgetList<DecoratedBox>(find.descendant(of: sidebar, matching: find.byType(DecoratedBox)))
        .map((d) => d.decoration)
        .whereType<BoxDecoration>();
    final glass = boxes.firstWhere((d) => d.border != null);
    final edge = (glass.border! as Border).top;
    expect(edge.width, 1);
    expect(edge.color.computeLuminance(), greaterThan(0.5), reason: 'a light edge');
    final tint = glass.color ?? (glass.gradient! as LinearGradient).colors.first;
    expect(tint.a, inExclusiveRange(0.05, 0.6), reason: 'translucent');
    expect(tint.computeLuminance(), greaterThan(0.8), reason: 'white');
    final shadow = tester
        .widgetList<CustomPaint>(find.descendant(of: sidebar, matching: find.byType(CustomPaint)))
        .map((p) => p.painter)
        .whereType<OuterShadowPainter>()
        .single
        .shadow;
    expect(shadow.blurRadius, greaterThanOrEqualTo(12), reason: 'soft');
    expect(shadow.color.a, inExclusiveRange(0, 0.6));
  });

  testWidgets('S1 one indicator per metric, top to bottom, each a picture with its label and (i) under it',
      (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1920, 1200));
    // M40 C2: the indicators are slides of four carousels, top to bottom; each shown by its
    // dot here, inside the sidebar (M43: read after the dot, which may scroll the page).
    double? lastTop;
    for (final k in indicatorKeys) {
      await showIndicator(tester, k);
      final side = tester.getRect(sidebar);
      final f = find.byKey(Key(k));
      expect(f, findsOneWidget, reason: k);
      final r = tester.getRect(f);
      expect(side.contains(r.topLeft) && side.contains(r.bottomRight - const Offset(1, 1)), isTrue,
          reason: '$k inside the sidebar');
    }
    for (final k in ['indicator-delivered', 'indicator-cost', 'indicator-runs', 'indicator-apps']) {
      await showIndicator(tester, k);
      final top = tester.getRect(find.byKey(Key(k))).top;
      if (lastTop != null) expect(top, greaterThan(lastTop), reason: '$k below the one before');
      lastTop = top;
    }
    final topics = {
      'indicator-delivered': HelpTopic.metricDelivered,
      'indicator-cost': HelpTopic.metricCostEuro,
      'indicator-runs': HelpTopic.metricRuns,
      'indicator-local': HelpTopic.metricLocalCalls,
      'indicator-tokens': HelpTopic.metricTokens,
      'indicator-median': HelpTopic.metricMedian,
      'indicator-apps': HelpTopic.metricApps,
      'indicator-rules': HelpTopic.metricRules,
    };
    for (final MapEntry(:key, :value) in topics.entries) {
      await showIndicator(tester, key);
      final label = find.descendant(of: find.byKey(Key(key)), matching: find.byKey(Key('$key-label')));
      final tip = find.descendant(of: label, matching: find.byType(HelpTip));
      expect(tester.widget<HelpTip>(tip).topic, value, reason: key);
      final picture = find.descendant(of: find.byKey(Key(key)), matching: find.byKey(Key('$key-picture')));
      expect(tester.getRect(label).top, greaterThanOrEqualTo(tester.getRect(picture).bottom), reason: '$key label under');
    }
    // The cost's (i) names the rate's setting and its default.
    final costHelp = helpText(HelpTopic.metricCostEuro).body;
    expect(costHelp, contains('FACTORY_EUR_PER_USD'));
    expect(costHelp, contains('0.92'));
  });

  testWidgets('S1 the indicators\' values', (tester) async {
    final fake = filled()
      ..metricsValue = const Metrics(
        runs7d: 5,
        delivered7d: 3,
        stopped7d: 1,
        deliveredRate30d: 0.75,
        costTodayUsd: 0.12,
        cost7dUsd: 1.5,
        cost30dUsd: 4.49,
        unknownCostCalls30d: 2,
        modelCalls7d: 75,
        localCalls7d: 64,
        tokens7d: 797412,
        medianRunMinutes30d: 14,
        apps: 3,
        rulesApproved: 9,
        eurPerUsd: 0.9,
      );
    await pumpDashboard(tester, fake, size: const Size(1920, 1200));
    expect(textOf(tester, 'indicator-delivered'), contains('75%'));
    expect(textOf(tester, 'indicator-delivered'), contains('Delivered'));
    final delivered = tester.widget<CustomPaint>(find.byKey(const Key('indicator-delivered-doughnut')));
    expect((delivered.painter! as DoughnutPainter).fraction, 0.75);
    final cost = textOf(tester, 'indicator-cost');
    expect(cost, contains('4.04 €'), reason: '4.49 \$ at 0.9');
    expect(cost, contains('+ unknown'));
    expect(cost, contains('2 calls without a cost'));
    expect(find.descendant(of: find.byKey(const Key('indicator-cost')), matching: find.byKey(const Key('help-metricUnknownCost'))),
        findsOneWidget, reason: 'the unknown cost keeps its (i)');
    expect(textOf(tester, 'indicator-runs'), contains('5'));
    expect(textOf(tester, 'indicator-runs'), contains('3 delivered · 1 stopped'));
    await showIndicator(tester, 'indicator-local');
    expect(textOf(tester, 'indicator-local'), contains('64 of 75'));
    final local = tester.widget<CustomPaint>(find.byKey(const Key('indicator-local-doughnut')));
    expect((local.painter! as DoughnutPainter).fraction, moreOrLessEquals(64 / 75));
    await showIndicator(tester, 'indicator-tokens');
    expect(textOf(tester, 'indicator-tokens'), contains('797k'));
    await showIndicator(tester, 'indicator-median');
    expect(textOf(tester, 'indicator-median'), contains('14 min'));
    expect(textOf(tester, 'indicator-apps'), contains('3'));
    await showIndicator(tester, 'indicator-rules');
    expect(textOf(tester, 'indicator-rules'), contains('9'));
    expect(textOf(tester, 'indicator-rules'), contains('Rules'));
  });

  testWidgets('S1 nothing finished and an unknown cost: "–" and "unknown", never 0', (tester) async {
    final fake = filled()
      ..metricsValue = const Metrics(runs7d: 0, cost30dUsd: 0, unknownCostCalls30d: 3);
    await pumpDashboard(tester, fake, size: const Size(1920, 1200));
    expect(textOf(tester, 'indicator-delivered'), contains('–'));
    expect((tester.widget<CustomPaint>(find.byKey(const Key('indicator-delivered-doughnut'))).painter!
            as DoughnutPainter)
        .fraction, 0);
    final cost = textOf(tester, 'indicator-cost');
    expect(cost, contains('unknown'));
    expect(cost, isNot(contains('0.00')));
    expect(cost, isNot(contains('0 €')));
    await showIndicator(tester, 'indicator-median');
    expect(textOf(tester, 'indicator-median'), contains('–'));
    final all = sectionText(tester, 'dashboard-sidebar');
    expect(all, isNot(contains('0.00 €')));
  });

  testWidgets('U2 the Usage section keeps its heading and chart, the metrics table is gone', (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1920, 1200));
    expect(find.byKey(const Key('usage-table')), findsNothing);
    expect(find.byWidgetPredicate((w) => '${w.key}'.contains('usage-label-')), findsNothing);
    // M39 T3: the heading is now the question.
    // M48 H1: the question became "Trends".
    expect(find.descendant(of: find.byKey(const Key('dashboard-right')), matching: find.text('Trends')),
        findsOneWidget);
    final usage = sectionText(tester, 'usage');
    expect(usage, isNot(contains('Runs this week')));
    expect(usage, isNot(contains('Tokens this week')));
  });

  for (final size in [const Size(1920, 1200), const Size(1400, 1000), const Size(1000, 900)]) {
    testWidgets('S2 nothing overflows at ${size.width.toInt()} px', (tester) async {
      await pumpDashboard(tester, filled()..metricsValue = metrics, size: size);
      expect(tester.takeException(), isNull);
      for (final k in indicatorKeys) {
        await showIndicator(tester, k); // M40 C2: one slide at a time
        expect(find.byKey(Key(k)), findsOneWidget, reason: k);
      }
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('S2 narrower than 1400 px: one wrapping row under the band, above the columns', (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1399, 1000));
    final side = tester.getRect(sidebar);
    final band = tester.getRect(find.byKey(const Key('production-line')));
    final left = tester.getRect(find.byKey(const Key('dashboard-left')));
    final right = tester.getRect(find.byKey(const Key('dashboard-right')));
    expect(side.top, greaterThanOrEqualTo(band.bottom));
    expect(side.bottom, lessThanOrEqualTo(left.top));
    expect(side.bottom, lessThanOrEqualTo(right.top));
    expect(side.left, moreOrLessEquals(band.left, epsilon: 1));
    expect(side.right, moreOrLessEquals(band.right, epsilon: 1));
    // The indicators run left to right.
    final delivered = tester.getRect(find.byKey(const Key('indicator-delivered')));
    final cost = tester.getRect(find.byKey(const Key('indicator-cost')));
    expect(cost.left, greaterThan(delivered.right));
    expect(cost.top, moreOrLessEquals(delivered.top));
  });

  // M40 C2: the row holds four carousels now, which fit one row at 1000 px.
  testWidgets('S2 at 1000 px the row holds the four carousels', (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1000, 900));
    final tops = {
      for (final id in ['doughnut-carousel', 'cost-carousel', 'runs-carousel', 'apps-carousel'])
        tester.getRect(find.byKey(Key(id))).top.round(),
    };
    expect(tops.length, lessThanOrEqualTo(2));
    expect(tester.takeException(), isNull);
  });

  testWidgets('S1 an engine without metrics: the sidebar says so', (tester) async {
    await pumpDashboard(tester, FakeEngineClient(), size: const Size(1920, 1200));
    expect(sectionText(tester, 'dashboard-sidebar'), contains('not available'));
  });
}
