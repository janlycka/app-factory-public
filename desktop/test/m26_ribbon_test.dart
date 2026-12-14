// M37 S1 retired the ribbon; these tests now check what took its place (m37_ribbon_test).
// M26 U1/U2 (docs/milestones/M26.criteria.md, ADR-027 section 1): one ribbon on every
// screen, rail pages and pushed screens alike: "App Factory", the page's name, Refresh and
// the bell; no AppBar anywhere; a page's own controls in the ribbon; a back arrow on a
// pushed screen; the bell works there too.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'setup_checklist_test.dart' show setupBody;

/// M37 S1: the ribbon is retired; what it held is in the page's header (back arrow, title,
/// the page's controls) and, since M42, the title bar (the cloud, Refresh, the bell, the (i)).
// M48 V2: an opened run draws its back arrow and title at the top of its glass pane
// ('run-header') instead of the page header.
Finder inRibbon(Finder f) => find.descendant(
  of: find.byWidgetPredicate((w) =>
      w.key == const Key('page-header') || w.key == const Key('title-bar') || w.key == const Key('run-header') ||
      w.key == const Key('app-header')),
  matching: f,
);

/// No AppBar; Refresh and the bell in the title bar (M42; M37 S1 had them in the cluster or,
/// on the Dashboard, in its sidebar); a page opened on top shows its back arrow and [title] at
/// its top left, a top-level tab no title (the rail names it).
void expectOneRibbon(WidgetTester tester, String title, {required bool back}) {
  expect(find.byKey(const Key('ribbon')), findsNothing, reason: '$title: no ribbon');
  expect(find.byType(AppBar), findsNothing, reason: '$title: no bar');
  // M42 H2: "App Factory" once, in the title bar.
  expect(find.text('App Factory'), findsOneWidget, reason: title);
  expect(find.descendant(of: find.byKey(const Key('title-bar')), matching: find.text('App Factory')), findsOneWidget);
  expect(find.byKey(const Key('ribbon-refresh')), findsOneWidget, reason: title);
  expect(find.byKey(const Key('bell')), findsOneWidget, reason: title);
  expect(find.byKey(const Key('ribbon-back')), back ? findsOneWidget : findsNothing, reason: '$title: back arrow');
  if (back) {
    expect(tester.getRect(inRibbon(find.text(title))).left,
        greaterThan(tester.getRect(inRibbon(find.byKey(const Key('ribbon-back')))).right));
  } else {
    expect(find.byKey(const Key('ribbon-title')), findsNothing, reason: '$title: no title');
  }
  expect(tester.getRect(find.byKey(const Key('ribbon-refresh'))).right,
      lessThanOrEqualTo(tester.getRect(find.byKey(const Key('bell'))).left));
}

Future<void> push(WidgetTester tester, Widget screen) async {
  final context = tester.element(find.byType(DashboardScreen));
  pushInstantFrom(context, screen);
  await tester.pumpAndSettle();
}

void pushInstantFrom(BuildContext context, Widget screen) =>
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));

/// The shell in the full view (Runs in the rail, Details on a run), as the app has it.
Future<void> pumpFullShell(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) => ViewLevel(level: DesktopView.full, child: child!),
    home: HomeShell(client: fake),
  ));
  await tester.pumpAndSettle();
}

