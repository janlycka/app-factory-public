// M27 S1, S2 (docs/milestones/M27.criteria.md, ADR-028 section 2): the side rail on every
// screen, pushed ones too, its selection following the screen's section; a pushed screen
// keeps its back arrow; "App Factory" in the ribbon in the page name's text style.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'banner_test.dart' as d7;
import 'm26_ribbon_test.dart' show inRibbon, push, pumpFullShell;
import 'setup_checklist_test.dart' show setupBody;

/// The label of the rail's selected destination.
String selectedSection(WidgetTester tester) {
  final rail = tester.widget<FactoryRail>(find.byType(FactoryRail));
  final label = rail.destinations[rail.selectedIndex!].label as Text;
  return label.data!;
}

FakeEngineClient fakeWithEverything() {
  final fake = everyKind()
    ..appViews['a-1'] = appView('a-1')
    ..ruleList = [makeRule('demo-001', principle: 'A page says what it is for.', status: 'approved')];
  fake.views['r1'] = RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []);
  return fake;
}

void main() {
  group('S1 the rail on pushed screens', () {
    final screens = <(String, String, Widget Function(FakeEngineClient))>[
      ('the spec approval', 'Apps', (f) => approvalScreen(f, f.views['r-spec']!)!),
      ('the result approval', 'Apps', (f) => approvalScreen(f, f.views['r-result']!)!),
      ('the app page', 'Apps', (f) => AppViewScreen(client: f, appId: 'a-1')),
      ('the pitch', 'Apps', (f) => PitchScreen(client: f, appId: 'a-1', appTitle: 'Todo')),
      ('a follow-up', 'Apps', (f) => FollowUpPage(client: f, appId: 'a-1', appTitle: 'Todo', kind: 'feature')),
      ('the run view', 'Runs', (f) => RunViewScreen(client: f, runId: 'r1')),
      ('a rule page', 'Rulebook', (f) => RuleDetailScreen(client: f, ruleId: 'demo-001')),
      ('the setup checklist', 'Settings', (f) => SetupChecklistScreen(
          client: f, initial: SetupStatus.fromJson(setupBody), onOpenModelSettings: () {}, onContinue: () {})),
    ];
    for (final (name, section, build) in screens) {
      testWidgets('$name: the rail shows, $section selected, the back arrow kept', (tester) async {
        final fake = fakeWithEverything();
        await pumpFullShell(tester, fake);
        await push(tester, build(fake));
        expect(find.byType(FactoryRail), findsOneWidget);
        expect(selectedSection(tester), section);
        expect(inRibbon(find.byKey(const Key('ribbon-back'))), findsOneWidget);
      });
    }

    testWidgets('in the easy view (no Runs) a run belongs to Apps', (tester) async {
      final fake = fakeWithEverything();
      await pumpShell(tester, fake);
      await tester.pumpWidget(MaterialApp(
        theme: ThemeData(pageTransitionsTheme: noPageTransitions),
        builder: (context, child) => ViewLevel(level: DesktopView.easy, child: child!),
        home: HomeShell(client: fake),
      ));
      await tester.pumpAndSettle();
      await push(tester, RunViewScreen(client: fake, runId: 'r1'));
      expect(selectedSection(tester), 'Apps');
    });

    testWidgets('a screen the shell does not know keeps the section it was opened from',
        (tester) async {
      final fake = fakeWithEverything();
      await pumpFullShell(tester, fake);
      await tapKey(tester, 'nav-inbox');
      Navigator.of(tester.element(find.byType(FactoryRail))).push(MaterialPageRoute<void>(
        builder: (_) => const PlainPushed(),
      ));
      await tester.pumpAndSettle();
      expect(find.byType(FactoryRail), findsOneWidget);
      expect(selectedSection(tester), 'To-dos'); // M36 T1
    });

    testWidgets('a rail item on a pushed screen pops to that section\'s page', (tester) async {
      final fake = fakeWithEverything();
      await pumpFullShell(tester, fake);
      await push(tester, RunViewScreen(client: fake, runId: 'r1'));
      expect(selectedSection(tester), 'Runs');
      await tapKey(tester, 'nav-rulebook');
      expect(find.byType(RunViewScreen), findsNothing);
      // M37 S1: a top-level tab shows no title and no back arrow.
      expect(find.byKey(const Key('ribbon-title')), findsNothing);
      expect(find.byKey(const Key('ribbon-back')), findsNothing);
      expect(selectedSection(tester), 'Rulebook');
      // The back stack is gone: the rule list is the page, not on top of a run.
      expect(find.byType(DashboardScreen), findsNothing);
    });

    testWidgets('the rail starts at the window\'s top on a pushed screen too (M37 S1: no ribbon; M45)', (tester) async {
      final fake = fakeWithEverything();
      await pumpFullShell(tester, fake);
      await push(tester, AppViewScreen(client: fake, appId: 'a-1'));
      expect(tester.getRect(find.byType(FactoryRail)).top, 0);
      expect(find.byKey(const Key('ribbon')), findsNothing);
    });
  });

  group('S2 one text style for the page name', () {
    // M36 R1: no "App Factory". M37 S1: the name of a page opened on top, at the top left
    // of its content, in the title style.
    testWidgets('the page name in the title style, no "App Factory" before it', (tester) async {
      final fake = fakeWithEverything();
      await pumpFullShell(tester, fake);
      await push(tester, AppViewScreen(client: fake, appId: 'a-1'));
      expect(find.byKey(const Key('ribbon-app')), findsNothing);
      final pageSize = tester.renderObject<RenderParagraph>(inRibbon(find.byKey(const Key('ribbon-title'))));
      // M57 P1: the app page draws its own header at the top of its glass pane.
      final title = Theme.of(tester.element(find.byKey(const Key('app-header')))).textTheme.titleLarge!;
      expect(pageSize.text.style?.fontSize, title.fontSize);
    });
  });
  group('M27 the mode in the ribbon (Jan, overriding M26 U1\'s banner above it)', () {
    /// M37 S1: the mode is a cloud icon, its words in its tooltip only, first in the glass
    /// cluster, before [next] (the bell; M49 C1: the cloud is Refresh).
    void expectChipFirst(WidgetTester tester, String text, Finder next) {
      expect(find.byKey(const Key('scripted-banner')), findsNothing);
      expect(find.byKey(const Key('live-banner')), findsNothing);
      expect(find.byKey(const Key('ribbon')), findsNothing, reason: 'no ribbon');
      expect(d7.modeChipText(text), findsOneWidget);
      expect(find.text(text), findsNothing, reason: 'only in the tooltip');
      final chip = tester.getRect(find.byKey(const Key('mode-chip')));
      expect(chip.right, lessThanOrEqualTo(tester.getRect(inRibbon(next)).left));
    }

    for (final (mode, text) in [('scripted', 'Scripted — no model, no cost'), ('live', 'Live — OpenRouter')]) {
      testWidgets('$mode: the chip on a rail page and on a pushed screen', (tester) async {
        final fake = fakeWithEverything()..mode = mode;
        await d7.pumpApp(tester, fake);
        await tapKey(tester, 'nav-apps');
        expectChipFirst(tester, text, find.byKey(const Key('bell')));
        await tapKey(tester, 'nav-dashboard');
        await push(tester, RunViewScreen(client: fake, runId: 'r1'));
        expect(inRibbon(find.byKey(const Key('ribbon-back'))), findsOneWidget);
        expectChipFirst(tester, text, find.byKey(const Key('bell')));
      });
    }

    testWidgets('live on a local server says so', (tester) async {
      final fake = fakeWithEverything()
        ..mode = 'live'
        ..modelSettingsValue = localSettings();
      await d7.pumpApp(tester, fake);
      await tapKey(tester, 'nav-apps');
      expectChipFirst(tester, 'Live — local server', find.byKey(const Key('bell')));
    });
  });
}


/// A pushed screen the shell has no section for.
class PlainPushed extends StatelessWidget {
  const PlainPushed({super.key});

  @override
  Widget build(BuildContext context) => const FactoryScaffold(title: 'Plain', body: SizedBox());
}
