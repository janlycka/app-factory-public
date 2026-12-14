// M23 H1, H2 and the shell's part of H3 (docs/milestones/M23.criteria.md, Task 5): each app
// row starts with its icon as a 48 px squircle, or a grey squircle with an (i) that says
// when the icon appears; one HelpTip widget whose card opens beside the (i), closes on a
// second click, a click outside or Esc, and stays inside the window; an (i) on the
// dashboard's sections and metrics, the bell's panel, New idea, the Apps list and its
// action buttons, and Settings' "System notifications". Task 5's H3 walk: both spec
// approval pages, the result approval, Try it on a device, a run and its Details, Runs,
// phone ideas, trust, Inbox and its dialogs, the rulebook, Settings and the setup
// checklist; a few cards opened, read and closed with Esc.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/document_dialog.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_outside_test.dart' show invocation, removed, unseen;
import 'approve_spec_document_test.dart' show fullSpec, speedometer;
import 'approve_spec_recheck_test.dart' show pendingJson;
import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show tinyPng, metrics;
import 'm23_helpers.dart';
import 'setup_checklist_test.dart' show setupBody;
import 'm40_sidebar_test.dart' show showIndicator;

Finder inside(String key, Finder f) => find.descendant(of: find.byKey(Key(key)), matching: f);

Future<void> pumpTip(WidgetTester tester, Alignment where, {Size size = const Size(500, 400)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: Stack(children: [
        const Positioned.fill(child: ColoredBox(key: Key('outside'), color: Colors.white)),
        Align(alignment: where, child: const HelpTip(HelpTopic.dashboardTodo)),
      ]),
    ),
  ));
  await tester.pumpAndSettle();
}

FakeEngineClient withIcons() {
  final fake = everyKind()..metricsValue = metrics;
  fake.appList = [
    appSummary('a-1', title: 'Speedometer', iconRun: 'r-icon', updatedAt: DateTime.utc(2026, 12, 11, 12)),
    appSummary('a-2', title: 'Timer', updatedAt: DateTime.utc(2026, 12, 11, 11),
        outstanding: [fake.outstandingList[1]]),
  ];
  fake.icons['r-icon'] = tinyPng;
  return fake;
}

