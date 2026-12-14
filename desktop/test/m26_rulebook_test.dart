// M26 D2 (docs/milestones/M26.criteria.md, ADR-027 sections 3 and 4): the Rulebook with the
// search bar (the status of the current filter), the rules as ~420 px cards in columns, the
// filters in the ribbon (M52: the filters in a glass pane, the rules a table), and a rule opening in a dialog with its history, nearest rules,
// Retire and Edit, same keys and results as its page.
import 'package:app_factory_desktop/engine/search_models.dart';
import 'package:app_factory_desktop/ui/card_grid.dart' show SearchBarRow;
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/rule_dialogs.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'rulebook_screen_test.dart' show closeDialog, inDialog, pick;

/// M34: a list screen's page sits in a sheet; positions count from the sheet's edge.
Rect pageSheet(WidgetTester tester) => tester.getRect(find.byKey(const Key('page-sheet')));

Future<void> pumpBook(WidgetTester tester, FakeEngineClient fake, {RuleSearch? search}) async {
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: RulebookScreen(client: fake, search: search)));
  await tester.pumpAndSettle();
}

FakeEngineClient nine() => FakeEngineClient()
  ..ruleList = [
    for (var i = 1; i <= 9; i++)
      makeRule('demo-00$i',
          principle: 'Rule number $i.',
          status: i <= 6 ? 'approved' : 'proposed',
          from: 'demo',
          nearest: i == 1
              ? [
                  {'id': 'demo-002', 'principle': 'Rule number 2.', 'status': 'approved'},
                ]
              : const [],
          history: [
            {'at': '2026-12-04T09:00:00Z', 'status': 'approved', 'decision': 'seed', 'by': 'engine', 'reason': 'seeded'},
          ]),
  ];

Finder inPane(Finder f) => find.descendant(of: find.byKey(const Key('rules-panel')), matching: f);
Finder inRibbon(Finder f) => find.descendant(of: find.byKey(const Key('page-header')), matching: f);

List<String> shownIds(WidgetTester tester) {
  final found = [
    for (final e in find.byWidgetPredicate((w) => w is InkWell && w.key is ValueKey<String> &&
        (w.key! as ValueKey<String>).value.startsWith('rule-')).evaluate())
      ((e.widget.key! as ValueKey<String>).value.substring(5), tester.getTopLeft(find.byWidget(e.widget))),
  ]..sort((a, b) => a.$2.dy != b.$2.dy ? a.$2.dy.compareTo(b.$2.dy) : a.$2.dx.compareTo(b.$2.dx));
  return [for (final f in found) f.$1];
}

