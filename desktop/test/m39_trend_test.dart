// M39 T2, T3 (docs/milestones/M39.criteria.md): "Is the factory getting better?" replaces the
// usage chart. Four tiles in a 2 x 2 grid in the chart's place (no taller, the section's
// width): Tokens per delivered app, Delivered rate, Minutes per run, Fix rounds per run; each
// its latest value large, the change against last week's median (green better, red worse;
// lower is better except Delivered rate; none without a previous week), a sparkline with
// real-unit min/max labels, last week's median dashed, the latest ringed, and "lower/higher
// is better". Fewer than 2 points: "not enough finished runs yet". The switch is Per run /
// Per week (key `usage-mode`, kept in desktop.json, the M35 names carried over); the old line
// chart and its legend are gone; the (i) explains the four measures.
import 'dart:io';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/usage_chart.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm34_dashboard_test.dart' show pumpDashboard;
import 'm37_dashboard_test.dart' show withBoard;

/// 12 finished runs, oldest first: every third stopped; tokens falling from 120k; minutes
/// falling from 6; fix rounds 2, 1, 0 in turn.
List<TrendRun> twelve() => [
      for (var i = 0; i < 12; i++)
        TrendRun(
          runId: 'r-$i',
          status: i % 3 == 0 ? 'stopped' : 'delivered',
          finishedAt: DateTime.utc(2026, 12, 1 + i),
          tokens: 120000 - i * 5000,
          minutes: 6 - i * 0.25,
          fixRounds: 2 - i % 3,
        ),
    ];

/// Six weeks, this week last; last week: tokens 80k, 50 % delivered, 4 min, 1 fix round.
List<TrendWeek> sixWeeks() => [
      for (var i = 0; i < 6; i++)
        TrendWeek(
          weekStart: '2026-11-${(2 + 7 * i).toString().padLeft(2, '0')}',
          finished: i == 0 ? 0 : 4,
          delivered: i == 0 ? 0 : 2,
          deliveredRate: i == 0 ? null : (i == 4 ? 0.5 : 0.6),
          tokens: i == 0 ? null : (i == 4 ? 80000 : 90000 - i * 2000),
          minutes: i == 0 ? null : (i == 4 ? 4 : 5 - i * 0.3),
          fixRounds: i == 0 ? null : (i == 4 ? 1 : 1.5),
        ),
    ];

Metrics withTrend(List<TrendRun>? trend, [List<TrendWeek>? weeks]) =>
    Metrics(runs7d: 3, delivered7d: 2, stopped7d: 1, trend: trend, trendWeeks: weeks);

/// The old Usage section's height at the 1920 x 1200 Dashboard (M38: heading, 150 px chart,
/// axis labels, legend and readout), measured before M39.
const oldSectionHeight = 308.0;