void main() {
  group('H1 the app icon', () {
    for (final (where, prefix) in [('Apps', 'app-'), ('Recent apps', 'recent-')]) {
      testWidgets('$where: the icon as a 48 px squircle, else the placeholder', (tester) async {
        await pumpShell(tester, withIcons());
        if (where == 'Apps') await tapKey(tester, 'nav-apps');
        final icon = inside('${prefix}a-1', find.byKey(const Key('app-icon')));
        expect(icon, findsOneWidget);
        expect(tester.widget(icon), isA<ClipRSuperellipse>());
        expect(tester.getSize(icon), const Size(48, 48));
        expect(inside('${prefix}a-1', find.byKey(const Key('app-icon-placeholder'))), findsNothing);

        final placeholder = inside('${prefix}a-2', find.byKey(const Key('app-icon-placeholder')));
        expect(placeholder, findsOneWidget);
        expect(tester.getSize(placeholder), const Size(48, 48));
        final decoration = tester.widget<Container>(placeholder).decoration! as ShapeDecoration;
        expect(decoration.shape, isA<RoundedSuperellipseBorder>());
        await tester.tap(inside('${prefix}a-2', find.byKey(const Key('help-appIcon'))));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('help-card')), findsOneWidget);
        expect(find.text(iconNotYetWords), findsOneWidget);
        expect(iconNotYetWords,
            'The icon appears when the app is finished: App Factory draws it after the build '
            'passes its checks.');
      });
    }
  });

  group('H2 HelpTip', () {
    testWidgets('opens a card with the title and text; a second click closes it', (tester) async {
      await pumpTip(tester, Alignment.center);
      final tip = find.byKey(const Key('help-dashboardTodo'));
      expect(find.byKey(const Key('help-card')), findsNothing);
      expect(find.descendant(of: tip, matching: find.byIcon(Icons.info_outline)), findsOneWidget);
      await tester.tap(tip);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-card')), findsOneWidget);
      expect(find.descendant(of: tip, matching: find.byIcon(Icons.info)), findsOneWidget,
          reason: 'filled while open');
      final text = helpText(HelpTopic.dashboardTodo);
      expect(find.text(text.title), findsOneWidget);
      expect(find.text(text.body), findsOneWidget);
      await tester.tap(tip);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-card')), findsNothing);
    });

    testWidgets('a click outside closes it', (tester) async {
      await pumpTip(tester, Alignment.center);
      await tester.tap(find.byKey(const Key('help-dashboardTodo')));
      await tester.pumpAndSettle();
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-card')), findsNothing);
    });

    testWidgets('Esc closes it', (tester) async {
      await pumpTip(tester, Alignment.center);
      await tester.tap(find.byKey(const Key('help-dashboardTodo')));
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-card')), findsNothing);
    });

    for (final where in [Alignment.topLeft, Alignment.bottomRight, Alignment.topRight, Alignment.bottomLeft]) {
      testWidgets('the card stays inside the window ($where)', (tester) async {
        await pumpTip(tester, where);
        await tester.tap(find.byKey(const Key('help-dashboardTodo')));
        await tester.pumpAndSettle();
        final card = tester.getRect(find.byKey(const Key('help-card')));
        const window = Rect.fromLTWH(0, 0, 500, 400);
        expect(window.contains(card.topLeft) && window.contains(card.bottomRight - const Offset(1, 1)),
            isTrue, reason: '$card');
      });
    }

    test('every topic has a title and one to four sentences', () {
      for (final topic in HelpTopic.values) {
        final t = helpText(topic);
        expect(t.title.trim(), isNotEmpty, reason: topic.name);
        final sentences = RegExp(r'[.!?](\s|$)').allMatches(t.body).length;
        expect(sentences, inInclusiveRange(1, 4), reason: '${topic.name}: ${t.body}');
      }
    });
  });

  group('H3 an (i) on the shell\'s screens', () {
    testWidgets('the dashboard: To do, Recent apps, Usage and each metric', (tester) async {
      await pumpShell(tester, withIcons());
      for (final topic in [
        HelpTopic.dashboardTodo,
        HelpTopic.dashboardRecentApps,
        HelpTopic.dashboardUsage,
        HelpTopic.metricRuns,
        HelpTopic.metricDelivered,
        HelpTopic.metricCostEuro, // M35 S1: the sidebar's cost, in euro
        HelpTopic.metricUnknownCost,
        HelpTopic.metricLocalCalls,
        HelpTopic.metricTokens,
        HelpTopic.metricMedian,
        HelpTopic.metricApps, // M35 S1: Apps and Rules, each with its (i)
        HelpTopic.metricRules,
      ]) {
        // M40 C2: the metrics are slides of the sidebar's carousels; shown one at a time.
        final indicator = {
          HelpTopic.metricLocalCalls: 'indicator-local',
          HelpTopic.metricTokens: 'indicator-tokens',
          HelpTopic.metricMedian: 'indicator-median',
          HelpTopic.metricRules: 'indicator-rules',
        }[topic];
        if (indicator != null) await showIndicator(tester, indicator);
        expect(find.byKey(Key('help-${topic.name}')), findsOneWidget, reason: topic.name);
      }
    });

    testWidgets('the bell\'s panel', (tester) async {
      await pumpShell(tester, withIcons());
      await tapKey(tester, 'bell');
      expect(inside('bell-panel', find.byKey(const Key('help-bell'))), findsOneWidget);
    });

    testWidgets('New idea', (tester) async {
      await pumpShell(tester, withIcons());
      await tapKey(tester, 'nav-new-idea');
      expect(find.byKey(const Key('help-newIdea')), findsOneWidget);
    });

    testWidgets('the Apps list', (tester) async {
      await pumpShell(tester, withIcons());
      await tapKey(tester, 'nav-apps');
      expect(find.byKey(const Key('help-appsList')), findsOneWidget);
      // M52 A2: the cards have no action buttons (was: each with its own (i)); the items
      // and their (i) are in To do.
      expect(find.byKey(const Key('help-actionResult')), findsNothing);
    });

    testWidgets('Settings: System notifications', (tester) async {
      tester.view.physicalSize = const Size(1600, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
        home: SettingsScreen(client: withIcons(), onSystemNotificationsChanged: (_) {}),
      ));
      await tester.pumpAndSettle();
      // M63: behind the This app drawer.
      await tester.tap(find.byKey(SettingsScreen.drawerKey('app')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-systemNotifications')), findsOneWidget);
    });
  });

  group('H3 an (i) on the remaining screens (Task 5)', () {
    Finder tip(HelpTopic t) => find.byKey(Key('help-${t.name}'), skipOffstage: false);

    void expectTips(List<HelpTopic> topics) {
      for (final t in topics) {
        expect(tip(t), findsWidgets, reason: t.name);
      }
    }

    /// Opens [topic]'s card, reads its text, closes it with Esc.
    Future<void> readCard(WidgetTester tester, HelpTopic topic) async {
      await tester.ensureVisible(tip(topic).first);
      await tester.pumpAndSettle();
      await tester.tap(tip(topic).first);
      await tester.pumpAndSettle();
      final card = find.byKey(const Key('help-card'));
      expect(card, findsOneWidget, reason: topic.name);
      final text = helpText(topic);
      expect(text.body.trim(), isNotEmpty);
      expect(find.descendant(of: card, matching: find.text(text.body)), findsOneWidget);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(card, findsNothing, reason: '${topic.name}: Esc closes it');
    }

    Future<void> pumpHome(WidgetTester tester, Widget home, {Size size = const Size(1600, 1400)}) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: home));
      await tester.pumpAndSettle();
    }

    testWidgets('the spec approval, both pages', (tester) async {
      await pumpHome(tester,
          ApproveSpecScreen(client: FakeEngineClient(), runId: 'r1', spec: fullSpec(overview: speedometer())),
          size: const Size(1920, 1400));
      expectTips([
        HelpTopic.specGlance,
        HelpTopic.specTldr,
        HelpTopic.specSaid,
        HelpTopic.specImplied,
        HelpTopic.specGaps,
        HelpTopic.specText,
        HelpTopic.specQuestions,
        HelpTopic.specChart,
        HelpTopic.specNext,
        HelpTopic.specReject,
      ]);
      await readCard(tester, HelpTopic.specGaps);
      await readCard(tester, HelpTopic.specNext);
      await tester.ensureVisible(find.byKey(const Key('next')));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expectTips([
        HelpTopic.specLayouts,
        HelpTopic.specAdjust,
        HelpTopic.specOverrides,
        HelpTopic.specCriteria,
        HelpTopic.specLeftOut,
        HelpTopic.specBuildAs,
        HelpTopic.specBuilder,
        HelpTopic.specApprove,
        HelpTopic.specReject,
      ]);
      await readCard(tester, HelpTopic.specBuilder);
      await readCard(tester, HelpTopic.specApprove);
    });

    testWidgets('the spec approval: Check again', (tester) async {
      await pumpHome(tester,
          ApproveSpecScreen(
              client: FakeEngineClient(),
              runId: 'r1',
              spec: SpecPending.fromJson(pendingJson(phoneAvailable: false, missing: ['flutter']))),
          size: const Size(1920, 1400));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expectTips([HelpTopic.specRecheck]);
      await readCard(tester, HelpTopic.specRecheck);
    });

    testWidgets('the result approval and Try it on a device', (tester) async {
      final result = ResultPending.fromJson({
        'kind': 'result',
        'target': flutterTarget,
        'build': {
          'summary': 'Built the app.',
          'outside': {
            'builder': 'opencode',
            'version': '2.4.5',
            'invocations': [invocation(1, removed())],
            'trace': <Object>[],
            'unseen': unseen,
          },
        },
        'checks': {
          'passed': false,
          'items': [
            {'name': 'loads', 'passed': true},
            {'name': 'console', 'passed': false, 'detail': '2 errors'},
          ],
        },
        'criteria': [
          {'id': 'c1', 'says': 'Shows the speed', 'steps': <Object>[], 'expect': <Object>[]},
        ],
        'findings': [
          {'rule_id': 'demo-001', 'what': 'No heading', 'reason': 'A page says what it is for.', 'group': 'taste'},
        ],
        'overridden': [
          {'rule_id': 'demo-002', 'principle': 'Every page has a heading', 'why': 'none asked'},
        ],
        'assumptions': ['km/h'],
        'cost': {'known_usd': 0.25, 'unknown_calls': 0},
      });
      final fake = FakeEngineClient()
        ..devicesValue = const DeviceList(devices: [
          Device(id: 'R5CT1234ABC', kind: 'usb', model: 'SM F731B', state: 'device'),
        ], adb: true);
      await pumpHome(
        tester,
        ApproveResultScreen(
          client: fake,
          runId: 'r1',
          result: result,
          tryOnDevice: TryOnDevice(runId: 'r1', isPhone: true, client: fake),
        ),
      );
      expectTips([
        HelpTopic.resultChecks,
        HelpTopic.resultCriteria,
        HelpTopic.resultFindings,
        HelpTopic.resultOverridden,
        HelpTopic.resultAssumptions,
        HelpTopic.resultCost,
        HelpTopic.resultDetails,
        HelpTopic.resultUnseen,
        HelpTopic.resultAccept,
        HelpTopic.resultCorrect,
        HelpTopic.tryOnDevice,
        HelpTopic.devicesRefresh,
        HelpTopic.deviceInstall,
        HelpTopic.wifiConnect,
      ]);
      await readCard(tester, HelpTopic.resultCorrect);
      await readCard(tester, HelpTopic.resultUnseen);
      await readCard(tester, HelpTopic.wifiConnect);
    });

    testWidgets('a run and its Details', (tester) async {
      final fake = FakeEngineClient(views: {
        'r1': RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []),
      });
      await pumpHome(tester, RunViewScreen(client: fake, runId: 'r1'));
      expectTips([HelpTopic.runStatus, HelpTopic.runWhatHappened, HelpTopic.runDetails]);
      await readCard(tester, HelpTopic.runDetails);
      // M27 N3: the Details screen's tips are on the run page itself now.
      expectTips([
        HelpTopic.detailsStages,
        HelpTopic.detailsTrace,
        HelpTopic.detailsDiagram,
        HelpTopic.detailsSequence,
        HelpTopic.detailsStageLog,
      ]);
      await readCard(tester, HelpTopic.detailsSequence);
    });

    // M48 N1: "New run" and its dialog are gone (a run starts from New idea).
    testWidgets('Runs and the phone ideas', (tester) async {
      final fake = FakeEngineClient()..ideasValue = ideasStatus(ideas: [phoneIdea('idea-1', 'A timer')]);
      await pumpHome(tester, RunsScreen(client: fake));
      expectTips([HelpTopic.runsList, HelpTopic.phoneIdeas, HelpTopic.phoneIdeasNew]);
      await readCard(tester, HelpTopic.phoneIdeas);
    });

    testWidgets('the Apps screen\'s trust section: the (i) after its heading, outside it',
        (tester) async {
      await pumpHome(tester, Scaffold(body: TrustSection(trust: TrustView(minRuns: 5, kinds: [trustKind('web-small')]))));
      expectTips([HelpTopic.trust]);
      expect(find.descendant(of: find.byKey(const Key('trust')), matching: tip(HelpTopic.trust)), findsNothing);
      final heading = tester.getRect(find.text(trustHeading));
      final i = tester.getRect(tip(HelpTopic.trust));
      expect(i.left, inInclusiveRange(heading.right, heading.right + 8));
      expect(i.center.dy, closeTo(heading.center.dy, 2));
      await readCard(tester, HelpTopic.trust);
    });

    testWidgets('the Inbox and its dialogs', (tester) async {
      final fake = FakeEngineClient()
        ..ruleList = [makeRule('learned-001', principle: 'Buttons say what they do.')];
      await pumpHome(tester, InboxScreen(client: fake));
      expectTips([HelpTopic.todos, HelpTopic.todoList, HelpTopic.requests]); // M36 T1
      // M58 T3: the decision's (i) is in the request's dialog.
      await tester.tap(find.byKey(const Key('rule-learned-001')));
      await tester.pumpAndSettle();
      expectTips([HelpTopic.ruleDecision]);
      await readCard(tester, HelpTopic.ruleDecision);
      await tester.tap(find.byKey(const Key('edit-learned-001')));
      await tester.pumpAndSettle();
      expectTips([HelpTopic.ruleEdit, HelpTopic.ruleScope, HelpTopic.ruleCheckedFrom]);
      await readCard(tester, HelpTopic.ruleScope);
      // M58 T3: Edit's dialog over the request's.
      expect(find.byType(DocumentDialog), findsNWidgets(2), reason: 'Esc closed the card, not the dialog');
      Navigator.of(tester.element(find.byType(DocumentDialog).last)).pop();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('reject-learned-001')));
      await tester.pumpAndSettle();
      expectTips([HelpTopic.ruleReject]);
    });

    testWidgets('the rulebook and a rule', (tester) async {
      final fake = FakeEngineClient()
        ..ruleList = [
          makeRule('demo-001', principle: 'A page says what it is for.', status: 'approved', from: 'demo',
              nearest: [
                {'id': 'demo-002', 'principle': 'A title.', 'status': 'approved'},
              ]),
        ];
      await pumpHome(tester, RulebookScreen(client: fake));
      expectTips([HelpTopic.rulebook, HelpTopic.rulebookScope, HelpTopic.rulebookStatus]);
      await readCard(tester, HelpTopic.rulebookStatus);
      await pumpHome(tester, RuleDetailScreen(client: fake, ruleId: 'demo-001'));
      expectTips([HelpTopic.ruleNearest, HelpTopic.ruleHistory, HelpTopic.ruleRetire]);
      await tester.tap(find.byKey(const Key('retire')));
      await tester.pumpAndSettle();
      expect(tip(HelpTopic.ruleRetire), findsNWidgets(2), reason: 'beside Retire and in its dialog');
    });

    testWidgets('Settings: each group', (tester) async {
      final fake = withIcons();
      await pumpHome(
        tester,
        SettingsScreen(
          client: fake,
          onViewChanged: (_) {},
          onSystemNotificationsChanged: (_) {},
        ),
        size: const Size(1600, 2400),
      );
      // M63: the setup checklist is in the glass pane; each group behind its drawer.
      expectTips([HelpTopic.setupChecklist, HelpTopic.setupRefresh]);
      await tester.tap(find.byKey(SettingsScreen.drawerKey('app')));
      await tester.pumpAndSettle();
      expectTips([HelpTopic.settingsApp, HelpTopic.viewLevel, HelpTopic.systemNotifications]);
      await tester.tap(find.byKey(SettingsScreen.backKey));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
      await tester.pumpAndSettle();
      expectTips([
        HelpTopic.settingsMode,
        HelpTopic.modelServer,
        HelpTopic.builderModel,
        HelpTopic.lightModel,
        HelpTopic.imageModel,
        HelpTopic.testConnection,
        HelpTopic.stageModels,
      ]);
      await readCard(tester, HelpTopic.testConnection);
      await readCard(tester, HelpTopic.stageModels);
    });

    testWidgets('the setup checklist: the screen and each row', (tester) async {
      await pumpHome(
        tester,
        SetupChecklistScreen(
          client: FakeEngineClient(),
          initial: SetupStatus.fromJson(setupBody),
          onOpenModelSettings: () {},
          onContinue: () {},
        ),
      );
      expectTips([HelpTopic.setupChecklist, HelpTopic.setupRefresh]);
      for (final item in SetupStatus.fromJson(setupBody).items) {
        final topic = setupHelp[item.id];
        expect(topic, isNotNull, reason: 'row ${item.id} has a text');
        expect(find.descendant(of: find.byKey(Key('setup-${item.id}')), matching: tip(topic!)),
            findsOneWidget, reason: item.id);
      }
      await readCard(tester, HelpTopic.setupToken);
    });
  });

  test('M28 I5: Install no longer says every factory app shares one id', () {
    final body = helpText(HelpTopic.deviceInstall).body;
    expect(body, isNot(contains('has the same id')));
    expect(body, isNot(contains('share one id')));
    expect(body, contains('its own id'));
  });
}
