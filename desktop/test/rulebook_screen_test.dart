// D10: the Rulebook shows every rule with id, principle, reason, example, scope, group and
// status; filters by scope and by status; a rule opens its detail with the status
// history; Retire (needs a reason) on an approved rule.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/rule_dialogs.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<FakeEngineClient> pumpRulebook(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1400, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: RulebookScreen(client: fake)));
  await tester.pumpAndSettle();
  return fake;
}

final history = [
  {'at': '2026-12-04T09:00:00Z', 'status': 'approved', 'decision': 'seed', 'by': 'engine', 'reason': 'demo rulebook'},
];

FakeEngineClient book() => FakeEngineClient()
  ..ruleList = [
    makeRule('demo-001',
        principle: 'A page says what it is for.',
        reason: 'A visitor does not know what the tool does.',
        example: {'wrong': 'a bare form', 'fix': 'an h1'},
        scope: 'layout',
        status: 'approved',
        from: 'demo',
        history: history),
    makeRule('demo-009',
        principle: 'Pin the versions you use.',
        reason: 'Builds broke.',
        example: 'requirements without versions',
        scope: 'stack',
        status: 'approved',
        from: 'demo',
        history: history),
    makeRule('learned-001', scope: null),
    makeRule('demo-004', principle: 'An old rule.', scope: 'wording', status: 'retired', from: 'demo'),
  ];

bool shown(String principle) => find.text(principle).evaluate().isNotEmpty;

/// M26 D2: a rule opens in a dialog over the list; these find inside it and close it.
Finder inDialog(Finder f) => find.descendant(of: find.byKey(const Key('rule-dialog')), matching: f);

Future<void> closeDialog(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('rule-dialog-close')));
  await tester.pumpAndSettle();
}

Future<void> pick(WidgetTester tester, String key, String item) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
  await tester.tap(find.text(item).last);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('every rule with id, principle, reason, example, scope, group and status', (tester) async {
    final fake = await pumpRulebook(tester, book());
    expect(fake.rulesRequests, contains(null), reason: 'the Rulebook asks for every rule');

    final row = find.byKey(const Key('rule-demo-001'));
    String texts(Finder f) =>
        tester.widgetList<Text>(find.descendant(of: f, matching: find.byType(Text))).map((t) => t.data).join('\n');
    final a = texts(row);
    // M37 B1, M52 R2: the row shows the principle, the id, and scope, group and status in
    // their columns; the reason and the examples are in the rule's dialog.
    expect(a, contains('demo-001'));
    expect(a, contains('A page says what it is for.'));
    expect(a, isNot(contains('Reason: A visitor does not know what the tool does.')));
    expect(a, isNot(contains('Example: wrong: a bare form')));
    List<String> cells(Finder row) => texts(row).split('\n');
    expect(cells(row), containsAll(['layout', 'Taste', 'approved']));
    expect(cells(find.byKey(const Key('rule-demo-009'))), containsAll(['stack', 'House', 'approved']));
    expect(cells(find.byKey(const Key('rule-learned-001'))), containsAll(['no scope yet', 'no group', 'proposed']));

    expect(shown('An old rule.'), isTrue, reason: 'retired rules are in the book too');
  });

  testWidgets('filters by scope and by status', (tester) async {
    await pumpRulebook(tester, book());
    await pick(tester, 'filter-status', 'retired');
    expect(shown('An old rule.'), isTrue);
    expect(shown('A page says what it is for.'), isFalse);
    expect(shown('Pin the versions you use.'), isFalse);

    await pick(tester, 'filter-status', 'approved');
    expect(shown('A page says what it is for.'), isTrue);
    expect(shown('Pin the versions you use.'), isTrue);
    expect(shown('An old rule.'), isFalse);

    await pick(tester, 'filter-scope', 'stack');
    expect(shown('Pin the versions you use.'), isTrue);
    expect(shown('A page says what it is for.'), isFalse);

    await pick(tester, 'filter-status', 'every status');
    await pick(tester, 'filter-scope', 'no scope yet');
    expect(shown('Say what the page is for.'), isTrue);
    expect(shown('Pin the versions you use.'), isFalse);

    await pick(tester, 'filter-scope', 'every scope');
    expect(find.byKey(const Key('rule-demo-004')), findsOneWidget);
    expect(find.byKey(const Key('rule-learned-001')), findsOneWidget);
  });

  testWidgets('a rule opens its detail with the status history', (tester) async {
    await pumpRulebook(tester, book());
    await tester.tap(find.byKey(const Key('rule-demo-001')));
    await tester.pumpAndSettle();
    expect(inDialog(find.byType(RuleDetailView)), findsOneWidget);
    expect(inDialog(find.text('A page says what it is for.')), findsOneWidget);
    expect(inDialog(find.text('History')), findsOneWidget);
    expect(inDialog(find.textContaining('approved (seed, by engine): demo rulebook')), findsOneWidget);
    expect(inDialog(find.text('From demo, 04.12.26')), findsOneWidget);
  });

  testWidgets('Retire needs a reason and sends retire; it is offered only on an approved rule',
      (tester) async {
    final fake = await pumpRulebook(tester, book());
    await tester.tap(find.byKey(const Key('rule-learned-001')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('retire')), findsNothing, reason: 'a proposed rule is decided in the Inbox');
    await closeDialog(tester);

    await tester.tap(find.byKey(const Key('rule-demo-001')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('retire')));
    await tester.pumpAndSettle();
    final confirm = find.byKey(const Key('retire-confirm'));
    expect(tester.widget<ButtonStyleButton>(confirm).onPressed, isNull);
    await tester.enterText(find.byKey(const Key('retire-reason')), 'no longer true');
    await tester.pump();
    await tester.tap(confirm);
    await tester.pumpAndSettle();

    final d = fake.decisions.single;
    expect([d.ruleId, d.decision, d.reason], ['demo-001', 'retire', 'no longer true']);
    expect(inDialog(find.descendant(of: find.byKey(const Key('rule-fields')), matching: find.text('retired'))), findsOneWidget);
    expect(inDialog(find.textContaining('retired (retire, by api): no longer true')), findsOneWidget);
    expect(find.byKey(const Key('retire')), findsNothing);

    await closeDialog(tester);
    // M52 R2: the row's Status column.
    final row = find.descendant(of: find.byKey(const Key('rule-demo-001')), matching: find.text('retired'));
    expect(row, findsOneWidget, reason: 'the list reloads after the detail closes');
  });

  testWidgets('a 409 on Retire is a plain message and the detail stays', (tester) async {
    final fake = book()..decideError = const EngineRefused(409, 'rule state');
    await pumpRulebook(tester, fake);
    await tester.tap(find.byKey(const Key('rule-demo-001')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('retire')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('retire-reason')), 'old');
    await tester.pump();
    await tester.tap(find.byKey(const Key('retire-confirm')));
    await tester.pumpAndSettle();
    expect(inDialog(find.byType(RuleDetailView)), findsOneWidget);
    expect(find.text('This rule has already been decided. Reload the list.'), findsOneWidget);
  });
}
