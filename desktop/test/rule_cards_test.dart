// M14 D5 (ADR-018 section 2.3): rulebook rows and the rule detail show a rule's card: the
// source line (a correction with its app; "app not recorded"; demo; by hand) and "Applied
// in N apps · overridden in M", with "K earlier apps not recorded" when there are some and
// singular words for 1; a rule without `card` shows neither line.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/ui/card_words.dart';
import 'package:app_factory_desktop/ui/rule_dialogs.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'rulebook_screen_test.dart' show inDialog, pumpRulebook;

RuleCard card(Map<String, dynamic> json) => RuleCard.fromJson(json);

/// The texts inside a rule's row, in order.
List<String> rowTexts(WidgetTester tester, String id) => [
      for (final t in tester.widgetList<Text>(
          find.descendant(of: find.byKey(Key('rule-$id')), matching: find.byType(Text))))
        t.data ?? '',
    ];

FakeEngineClient carded() => FakeEngineClient()
  ..ruleList = [
    makeRule('learned-001',
        principle: 'The add button sits next to the field.',
        status: 'approved',
        card: ruleCardJson()),
    makeRule('demo-001',
        principle: 'A page says what it is for.',
        status: 'approved',
        from: 'demo',
        card: ruleCardJson(from: 'demo', applied: 1, overridden: 0, notRecorded: 1)),
    makeRule('hand-001',
        principle: 'Dates read as words.',
        status: 'approved',
        from: 'hand',
        card: ruleCardJson(from: 'hand', applied: 0, overridden: 0, notRecorded: 0)),
    makeRule('learned-002',
        principle: 'Lost its run.',
        card: ruleCardJson(appId: null, appTitle: null, correction: null, applied: 2,
            overridden: 2, notRecorded: 0)),
    makeRule('old-001', principle: 'From an older engine.'),
  ];

void main() {
  setUp(resetSeq);

  group('the words', () {
    test('a correction with its app, without text, without app', () {
      expect(cardSourceWords(card(ruleCardJson())),
          'From your correction on Shopping list: "Put the add button next to the field"');
      expect(cardSourceWords(card(ruleCardJson(correction: null))),
          'From your correction on Shopping list');
      expect(cardSourceWords(card(ruleCardJson(appId: null, appTitle: null, correction: null))),
          'From your correction (app not recorded)');
    });

    test('demo and by hand', () {
      expect(cardSourceWords(card(ruleCardJson(from: 'demo'))), 'Demo rule, written for App Factory');
      expect(cardSourceWords(card(ruleCardJson(from: 'hand'))), 'Written by hand');
    });

    test('counts, earlier apps not recorded, singular for 1', () {
      expect(cardCountWords(card(ruleCardJson())),
          'Applied in 3 apps · overridden in 1 · 5 earlier apps not recorded');
      expect(cardCountWords(card(ruleCardJson(applied: 1, overridden: 0, notRecorded: 1))),
          'Applied in 1 app · overridden in 0 · 1 earlier app not recorded');
      expect(cardCountWords(card(ruleCardJson(applied: 2, overridden: 1, notRecorded: 0))),
          'Applied in 2 apps · overridden in 1');
    });

    test('nothing recorded yet', () {
      expect(
          cardCountWords(
              card(ruleCardJson(applied: 0, overridden: 0, notRecorded: 4, since: null))),
          'Applied in: not recorded yet');
    });
  });

  // M37 B1 (docs/milestones/M37.criteria.md): a Rulebook card shows only the principle, the
  // id and scope · group · status; the source line and the counts are in the rule's dialog.
  testWidgets('rulebook cards no longer show the source line or the counts (M37 B1)', (tester) async {
    await pumpRulebook(tester, carded());
    for (final id in ['learned-001', 'demo-001', 'hand-001', 'learned-002', 'old-001']) {
      final texts = rowTexts(tester, id);
      expect(texts.where((t) => t.startsWith('Applied in')), isEmpty, reason: id);
      expect(texts.where((t) => t.startsWith('From your correction') || t == 'Written by hand'), isEmpty, reason: id);
    }
    expect(find.byKey(const Key('card-source')), findsNothing);
    expect(find.byKey(const Key('card-counts')), findsNothing);
  });

  testWidgets('the rule detail shows both lines under the principle', (tester) async {
    await pumpRulebook(tester, carded());
    await tester.tap(find.text('The add button sits next to the field.'));
    await tester.pumpAndSettle();
    expect(inDialog(find.byType(RuleDetailView)), findsOneWidget);
    expect(inDialog(find.text('From your correction on Shopping list: "Put the add button next to the field"')),
        findsOneWidget);
    // M32: the counts as a table (m32_rule_dialog_test checks its layout).
    for (final s in ['Applied in', '3 apps', 'Overridden in', '1', 'Earlier apps not recorded', '5']) {
      expect(find.descendant(of: inDialog(find.byKey(const Key('card-counts'))), matching: find.text(s)), findsOneWidget);
    }
    final principleY = tester.getTopLeft(inDialog(find.text('The add button sits next to the field.'))).dy;
    final sourceY = tester.getTopLeft(inDialog(find.byKey(const Key('card-source')))).dy;
    final countsY = tester.getTopLeft(inDialog(find.byKey(const Key('card-counts')))).dy;
    expect(principleY < sourceY && sourceY < countsY, isTrue);
    // M64 integration: a rule with no history shows no empty History section.
    expect(inDialog(find.text('History')), findsNothing);
  });

  testWidgets('the detail of a rule without a card shows neither line', (tester) async {
    await pumpRulebook(tester, carded());
    await tester.tap(find.text('From an older engine.'));
    await tester.pumpAndSettle();
    expect(inDialog(find.byType(RuleDetailView)), findsOneWidget);
    expect(inDialog(find.byKey(const Key('card-source'))), findsNothing);
    expect(inDialog(find.byKey(const Key('card-counts'))), findsNothing);
  });
}
