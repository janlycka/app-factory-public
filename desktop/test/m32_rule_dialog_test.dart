// M32 (Jan, 12 December; docs/milestones/M32.criteria.md): in a rule's dialog the nearest
// rules are chips in their status's colours that open their rule; the fields from Reason
// to the source are a two-column table; the counts a three-column table, numbers centred
// under their headings.
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'rulebook_screen_test.dart' show pumpRulebook;

FakeEngineClient book() => FakeEngineClient()
  ..ruleList = [
    makeRule('demo-001',
        principle: 'A page says what it is for.',
        status: 'approved',
        from: 'demo',
        appliesWhen: 'a page has a title',
        nearest: const [
          {'id': 'demo-002', 'principle': 'Buttons say what they do.', 'status': 'proposed'},
          {'id': 'demo-003', 'principle': 'Old wording rule.', 'status': 'retired'},
        ],
        card: ruleCardJson(from: 'demo', applied: 3, overridden: 1, notRecorded: 5)),
    makeRule('demo-002', principle: 'Buttons say what they do.', status: 'proposed', from: 'demo'),
    makeRule('demo-003', principle: 'Old wording rule.', status: 'retired', from: 'demo',
        card: ruleCardJson(from: 'demo', applied: 0, overridden: 0, notRecorded: 0, since: null)),
  ];

Future<void> open(WidgetTester tester, String principle) async {
  await tester.tap(find.text(principle).first);
  await tester.pumpAndSettle();
}

/// The rule dialog on top (the last one opened).
Finder top(Finder f) => find.descendant(of: find.byKey(const Key('rule-dialog')).last, matching: f);

void main() {
  testWidgets('C1: nearest rules as chips in their colours; a chip opens its rule (M37 B2: in the same dialog)',
      (tester) async {
    await pumpRulebook(tester, book());
    await open(tester, 'A page says what it is for.');
    for (final (id, status) in [('demo-002', 'proposed'), ('demo-003', 'retired')]) {
      final chip = top(find.byKey(Key('nearest-$id')));
      expect(chip, findsOneWidget);
      expect(find.descendant(of: chip, matching: find.text(id)), findsOneWidget);
      final chipBox = tester.widget<StatusChip>(find.descendant(of: chip, matching: find.byType(StatusChip)));
      expect(chipBox.color, ruleColor(status));
    }
    // The principle beside its chip.
    final chip = tester.getRect(top(find.byKey(const Key('nearest-demo-002'))));
    final words = tester.getRect(top(find.text('Buttons say what they do.')));
    expect(words.left, greaterThan(chip.right - 1));
    expect(words.center.dy, closeTo(chip.center.dy, 6));

    // M37 B2: the chip shows its rule in the same dialog; back returns to the one before.
    await tester.tap(top(find.byKey(const Key('nearest-demo-002'))));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rule-dialog')), findsOneWidget);
    expect(top(find.text('Rule demo-002')), findsOneWidget);

    await tester.tap(find.byKey(const Key('rule-dialog-back')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rule-dialog')), findsOneWidget);
    expect(top(find.text('Rule demo-001')), findsOneWidget);
  });

  testWidgets('C2: the fields as a table, bold labels left, values right', (tester) async {
    await pumpRulebook(tester, book());
    await open(tester, 'A page says what it is for.');
    final table = top(find.byKey(const Key('rule-fields')));
    expect(table, findsOneWidget);
    final rows = tester.widget<Table>(table).children;
    String text(Widget w) =>
        tester.widgetList<Text>(find.descendant(of: find.byWidget(w), matching: find.byType(Text))).single.data ?? '';
    final labels = [for (final r in rows) text(r.children[0])];
    expect(labels, [
      'Reason',
      'Applies when',
      'Example',
      'Example',
      'Scope',
      'Group',
      'Status',
      'Checked from',
      'Source',
    ]);
    final values = {for (final r in rows) text(r.children[0]): text(r.children[1])};
    expect(values['Reason'], 'I could not tell what it did');
    expect(values['Applies when'], 'a page has a title');
    expect(values['Status'], 'approved');
    expect(values['Source'], startsWith('From demo'));
    for (final r in rows) {
      final label = tester.widgetList<Text>(find.descendant(of: find.byWidget(r.children[0]), matching: find.byType(Text))).single;
      expect(label.style?.fontWeight, FontWeight.w700);
      final l = tester.getRect(find.byWidget(label));
      final v = tester.getRect(find.descendant(of: find.byWidget(r.children[1]), matching: find.byType(Text)));
      expect(v.left, greaterThan(l.left), reason: '${label.data}: value right of label');
    }
    expect(top(find.textContaining('Counter-example')), findsNothing, reason: 'no row for a missing field');
  });

  testWidgets('C3: the counts as three columns, numbers centred under their headings', (tester) async {
    await pumpRulebook(tester, book());
    await open(tester, 'A page says what it is for.');
    final counts = top(find.byKey(const Key('card-counts')));
    expect(counts, findsOneWidget);
    for (final (heading, value) in [('Applied in', '3 apps'), ('Overridden in', '1'), ('Earlier apps not recorded', '5')]) {
      final h = tester.getRect(find.descendant(of: counts, matching: find.text(heading)));
      final v = tester.getRect(find.descendant(of: counts, matching: find.text(value)));
      expect(v.top, greaterThanOrEqualTo(h.bottom - 1), reason: '$value under $heading');
      expect(v.center.dx, closeTo(h.center.dx, 2), reason: '$value centred under $heading');
    }
  });

  testWidgets('C3: nothing recorded yet', (tester) async {
    await pumpRulebook(tester, book());
    await open(tester, 'Old wording rule.');
    final counts = top(find.byKey(const Key('card-counts')));
    expect(find.descendant(of: counts, matching: find.text('not recorded yet')), findsOneWidget);
    expect(find.descendant(of: counts, matching: find.text('–')), findsNWidgets(2));
  });

  testWidgets('C3: a rule without a card has no counts table', (tester) async {
    await pumpRulebook(tester, book());
    await open(tester, 'Buttons say what they do.');
    expect(top(find.byKey(const Key('card-counts'))), findsNothing);
  });
}
