// M33 (Jan, 12 December; docs/milestones/M33.criteria.md): Apps without its "New idea"
// button; the Rulebook's rules under one heading per scope (M52: a table ordered by scope).
import 'package:app_factory_desktop/engine/search_models.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm26_apps_test.dart' show apps, pumpApps, rectOf;
import 'm29_trust_table_test.dart' show trust;
import 'm26_rulebook_test.dart' show pumpBook;

/// M34: a list screen's page sits in a sheet; positions count from the sheet's edge.
Rect pageSheet(WidgetTester tester) => tester.getRect(find.byKey(const Key('page-sheet')));

FakeEngineClient scoped() => FakeEngineClient()
  ..ruleList = [
    makeRule('w-1', principle: 'Wording one.', scope: 'wording', status: 'approved'),
    makeRule('l-1', principle: 'Layout one.', scope: 'layout', status: 'approved'),
    makeRule('n-1', principle: 'No scope one.', scope: null, status: 'proposed'),
    makeRule('w-2', principle: 'Wording two.', scope: 'wording', status: 'proposed'),
    makeRule('k-1', principle: 'Known bug one.', scope: 'known-bugs', status: 'approved'),
  ];

/// M52 R2: the rule rows, top to bottom (no scope headings any more).
List<String> sections(WidgetTester tester) {
  final found = <(String, double)>[];
  for (final e in find.byWidgetPredicate((w) => w is InkWell && '${w.key}'.startsWith("[<'rule-")).evaluate()) {
    final k = (e.widget.key! as ValueKey<String>).value;
    found.add((k, tester.getTopLeft(find.byWidget(e.widget)).dy));
  }
  found.sort((a, b) => a.$2.compareTo(b.$2));
  return [for (final f in found) f.$1];
}

void main() {
  setUp(resetSeq);

  for (final width in [1600.0, 1200.0, 800.0]) {
    testWidgets('C1: no "New idea" on Apps at $width px', (tester) async {
      // M34: the window grows by the sheet's navy margin, so the page keeps [width].
      await pumpApps(tester, apps(3)..trustValue = trust, size: Size(width + 2 * PageSheet.margin, 1200));
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('apps-new-idea')), findsNothing);
      expect(find.text('New idea'), findsNothing);
      // M37 P1: the search starts the control panel, inside its 24 px padding (the trust
      // table moved into the panel too: m37_apps_test).
      final panel = rectOf(tester, find.byKey(const Key('control-panel')));
      expect(rectOf(tester, find.byKey(const Key('search'))).left, closeTo(panel.left + 24, 1));
    });
  }

  // M52 R2 (Jan, 13 December): the scope headings gave way to a table with a Scope column;
  // at first the table is ordered by it, in the scopes' order, "no scope yet" last.
  testWidgets('C2: at first by scope in the scope order, "no scope yet" last', (tester) async {
    await pumpBook(tester, scoped());
    expect(sections(tester), ['rule-l-1', 'rule-w-1', 'rule-w-2', 'rule-k-1', 'rule-n-1']);
    expect(find.byKey(const Key('scope-none')), findsNothing, reason: 'no headings');
    expect(tester.widget<Text>(find.byKey(const Key('rule-scope-n-1'))).data, 'no scope yet');
  });

  testWidgets('C2: the search order within a scope', (tester) async {
    await pumpBook(tester, scoped(),
        search: (q, {status}) async => const SearchResult('hybrid', ['w-2', 'n-1', 'w-1']));
    await tester.enterText(find.byKey(const Key('search')), 'wording');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(sections(tester), ['rule-w-2', 'rule-w-1', 'rule-n-1']);
  });
}
