// M58 A1 (docs/milestones/M58.criteria.md, Jan 14 December): Approve spec and Approve
// result as one window, as Runs: a glass pane on the left holding what is decided there (the
// decision buttons, the choices, the warnings, Back), the document in the white sheet on the
// right. The whole shell at Jan's 1854 × 1168, laid out as on Linux.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/glass.dart' show GlassWindow;
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_spec_document_test.dart' show fullSpec;
import 'fake_engine_client.dart';
import 'm42_titlebar_test.dart' show FakeWindowControls;
import 'm54_run_test.dart' show jan, settle;

/// A spec with a question, layouts, overrides, criteria, Build as, and an outside builder
/// picked (its warning shows).
final spec = fullSpec();

final result = ResultPending.fromJson(const {
  'kind': 'result',
  'target': 'web-small',
  'build': {'summary': 'Built a shopping list'},
  'checks': {
    'passed': true,
    'items': [
      {'name': 'launches', 'passed': true},
    ],
  },
  'assumptions': ['One list only'],
  'cost': {'known_usd': 0.25, 'unknown_calls': 0},
});

Future<FakeEngineClient> openPage(WidgetTester tester, Widget Function(FakeEngineClient) page) async {
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
  tester.view.physicalSize = jan;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) => AppWindow(controls: FakeWindowControls(), child: child!),
    home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake)),
  ));
  await settle(tester);
  Navigator.of(tester.element(find.byType(DashboardScreen))).push(instantRoute<void>((_) => page(fake)));
  await settle(tester);
  return fake;
}

/// The window: its glass pane and white sheet side by side, touching, the sheet the wider,
/// the window right under the title bar.
void expectWindow(WidgetTester tester, Finder pane, Finder sheet) {
  expect(find.byKey(const Key('glass-window')), findsOneWidget);
  final p = tester.getRect(pane), s = tester.getRect(sheet);
  expect(p.right, moreOrLessEquals(s.left, epsilon: 0.5));
  expect(p.top, s.top);
  expect(s.width, greaterThan(p.width * 2));
  expect(tester.getRect(find.byType(GlassWindow)).top, tester.getRect(find.byType(FactoryTitleBar)).bottom);
}

Finder on(Finder area, String key) => find.descendant(of: area, matching: find.byKey(Key(key)));

void main() {
  final pane = find.byKey(const Key('approval-pane'));
  final sheet = find.byKey(const Key('approval-sheet'));

  testWidgets('Approve spec, page 1: Next and Reject on the glass, the spec in the sheet', (tester) async {
    await openPage(tester, (fake) => ApproveSpecScreen(client: fake, runId: 'r1', spec: spec));
    expectWindow(tester, pane, sheet);
    for (final k in ['next', 'reject']) {
      expect(on(pane, k), findsOneWidget, reason: k);
    }
    for (final k in ['spec-text', 'answer-0']) {
      expect(on(sheet, k), findsOneWidget, reason: k);
    }
    expect(find.descendant(of: sheet, matching: find.text('Todo')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Approve spec, page 2: Build as, Builder and its warning, Approve, Reject, Back on the glass; '
      'the layouts and criteria in the sheet; Approve still sends the answer', (tester) async {
    final fake = await openPage(tester, (fake) => ApproveSpecScreen(client: fake, runId: 'r1', spec: spec));
    await tester.tap(find.byKey(const Key('next')));
    await settle(tester);
    expectWindow(tester, pane, sheet);
    for (final k in ['approve', 'reject', 'back', 'builder-opencode', 'builder-native', 'builder-warning', 'target-web-small']) {
      expect(on(pane, k), findsOneWidget, reason: k);
    }
    for (final k in ['layout-Stacked', 'criterion-c1', 'override-demo-001', 'adjust-text']) {
      expect(on(sheet, k), findsOneWidget, reason: k);
    }
    expect(find.descendant(of: pane, matching: find.text('Uses its own tools.')), findsOneWidget);

    await tester.tap(find.byKey(const Key('approve')));
    await settle(tester);
    final answer = fake.answers.single;
    expect(answer.kind, 'spec');
    expect(answer.answer['decision'], 'approve');
    expect(answer.answer['builder'], 'opencode');
    expect(answer.answer['builder_warning_shown'], true);
  });

  testWidgets('Back on the glass returns to page 1, edits kept', (tester) async {
    await openPage(tester, (fake) => ApproveSpecScreen(client: fake, runId: 'r1', spec: spec));
    await tester.enterText(find.byKey(const Key('answer-0')), 'me');
    await tester.tap(find.byKey(const Key('next')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('back')));
    await settle(tester);
    expect(on(pane, 'next'), findsOneWidget);
    expect(find.text('me'), findsOneWidget);
  });

  testWidgets('Approve result: the cost, Accept and the Correct box on the glass, the document in the sheet',
      (tester) async {
    final fake = await openPage(
        tester, (fake) => ApproveResultScreen(client: fake, runId: 'r1', result: result, appTitle: 'Shopping list'));
    final actions = find.byKey(actionsKey);
    expectWindow(tester, actions, sheet);
    for (final k in ['accept', 'correction', 'reason', 'correct', 'cost']) {
      expect(on(actions, k), findsOneWidget, reason: k);
    }
    expect(on(sheet, 'result-title'), findsOneWidget);
    expect(find.descendant(of: sheet, matching: find.byKey(documentKey)), findsOneWidget);
    expect(find.descendant(of: sheet, matching: find.text('• One list only')), findsOneWidget);

    await tester.enterText(find.byKey(const Key('correction')), 'bigger buttons');
    await tester.enterText(find.byKey(const Key('reason')), 'hard to tap');
    await tester.pump();
    await tester.tap(find.byKey(const Key('correct')));
    await settle(tester);
    expect(fake.answers.single.answer, {'decision': 'correct', 'correction': 'bigger buttons', 'reason': 'hard to tap'});
  });
}
