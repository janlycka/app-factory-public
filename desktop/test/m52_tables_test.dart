// M52 (docs/milestones/M52.criteria.md, Jan, 13 December). A1, A2: Apps as Runs' window
// (M48): the glass pane (search, legend, trust) and the white sheet one window right under
// the title bar; in the sheet the apps as the Dashboard's Recent apps cards. R1, R2: the
// Rulebook the same, its rules a sortable table with Status and Scope among its columns.
// U1: New idea, Production and Settings start right under the title bar. U2: Settings'
// sheet has no "Settings" heading. Measured as in the app: 1854 × 1168, the Linux platform,
// AppTheme.light, the whole shell.
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/engine/engine_client.dart' show SearchResult;
import 'package:app_factory_desktop/ui/app_view.dart' show AppViewScreen;
import 'package:app_factory_desktop/ui/apps_screen.dart' show AppCard;
import 'package:app_factory_desktop/ui/card_grid.dart' show GlassCard;
import 'package:app_factory_desktop/ui/dashboard_screen.dart' show pearlRow;
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/ribbon.dart' show FactoryScaffold;
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/rule_cards.dart' show RuleGlassCard;
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm48_runs_test.dart' show expectOneWindow;

const jan = Size(1854, 1168);

Map<String, dynamic> card(int applied) => {
      'source': {'from': 'demo'},
      'applied_apps': applied,
      'overridden_apps': 0,
      'not_recorded_apps': 0,
    };

FakeEngineClient everything() => FakeEngineClient()
  ..appList = [
    appSummary('a-0', title: 'Speedometer', runs: 3, updatedAt: DateTime.utc(2026, 12, 13, 12)),
    appSummary('a-1', title: 'Kitchen timer', state: 'building', updatedAt: DateTime.utc(2026, 12, 13, 11)),
    appSummary('a-2', title: 'Notes', state: 'stopped', runs: 2, updatedAt: DateTime.utc(2026, 12, 13, 10)),
    appSummary('a-3',
        title: 'Plates',
        state: 'building',
        updatedAt: DateTime.utc(2026, 12, 13, 9),
        outstanding: [item('approve_spec', appId: 'a-3', runId: 'r-3')]),
  ]
  ..ruleList = [
    makeRule('demo-001', principle: 'Say what the page is for.', scope: 'wording', status: 'approved', card: card(3)),
    makeRule('demo-002', principle: 'Buttons say what they do.', scope: 'layout', status: 'proposed', card: card(0)),
    makeRule('demo-003', principle: 'Pin the versions you use.', scope: 'stack', status: 'retired', card: card(1)),
    makeRule('hand-004', principle: 'An empty list says why.', scope: null, status: 'approved', from: 'hand'),
  ];

Future<void> pumpAt(WidgetTester tester, FakeEngineClient fake, String tab) async {
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
  tester.view.physicalSize = jan;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake)),
  ));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(Key(tab)));
  await tester.pumpAndSettle();
}

Rect titleBar(WidgetTester tester) => tester.getRect(find.byType(FactoryTitleBar));

/// The rule ids in the table, top to bottom.
List<String> ruleOrder(WidgetTester tester) {
  final rows = [
    for (final e in find.byWidgetPredicate((w) => w is InkWell && '${w.key}'.startsWith("[<'rule-")).evaluate())
      ((e.widget.key! as ValueKey<String>).value.substring(5), tester.getRect(find.byWidget(e.widget)).top),
  ]..sort((a, b) => a.$2.compareTo(b.$2));
  return [for (final r in rows) r.$1];
}

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