void main() {
  // M52 R2 (was: ~420 px cards in columns): the rules are rows of a table on the white
  // sheet, one under the other, the sheet's full width.
  testWidgets('rules as table rows, one per line, the sheet\'s width', (tester) async {
    await pumpBook(tester, nine());
    final rects = [for (var i = 1; i <= 9; i++) tester.getRect(find.byKey(Key('rule-demo-00$i')))];
    final sheet = pageSheet(tester);
    for (final r in rects) {
      expect(r.width, rects.first.width);
      expect(r.left, sheet.left);
      expect(r.right, sheet.right);
    }
    expect({for (final r in rects) r.top}, hasLength(9), reason: 'one per line');
    // The search bar is in the glass pane, left of the sheet.
    expect(tester.getRect(find.byType(SearchBarRow)).right, lessThanOrEqualTo(sheet.left));
  });

  // M52 R1 (was: in the ribbon): the filters sit in the glass pane.
  testWidgets('the filters sit in the glass pane, each (i) right of its dropdown', (tester) async {
    await pumpBook(tester, nine());
    for (final (key, topic) in [('filter-scope', HelpTopic.rulebookScope), ('filter-status', HelpTopic.rulebookStatus)]) {
      expect(inRibbon(find.byKey(Key(key))), findsNothing, reason: key);
      final box = tester.getRect(inPane(find.byKey(Key(key))));
      final help = tester.getRect(inPane(find.byKey(Key('help-${topic.name}'))));
      expect(help.left, greaterThanOrEqualTo(box.right), reason: key);
      expect(help.center.dy, closeTo(box.center.dy, 4), reason: key);
    }
  });

  testWidgets('the search asks with the status filter and shows only matches, best first',
      (tester) async {
    final asked = <(String, String?)>[];
    await pumpBook(tester, nine(), search: (q, {status}) async {
      asked.add((q, status));
      return SearchResult('hybrid', ['demo-005', 'demo-002', 'demo-008']);
    });
    await tester.enterText(find.byKey(const Key('search')), 'heading');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(asked, [('heading', null)]);
    expect(shownIds(tester), ['demo-005', 'demo-002', 'demo-008']);

    await pick(tester, 'filter-status', 'approved');
    expect(asked.last, ('heading', 'approved'), reason: 'the status of the current filter');
    expect(shownIds(tester), ['demo-005', 'demo-002'], reason: 'and the filter still applies');

    await tester.tap(find.byKey(const Key('search-clear')));
    await tester.pumpAndSettle();
    expect(shownIds(tester), hasLength(6));
  });

  testWidgets('no match says so', (tester) async {
    await pumpBook(tester, nine(), search: (q, {status}) async => const SearchResult('keywords', []));
    await tester.enterText(find.byKey(const Key('search')), 'zebra');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(find.text('No rules match.'), findsOneWidget);
  });

  testWidgets('a rule opens in a dialog with its history and nearest rules; Retire as on its page',
      (tester) async {
    final fake = nine();
    await pumpBook(tester, fake);
    await tester.tap(find.byKey(const Key('rule-demo-001')));
    await tester.pumpAndSettle();
    expect(find.byType(Dialog), findsOneWidget);
    expect(inDialog(find.byType(RuleDetailView)), findsOneWidget);
    expect(inDialog(find.text('Nearest rules')), findsOneWidget);
    // M32: a chip with the id, the principle beside it.
    expect(inDialog(find.byKey(const Key('nearest-demo-002'))), findsOneWidget);
    expect(inDialog(find.text('Rule number 2.')), findsOneWidget);
    expect(inDialog(find.text('History')), findsOneWidget);
    expect(inDialog(find.textContaining('approved (seed, by engine): seeded')), findsOneWidget);

    await tester.tap(inDialog(find.byKey(const Key('retire'))));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('retire-reason')), 'too strict');
    await tester.pump();
    await tester.tap(find.byKey(const Key('retire-confirm')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    expect([d.ruleId, d.decision, d.reason], ['demo-001', 'retire', 'too strict']);
    expect(inDialog(find.descendant(of: find.byKey(const Key('rule-fields')), matching: find.text('retired'))), findsOneWidget);

    await closeDialog(tester);
    expect(find.byType(Dialog), findsNothing);
    // M52 R2: the row's Status column.
    expect(tester.widget<Text>(find.byKey(const Key('rule-status-demo-001'))).data, 'retired',
        reason: 'the list reloads after the dialog closes');
  });

  testWidgets('a proposed rule can be edited from its dialog, as in the Inbox', (tester) async {
    final fake = nine();
    var changed = 0;
    tester.view.physicalSize = const Size(1920, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(home: RulebookScreen(client: fake, onChanged: () => changed++)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('rule-demo-001')));
    await tester.pumpAndSettle();
    expect(inDialog(find.byKey(const Key('edit'))), findsNothing, reason: 'an approved rule is retired, not edited');
    await closeDialog(tester);

    await tester.tap(find.byKey(const Key('rule-demo-008')));
    await tester.pumpAndSettle();
    expect(inDialog(find.byKey(const Key('retire'))), findsNothing);
    await tester.tap(inDialog(find.byKey(const Key('edit'))));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('edit-principle')), 'Rule eight, clearer.');
    await tester.enterText(find.byKey(const Key('edit-reason')), 'clearer');
    await tester.pump();
    await tester.tap(find.byKey(const Key('edit-confirm')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    expect([d.ruleId, d.decision, d.reason, d.fields?['principle']],
        ['demo-008', 'edit', 'clearer', 'Rule eight, clearer.']);
    expect(changed, 1);
    expect(inDialog(find.descendant(of: find.byKey(const Key('rule-fields')), matching: find.text('approved'))), findsOneWidget);
  });
}
