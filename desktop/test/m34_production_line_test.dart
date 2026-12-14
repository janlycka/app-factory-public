// M34 D6 (docs/milestones/M34.criteria.md; Jan, 12 December): the production line, a band
// across the Dashboard: the eleven stations, one marker per app whose latest run is
// building, clusters, the delivered tray and the red stopped trays, the glow, the taps.
import 'dart:convert';

import 'package:app_factory_desktop/ui/production_line.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

/// A 1x1 PNG (as app_icon_test.dart).
final png = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==');

DateTime at(int hour) => DateTime.utc(2026, 12, 12, hour);

/// Five apps: two building at build (a cluster), one waiting for its spec, one delivered,
/// one stopped at checks; a sixth with no run.
FakeEngineClient floor() {
  final fake = FakeEngineClient()
    ..appList = [
      appSummary('a-1', title: 'Speedometer', state: 'building', iconRun: 'r-1'),
      appSummary('a-2', title: 'Timer', state: 'building'),
      appSummary('a-3', title: 'Notes', state: 'building'),
      appSummary('a-4', title: 'Weather', state: 'delivered'),
      appSummary('a-5', title: 'Diary', state: 'stopped'),
      appSummary('a-6', title: 'Empty', state: 'building', runs: 0),
    ]
    ..runList = [
      // a-1's older run ended; its latest builds.
      summary('r-1-old', status: 'stopped', stage: 'review', appId: 'a-1', createdAt: at(1)),
      summary('r-1', status: 'running', stage: 'build', appId: 'a-1', createdAt: at(9)),
      summary('r-2', status: 'running', stage: 'build', appId: 'a-2', createdAt: at(8)),
      summary('r-3', status: 'waiting', stage: 'approve_spec', appId: 'a-3', createdAt: at(7)),
      summary('r-4', status: 'delivered', stage: 'deliver', appId: 'a-4', createdAt: at(6)),
      summary('r-5', status: 'stopped', stage: 'checks', appId: 'a-5', createdAt: at(5)),
      summary('r-x', status: 'running', stage: 'plan', createdAt: at(4)), // no app: not shown
    ];
  fake.icons['r-1'] = png;
  return fake;
}

Future<void> pumpLine(
  WidgetTester tester,
  FakeEngineClient fake, {
  bool still = true,
  ValueChanged<String>? onOpenRun,
  VoidCallback? onOpenProduction,
  double width = 1400,
}) async {
  tester.view.physicalSize = Size(width, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => MediaQuery(
        data: MediaQuery.of(context).copyWith(disableAnimations: still),
        child: Scaffold(
          body: Align(
            alignment: Alignment.topCenter,
            child: ProductionLine(
              client: fake,
              apps: fake.appList,
              runs: fake.runList,
              onOpenRun: onOpenRun,
              onOpenProduction: onOpenProduction,
            ),
          ),
        ),
      ),
    ),
  ));
  await tester.pump();
  await tester.pump();
}

Finder byKey(String k) => find.byKey(Key(k));

double centreX(WidgetTester tester, String key) => tester.getCenter(byKey(key)).dx;