void main() {
  setUp(resetSeq);
  final sheet = find.byKey(const Key('page-sheet'));

  group('Apps', () {
    final pane = find.byKey(const Key('control-panel'));

    testWidgets('A1 one window right under the title bar', (tester) async {
      await pumpAt(tester, everything(), 'nav-apps');
      expectOneWindow(tester, pane, sheet);
      expect(tester.getRect(find.byType(GlassWindow)).top, titleBar(tester).bottom);
      final main = tester.getRect(find.byKey(const Key('main-view')));
      final window = tester.getRect(find.byType(GlassWindow));
      expect(window.left - main.left, PageSheet.margin);
      expect(main.right - window.right, PageSheet.margin);
      expect(main.bottom - window.bottom, PageSheet.margin);
      expect(tester.takeException(), isNull);
    });

    testWidgets('A2 the apps as Recent apps cards in the white sheet, as many per row as fit', (tester) async {
      await pumpAt(tester, everything(), 'nav-apps');
      for (final id in ['a-0', 'a-1', 'a-2', 'a-3']) {
        final c = find.byKey(Key('app-$id'));
        expect(find.descendant(of: sheet, matching: c), findsOneWidget, reason: id);
        expect(tester.widget(c), isA<AppCard>());
        expect(find.descendant(of: c, matching: find.byKey(Key('app-tile-$id'))), findsOneWidget, reason: 'a ListTile');
        expect(find.descendant(of: c, matching: find.byType(PearlCard)), findsOneWidget, reason: 'the pearl card');
        expect(find.descendant(of: c, matching: find.byIcon(Icons.chevron_right)), findsOneWidget);
        expect(find.descendant(of: c, matching: find.byKey(Key('app-dot-$id'))), findsOneWidget);
      }
      expect(find.text('Speedometer'), findsOneWidget);
      expect(find.text('delivered   ·   3 runs'), findsOneWidget);
      expect(find.text('building   ·   1 run   ·   1 thing to do'), findsOneWidget);
      expect(find.byType(GlassCard), findsNothing, reason: 'no tinted glass cards');
      // The list: one card per row, the sheet's width.
      final grid = tester.getRect(find.byKey(const Key('apps-grid')));
      expect(tester.getRect(find.byKey(const Key('app-a-0'))).width, grid.width);
      // Jan: the grid switch stays, in the pane: several per row at Jan's size, all of one size.
      expect(find.descendant(of: pane, matching: find.byKey(const Key('apps-layout'))), findsOneWidget);
      await tester.tap(find.byKey(const Key('layout-grid')));
      await tester.pumpAndSettle();
      final r0 = tester.getRect(find.byKey(const Key('app-a-0')));
      final r1 = tester.getRect(find.byKey(const Key('app-a-1')));
      expect(r1.top, r0.top, reason: 'side by side');
      expect(r1.size, r0.size);
      // The pane holds the search, the legend and the trust table.
      for (final k in ['search', 'legend']) {
        expect(find.descendant(of: pane, matching: find.byKey(Key(k))), findsOneWidget, reason: k);
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('A2 the same row widget as the Dashboard: pearlRow', (tester) async {
      // The look comes from dashboard_screen.dart's pearlRow, not a copy.
      expect(pearlRow(const SizedBox()), isA<Padding>());
      await pumpAt(tester, everything(), 'nav-apps');
      final pad = find.ancestor(of: find.byType(PearlCard).first, matching: find.byType(Padding)).first;
      expect(tester.widget<Padding>(pad).padding, const EdgeInsets.only(bottom: 12));
    });

    testWidgets('A2 a click opens the app', (tester) async {
      await pumpAt(tester, everything(), 'nav-apps');
      await tapKey(tester, 'app-a-2');
      expect(find.byType(AppViewScreen), findsOneWidget);
    });

    testWidgets('A2 the search narrows the cards; no match says so in the sheet', (tester) async {
      final fake = everything()..searchAppsResult = const SearchResult('keyword', ['a-2']);
      await pumpAt(tester, fake, 'nav-apps');
      await tester.enterText(find.byKey(const Key('search')), 'notes');
      await tester.pumpAndSettle(const Duration(milliseconds: 400));
      expect(find.byKey(const Key('app-a-2')), findsOneWidget);
      expect(find.byKey(const Key('app-a-0')), findsNothing);
      fake.searchAppsResult = const SearchResult('keyword', <String>[]);
      await tester.enterText(find.byKey(const Key('search')), 'zebra');
      await tester.pumpAndSettle(const Duration(milliseconds: 400));
      expect(find.descendant(of: sheet, matching: find.byKey(const Key('no-match'))), findsOneWidget);
    });

    testWidgets('A2 the empty state sits in the sheet', (tester) async {
      await pumpAt(tester, FakeEngineClient(), 'nav-apps');
      expect(find.descendant(of: sheet, matching: find.byKey(const Key('no-apps'))), findsOneWidget);
    });
  });

  group('Rulebook', () {
    final pane = find.byKey(const Key('rules-panel'));
    Finder inPane(String k) => find.descendant(of: pane, matching: find.byKey(Key(k)));

    testWidgets('R1 one window right under the title bar; the pane holds the search, the filters, New rule',
        (tester) async {
      await pumpAt(tester, everything(), 'nav-rulebook');
      expectOneWindow(tester, pane, sheet);
      expect(tester.getRect(find.byType(GlassWindow)).top, titleBar(tester).bottom);
      for (final k in ['search', 'filter-scope', 'filter-status', 'new-rule']) {
        expect(inPane(k), findsOneWidget, reason: k);
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('R2 a table, no cards: one row per rule with its columns', (tester) async {
      await pumpAt(tester, everything(), 'nav-rulebook');
      expect(find.byType(RuleGlassCard), findsNothing);
      for (final h in ['Rule', 'Status', 'Scope', 'Group', 'Source', 'Checked from', 'Uses']) {
        expect(find.descendant(of: find.byKey(const Key('rules-headings')), matching: find.text(h)), findsOneWidget,
            reason: h);
      }
      expect(find.descendant(of: sheet, matching: find.byKey(const Key('rule-demo-001'))), findsOneWidget);
      String text(String k) => tester.widget<Text>(find.byKey(Key(k))).data!;
      expect(text('rule-principle-demo-001'), 'Say what the page is for.');
      expect(text('rule-status-demo-001'), 'approved');
      expect(text('rule-scope-demo-001'), 'wording');
      expect(text('rule-scope-hand-004'), 'no scope yet');
      expect(text('rule-group-demo-003'), 'House');
      expect(text('rule-source-demo-001'), 'From run r-1, 04.12.26');
      expect(text('rule-checked-demo-001'), 'the code');
      expect(text('rule-uses-demo-001'), '3 apps');
      expect(text('rule-uses-demo-003'), '1 app');
      expect(text('rule-uses-hand-004'), '–');
      // Every row as tall, on one line.
      final h = tester.getSize(find.byKey(const Key('rule-demo-001'))).height;
      expect(tester.getSize(find.byKey(const Key('rule-hand-004'))).height, h);
      expect(tester.takeException(), isNull);
    });

    testWidgets('R2 at first by Scope in the scopes\' order, "no scope yet" last; a heading sorts, again reverses',
        (tester) async {
      await pumpAt(tester, everything(), 'nav-rulebook');
      expect(ruleOrder(tester).last, 'hand-004');
      expect(find.byKey(const Key('rules-sort-arrow-up')), findsOneWidget);
      await tapKey(tester, 'rules-sort-rule');
      expect(ruleOrder(tester), ['hand-004', 'demo-002', 'demo-003', 'demo-001']);
      expect(find.descendant(of: find.byKey(const Key('rules-sort-rule')), matching: find.byKey(const Key('rules-sort-arrow-up'))),
          findsOneWidget);
      await tapKey(tester, 'rules-sort-rule');
      expect(ruleOrder(tester), ['demo-001', 'demo-003', 'demo-002', 'hand-004']);
      expect(find.byKey(const Key('rules-sort-arrow-down')), findsOneWidget);
      await tapKey(tester, 'rules-sort-status');
      expect(ruleOrder(tester).take(2).toSet(), {'demo-001', 'hand-004'});
      expect(ruleOrder(tester).last, 'demo-003');
      await tapKey(tester, 'rules-sort-uses');
      expect(ruleOrder(tester), ['demo-001', 'demo-003', 'demo-002', 'hand-004'], reason: 'most uses first');
    });

    testWidgets('R2 a click on a row opens the rule', (tester) async {
      await pumpAt(tester, everything(), 'nav-rulebook');
      await tapKey(tester, 'rule-demo-002');
      expect(find.byKey(const Key('rule-dialog')), findsOneWidget);
    });

    testWidgets('R2 the filters and the search narrow the rows', (tester) async {
      final fake = everything();
      await pumpAt(tester, fake, 'nav-rulebook');
      await tapKey(tester, 'filter-status');
      await tester.tap(find.text('approved').last);
      await tester.pumpAndSettle();
      expect(ruleOrder(tester).toSet(), {'demo-001', 'hand-004'});
      await tapKey(tester, 'filter-scope');
      await tester.tap(find.text('wording').last);
      await tester.pumpAndSettle();
      expect(ruleOrder(tester), ['demo-001']);
      await tapKey(tester, 'filter-scope');
      await tester.tap(find.text('every scope').last);
      await tester.pumpAndSettle();
      fake.searchRulesResult = const SearchResult('keyword', ['hand-004']);
      await tester.enterText(find.byKey(const Key('search')), 'empty');
      await tester.pumpAndSettle(const Duration(milliseconds: 400));
      expect(ruleOrder(tester), ['hand-004']);
      fake.searchRulesResult = const SearchResult('keyword', <String>[]);
      await tester.enterText(find.byKey(const Key('search')), 'zebra');
      await tester.pumpAndSettle(const Duration(milliseconds: 400));
      expect(find.descendant(of: sheet, matching: find.byKey(const Key('no-match'))), findsOneWidget);
    });
  });

  group('U1 New idea, Production and Settings right under the title bar', () {
    for (final (tab, key) in [
      ('nav-new-idea', null),
      ('nav-production', null),
      ('nav-settings', 'settings-sheet'),
    ]) {
      testWidgets(tab, (tester) async {
        await pumpAt(tester, everything(), tab);
        final content = find.byType(FactoryScaffold).last;
        final first = key != null
            ? find.byKey(Key(key))
            : find.descendant(of: content, matching: find.byType(MilkyPanel)).first;
        expect(tester.getRect(first).top, titleBar(tester).bottom, reason: '0 px');
        expect(tester.takeException(), isNull);
      });
    }
  });

  testWidgets('U2 the Settings sheet has no "Settings" heading', (tester) async {
    await pumpAt(tester, everything(), 'nav-settings');
    final sheetBox = find.byKey(const Key('settings-sheet'));
    expect(find.descendant(of: sheetBox, matching: find.byType(DocumentTitle)), findsNothing);
    expect(find.descendant(of: sheetBox, matching: find.text('Settings')), findsNothing);
    // The sections keep their headings (M63: on the Model drawer's page).
    await tester.tap(find.byKey(const Key('settings-drawer-model')));
    await tester.pumpAndSettle();
    expect(find.descendant(of: sheetBox, matching: find.text('Settings')), findsNothing);
    expect(find.descendant(of: sheetBox, matching: find.byType(DocumentHeading)), findsWidgets);
  });
}