Future<void> pumpSection(
  WidgetTester tester, {
  List<TrendRun>? trend,
  List<TrendWeek>? weeks,
  UsageMode initialMode = UsageMode.perRun,
  ValueChanged<UsageMode>? onModeChanged,
  double width = 664,
}) async {
  tester.view.physicalSize = const Size(1000, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: Align(
        alignment: Alignment.topLeft,
        child: SizedBox(
          key: const Key('host'),
          width: width,
          child: UsageSection(
              trend: trend, trendWeeks: weeks, initialMode: initialMode, onModeChanged: onModeChanged),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
}

String text(WidgetTester tester, String key) => tester.widget<Text>(find.byKey(Key(key))).data!;
Color colorOf(WidgetTester tester, String key) => tester.widget<Text>(find.byKey(Key(key))).style!.color!;
TrendSparkPainter spark(WidgetTester tester, String measure) =>
    tester.widget<CustomPaint>(find.byKey(Key('trend-$measure-spark'))).painter! as TrendSparkPainter;

TrendArrow arrowOf(WidgetTester tester, String measure) => tester.widget<TrendArrow>(
    find.descendant(of: find.byKey(Key('trend-$measure')), matching: find.byType(TrendArrow)));

const measures = ['tokens', 'delivered', 'minutes', 'fix-rounds'];

void main() {
  group('T1 the model', () {
    test('trend and trend_weeks parse loosely; null from an older engine', () {
      final m = Metrics.fromJson({
        'trend': [
          {'run_id': 'r-1', 'finished_at': '2026-12-11T10:00:00+00:00', 'status': 'delivered',
           'tokens': 69000, 'minutes': 3.1, 'fix_rounds': 1},
          {'run_id': 'r-2', 'status': 'stopped', 'tokens': null, 'minutes': 'x'},
          'junk',
        ],
        'trend_weeks': [
          {'week_start': '2026-12-07', 'finished': 3, 'delivered': 2, 'delivered_rate': 0.667,
           'tokens': 2000.0, 'minutes': 20.0, 'fix_rounds': 1},
        ],
      });
      expect(m.trend!.length, 2);
      expect(m.trend!.first.tokens, 69000);
      expect(m.trend!.first.delivered, isTrue);
      expect(m.trend!.first.finishedAt, DateTime.utc(2026, 12, 11, 10));
      expect(m.trend!.last.tokens, isNull);
      expect(m.trend!.last.minutes, isNull);
      expect(m.trendWeeks!.single.deliveredRate, 0.667);
      expect(m.trendWeeks!.single.fixRounds, 1.0);
      expect(Metrics.fromJson({'runs_7d': 1}).trend, isNull);
      expect(Metrics.fromJson({'runs_7d': 1}).trendWeeks, isNull);
    });
  });

  group('T2 the measures', () {
    test('per run: tokens of delivered runs only, the delivered share of the last 5', () {
      final runs = twelve();
      final tokens = trendSeries(TrendMeasure.tokens, UsageMode.perRun, runs, sixWeeks());
      expect(tokens.points.length, 8, reason: '4 of the 12 are stopped');
      expect(tokens.points.last, 65000);
      expect(tokens.lastWeek, 80000);
      final rate = trendSeries(TrendMeasure.delivered, UsageMode.perRun, runs, sixWeeks());
      expect(rate.points.length, 12);
      expect(rate.points.first, 0, reason: 'the first run, stopped, alone');
      expect(rate.points[1], 0.5);
      // runs 7–11: 7, 8, 10, 11 delivered, 9 stopped
      expect(rate.points.last, 0.8);
      expect(trendSeries(TrendMeasure.minutes, UsageMode.perRun, runs, sixWeeks()).points.last, 3.25);
      expect(trendSeries(TrendMeasure.fixRounds, UsageMode.perRun, runs, sixWeeks()).points.last, 0);
    });

    test('per week: the weeks\' medians, empty weeks left out', () {
      final s = trendSeries(TrendMeasure.minutes, UsageMode.perWeek, twelve(), sixWeeks());
      expect(s.points.length, 5);
      expect(s.points[3], 4);
      expect(s.lastWeek, 4);
      expect(s.latestAfterLastWeek, isTrue);
      // This week empty: the latest point is last week itself, nothing to compare.
      final weeks = [...sixWeeks().take(5), const TrendWeek(weekStart: '2026-12-07')];
      expect(trendSeries(TrendMeasure.minutes, UsageMode.perWeek, twelve(), weeks).latestAfterLastWeek, isFalse);
    });

    test('values in real units', () {
      expect(TrendMeasure.tokens.value(69000), '69k');
      expect(TrendMeasure.tokens.value(1240000), '1.2M');
      expect(TrendMeasure.tokens.value(850), '850');
      expect(TrendMeasure.delivered.value(0.8), '80 %');
      expect(TrendMeasure.minutes.value(3.1), '3.1 min');
      expect(TrendMeasure.minutes.value(42.4), '42 min');
      expect(TrendMeasure.fixRounds.value(1.3), '1.3');
      expect(TrendMeasure.fixRounds.value(1), '1');
    });

    test('the change against last week: its unit, its arrow, better or worse', () {
      final tokens = trendChange(TrendMeasure.tokens, 69000, 92000)!;
      expect(tokens.line, '▼ −25 % vs last week');
      expect(tokens.words, '−25 % vs last week');
      expect(tokens.falling, isTrue);
      expect(tokens.better, isTrue);
      final rate = trendChange(TrendMeasure.delivered, 0.8, 0.68)!;
      expect(rate.line, '▲ +12 pts vs last week');
      expect(rate.better, isTrue, reason: 'higher is better');
      final minutes = trendChange(TrendMeasure.minutes, 3.1, 3.9)!;
      expect(minutes.line, '▼ −0.8 min vs last week');
      expect(minutes.better, isTrue);
      final fix = trendChange(TrendMeasure.fixRounds, 1.3, 1.0)!;
      expect(fix.line, '▲ +0.3 vs last week');
      expect(fix.falling, isFalse);
      expect(fix.better, isFalse);
      expect(fix.color, trendWorse);
      expect(trendChange(TrendMeasure.delivered, 0.5, 0.8)!.color, trendWorse);
      expect(trendChange(TrendMeasure.minutes, 3, null), isNull, reason: 'no previous week');
      expect(trendChange(TrendMeasure.minutes, 3, 3)!.same, isTrue);
    });
  });

  group('T2 the tiles', () {
    testWidgets('four tiles 2 x 2 across the section\'s width, latest values large', (tester) async {
      await pumpSection(tester, trend: twelve(), weeks: sixWeeks());
      final host = tester.getRect(find.byKey(const Key('host')));
      final r = {for (final k in measures) k: tester.getRect(find.byKey(Key('trend-$k')))};
      expect(r['tokens']!.top, r['delivered']!.top);
      expect(r['minutes']!.top, r['fix-rounds']!.top);
      expect(r['minutes']!.top, greaterThan(r['tokens']!.bottom));
      expect(r['tokens']!.left, r['minutes']!.left);
      expect(r['delivered']!.left, greaterThan(r['tokens']!.right));
      expect(r['tokens']!.left, host.left);
      expect(r['delivered']!.right, host.right);
      expect(text(tester, 'trend-tokens-value'), '65k');
      expect(text(tester, 'trend-delivered-value'), '80 %');
      expect(text(tester, 'trend-minutes-value'), '3.3 min');
      expect(text(tester, 'trend-fix-rounds-value'), '0');
      for (final k in measures) {
        final big = tester.widget<Text>(find.byKey(Key('trend-$k-value'))).style!.fontSize!;
        final name = tester.widget<Text>(find.byKey(Key('trend-$k-name'))).style!.fontSize!;
        expect(big, greaterThanOrEqualTo(2 * name), reason: '$k: the value large');
      }
    });

    testWidgets('no taller than the old chart\'s section, in the Dashboard too', (tester) async {
      await pumpDashboard(tester, withBoard()..metricsValue = withTrend(twelve(), sixWeeks()),
          size: const Size(1920, 1200));
      final section = tester.getRect(find.byType(UsageSection));
      expect(section.height, lessThanOrEqualTo(oldSectionHeight));
      expect(tester.getRect(find.byKey(const Key('trend-grid'))).width, section.width);
      expect(tester.takeException(), isNull);
    });

    testWidgets('the change line: green when better, red when worse, its words', (tester) async {
      await pumpSection(tester, trend: twelve(), weeks: sixWeeks());
      // tokens 65k against 80k: −19 %, better
      expect(text(tester, 'trend-tokens-change'), '−19 % vs last week');
      expect(arrowOf(tester, 'tokens').falling, isTrue);
      expect(colorOf(tester, 'trend-tokens-change'), trendBetter);
      // delivered 80 % against 50 %: +30 pts, better
      expect(text(tester, 'trend-delivered-change'), '+30 pts vs last week');
      expect(arrowOf(tester, 'delivered').falling, isFalse);
      expect(arrowOf(tester, 'delivered').color, trendBetter);
      expect(colorOf(tester, 'trend-delivered-change'), trendBetter);
      // fix rounds 0 against 1: better
      expect(colorOf(tester, 'trend-fix-rounds-change'), trendBetter);
      expect(text(tester, 'trend-tokens-better'), 'lower is better');
      expect(text(tester, 'trend-delivered-better'), 'higher is better');
      expect(text(tester, 'trend-minutes-better'), 'lower is better');
      // Worse: more minutes than last week
      final slow = [for (final r in twelve()) TrendRun(runId: r.runId, status: r.status, minutes: 9, fixRounds: 3)];
      await pumpSection(tester, trend: slow, weeks: sixWeeks());
      expect(text(tester, 'trend-minutes-change'), '+5 min vs last week');
      expect(colorOf(tester, 'trend-minutes-change'), trendWorse);
      expect(colorOf(tester, 'trend-fix-rounds-change'), trendWorse);
    });

    testWidgets('no previous week: no change line', (tester) async {
      await pumpSection(tester, trend: twelve(), weeks: [sixWeeks().last]);
      for (final k in measures) {
        expect(find.byKey(Key('trend-$k-value')), findsOneWidget, reason: k);
        expect(find.byKey(Key('trend-$k-change')), findsNothing, reason: k);
      }
    });

    testWidgets('the sparkline: the points, last week\'s median, min/max in real units', (tester) async {
      await pumpSection(tester, trend: twelve(), weeks: sixWeeks());
      final p = spark(tester, 'tokens');
      expect(p.points.length, 8);
      expect(p.lastWeek, 80000);
      expect(p.label(120000 - 5000.0), '115k');
      expect(spark(tester, 'delivered').label(0.8), '80 %');
      expect(spark(tester, 'minutes').points.length, 12);
      // The highest point at the top of the plot, the latest at its right end.
      const size = Size(160, 80);
      final at = TrendSparkPainter.pointsFor([1, 3, 2], null, size);
      final plot = TrendSparkPainter.plotRect(size);
      expect(at[1].dy, moreOrLessEquals(plot.top));
      expect(at[0].dy, moreOrLessEquals(plot.bottom));
      expect(at.last.dx, moreOrLessEquals(plot.right));
      // Last week's median below every point widens the range down to it.
      expect(TrendSparkPainter.range([2, 3], 1), (1.0, 3.0));
    });

    testWidgets('fewer than 2 points: "not enough finished runs yet"', (tester) async {
      final one = [twelve()[1]];
      await pumpSection(tester, trend: one, weeks: sixWeeks());
      for (final k in measures) {
        expect(find.byKey(Key('trend-$k-empty')), findsOneWidget, reason: k);
        expect(text(tester, 'trend-$k-empty'), 'not enough finished runs yet');
        expect(find.byKey(Key('trend-$k-spark')), findsNothing, reason: k);
      }
      // Two runs, one delivered: tokens still has one point only.
      await pumpSection(tester, trend: twelve().take(2).toList(), weeks: sixWeeks());
      expect(find.byKey(const Key('trend-tokens-empty')), findsOneWidget);
      expect(find.byKey(const Key('trend-minutes-spark')), findsOneWidget);
      await pumpSection(tester, trend: const [], weeks: sixWeeks());
      expect(find.byKey(const Key('trend-minutes-empty')), findsOneWidget);
    });

    testWidgets('narrow: nothing overflows in either mode', (tester) async {
      for (final mode in UsageMode.values) {
        await pumpSection(tester, trend: twelve(), weeks: sixWeeks(), initialMode: mode, width: 320);
        expect(tester.takeException(), isNull, reason: '$mode');
      }
    });
  });

  group('T3 the switch, the heading, the (i)', () {
    testWidgets('Per run first; Per week draws the weekly medians and is reported', (tester) async {
      final chosen = <UsageMode>[];
      await pumpSection(tester, trend: twelve(), weeks: sixWeeks(), onModeChanged: chosen.add);
      final toggle = find.byKey(const Key('usage-mode'));
      expect(tester.widget<SegmentedButton<UsageMode>>(toggle).selected, {UsageMode.perRun});
      expect(find.descendant(of: toggle, matching: find.text('Per run')), findsOneWidget);
      expect(find.descendant(of: toggle, matching: find.text('Per week')), findsOneWidget);
      expect(spark(tester, 'minutes').points.length, 12);
      await tester.tap(find.text('Per week'));
      await tester.pumpAndSettle();
      expect(chosen, [UsageMode.perWeek]);
      expect(spark(tester, 'minutes').points, [for (final w in sixWeeks().skip(1)) w.minutes]);
      expect(text(tester, 'trend-minutes-value'), '3.5 min');
      // The switch floats right on the heading's line.
      final heading = tester.getRect(find.text(UsageSection.heading));
      final at = tester.getRect(toggle);
      expect(at.center.dy, moreOrLessEquals(heading.center.dy, epsilon: 8));
      expect(at.right, tester.getRect(find.byKey(const Key('host'))).right);
    });

    testWidgets('the heading with the Usage (i); the old chart and legend are gone', (tester) async {
      await pumpSection(tester, trend: twelve(), weeks: sixWeeks());
      // M48 H1: the heading is "Trends".
      expect(find.text('Trends'), findsOneWidget);
      expect(find.text('Usage'), findsNothing);
      expect(find.byWidgetPredicate((w) => w is HelpTip && w.topic == HelpTopic.dashboardUsage), findsOneWidget);
      expect(find.byKey(const Key('usage-chart')), findsNothing);
      expect(find.byWidgetPredicate((w) => '${w.key}'.contains('usage-legend')), findsNothing);
      for (final old in ['Discrete', 'Cumulative', 'Model calls', 'Local calls']) {
        expect(find.text(old), findsNothing, reason: old);
      }
      final body = helpText(HelpTopic.dashboardUsage).body;
      for (final words in [
        'Tokens per delivered app',
        'Delivered rate',
        'last 5 finished',
        'Minutes per run',
        'Fix rounds per run',
        'review sent the build back',
        'dashed line is last week',
        'Per week',
      ]) {
        expect(body, contains(words), reason: words);
      }
    });

    testWidgets('an engine before M39: the heading only, no switch, no tiles', (tester) async {
      await pumpSection(tester, trend: null);
      expect(find.text(UsageSection.heading), findsOneWidget);
      expect(find.byKey(const Key('usage-mode')), findsNothing);
      expect(find.byKey(const Key('trend-grid')), findsNothing);
    });

    test('desktop.json keeps the mode; the M35 names carry over', () {
      final dir = Directory.systemTemp.createTempSync('m39-');
      addTearDown(() => dir.deleteSync(recursive: true));
      final file = File('${dir.path}/desktop.json');
      final prefs = ViewPreferences(file.path);
      expect(prefs.readUsageMode(), UsageMode.perRun, reason: 'no file');
      file.writeAsStringSync('{"usageMode": "cumulative", "viewLevel": "full"}');
      expect(prefs.readUsageMode(), UsageMode.perRun);
      file.writeAsStringSync('{"usageMode": "discrete", "viewLevel": "full"}');
      expect(prefs.readUsageMode(), UsageMode.perWeek);
      prefs.writeUsageMode(UsageMode.perRun);
      expect(prefs.readUsageMode(), UsageMode.perRun);
      prefs.writeUsageMode(UsageMode.perWeek);
      expect(prefs.readUsageMode(), UsageMode.perWeek);
      expect(file.readAsStringSync(), contains('"usageMode":"perWeek"'));
      expect(prefs.read(), DesktopView.full, reason: 'the other settings kept');
    });
  });
}