void main() {
  group('U1 rail pages', () {
    for (final (key, title) in [
      ('nav-dashboard', 'Dashboard'),
      ('nav-new-idea', 'New idea'),
      ('nav-apps', 'Apps'),
      ('nav-runs', 'Runs'),
      ('nav-inbox', 'To-dos'), // M36 T1
      ('nav-rulebook', 'Rulebook'),
      ('nav-settings', 'Settings'),
    ]) {
      testWidgets('$title: no ribbon, no title, no back arrow', (tester) async {
        final fake = everyKind();
        await pumpFullShell(tester, fake); // Runs shows in the full view only
        await tapKey(tester, key);
        expectOneRibbon(tester, title, back: false);
        // M37 S1: the rail starts at the window's top; M42: under the title bar; M45: at the
        // window's top again, beside the bar.
        expect(tester.getRect(find.byType(FactoryRail)).top, 0);
        expect(tester.getRect(find.byKey(const Key('title-bar'))).left,
            tester.getRect(find.byType(FactoryRail)).right);
      });
    }

    testWidgets('Refresh reloads the page and the bell', (tester) async {
      final fake = everyKind();
      await pumpShell(tester, fake);
      await tapKey(tester, 'nav-apps');
      final apps = fake.appsCalls;
      final outstanding = fake.outstandingCalls;
      await tester.tap(find.byKey(const Key('ribbon-refresh')));
      await tester.pumpAndSettle();
      expect(fake.appsCalls, greaterThan(apps), reason: 'the page');
      expect(fake.outstandingCalls, greaterThan(outstanding),
          reason: 'the bell');
    });
  });

  group('U1 pushed screens', () {
    final view = RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []);
    final screens = <(String, Widget Function(FakeEngineClient))>[
      ('Approve the spec', (f) => approvalScreen(f, f.views['r-spec']!)!),
      ('Approve the result', (f) => approvalScreen(f, f.views['r-result']!)!),
      ('Todo', (f) => AppViewScreen(client: f, appId: 'a-1')),
      ('Running', (f) => RunViewScreen(client: f, runId: 'r1')),
      // M29: the app's title is the ribbon's breadcrumb (m29_breadcrumb_test).
      ('Pitch', (f) => PitchScreen(client: f, appId: 'a-1', appTitle: 'Todo')),
      ('Add a feature', (f) => FollowUpPage(client: f, appId: 'a-1', appTitle: 'Todo', kind: 'feature')),
      ('Report a bug', (f) => FollowUpPage(client: f, appId: 'a-1', appTitle: 'Todo', kind: 'fix')),
      ('Rule demo-001', (f) => RuleDetailScreen(client: f, ruleId: 'demo-001')),
      ('Setup checklist', (f) => SetupChecklistScreen(
          client: f, initial: SetupStatus.fromJson(setupBody), onOpenModelSettings: () {}, onContinue: () {})),
    ];
    for (final (title, build) in screens) {
      testWidgets('$title: a back arrow, the title and the bell', (tester) async {
        final fake = everyKind()
          ..appViews['a-1'] = appView('a-1')
          ..ruleList = [makeRule('demo-001', principle: 'A page says what it is for.', status: 'approved')];
        fake.views['r1'] = view;
        await pumpShell(tester, fake);
        await push(tester, build(fake));
        final shown = title == 'Running' ? tester.widget<Text>(find.byKey(const Key('run-title'))).data! : title;
        expectOneRibbon(tester, shown, back: true);
        expect(find.byType(FactoryRail), findsOneWidget, reason: 'M27 S1: the rail on pushed screens too');

        // The bell works here: its panel opens over this screen.
        await tester.tap(inRibbon(find.byKey(const Key('bell'))));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('bell-panel')), findsOneWidget);
        await tester.tap(inRibbon(find.byKey(const Key('bell'))));
        await tester.pumpAndSettle();

        // The back arrow returns to the shell.
        await tester.tap(find.byKey(const Key('ribbon-back')));
        await tester.pumpAndSettle();
        expect(find.byType(DashboardScreen), findsOneWidget);
        expectOneRibbon(tester, 'Dashboard', back: false);
      });
    }

    testWidgets('an item opened from a pushed screen\'s bell opens its screen', (tester) async {
      final fake = everyKind()..appViews['a-1'] = appView('a-1');
      await pumpShell(tester, fake);
      await push(tester, AppViewScreen(client: fake, appId: 'a-1'));
      await tester.tap(inRibbon(find.byKey(const Key('bell'))));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('bell-item-spec:r-spec')));
      await tester.pumpAndSettle();
      expectOneRibbon(tester, 'Approve the spec', back: true);
    });
  });

  group('U2 a page\'s controls (M37 S1: at the top of its content)', () {
    // M27 N3 retired the Details button and its pushed screen ("Details: run r1" left U1's
    // list): Stages and Trace are buttons in the run page's document column, not in the
    // ribbon.
    testWidgets('the run view: Stages and Trace in the page, not the ribbon', (tester) async {
      final fake = everyKind();
      fake.views['r1'] = RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []);
      await pumpFullShell(tester, fake);
      await push(tester, RunViewScreen(client: fake, runId: 'r1'));
      expect(inRibbon(find.byKey(const Key('details'))), findsNothing);
      expect(find.byKey(const Key('show-stages')), findsOneWidget);
      expect(inRibbon(find.byKey(const Key('show-stages'))), findsNothing);
      expect(inRibbon(find.byKey(const Key('ribbon-refresh'))), findsOneWidget);
    });

    testWidgets('a page\'s (i) is in the title bar, last (M42 H2; M37 S1: right of its title)', (tester) async {
      await tester.pumpWidget(const MaterialApp(
        home: FactoryScaffold(title: 'Apps', help: HelpTopic.appsList, body: SizedBox()),
      ));
      final bar = find.byKey(const Key('title-bar'));
      final tip = tester.getRect(find.descendant(of: bar, matching: find.byKey(const Key('help-appsList'))));
      expect(tip.left, greaterThanOrEqualTo(tester.getRect(find.byKey(const Key('ribbon-refresh'))).right));
      expect(find.byKey(const Key('help-appsList')), findsOneWidget, reason: 'not by the title too');
    });

    testWidgets('M42: on a top-level tab the page\'s (i) is in the title bar', (tester) async {
      await pumpShell(tester, everyKind());
      await tapKey(tester, 'nav-apps');
      expect(find.descendant(of: find.byKey(const Key('title-bar')), matching: find.byKey(const Key('help-appsList'))),
          findsOneWidget);
    });

    testWidgets('a FactoryScaffold puts its actions at the top of its content', (tester) async {
      await tester.pumpWidget(MaterialApp(
        home: FactoryScaffold(
          title: 'Page',
          actions: [TextButton(key: const Key('mine'), onPressed: () {}, child: const Text('Mine'))],
          body: const SizedBox(),
        ),
      ));
      expect(inRibbon(find.byKey(const Key('mine'))), findsOneWidget);
      expect(find.byType(AppBar), findsNothing);
    });
  });
}