void main() {
  testWidgets('D6 the eleven stations in order, each an icon and a short name, one band', (tester) async {
    await pumpLine(tester, floor());
    expect(byKey('production-line'), findsOneWidget);
    final xs = [for (final s in productionStations) centreX(tester, 'station-${s.stage}')];
    expect([for (final s in productionStations) s.stage], [
      'intake', 'shape', 'layouts', 'plan', 'criteria_tests', 'build', 'checks', 'icon',
      'review', 'learn', 'deliver',
    ]);
    for (var i = 1; i < xs.length; i++) {
      expect(xs[i], greaterThan(xs[i - 1]), reason: 'left to right');
    }
    for (final s in productionStations) {
      final station = byKey('station-${s.stage}');
      expect(find.descendant(of: station, matching: find.byType(Icon)), findsOneWidget);
      expect(find.descendant(of: station, matching: find.text(s.label)), findsOneWidget);
    }
    expect(productionStations.firstWhere((s) => s.stage == 'criteria_tests').label, 'Tests');
    // The band spans the width it is given.
    expect(tester.getSize(byKey('production-line')).width, greaterThan(1300));
  });

  testWidgets('D6 a building app sits at its latest run\'s stage; two at one station cluster', (tester) async {
    await pumpLine(tester, floor());
    // a-1 and a-2 at build: one cluster, the newest run's app first, a count of 2.
    expect(byKey('cluster-build'), findsOneWidget);
    expect(find.descendant(of: byKey('cluster-build'), matching: find.text('2')), findsOneWidget);
    expect(byKey('marker-a-1'), findsOneWidget);
    expect(byKey('marker-a-2'), findsNothing, reason: 'only the first icon of a cluster');
    expect((centreX(tester, 'cluster-build') - centreX(tester, 'station-build')).abs(), lessThan(1));
    // The waiting run at its approval sits at the station before it, with a pause mark.
    expect((centreX(tester, 'marker-a-3') - centreX(tester, 'station-layouts')).abs(), lessThan(1));
    expect(byKey('marker-pause-a-3'), findsOneWidget);
    expect(byKey('marker-pause-a-1'), findsNothing);
    // No marker for a run without an app, a delivered or stopped app, or an app with no run.
    for (final id in ['a-4', 'a-5', 'a-6']) {
      expect(byKey('marker-$id'), findsNothing, reason: id);
    }
    expect(byKey('marker-plan'), findsNothing);
  });

  testWidgets('D6 markers are round, 28 to 36 px; the icon when drawn, else a dot in the app colour',
      (tester) async {
    await pumpLine(tester, floor());
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pump();
    for (final id in ['a-1', 'a-3']) {
      final size = tester.getSize(byKey('marker-$id'));
      expect(size.width, inInclusiveRange(28, 36), reason: id);
      expect(size.height, size.width, reason: '$id is round');
    }
    expect(find.descendant(of: byKey('marker-a-1'), matching: find.byType(ClipOval)), findsOneWidget);
    expect(find.descendant(of: byKey('marker-a-1'), matching: find.byType(Image)), findsOneWidget);
    final dot = tester.widget<Container>(byKey('marker-dot-a-3'));
    final decoration = dot.decoration! as BoxDecoration;
    expect(decoration.shape, BoxShape.circle);
    expect(decoration.color, isNotNull);
  });

  testWidgets('D6 the delivered tray after deliver, a red stopped tray under its station', (tester) async {
    await pumpLine(tester, floor());
    expect(find.descendant(of: byKey('delivered-tray'), matching: find.text('1')), findsOneWidget);
    expect(centreX(tester, 'delivered-tray'), greaterThan(centreX(tester, 'station-deliver')));
    final stopped = byKey('stopped-tray-checks');
    expect(find.descendant(of: stopped, matching: find.text('1')), findsOneWidget);
    expect((tester.getCenter(stopped).dx - centreX(tester, 'station-checks')).abs(), lessThan(1));
    expect(tester.getTopLeft(stopped).dy, greaterThan(tester.getBottomLeft(byKey('station-checks')).dy - 1));
    // a-1's older stopped run is not its latest: no tray at review.
    expect(byKey('stopped-tray-review'), findsNothing);
    final box = tester.widget<Container>(byKey('stopped-tray-checks'));
    final color = (box.decoration! as BoxDecoration).color!;
    expect((color.r * 255).round(), greaterThan((color.g * 255).round() + 40), reason: 'red');
  });

  testWidgets('D6 nothing building: the stations and "Nothing on the line"', (tester) async {
    final fake = FakeEngineClient()
      ..appList = [appSummary('a-4', title: 'Weather')]
      ..runList = [summary('r-4', status: 'delivered', stage: 'deliver', appId: 'a-4')];
    await pumpLine(tester, fake);
    expect(find.text('Nothing on the line'), findsOneWidget);
    expect(find.byWidgetPredicate((w) => w.key is ValueKey<String> &&
        (w.key! as ValueKey<String>).value.startsWith('station-')), findsNWidgets(11));
    expect(find.byWidgetPredicate((w) => w.key is ValueKey<String> &&
        (w.key! as ValueKey<String>).value.startsWith('marker-')), findsNothing);
    await pumpLine(tester, floor());
    expect(find.text('Nothing on the line'), findsNothing);
  });

  testWidgets('D6 the station of a running marker glows; the glow animates, and stops when left',
      (tester) async {
    await pumpLine(tester, floor(), still: false);
    expect(byKey('glow-build'), findsOneWidget);
    expect(byKey('glow-intake'), findsNothing);
    expect(SchedulerBinding.instance.transientCallbackCount, greaterThan(0), reason: 'animating');
    await tester.pump(const Duration(milliseconds: 500));
    // Left: the line is gone, no frame is asked for any more.
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump();
    expect(SchedulerBinding.instance.transientCallbackCount, 0);
  });

  testWidgets('D6 no animation under disableAnimations (the glow still shows)', (tester) async {
    await pumpLine(tester, floor(), still: true);
    expect(byKey('glow-build'), findsOneWidget);
    expect(SchedulerBinding.instance.transientCallbackCount, 0);
    await tester.pumpAndSettle();
  });

  testWidgets('D6 a waiting run alone: its station marked, nothing animates', (tester) async {
    final fake = FakeEngineClient()
      ..appList = [appSummary('a-3', title: 'Notes', state: 'building')]
      ..runList = [summary('r-3', status: 'waiting', stage: 'approve_result', appId: 'a-3')];
    await pumpLine(tester, fake, still: false);
    expect((centreX(tester, 'marker-a-3') - centreX(tester, 'station-review')).abs(), lessThan(1));
    expect(SchedulerBinding.instance.transientCallbackCount, 0);
  });

  testWidgets('D6 tapping a marker opens its app\'s latest run; elsewhere opens Production', (tester) async {
    final opened = <String>[];
    var production = 0;
    await pumpLine(tester, floor(), onOpenRun: opened.add, onOpenProduction: () => production++);
    await tester.tap(byKey('marker-a-3'));
    await tester.pump();
    expect(opened, ['r-3']);
    expect(production, 0);

    await tester.tap(byKey('station-intake'));
    await tester.pump();
    expect(production, 1);
    await tester.tapAt(tester.getTopLeft(byKey('production-line')) + const Offset(8, 8));
    await tester.pump();
    expect(production, 2);
    expect(opened, ['r-3']);
  });

  testWidgets('D6 tapping a cluster lists its apps; choosing one opens its latest run', (tester) async {
    final opened = <String>[];
    var production = 0;
    await pumpLine(tester, floor(), onOpenRun: opened.add, onOpenProduction: () => production++);
    await tester.tap(byKey('cluster-build'));
    await tester.pumpAndSettle();
    expect(find.text('Speedometer'), findsOneWidget);
    await tester.tap(find.text('Timer'));
    await tester.pumpAndSettle();
    expect(opened, ['r-2']);
    expect(production, 0);
  });

  testWidgets('D6 fits a narrow window without overflow', (tester) async {
    await pumpLine(tester, floor(), width: 700);
    expect(tester.takeException(), isNull);
    expect(byKey('station-deliver'), findsOneWidget);
  });

  test('D6 latest run per app; approvals map to the station before them', () {
    final latest = latestRunByApp(floor().runList);
    expect(latest['a-1']!.runId, 'r-1');
    expect(stationIndex('approve_spec'), stationIndex('layouts'));
    expect(stationIndex('approve_result'), stationIndex('review'));
    expect(stationIndex('criteria_tests'), 4);
    expect(stationIndex(null), 0);
    expect(stationIndex('something new'), 0);
  });
}
