// M58 T1-T3 (docs/milestones/M58.criteria.md, Jan 14 December): the To-dos tab in the whole
// shell at Jan's 1854 × 1168, as the app lays out on Linux. T1 one window as Runs: the search
// on the glass pane, one list on the white sheet; T2 each proposed rule one to-do marked
// "Request", nothing lost; T3 a request's dialog with its parts and Approve, Edit, Reject.
import 'dart:async';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/document_dialog.dart';
import 'package:app_factory_desktop/ui/glass.dart' show GlassWindow;
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'm42_titlebar_test.dart' show FakeWindowControls;
import 'm54_run_test.dart' show jan, settle;

/// Every kind of item (one of them learned-001's), learned-002 waiting with no item of its
/// own and no scope, and an approved rule that is no request.
FakeEngineClient todos() => everyKind()
  ..ruleList = [
    makeRule('learned-001', principle: 'Buttons say what they do.', appliesWhen: 'a page has buttons'),
    makeRule('learned-002', principle: 'A page says what it is for.', scope: null),
    makeRule('demo-003', principle: 'An approved one', status: 'approved'),
  ];

class _HeldDecisionClient extends FakeEngineClient {
  final reply = Completer<void>();
  bool decisionStarted = false;

  @override
  Future<Rule> decideRule(String ruleId, String decision,
      {String? reason, Map<String, Object?>? fields}) async {
    decisionStarted = true;
    await reply.future;
    return super.decideRule(ruleId, decision, reason: reason, fields: fields);
  }
}

Future<FakeEngineClient> openTodos(WidgetTester tester, FakeEngineClient fake, {Size size = jan}) async {
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) => AppWindow(controls: FakeWindowControls(), child: child!),
    home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake)),
  ));
  await settle(tester);
  await tester.tap(find.byKey(const Key('nav-inbox')));
  await settle(tester);
  expect(find.byType(InboxScreen), findsOneWidget);
  return fake;
}

final pane = find.byKey(const Key('todos-panel'));
final sheet = find.byKey(const Key('page-sheet'));
final list = find.byKey(const Key('todo-list'));
final dialog = find.byKey(const Key('request-dialog'));

Finder inList(Finder f) => find.descendant(of: list, matching: f);

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.ensureVisible(find.byKey(Key(key)));
  await tester.tap(find.byKey(Key(key)));
  await settle(tester);
}

