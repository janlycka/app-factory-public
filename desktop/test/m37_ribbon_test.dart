// M37 S1 (docs/milestones/M37.criteria.md): the ribbon is retired on every top-level tab
// (Settings too, Jan's addition): no bar, no page title. The server state is a cloud icon
// alone, its words in its tooltip; the cloud, Refresh and the bell float at the top right,
// spaced evenly, in a small glass cluster (on the Dashboard inside the top of its glass
// sidebar). A page's own controls (the Rulebook's filters) sit in its content. Pages
// opened on top keep a back arrow and their title at the top left of their content. Every
// key the ribbon's buttons had stays.
// M42 H4 (docs/milestones/M42.criteria.md): the cloud, Refresh and the bell left the glass
// cluster and the Dashboard sidebar's top for the app's title bar ([FactoryTitleBar]);
// the checks below follow them there.
import 'package:app_factory_desktop/ui/help.dart' show HelpTip;
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/scripted_banner.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'm26_ribbon_test.dart' show push, pumpFullShell;
import 'm27_shell_test.dart' show fakeWithEverything;

final cluster = find.byKey(const Key('title-bar-actions'));
final titleBar = find.byKey(const Key('title-bar'));
final mainView = find.byKey(const Key('main-view'));
Finder inCluster(String key) => find.descendant(of: cluster, matching: find.byKey(Key(key)));

/// The cloud, Refresh and the bell sit in the title bar at the right, left of the window
/// buttons, with equal gaps between them (M42; M37 S1: a glass cluster in the main view).
void expectCluster(WidgetTester tester, String page) {
  expect(find.byKey(const Key('ribbon')), findsNothing, reason: '$page: no ribbon bar');
  expect(find.byKey(const Key('shell-cluster')), findsNothing, reason: '$page: no in-page cluster');
  expect(cluster, findsOneWidget, reason: page);
  expect(find.descendant(of: titleBar, matching: cluster), findsOneWidget, reason: page);
  // M49 C1: the cloud is Refresh; the cloud, the bell and the page's (i) if any.
  expect(find.descendant(of: inCluster('mode-chip'), matching: find.byKey(const Key('ribbon-refresh'))), findsOneWidget);
  final items = [
    for (final k in ['mode-chip', 'bell']) tester.getRect(inCluster(k)),
    for (final tip in tester.widgetList<HelpTip>(find.descendant(of: titleBar, matching: find.byType(HelpTip))).take(1))
      tester.getRect(find.byWidget(tip)),
  ];
  final bar = tester.getRect(titleBar);
  final box = tester.getRect(cluster);
  expect(box.right, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('window-minimize'))).left),
      reason: '$page: left of the window buttons');
  expect(box.left, greaterThan(bar.center.dx), reason: '$page: at the right');
  expect(box.top, greaterThanOrEqualTo(bar.top), reason: '$page: in the bar');
  expect(box.bottom, lessThanOrEqualTo(bar.bottom), reason: '$page: in the bar');
  final gaps = [for (var i = 1; i < items.length; i++) items[i].center.dx - items[i - 1].center.dx];
  for (final g in gaps) {
    expect(g, closeTo(gaps.first, 0.5), reason: '$page: spaced evenly');
  }
  for (final r in items) {
    expect(r.center.dy, closeTo(box.center.dy, 1), reason: '$page: in one line');
  }
}

/// A page opened on top: the back arrow at the content's top left, the title right of it.
/// M48 V2: an opened run's arrow sits at the top left of its glass pane ([within]).
void expectBackAndTitle(WidgetTester tester, Key titleKey, {Finder? within, Finder? subtitle}) {
  final view = tester.getRect(within ?? mainView);
  final back = tester.getRect(find.byKey(const Key('ribbon-back')));
  expect(back.left - view.left, lessThan(32));
  expect(back.top - view.top, lessThan(40));
  final title = tester.getRect(find.byKey(titleKey));
  expect(title.left, greaterThan(back.right));
  // M62 H1: the arrow is centred beside the run's two-line header, with the id under the title.
  final subtitleBox = subtitle == null ? null : tester.getRect(subtitle);
  if (subtitleBox != null) expect(subtitleBox.top, greaterThanOrEqualTo(title.bottom));
  final header = subtitleBox == null ? title : title.expandToInclude(subtitleBox);
  expect(header.center.dy, closeTo(back.center.dy, 4));
}

