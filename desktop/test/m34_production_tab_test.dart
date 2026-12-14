// M34 D7 (docs/milestones/M34.criteria.md): the Production tab, right after Dashboard in
// the rail: one line per app with the same stations, one marker each; the app's title and
// icon on the left, its state and its latest run's time on the right; building or waiting
// apps first, the others greyed; a line opens its app; it reloads on app and run events.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_thumb.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/dates.dart';
import 'package:app_factory_desktop/ui/production_line.dart';
import 'package:app_factory_desktop/ui/production_screen.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'm34_production_line_test.dart' show at, byKey, floor;

Future<void> pumpTab(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => MediaQuery(
        data: MediaQuery.of(context).copyWith(disableAnimations: true),
        child: ProductionScreen(client: fake),
      ),
    ),
  ));
  await tester.pumpAndSettle();
}

/// The rows' app ids, top to bottom.
List<String> rowOrder(WidgetTester tester) {
  final found = <(String, double)>[];
  for (final e in find.byWidgetPredicate((w) {
    final k = w.key;
    return k is ValueKey<String> && k.value.startsWith('production-row-');
  }).evaluate()) {
    final k = (e.widget.key! as ValueKey<String>).value;
    found.add((k.substring('production-row-'.length), tester.getTopLeft(find.byWidget(e.widget)).dy));
  }
  found.sort((a, b) => a.$2.compareTo(b.$2));
  return [for (final f in found) f.$1];
}

double cx(WidgetTester tester, String key) => tester.getCenter(byKey(key)).dx;

void main() {
  testWidgets('D7 the Production tab sits right after Dashboard and opens the tab', (tester) async {
    await pumpShell(tester, everyKind());
    final rail = tester.widget<FactoryRail>(find.byType(FactoryRail));
    expect((rail.destinations[1].label as Text).data, 'Production');
    expect(byKey('nav-production'), findsOneWidget);
    await tester.tap(byKey('nav-production'));
    await tester.pumpAndSettle();
    expect(find.byType(ProductionScreen), findsOneWidget);
    expect(tester.widget<FactoryRail>(find.byType(FactoryRail)).selectedIndex, 1);
  });

  testWidgets('D7 one line per app: building and waiting first, newest first; then the others',
      (tester) async {
    await pumpTab(tester, floor());
    // a-1 (9h), a-2 (8h) build, a-3 (7h) waits; then a-4 (6h), a-5 (5h); a-6 has no run.
    expect(rowOrder(tester), ['a-1', 'a-2', 'a-3', 'a-4', 'a-5', 'a-6']);
    // The station names once, over the lines.
    for (final s in productionStations) {
      expect(byKey('station-${s.stage}'), findsOneWidget);
    }
  });

  testWidgets('D7 each line: one marker at its station, title and icon left, state and time right',
      (tester) async {
    await pumpTab(tester, floor());
    for (final (id, stage) in [
      ('a-1', 'build'), ('a-2', 'build'), ('a-3', 'layouts'), ('a-4', 'deliver'), ('a-5', 'checks'),
    ]) {
      expect(find.descendant(of: byKey('production-row-$id'), matching: byKey('marker-$id')),
          findsOneWidget, reason: id);
      expect((cx(tester, 'marker-$id') - cx(tester, 'station-$stage')).abs(), lessThan(1), reason: id);
    }
    expect(byKey('marker-a-6'), findsNothing, reason: 'no run, no marker');
    final row = byKey('production-row-a-1');
    final title = find.descendant(of: row, matching: find.text('Speedometer'));
    expect(title, findsOneWidget);
    expect(tester.getCenter(title).dx, lessThan(cx(tester, 'station-intake')));
    final thumb = find.descendant(of: row, matching: find.byType(AppThumb));
    expect(thumb, findsOneWidget, reason: 'the app\'s icon');
    expect(tester.getCenter(thumb).dx, lessThan(tester.getCenter(title).dx));
    final time = find.descendant(of: row, matching: find.text(shortDate(at(9))));
    expect(time, findsOneWidget);
    expect(tester.getCenter(time).dx, greaterThan(cx(tester, 'station-deliver')));
    expect(find.descendant(of: byKey('production-row-a-3'), matching: find.text('Waiting for you')),
        findsOneWidget);
    expect(find.descendant(of: byKey('production-row-a-5'), matching: find.text('Stopped')), findsOneWidget);
    // The waiting run carries its pause mark here too.
    expect(byKey('marker-pause-a-3'), findsOneWidget);
  });

  testWidgets('D7 finished lines are greyed; delivered at the end, stopped with a red mark', (tester) async {
    await pumpTab(tester, floor());
    double opacity(String id) => tester
        .widget<Opacity>(find.descendant(of: byKey('production-row-$id'), matching: byKey('line-$id')))
        .opacity;
    expect(opacity('a-1'), 1);
    expect(opacity('a-3'), 1);
    expect(opacity('a-4'), lessThan(1));
    expect(opacity('a-5'), lessThan(1));
    expect(byKey('stopped-mark-a-5'), findsOneWidget);
    expect((cx(tester, 'stopped-mark-a-5') - cx(tester, 'station-checks')).abs(), lessThan(24));
    expect(byKey('delivered-mark-a-4'), findsOneWidget);
    expect(byKey('stopped-mark-a-4'), findsNothing);
  });

  testWidgets('D7 tapping a line opens its app', (tester) async {
    final fake = floor();
    fake.appViews['a-4'] = appView('a-4', title: 'Weather');
    await pumpTab(tester, fake);
    await tester.tap(byKey('production-row-a-4'));
    await tester.pumpAndSettle();
    expect(find.byType(AppViewScreen), findsOneWidget);
    expect(fake.appCalls, contains('a-4'));
  });

  testWidgets('D7 an app_changed or run event reloads; other events do not', (tester) async {
    final fake = floor();
    await pumpTab(tester, fake);
    final before = fake.appsCalls;
    fake.eventsController.add(EngineEvent(seq: 1, runId: 'r-1', type: 'model_call', at: at(10)));
    await tester.pump(const Duration(seconds: 1));
    expect(fake.appsCalls, before);

    fake.runList = [
      ...fake.runList.where((r) => r.runId != 'r-1'),
      summary('r-1', status: 'running', stage: 'review', appId: 'a-1', createdAt: at(9)),
    ];
    fake.eventsController.add(EngineEvent(seq: 2, runId: 'r-1', type: 'stage_started', at: at(10)));
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(fake.appsCalls, before + 1);
    expect((cx(tester, 'marker-a-1') - cx(tester, 'station-review')).abs(), lessThan(1));

    fake.eventsController.add(EngineEvent(seq: 3, runId: 'apps', type: 'app_changed', at: at(10)));
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(fake.appsCalls, before + 2);
  });

  testWidgets('D7 no apps: says so', (tester) async {
    await pumpTab(tester, FakeEngineClient());
    expect(find.text('No apps yet.'), findsOneWidget);
  });
}
