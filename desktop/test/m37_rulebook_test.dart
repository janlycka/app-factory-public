// M37 B1–B3 (docs/milestones/M37.criteria.md). B1: each Rulebook card is tinted glass in its
// rule's colour, showing only the principle cut to one line as its title, the id under it,
// and under that scope, group and status on one line. B2: in a rule's dialog a nearest
// rule's chip shows that rule in the same dialog, with a back arrow to the rule before;
// closing closes the one dialog. B3: a New rule button at the bottom left opens a form
// (principle, reason, applies when, an example, scope, group, checked from; principle,
// reason and scope needed) that sends the rule to `POST /rules`; a refused field is named.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'rulebook_screen_test.dart' show pumpRulebook;

const long = 'A page says in one sentence what it is for, at the top, before anything else, '
    'so that a visitor who lands on it from a link knows at once whether it is the page they want.';

FakeEngineClient book() => FakeEngineClient()
  ..ruleList = [
    makeRule('demo-001',
        principle: long,
        scope: 'layout',
        status: 'approved',
        from: 'demo',
        nearest: const [
          {'id': 'demo-002', 'principle': 'Buttons say what they do.', 'status': 'proposed'},
        ]),
    makeRule('demo-002',
        principle: 'Buttons say what they do.',
        scope: 'wording',
        status: 'proposed',
        from: 'demo',
        nearest: const [
          {'id': 'demo-003', 'principle': 'Pin the versions you use.', 'status': 'retired'},
        ]),
    makeRule('demo-003', principle: 'Pin the versions you use.', scope: 'stack', status: 'retired', from: 'demo'),
  ];

Finder card(String id) => find.byKey(Key('rule-$id'));
final dialog = find.byKey(const Key('rule-dialog'));
Finder inDialog(Finder f) => find.descendant(of: dialog, matching: f);

Future<void> pumpBook(WidgetTester tester, FakeEngineClient fake) async {
  await pumpRulebook(tester, fake);
}

Future<void> type(WidgetTester tester, String key, String text) async {
  await tester.enterText(find.byKey(Key(key)), text);
  await tester.pump();
}

Future<void> pick(WidgetTester tester, String key, String item) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
  await tester.tap(find.text(item).last);
  await tester.pumpAndSettle();
}

FilledButton save(WidgetTester tester) => tester.widget<FilledButton>(find.byKey(const Key('new-rule-save')));

