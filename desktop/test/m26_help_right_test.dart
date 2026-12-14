// M26 U3 (docs/milestones/M26.criteria.md, ADR-027 section 5): every (i) sits right of the
// control or heading it explains, on the same line. The walk opens every screen and, for
// each HelpTip, finds its target: the nearest thing before it in the same horizontal row
// (a Row or a Wrap; spacers do not count). The (i)'s left edge must be at or past the
// target's right edge and the two must share a line. An (i) first in its row with
// something after it is an (i) left of its control: a failure.
import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_outside_test.dart' show invocation, removed, unseen;
import 'approve_spec_document_test.dart' show fullSpec, speedometer;
import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';
import 'setup_checklist_test.dart' show setupBody;

bool _horizontal(RenderObject r) =>
    (r is RenderFlex && r.direction == Axis.horizontal) || (r is RenderWrap && r.direction == Axis.horizontal);

bool _vertical(RenderObject r) =>
    (r is RenderFlex && r.direction == Axis.vertical) || (r is RenderWrap && r.direction == Axis.vertical);

List<RenderBox> _children(RenderObject parent) {
  final out = <RenderBox>[];
  parent.visitChildren((c) => out.add(c as RenderBox));
  return out;
}

/// A child that shows something: not an empty spacer.
bool _visible(RenderBox b) {
  if (!b.hasSize || b.size.width <= 0 || b.size.height <= 0) return false;
  var hasChild = false;
  b.visitChildren((_) => hasChild = true);
  return hasChild || b is! RenderConstrainedBox;
}

Rect _rect(RenderBox b) => b.localToGlobal(Offset.zero) & b.size;

/// Every HelpTip on screen that is not right of its target, as "topic: why".
List<String> helpLeftOfTarget(WidgetTester tester) {
  final problems = <String>[];
  for (final element in find.byType(HelpTip).evaluate()) {
    final topic = (element.widget as HelpTip).topic.name;
    final tip = element.renderObject! as RenderBox;
    if (!tip.attached || !tip.hasSize) continue;
    final tipRect = _rect(tip);
    RenderObject slot = tip;
    RenderObject? parent = tip.parent;
    while (parent != null) {
      if (_vertical(parent)) break; // a line of its own under a heading: no row to check
      if (_horizontal(parent)) {
        final row = _children(parent).where(_visible).toList();
        final at = row.indexOf(slot as RenderBox);
        if (at > 0) {
          final target = _rect(row[at - 1]);
          if (tipRect.left < target.right - 0.5) {
            problems.add('$topic: left edge ${tipRect.left} < target right ${target.right}');
          }
          final sameLine = tipRect.center.dy >= target.top - 1 && tipRect.center.dy <= target.bottom + 1;
          if (!sameLine) problems.add('$topic: not on its target\'s line');
          break;
        }
        if (at == 0 && row.length > 1) {
          problems.add('$topic: first in its row, left of what follows');
          break;
        }
        // Alone in this row: look one row further out.
      }
      slot = parent;
      parent = parent.parent;
    }
  }
  return problems;
}

void expectHelpRight(WidgetTester tester, String screen) {
  expect(find.byType(HelpTip), findsWidgets, reason: '$screen has (i)s');
  expect(helpLeftOfTarget(tester), isEmpty, reason: screen);
}

Future<void> pumpHome(WidgetTester tester, Widget home, {Size size = const Size(1600, 1400)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: home));
  await tester.pumpAndSettle();
}

FakeEngineClient shellFake() {
  final fake = everyKind()..metricsValue = metrics;
  fake.appList = [
    appSummary('a-1', title: 'Speedometer', updatedAt: DateTime.utc(2026, 12, 11, 12),
        outstanding: [fake.outstandingList.first]),
  ];
  fake.ideasValue = ideasStatus(ideas: [phoneIdea('idea-1', 'A timer')]);
  fake.ruleList = [
    makeRule('demo-001', principle: 'A page says what it is for.', status: 'approved', from: 'demo',
        nearest: [
          {'id': 'demo-002', 'principle': 'A title.', 'status': 'approved'},
        ]),
    makeRule('learned-001', principle: 'Buttons say what they do.'),
  ];
  return fake;
}

