// M57 (docs/milestones/M57.criteria.md, Jan, 14 December). V1: the Apps pane's switch is
// the house pill with List, Grid and Table. V2: List, one card per row, the icon as the
// 48 px squircle. V3: Grid, an iPhone-like home screen: 96 px squircle icons with the
// title under each, no card. V4: Table, a sortable table with App, Status, Runs, Last
// run, Cost, Platform, Created. I1: the navy behind the icons comes from the engine's
// icon prompt (engine/tests/test_m57_icon_navy.py); here, the table's columns from the
// engine's new fields. Measured as in the app: 1854 × 1168, Linux, AppTheme.light.
import 'dart:io';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_thumb.dart';
import 'package:app_factory_desktop/ui/app_view.dart' show AppViewScreen;
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/glass.dart' show PearlCard;
import 'package:app_factory_desktop/ui/segmented_pill.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show tinyPng;
import 'm52_tables_test.dart' show pumpAt, tapKey;

FakeEngineClient apps() => FakeEngineClient()
  ..icons['r-icon'] = tinyPng
  ..appViews['a-0'] = appView('a-0', title: 'Speedometer')
  ..appViews['a-1'] = appView('a-1', title: 'Kitchen timer', state: 'building')
  ..appViews['a-2'] = appView('a-2', title: 'Notes', state: 'stopped')
  ..appList = [
    appSummary(
      'a-0',
      title: 'Speedometer',
      runs: 3,
      cost: 0.40,
      iconRun: 'r-icon',
      updatedAt: DateTime.utc(2026, 12, 13, 12),
      createdAt: DateTime.utc(2026, 12, 1, 9),
      lastRunAt: DateTime.utc(2026, 12, 13, 11),
      target: 'flutter-android',
    ),
    appSummary(
      'a-1',
      title: 'Kitchen timer',
      state: 'building',
      cost: 0.05,
      updatedAt: DateTime.utc(2026, 12, 13, 11),
      createdAt: DateTime.utc(2026, 12, 10, 9),
      lastRunAt: DateTime.utc(2026, 12, 13, 10),
      target: 'web-small',
    ),
    appSummary(
      'a-2',
      title: 'Notes',
      state: 'stopped',
      runs: 2,
      cost: null,
      unknown: 1,
      updatedAt: DateTime.utc(2026, 12, 13, 10),
      createdAt: DateTime.utc(2026, 12, 5, 9),
      lastRunAt: DateTime.utc(2026, 12, 12, 10),
    ),
  ];

const ids = ['a-0', 'a-1', 'a-2'];
final sheet = find.byKey(const Key('page-sheet'));
final pane = find.byKey(const Key('control-panel'));

/// The app ids in the table, top to bottom.
List<String> tableOrder(WidgetTester tester) {
  final rows = [for (final id in ids) (id, tester.getRect(find.byKey(Key('app-$id'))).top)]
    ..sort((a, b) => a.$2.compareTo(b.$2));
  return [for (final r in rows) r.$1];
}

void expectOpenedApp(WidgetTester tester, String id, String title) {
  expect(tester.widget<AppViewScreen>(find.byType(AppViewScreen)).appId, id);
  expect(tester.widget<Text>(find.byKey(const Key('app-title'))).data, title);
}