void main() {
  group('T1: one window as Runs', () {
    testWidgets('the search on the glass pane, one list on the white sheet, right under the title bar',
        (tester) async {
      await openTodos(tester, todos());
      expect(find.descendant(of: find.byType(InboxScreen), matching: find.byKey(const Key('glass-window'))),
          findsOneWidget);
      expect(find.descendant(of: pane, matching: find.byKey(const Key('search'))), findsOneWidget);
      expect(find.descendant(of: sheet, matching: list), findsOneWidget);
      final p = tester.getRect(pane), s = tester.getRect(sheet);
      expect(p.right, moreOrLessEquals(s.left, epsilon: 0.5), reason: 'pane and sheet touch');
      expect(p.top, s.top);
      expect(tester.getRect(find.byType(GlassWindow)).top, tester.getRect(find.byType(FactoryTitleBar)).bottom,
          reason: 'the window starts right under the title bar');
      expect(s.width, greaterThan(p.width * 2));

      // One list: no second column, no Requests section.
      expect(find.byKey(const Key('requests-column')), findsNothing);
      expect(find.byKey(const Key('todos-column')), findsNothing);
      expect(inList(find.text('Requests')), findsNothing);
    });

    testWidgets('the search on the pane filters the one list; nothing matches says so', (tester) async {
      final fake = await openTodos(tester, todos());
      await tester.enterText(find.byKey(const Key('search')), 'Timer');
      await settle(tester);
      expect(inList(find.byKey(const Key('todo-result:r-result'))), findsOneWidget);
      expect(inList(find.byKey(const Key('todo-request:a-2:4'))), findsOneWidget);
      expect(inList(find.byKey(const Key('todo-spec:r-spec'))), findsNothing);
      expect(inList(find.byKey(const Key('rule-learned-001'))), findsNothing);

      // A rule is found by the rules' search (here the rules' own text).
      fake.searchRulesResult = const SearchResult('keyword', ['learned-002']);
      await tester.enterText(find.byKey(const Key('search')), 'page');
      await settle(tester);
      expect(inList(find.byKey(const Key('rule-learned-002'))), findsOneWidget);
      expect(inList(find.byKey(const Key('rule-learned-001'))), findsNothing);
      expect(fake.decisions, isEmpty);

      fake.searchRulesResult = null;
      await tester.enterText(find.byKey(const Key('search')), 'zzz');
      await settle(tester);
      expect(find.byKey(const Key('no-match')), findsOneWidget);
    });
  });

  group('T2: a request is a to-do marked Request', () {
    testWidgets('a 600 px shell shows distinct request titles and a reachable Decide button', (tester) async {
      final fake = todos();
      fake.outstandingList = [fake.outstandingList.singleWhere((i) => i.kind == 'rule')];
      await openTodos(tester, fake);
      tester.view.physicalSize = const Size(600, 720);
      await tester.pump();
      expect(tester.takeException(), isNull);

      for (final (id, principle, actionKey) in [
        ('learned-001', 'Buttons say what they do.', 'todo-rule:learned-001'),
        ('learned-002', 'A page says what it is for.', 'todo-rule-learned-002'),
      ]) {
        final row = inList(find.byKey(Key('rule-$id')));
        final title = find.descendant(of: row, matching: find.text(principle));
        expect(title.hitTestable(), findsOneWidget, reason: principle);
        final paragraph = tester.renderObject<RenderParagraph>(title);
        expect(paragraph.getBoxesForSelection(TextSelection(
          baseOffset: principle.length - 1,
          extentOffset: principle.length,
        )), isNotEmpty, reason: 'the end of "$principle" is visible at ${paragraph.size.width} px');
        expect(find.descendant(of: row, matching: find.text(requestTag)).hitTestable(), findsOneWidget);
        final decide = find.descendant(of: row, matching: find.byKey(Key(actionKey)));
        expect(decide.hitTestable(), findsOneWidget);
        await tester.tap(decide);
        await settle(tester);
        expect(find.descendant(of: dialog, matching: find.text(principle)), findsOneWidget);
        await tapKey(tester, 'request-close');
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('every item and every proposed rule is one row; each rule tagged Request', (tester) async {
      final fake = await openTodos(tester, todos());
      for (final i in fake.outstandingList) {
        if (i.kind == 'rule') continue;
        expect(inList(find.byKey(Key('todo-${i.id}'))), findsOneWidget, reason: i.id);
      }
      for (final id in ['learned-001', 'learned-002']) {
        final row = find.byKey(Key('rule-$id'));
        expect(inList(row), findsOneWidget);
        expect(find.descendant(of: row, matching: find.byKey(Key('request-tag-$id'))), findsOneWidget);
        expect(find.descendant(of: row, matching: find.text(requestTag)), findsOneWidget);
      }
      // learned-001 is the feed's rule item: one row, in its place, not two.
      expect(find.text('Buttons say what they do.'), findsOneWidget);
      expect(find.text(outstandingTitles['rule']!), findsNothing);
      expect(find.text('An approved one'), findsNothing, reason: 'only proposed rules are requests');
      // Six other items and two requests.
      expect(find.descendant(of: find.byKey(const Key('todo-count')), matching: find.text('8')), findsOneWidget);
      expect(find.byKey(const Key('request-tag-learned-001')), findsOneWidget);
      expect(find.textContaining('2 to-dos are requests'), findsOneWidget);

      // The rule's row takes the feed item's place: between the request and the pitch.
      double y(String key) => tester.getTopLeft(find.byKey(Key(key))).dy;
      expect(y('rule-learned-001'), greaterThan(y('todo-request:a-2:4')));
      expect(y('rule-learned-001'), lessThan(y('todo-pitch:a-3')));
      expect(y('rule-learned-002'), greaterThan(y('todo-setup:model')), reason: 'no item: after the others');
    });

    test('todoEntries keeps every item and adds each rule once', () {
      final items = [
        item('spec', runId: 'r-1'),
        item('rule', id: 'rule:x', ruleId: 'x', appId: null),
        item('rule', id: 'rule:gone', ruleId: 'gone', appId: null),
      ];
      final rules = [makeRule('y'), makeRule('x')];
      final entries = todoEntries(items, rules);
      expect([for (final e in entries) e.rule?.id ?? e.item!.id], ['spec:r-1', 'x', 'rule:gone', 'y']);
    });
  });

  group('T3: a request opens in a dialog', () {
    testWidgets('its parts and actions; Approve removes both rows even if the feed refresh fails',
        (tester) async {
      var changed = 0;
      final fake = todos();
      debugDefaultTargetPlatformOverride = TargetPlatform.linux;
      addTearDown(() => debugDefaultTargetPlatformOverride = null);
      tester.view.physicalSize = jan;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
        theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
        home: InboxScreen(client: fake, onChanged: () => changed++),
      ));
      await settle(tester);

      await tapKey(tester, 'rule-learned-001');
      expect(dialog, findsOneWidget);
      expect(tester.widget(dialog), isA<DocumentDialog>());
      Finder inDialog(Finder f) => find.descendant(of: dialog, matching: f);
      expect(inDialog(find.text('Buttons say what they do.')), findsOneWidget);
      for (final h in [InboxScreen.appliesHeading, InboxScreen.whyHeading, InboxScreen.correctionHeading]) {
        expect(inDialog(find.text(h)), findsOneWidget, reason: h);
      }
      expect(inDialog(find.text('a page has buttons')), findsOneWidget);
      expect(inDialog(find.text('I could not tell what it did')), findsOneWidget);
      expect(inDialog(find.textContaining('Scope: wording')), findsOneWidget);
      expect(inDialog(find.byKey(const Key('nearest-learned-001'))), findsOneWidget);
      for (final a in ['approve', 'edit', 'reject']) {
        expect(inDialog(find.byKey(Key('$a-learned-001'))), findsOneWidget, reason: a);
      }

      fake.outstandingError = const EngineUnreachable('http://127.0.0.1:8123');
      await tapKey(tester, 'approve-learned-001');
      expect(dialog, findsNothing, reason: 'acting closes the dialog');
      expect([fake.decisions.single.ruleId, fake.decisions.single.decision], ['learned-001', 'approve']);
      expect(find.textContaining('Could not read the list: Cannot reach the engine'), findsOneWidget);
      expect(find.byKey(const Key('rule-learned-001')), findsNothing, reason: 'the request leaves the list');
      expect(find.byKey(const Key('todo-rule:learned-001')), findsNothing, reason: 'the cached item leaves too');
      expect(find.byKey(const Key('rule-learned-002')), findsOneWidget);
      expect(changed, 1);
    });

    testWidgets('a decision that completes while the dialog closes leaves the home route in place', (tester) async {
      final fake = _HeldDecisionClient()..ruleList = todos().ruleList;
      await openTodos(tester, fake);
      await tapKey(tester, 'rule-learned-001');
      await tester.tap(find.byKey(const Key('approve-learned-001')));
      await tester.pump();
      expect(fake.decisionStarted, isTrue);
      expect(fake.decisions, isEmpty);

      await tester.tap(find.byKey(const Key('request-close')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 30));
      expect(dialog, findsOneWidget, reason: 'the dialog is still animating out');
      fake.reply.complete();
      await settle(tester);

      expect(fake.decisions.single.decision, 'approve');
      expect(dialog, findsNothing);
      expect(find.byType(HomeShell), findsOneWidget);
      expect(find.byType(InboxScreen), findsOneWidget);
    });

    testWidgets('a 2500-character principle scrolls and all three decision buttons stay visible', (tester) async {
      final principle = '${List.filled(49, 'Use clear labels so people can recognize actions. ').join()}'
          'Use clear labels so people can recognize controls.';
      expect(principle.length, 2500);
      final fake = todos()..ruleList = [makeRule('learned-001', principle: principle)];
      await openTodos(tester, fake, size: const Size(1280, 720));
      await tapKey(tester, 'rule-learned-001');

      void expectActionsVisible() {
        for (final action in ['approve', 'edit', 'reject']) {
          expect(find.byKey(Key('$action-learned-001')).hitTestable(), findsOneWidget, reason: action);
        }
      }

      expectActionsVisible();
      final scroll = find.descendant(of: dialog, matching: find.byKey(DocumentDialog.scrollKey));
      expect(find.descendant(of: scroll, matching: find.text(principle)), findsOneWidget);
      final viewport = find.descendant(of: scroll, matching: find.byType(Scrollable));
      await tester.drag(scroll, const Offset(0, -300));
      await settle(tester);
      expect(tester.state<ScrollableState>(viewport).position.pixels, greaterThan(0));
      expectActionsVisible();
      expect(tester.takeException(), isNull);
    });

    testWidgets('no scope: Approve is off and the dialog says to Edit; Reject needs a reason',
        (tester) async {
      final fake = await openTodos(tester, todos());
      await tapKey(tester, 'todo-rule-learned-002');
      expect(dialog, findsOneWidget);
      expect(tester.widget<FilledButton>(find.byKey(const Key('approve-learned-002'))).onPressed, isNull);
      expect(find.text('Give it a scope with Edit before you approve it.'), findsOneWidget);

      await tapKey(tester, 'reject-learned-002');
      await tester.enterText(find.byKey(const Key('reject-reason')), 'too narrow');
      await tester.pump();
      await tapKey(tester, 'reject-confirm');
      expect(dialog, findsNothing);
      expect([fake.decisions.single.decision, fake.decisions.single.reason], ['reject', 'too narrow']);
      expect(find.byKey(const Key('rule-learned-002')), findsNothing);
    });

    testWidgets('Edit sends the changed fields; a cancelled Edit keeps the dialog', (tester) async {
      final fake = await openTodos(tester, todos());
      await tapKey(tester, 'rule-learned-001');
      await tapKey(tester, 'edit-learned-001');
      await tester.tap(find.text('Cancel').last);
      await settle(tester);
      expect(dialog, findsOneWidget, reason: 'nothing was decided');
      expect(fake.decisions, isEmpty);

      await tapKey(tester, 'edit-learned-001');
      await tester.enterText(find.byKey(const Key('edit-principle')), 'Buttons name their action.');
      await tester.enterText(find.byKey(const Key('edit-reason')), 'clearer');
      await tester.pump();
      await tapKey(tester, 'edit-confirm');
      expect(dialog, findsNothing);
      expect(fake.decisions.single.decision, 'edit');
      expect(fake.decisions.single.fields?['principle'], 'Buttons name their action.');
    });

    testWidgets('a refusal shows in the dialog, which stays; the request stays', (tester) async {
      final fake = await openTodos(tester, todos());
      fake.decideError = const EngineRefused(409, 'rule state');
      await tapKey(tester, 'rule-learned-001');
      await tapKey(tester, 'approve-learned-001');
      expect(dialog, findsOneWidget);
      expect(find.descendant(of: dialog, matching: find.byKey(const Key('message'))), findsOneWidget);
      expect(find.text('This rule has already been decided. Reload the list.'), findsOneWidget);
      await tapKey(tester, 'request-close');
      expect(dialog, findsNothing);
      expect(find.byKey(const Key('rule-learned-001')), findsOneWidget);
    });
  });
}