void main() {
  group('U3 the shell\'s pages', () {
    for (final key in ['nav-dashboard', 'nav-new-idea', 'nav-apps', 'nav-runs', 'nav-inbox',
        'nav-rulebook', 'nav-settings']) {
      testWidgets(key, (tester) async {
        await pumpShell(tester, shellFake(), size: const Size(1920, 2400));
        await tapKey(tester, key);
        expectHelpRight(tester, key);
      });
    }

    testWidgets('the bell\'s panel', (tester) async {
      await pumpShell(tester, shellFake());
      await tapKey(tester, 'bell');
      expectHelpRight(tester, 'bell');
    });
  });

  group('U3 the pushed screens', () {
    testWidgets('the spec approval, both pages', (tester) async {
      await pumpHome(tester,
          ApproveSpecScreen(client: FakeEngineClient(), runId: 'r1', spec: fullSpec(overview: speedometer())),
          size: const Size(1920, 1400));
      expectHelpRight(tester, 'spec');
      await tester.ensureVisible(find.byKey(const Key('next')));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expectHelpRight(tester, 'spec, build page');
    });

    for (final width in [1920.0, 700.0]) {
      testWidgets('the result approval and Try it on a device at $width', (tester) async {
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
          size: Size(width, 2400),
        );
        expectHelpRight(tester, 'result');
      });
    }

    testWidgets('a run and its Details', (tester) async {
      final fake = FakeEngineClient(views: {
        'r1': RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []),
      });
      // M27 N3: the Details screen is part of the run page now; one pump covers both.
      await pumpHome(tester, RunViewScreen(client: fake, runId: 'r1'));
      expectHelpRight(tester, 'run');
    });

    testWidgets('Runs and the Inbox, the rulebook and a rule', (tester) async {
      final fake = shellFake();
      await pumpHome(tester, RunsScreen(client: fake));
      expectHelpRight(tester, 'runs');
      await pumpHome(tester, InboxScreen(client: fake));
      expectHelpRight(tester, 'inbox');
      await pumpHome(tester, RulebookScreen(client: fake));
      expectHelpRight(tester, 'rulebook');
      await pumpHome(tester, RuleDetailScreen(client: fake, ruleId: 'demo-001'));
      expectHelpRight(tester, 'rule');
    });

    testWidgets('Settings and the setup checklist', (tester) async {
      await pumpHome(
        tester,
        SettingsScreen(
          client: shellFake(),
          onViewChanged: (_) {},
          onSystemNotificationsChanged: (_) {},
        ),
        size: const Size(1600, 2400),
      );
      expectHelpRight(tester, 'settings');
      // M63: each drawer's page too.
      for (final id in ['app', 'model']) {
        await tester.tap(find.byKey(SettingsScreen.drawerKey(id)));
        await tester.pumpAndSettle();
        expectHelpRight(tester, 'settings $id');
        await tester.tap(find.byKey(SettingsScreen.backKey));
        await tester.pumpAndSettle();
      }
      await pumpHome(
        tester,
        SetupChecklistScreen(
          client: FakeEngineClient(),
          initial: SetupStatus.fromJson(setupBody),
          onOpenModelSettings: () {},
          onContinue: () {},
        ),
      );
      expectHelpRight(tester, 'setup');
    });

    testWidgets('the pitch, the app page and a follow-up', (tester) async {
      final fake = shellFake()..appViews['a-1'] = appView('a-1');
      await pumpHome(tester, PitchScreen(client: fake, appId: 'a-1', appTitle: 'Speedometer'));
      expectHelpRight(tester, 'pitch');
      await pumpHome(tester, AppViewScreen(client: fake, appId: 'a-1'), size: const Size(1920, 1400));
      expectHelpRight(tester, 'app');
      await pumpHome(tester, FollowUpPage(client: fake, appId: 'a-1', appTitle: 'Todo', kind: 'fix'));
      expectHelpRight(tester, 'follow-up');
    });
  });
}