void main() {
  setUp(resetSeq);

  testWidgets('V1 the switch is the house pill on the glass: List, Grid, Table', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    final pill = find.byKey(const Key('apps-layout'));
    expect(find.descendant(of: pane, matching: pill), findsOneWidget);
    final w = tester.widget<SegmentedPill<AppsLayout>>(pill);
    expect(w.onGlass, isTrue);
    expect([for (final s in w.segments) s.label], ['List', 'Grid', 'Table']);
    expect(w.selected, AppsLayout.list);
    expect(find.byType(SegmentedButton<AppsLayout>), findsNothing, reason: 'the old switch is gone');
    for (final (key, layout) in [
      ('layout-grid', AppsLayout.grid),
      ('layout-table', AppsLayout.table),
      ('layout-list', AppsLayout.list),
    ]) {
      await tapKey(tester, key);
      expect(tester.widget<SegmentedPill<AppsLayout>>(pill).selected, layout, reason: key);
    }
    expect(tester.takeException(), isNull);
  });

  test('V1 the choice is kept: Table comes back as Table', () {
    final dir = Directory.systemTemp.createTempSync('m57-apps');
    addTearDown(() => dir.deleteSync(recursive: true));
    final preferences = ViewPreferences('${dir.path}/desktop.json');
    preferences.writeAppsLayout(AppsLayout.table);
    expect(preferences.readAppsLayout(), AppsLayout.table);
    preferences.writeAppsLayout(AppsLayout.grid);
    expect(preferences.readAppsLayout(), AppsLayout.grid);
  });

  testWidgets('V2 List: one card per row, the full width, the icon a 48 px squircle', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    final grid = tester.getRect(find.byKey(const Key('apps-grid')));
    double? lastTop;
    for (final id in ids) {
      final c = find.byKey(Key('app-$id'));
      expect(tester.widget(c), isA<AppCard>());
      expect(find.descendant(of: c, matching: find.byType(PearlCard)), findsOneWidget);
      final r = tester.getRect(c);
      expect(r.width, grid.width, reason: 'one per row');
      if (lastTop != null) expect(r.top, greaterThan(lastTop));
      lastTop = r.top;
    }
    final thumb = tester.widget<AppThumb>(
      find.descendant(of: find.byKey(const Key('app-a-0')), matching: find.byType(AppThumb)),
    );
    expect(thumb.size, 48);
    expect(
      find.descendant(of: find.byKey(const Key('app-a-0')), matching: find.byKey(const Key('app-icon'))),
      findsOneWidget,
      reason: 'the drawn icon in its squircle',
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('List opens the tapped app with its loaded title', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    await tapKey(tester, 'app-a-2');
    expectOpenedApp(tester, 'a-2', 'Notes');
  });

  testWidgets('V3 Grid: 96 px squircles with the title under each, side by side, no card', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    await tapKey(tester, 'layout-grid');
    final tops = <double>{};
    for (final id in ids) {
      final tile = find.byKey(Key('app-$id'));
      expect(
        find.descendant(of: sheet, matching: tile),
        findsOneWidget,
        reason: id,
      );
      expect(tester.widget(tile), isA<AppTile>());
      expect(
        find.descendant(of: tile, matching: find.byType(PearlCard)),
        findsNothing,
        reason: 'no card',
      );
      expect(
        find.descendant(of: tile, matching: find.byType(Card)),
        findsNothing,
        reason: 'no card',
      );
      final thumb = find.descendant(of: tile, matching: find.byType(AppThumb));
      expect(tester.widget<AppThumb>(thumb).size, appTileIcon);
      expect(tester.getSize(thumb), const Size(96, 96));
      final title = tester.getRect(find.byKey(Key('app-title-$id')));
      expect(title.top, greaterThanOrEqualTo(tester.getRect(thumb).bottom), reason: 'the title under the icon');
      tops.add(tester.getRect(tile).top);
    }
    expect(tops, hasLength(1), reason: 'one row: side by side, as on a phone');
    // The drawn icon is clipped to a squircle.
    final icon = find.descendant(of: find.byKey(const Key('app-a-0')), matching: find.byKey(const Key('app-icon')));
    expect(tester.widget(icon), isA<ClipRSuperellipse>());
    expect(find.descendant(of: icon, matching: find.byType(Image)), findsOneWidget);
    await tapKey(tester, 'app-a-1');
    expectOpenedApp(tester, 'a-1', 'Kitchen timer');
    expect(tester.takeException(), isNull);
  });

  testWidgets('V4 Table: the columns, one row per app with its values', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    await tapKey(tester, 'layout-table');
    expect(find.descendant(of: sheet, matching: find.byKey(const Key('apps-table'))), findsOneWidget);
    for (final h in ['App', 'Status', 'Runs', 'Last run', 'Cost', 'Platform', 'Created']) {
      expect(
        find.descendant(of: find.byKey(const Key('apps-headings')), matching: find.text(h)),
        findsOneWidget,
        reason: h,
      );
    }
    String text(String k) => tester.widget<Text>(find.byKey(Key(k))).data!;
    expect(text('apps-cell-title-a-0'), 'Speedometer');
    expect(text('apps-cell-status-a-1'), 'building');
    expect(text('apps-cell-runs-a-0'), '3');
    expect(text('apps-cell-cost-a-2'), contains('unknown'));
    expect(text('apps-cell-platform-a-0'), 'Phone app (Android, Flutter)');
    expect(text('apps-cell-platform-a-1'), 'Web app');
    expect(text('apps-cell-platform-a-2'), 'not recorded');
    expect(text('apps-cell-created-a-0'), startsWith('01.12.26'));
    expect(text('apps-cell-last-a-0'), startsWith('13.12.26'));
    expect(
      find.descendant(of: find.byKey(const Key('app-a-0')), matching: find.byType(AppThumb)),
      findsOneWidget,
      reason: 'App: the icon and the name',
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('V4 Table: a heading sorts, a second click reverses; a row opens the app', (tester) async {
    await pumpAt(tester, apps(), 'nav-apps');
    await tapKey(tester, 'layout-table');
    expect(tableOrder(tester), ['a-0', 'a-1', 'a-2'], reason: 'last run, newest first');
    expect(find.byKey(const Key('apps-sort-arrow-down')), findsOneWidget);
    await tapKey(tester, 'apps-sort-app');
    expect(tableOrder(tester), ['a-1', 'a-2', 'a-0'], reason: 'A to Z');
    await tapKey(tester, 'apps-sort-app');
    expect(tableOrder(tester), ['a-0', 'a-2', 'a-1']);
    await tapKey(tester, 'apps-sort-created');
    expect(tableOrder(tester), ['a-1', 'a-2', 'a-0'], reason: 'newest first');
    await tapKey(tester, 'apps-sort-cost');
    expect(tableOrder(tester).first, 'a-2', reason: 'an unknown cost counts as the largest');
    await tapKey(tester, 'apps-sort-runs');
    expect(tableOrder(tester).first, 'a-0');
    await tapKey(tester, 'app-a-1');
    expectOpenedApp(tester, 'a-1', 'Kitchen timer');
    expect(tester.takeException(), isNull);
  });

  test('V4 /apps carries created_at, last_run_at and target; older engines leave them null', () {
    final a = AppSummary.fromJson({
      'app_id': 'a-1',
      'title': 'T',
      'state': 'delivered',
      'runs': 1,
      'updated_at': '2026-12-13T10:00:00+00:00',
      'created_at': '2026-12-01T09:00:00+00:00',
      'last_run_at': '2026-12-12T09:00:00+00:00',
      'target': 'web-small',
    });
    expect(a.createdAt, DateTime.utc(2026, 12, 1, 9));
    expect(a.lastRunAt, DateTime.utc(2026, 12, 12, 9));
    expect(a.target, 'web-small');
    final old = AppSummary.fromJson({
      'app_id': 'a-1',
      'title': 'T',
      'state': 'delivered',
      'runs': 0,
      'updated_at': '2026-12-13T10:00:00+00:00',
    });
    expect((old.createdAt, old.lastRunAt, old.target), (null, null, null));
  });
}