void main() {
  group('B1 glass cards (M52 R2: table rows)', () {
    // M52 R2 (was: each card tinted glass): a row of the table on the white sheet, its
    // rule's colour the dot before its status.
    testWidgets('each row\'s dot in its rule\'s colour, on the white sheet', (tester) async {
      final fake = book();
      await pumpBook(tester, fake);
      for (final r in fake.ruleList) {
        expect(tester.widget<StateDot>(find.byKey(Key('rule-dot-${r.id}'))).color,
            PearlCard.dotColor(ruleColor(r.status).stripe), reason: r.id);
        expect(find.descendant(of: find.byKey(const Key('page-sheet')), matching: card(r.id)), findsOneWidget);
        expect(find.ancestor(of: card(r.id), matching: find.byType(GlassPanel)), findsNothing, reason: r.id);
      }
    });

    // M52 R2 (was: three lines, the principle, the id, then scope · group · status): one
    // line, the principle cut, the id after it, then a cell per column, left to right.
    testWidgets('one line: the principle cut, the id, then status, scope, group and the rest',
        (tester) async {
      await pumpBook(tester, book());
      final c = card('demo-001');
      final texts = tester.widgetList<Text>(find.descendant(of: c, matching: find.byType(Text))).toList();
      expect(texts.map((t) => t.data).take(5), [long, '   ·   demo-001', 'approved', 'layout', 'Taste']);
      final title = texts.first;
      expect(title.maxLines, 1);
      expect(title.overflow, TextOverflow.ellipsis);
      for (final t in texts) {
        expect(t.maxLines, 1, reason: '${t.data}: one line');
      }
      // In that order, left to right, on one line.
      final lefts = [for (final t in texts) tester.getRect(find.byWidget(t)).left];
      expect(lefts, orderedEquals([...lefts]..sort()));
      // No reason, example or source on the card.
      expect(find.descendant(of: c, matching: find.textContaining('Reason')), findsNothing);
      expect(find.descendant(of: c, matching: find.textContaining('Example')), findsNothing);
      // The title is cut, not wrapped: one line tall.
      final h = tester.getSize(find.byWidget(title)).height;
      expect(h, lessThan(30));
    });

    testWidgets('meta words: no scope yet and no group', (tester) async {
      final fake = FakeEngineClient()..ruleList = [makeRule('learned-001', scope: null)];
      await pumpBook(tester, fake);
      for (final words in ['no scope yet', 'no group', 'proposed']) {
        expect(find.descendant(of: card('learned-001'), matching: find.text(words)), findsOneWidget, reason: words);
      }
    });

    testWidgets('a card opens its rule', (tester) async {
      await pumpBook(tester, book());
      await tester.tap(card('demo-002'));
      await tester.pumpAndSettle();
      expect(inDialog(find.text('Rule demo-002')), findsOneWidget);
    });
  });

  group('B2 one dialog', () {
    testWidgets('a nearest chip shows its rule in the same dialog, back returns, close closes it', (tester) async {
      await pumpBook(tester, book());
      await tester.tap(card('demo-001'));
      await tester.pumpAndSettle();
      expect(dialog, findsOneWidget);
      expect(find.byKey(const Key('rule-dialog-back')), findsNothing, reason: 'nothing to go back to yet');

      await tester.tap(inDialog(find.byKey(const Key('nearest-demo-002'))));
      await tester.pumpAndSettle();
      expect(dialog, findsOneWidget, reason: 'no second dialog');
      expect(find.byType(Dialog), findsOneWidget);
      expect(inDialog(find.text('Rule demo-002')), findsOneWidget);
      expect(inDialog(find.text('Buttons say what they do.')), findsWidgets);

      // One more step: demo-002's nearest, demo-003.
      await tester.tap(inDialog(find.byKey(const Key('nearest-demo-003'))));
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsOneWidget);
      expect(inDialog(find.text('Rule demo-003')), findsOneWidget);
      expect(inDialog(find.text('Back to rule demo-002')), findsOneWidget);

      await tester.tap(find.byKey(const Key('rule-dialog-back')));
      await tester.pumpAndSettle();
      expect(inDialog(find.text('Rule demo-002')), findsOneWidget);
      await tester.tap(find.byKey(const Key('rule-dialog-back')));
      await tester.pumpAndSettle();
      expect(inDialog(find.text('Rule demo-001')), findsOneWidget);
      expect(find.byKey(const Key('rule-dialog-back')), findsNothing);

      // Walk forward again, then close: the one dialog goes.
      await tester.tap(inDialog(find.byKey(const Key('nearest-demo-002'))));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('rule-dialog-close')));
      await tester.pumpAndSettle();
      expect(dialog, findsNothing);
      expect(find.byType(Dialog), findsNothing);
    });

    testWidgets('the back arrow is at the top left of the dialog, under its title', (tester) async {
      await pumpBook(tester, book());
      await tester.tap(card('demo-001'));
      await tester.pumpAndSettle();
      await tester.tap(inDialog(find.byKey(const Key('nearest-demo-002'))));
      await tester.pumpAndSettle();
      final back = tester.getRect(find.byKey(const Key('rule-dialog-back')));
      // M59 (Jan): the description is the dialog's heading; the id is a small line under the back arrow.
      final title = tester.getRect(inDialog(find.text('Buttons say what they do.')).first);
      final id = tester.getRect(inDialog(find.text('Rule demo-002')));
      expect(back.top, greaterThanOrEqualTo(title.bottom - 1));
      expect(back.bottom, lessThanOrEqualTo(id.top + 1));
      expect(back.left, closeTo(title.left, 12));
      expect(find.descendant(of: find.byKey(const Key('rule-dialog-back')), matching: find.byIcon(Icons.arrow_back)),
          findsOneWidget);
    });
  });

  group('B3 New rule', () {
    // M52 R1 (was: at the bottom left of the page): in the glass pane, under the filters.
    testWidgets('the button sits in the glass pane, under the filters', (tester) async {
      await pumpBook(tester, book());
      final pane = find.byKey(const Key('rules-panel'));
      expect(find.descendant(of: pane, matching: find.byKey(const Key('new-rule'))), findsOneWidget);
      final b = tester.getRect(find.byKey(const Key('new-rule')));
      expect(b.top, greaterThan(tester.getRect(find.byKey(const Key('filter-status'))).bottom));
      expect(find.descendant(of: find.byKey(const Key('new-rule')), matching: find.text('New rule')), findsOneWidget);
    });

    testWidgets('the form: principle, reason and scope needed; it sends every field; the rule shows',
        (tester) async {
      final fake = book();
      await pumpBook(tester, fake);
      await tester.tap(find.byKey(const Key('new-rule')));
      await tester.pumpAndSettle();
      for (final k in [
        'new-rule-principle',
        'new-rule-reason',
        'new-rule-applies-when',
        'new-rule-example',
        'new-rule-group',
        'new-rule-scope-any',
        'new-rule-checkable-from',
      ]) {
        expect(find.byKey(Key(k)), findsOneWidget, reason: k);
      }
      expect(save(tester).onPressed, isNull);
      await type(tester, 'new-rule-principle', 'Every screen has a way back.');
      expect(save(tester).onPressed, isNull, reason: 'reason and scope missing');
      await type(tester, 'new-rule-reason', 'I got stuck on the result page.');
      expect(save(tester).onPressed, isNull, reason: 'scope missing');
      await type(tester, 'new-rule-applies-when', 'a page is opened on top');
      await type(tester, 'new-rule-example', 'the result page had no back arrow');
      // The group narrows the scopes; a scope sets its group.
      await pick(tester, 'new-rule-group', 'House');
      await tester.tap(find.byKey(const Key('new-rule-scope-house')));
      await tester.pumpAndSettle();
      expect(find.text('flows'), findsNothing, reason: 'a taste scope is not offered under House');
      await tester.tap(find.text('known-bugs').last);
      await tester.pumpAndSettle();
      await pick(tester, 'new-rule-group', 'Taste');
      await pick(tester, 'new-rule-scope-taste', 'flows');
      await pick(tester, 'new-rule-checkable-from', 'a screenshot');
      expect(save(tester).onPressed, isNotNull);

      await tester.tap(find.byKey(const Key('new-rule-save')));
      await tester.pumpAndSettle();
      expect(fake.createdRules, [
        {
          'principle': 'Every screen has a way back.',
          'reason': 'I got stuck on the result page.',
          'scope': 'flows',
          'applies_when': 'a page is opened on top',
          'example': 'the result page had no back arrow',
          'group': 'taste',
          'checkable_from': 'screenshot',
        },
      ]);
      // Nothing in the request sets the status or the id.
      expect(fake.createdRules.single.keys, isNot(contains('status')));
      expect(fake.createdRules.single.keys, isNot(contains('id')));
      expect(find.byKey(const Key('new-rule-dialog')), findsNothing, reason: 'the form closes');
      expect(card('hand-001'), findsOneWidget, reason: 'the list reloads with the new rule');
      final saved = tester.widget<Text>(find.byKey(const Key('new-rule-saved')));
      expect(saved.data, contains('hand-001'));
      expect(saved.data, contains('To-dos'));
      expect(tester.widget<StateDot>(find.byKey(const Key('rule-dot-hand-001'))).color,
          PearlCard.dotColor(ruleColor('proposed').stripe));
    });

    testWidgets('only the principle, reason and scope: the optional fields are not sent', (tester) async {
      final fake = book();
      await pumpBook(tester, fake);
      await tester.tap(find.byKey(const Key('new-rule')));
      await tester.pumpAndSettle();
      await type(tester, 'new-rule-principle', 'Short.');
      await type(tester, 'new-rule-reason', 'Because.');
      await pick(tester, 'new-rule-scope-any', 'stack');
      await tester.tap(find.byKey(const Key('new-rule-save')));
      await tester.pumpAndSettle();
      final sent = fake.createdRules.single;
      expect(sent['applies_when'], isNull);
      expect(sent['example'], isNull);
      expect(sent['group'], 'house', reason: 'the scope set its group');
      expect(sent['checkable_from'], 'diff');
    });

    testWidgets('a field the engine refuses is named in place; the form stays open', (tester) async {
      final fake = book()..createRuleError = const EngineRefused(422, 'invalid rule', ['principle']);
      await pumpBook(tester, fake);
      await tester.tap(find.byKey(const Key('new-rule')));
      await tester.pumpAndSettle();
      await type(tester, 'new-rule-principle', 'x');
      await type(tester, 'new-rule-reason', 'y');
      await pick(tester, 'new-rule-scope-any', 'layout');
      await tester.tap(find.byKey(const Key('new-rule-save')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('new-rule-dialog')), findsOneWidget);
      final message = tester.widget<Text>(find.byKey(const Key('new-rule-message')));
      expect(message.data, contains('principle'));
      expect(find.text('Not accepted'), findsOneWidget, reason: 'marked on the field');
      expect(card('hand-001'), findsNothing);
    });

    testWidgets('Cancel sends nothing', (tester) async {
      final fake = book();
      await pumpBook(tester, fake);
      await tester.tap(find.byKey(const Key('new-rule')));
      await tester.pumpAndSettle();
      await type(tester, 'new-rule-principle', 'x');
      await tester.tap(find.byKey(const Key('new-rule-cancel')));
      await tester.pumpAndSettle();
      expect(fake.createdRules, isEmpty);
      expect(find.byKey(const Key('new-rule-saved')), findsNothing);
    });
  });
}