void main() {
  group('S1 top-level tabs', () {
    for (final (key, name) in [
      ('nav-production', 'Production'),
      ('nav-new-idea', 'New idea'),
      ('nav-apps', 'Apps'),
      ('nav-runs', 'Runs'),
      ('nav-inbox', 'To-dos'),
      ('nav-rulebook', 'Rulebook'),
      ('nav-settings', 'Settings'),
    ]) {
      testWidgets('$name: no ribbon, no title, the buttons in the title bar', (tester) async {
        await pumpFullShell(tester, fakeWithEverything());
        await tapKey(tester, key);
        expectCluster(tester, name);
        expect(find.byKey(const Key('ribbon-title')), findsNothing, reason: 'the rail names the tab');
        expect(find.byKey(const Key('ribbon-back')), findsNothing);
        // M45 (Jan): the rail runs to the window's top beside the title bar.
        expect(tester.getRect(find.byKey(const Key('rail'))).top, 0);
        expect(tester.getRect(titleBar).left, tester.getRect(find.byKey(const Key('rail'))).right);
      });
    }

    testWidgets('the Dashboard: the actions in the title bar, none in the glass sidebar (M42)', (tester) async {
      await pumpShell(tester, fakeWithEverything(), size: const Size(1920, 1200));
      final sidebar = find.byKey(const Key('dashboard-sidebar'));
      expect(sidebar, findsOneWidget);
      expect(find.byKey(const Key('sidebar-top-actions')), findsNothing);
      for (final k in ['mode-chip', 'ribbon-refresh', 'bell']) {
        expect(find.descendant(of: sidebar, matching: find.byKey(Key(k))), findsNothing, reason: k);
      }
      expectCluster(tester, 'Dashboard');
    });

    testWidgets('Refresh reloads the page and the bell; the bell opens its panel', (tester) async {
      final fake = fakeWithEverything();
      await pumpShell(tester, fake);
      await tapKey(tester, 'nav-apps');
      final apps = fake.appsCalls;
      final outstanding = fake.outstandingCalls;
      await tester.tap(inCluster('ribbon-refresh'));
      await tester.pumpAndSettle();
      expect(fake.appsCalls, greaterThan(apps));
      expect(fake.outstandingCalls, greaterThan(outstanding));
      await tester.tap(inCluster('bell'));
      await tester.pumpAndSettle();
      final panel = find.byKey(const Key('bell-panel'));
      expect(panel, findsOneWidget);
      expect(tester.getRect(panel).top, greaterThanOrEqualTo(tester.getRect(cluster).bottom));
    });

    testWidgets("the Rulebook's filters sit in its content, left of the cluster", (tester) async {
      await pumpShell(tester, fakeWithEverything());
      await tapKey(tester, 'nav-rulebook');
      for (final k in ['filter-scope', 'filter-status']) {
        final f = find.byKey(Key(k));
        expect(find.descendant(of: mainView, matching: f), findsOneWidget, reason: k);
        expect(tester.getRect(f).right, lessThan(tester.getRect(cluster).left), reason: k);
      }
    });
  });

  group('S1 the server state: a cloud icon alone', () {
    for (final (mode, words, key) in [
      ('scripted', 'Scripted — no model, no cost', 'mode-chip-scripted'),
      ('live', 'Live — OpenRouter', 'mode-chip-live'),
    ]) {
      testWidgets('$mode: the words in its tooltip only', (tester) async {
        await d7.pumpApp(tester, fakeWithEverything()..mode = mode);
        await tapKey(tester, 'nav-apps');
        expect(find.text(words), findsNothing, reason: 'no words on the page');
        expect(inCluster(key), findsOneWidget);
        expect(d7.modeChipText(words), findsOneWidget);
        expect(find.descendant(of: inCluster('mode-chip'), matching: find.byType(Icon)), findsOneWidget);
      });
    }

    testWidgets('scripted, live and no answer yet differ in icon or colour', (tester) async {
      final seen = <(IconData?, Color?)>{};
      for (final mode in ['scripted', 'live', null]) {
        // No mode: no answer from /info (here: no scope to give one).
        const chip = Scaffold(body: ModeChip());
        await tester.pumpWidget(MaterialApp(
          home: mode == null ? chip : EngineModeScope(client: FakeEngineClient(mode: mode), child: chip),
        ));
        await tester.pumpAndSettle();
        final icon = tester.widget<Icon>(find.descendant(of: find.byKey(const Key('mode-chip')), matching: find.byType(Icon)));
        seen.add((icon.icon, icon.color));
      }
      expect(seen, hasLength(3));
    });

    testWidgets('live on a local server says so in the tooltip', (tester) async {
      final fake = fakeWithEverything()
        ..mode = 'live'
        ..modelSettingsValue = localSettings();
      await d7.pumpApp(tester, fake);
      await tapKey(tester, 'nav-settings');
      expect(d7.modeChipText('Live — local server'), findsOneWidget);
    });
  });

  group('S1 pages opened on top: a back arrow and the title, top left', () {
    final screens = <(String, Key, Widget Function(FakeEngineClient))>[
      ('the run view', const Key('run-title'), (f) => RunViewScreen(client: f, runId: 'r1')),
      ('the app page', const Key('ribbon-title'), (f) => AppViewScreen(client: f, appId: 'a-1')),
      ('a rule page', const Key('ribbon-title'), (f) => RuleDetailScreen(client: f, ruleId: 'demo-001')),
    ];
    for (final (name, titleKey, build) in screens) {
      testWidgets(name, (tester) async {
        await pumpFullShell(tester, fakeWithEverything());
        await push(tester, build(fakeWithEverything()));
        // M48 V2: the run view's back arrow and title are at the top left of its glass pane;
        // M57 P1: the app page's too.
        expectBackAndTitle(tester, titleKey,
            subtitle: name == 'the run view' ? find.byKey(const Key('run-id')) : null,
            within: switch (name) {
              'the run view' => find.byKey(const Key('run-document')),
              'the app page' => find.byKey(const Key('app-pane')),
              _ => null,
            });
        expectCluster(tester, name);
        await tester.tap(find.byKey(const Key('ribbon-back')));
        await tester.pumpAndSettle();
        expect(find.byType(DashboardScreen), findsOneWidget);
        expect(find.byKey(const Key('ribbon-back')), findsNothing);
      });
    }

    // M63 T1: the setup checklist is in Settings' glass pane, no page on top of it: no back
    // arrow, Settings' own title bar.
    testWidgets('the setup checklist in Settings, no page on top', (tester) async {
      await pumpShell(tester, fakeWithEverything());
      await tapKey(tester, 'nav-settings');
      expectCluster(tester, 'Settings');
      expect(find.byKey(const Key('setup-pane')), findsOneWidget);
      expect(find.byType(SetupChecklistScreen), findsNothing);
      expect(find.byKey(const Key('ribbon-back')), findsNothing);
    });
  });

  group('R2 the rail glass edge traces the selected tab', () {
    /// The points along [path], every half pixel.
    List<Offset> points(Path path) => [
      for (final m in path.computeMetrics())
        for (var t = 0.0; t <= m.length; t += 0.5) m.getTangentForOffset(t)!.position,
    ];

    for (final (key, index) in [('nav-dashboard', 0), ('nav-apps', 3), ('nav-settings', 7)]) {
      testWidgets('tab $index selected', (tester) async {
        await pumpFullShell(tester, fakeWithEverything());
        await tapKey(tester, key);
        final paint = tester.widget<CustomPaint>(find.byKey(const Key('rail-edge')));
        final painter = paint.painter! as RailEdgePainter;
        expect(painter.selected, index);
        final railBox = tester.getRect(find.byKey(const Key('rail')));
        final tabBox = tester.getRect(find.byKey(Key('rail-tab-$index'))).shift(-railBox.topLeft);
        final path = RailEdgePainter.outline(railBox.size,
            selected: painter.selected, tabHeight: painter.tabHeight, inset: painter.inset, radius: painter.radius,
            lead: painter.lead);
        final r = FactoryRail.radius.x;
        // The bounds hug the tab: from its left side (the inset) to the rail's right edge,
        // from the curve above it to the curve below it.
        final b = path.getBounds();
        expect(b.left, closeTo(FactoryRail.inset - 0.5, 0.01));
        expect(b.right, lessThanOrEqualTo(railBox.width));
        expect(b.right, greaterThan(railBox.width - 1));
        // M41: glass above the first tab too, so its curve above it as for any other.
        expect(b.top, closeTo(tabBox.top - r, 0.6));
        expect(b.bottom, closeTo(tabBox.bottom + r, 0.6));
        // No line across the tab's opening on the right.
        final opening = [
          for (final p in points(path))
            if (p.dx > railBox.width - r && p.dy > tabBox.top + 0.5 && p.dy < tabBox.bottom - 0.5) p,
        ];
        expect(opening, isEmpty);
        // The tab's left side is traced from top to bottom corner.
        final left = [for (final p in points(path)) if ((p.dx - (FactoryRail.inset - 0.5)).abs() < 0.01) p.dy];
        expect(left.reduce((a, b) => a < b ? a : b), closeTo(tabBox.top + r, 0.6));
        expect(left.reduce((a, b) => a > b ? a : b), closeTo(tabBox.bottom - r, 0.6));
        // The glass's own edge: colour and width.
        expect(RailEdgePainter.edgePaint.color.toARGB32(), GlassColors.edge.toARGB32());
        expect(RailEdgePainter.edgePaint.strokeWidth, 1);
      });
    }
  });
}
