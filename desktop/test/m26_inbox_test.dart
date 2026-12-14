// M26 D3 (docs/milestones/M26.criteria.md, ADR-027 section 3): the Inbox with the search
// (status proposed) and the rules as ~420 px cards in columns; Approve, Edit and Reject on
// each card as before.
// M58 T1-T3: the rules are rows of the one to-do list, each marked Request, full width;
// Approve, Edit and Reject are in each one's dialog.
import 'package:app_factory_desktop/engine/search_models.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<FakeEngineClient> pumpInbox(WidgetTester tester, FakeEngineClient fake, {RuleSearch? search}) async {
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: InboxScreen(client: fake, search: search)));
  await tester.pumpAndSettle();
  return fake;
}

FakeEngineClient five() => FakeEngineClient()
  ..ruleList = [
    for (var i = 1; i <= 5; i++) makeRule('learned-00$i', principle: 'Proposal $i.'),
    makeRule('demo-001', principle: 'Approved.', status: 'approved'),
  ];

void main() {
  testWidgets('one row per proposed rule, all as wide, each opening Approve, Edit and Reject', (tester) async {
    await pumpInbox(tester, five());
    final rects = [for (var i = 1; i <= 5; i++) tester.getRect(find.byKey(Key('rule-learned-00$i')))];
    for (final r in rects) {
      expect(r.width, rects.first.width);
      expect(r.left, rects.first.left, reason: 'one column');
    }
    for (var i = 1; i <= 5; i++) {
      expect(find.byKey(Key('request-tag-learned-00$i')), findsOneWidget);
      await tester.tap(find.byKey(Key('rule-learned-00$i')));
      await tester.pumpAndSettle();
      final dialog = find.byKey(const Key('request-dialog'));
      for (final action in ['approve', 'edit', 'reject']) {
        expect(find.descendant(of: dialog, matching: find.byKey(Key('$action-learned-00$i'))), findsOneWidget);
      }
      await tester.tap(find.byKey(const Key('request-close')));
      await tester.pumpAndSettle();
    }
  });

  testWidgets('the search asks with status proposed and shows only the matches, best first',
      (tester) async {
    final asked = <(String, String?)>[];
    final fake = await pumpInbox(tester, five(), search: (q, {status}) async {
      asked.add((q, status));
      return SearchResult('hybrid', ['learned-004', 'learned-002']);
    });
    await tester.enterText(find.byKey(const Key('search')), 'buttons');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(asked, [('buttons', 'proposed')]);
    expect(find.byKey(const Key('rule-learned-001')), findsNothing);
    final a = tester.getTopLeft(find.byKey(const Key('rule-learned-004')));
    final b = tester.getTopLeft(find.byKey(const Key('rule-learned-002')));
    expect(a.dy < b.dy, isTrue, reason: 'best first');

    await tester.tap(find.byKey(const Key('rule-learned-004')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('approve-learned-004')));
    await tester.pumpAndSettle();
    expect(fake.decisions.single.decision, 'approve');
    expect(find.byKey(const Key('rule-learned-004')), findsNothing, reason: 'it leaves the list');
    expect(find.byKey(const Key('rule-learned-002')), findsOneWidget);

    await tester.tap(find.byKey(const Key('search-clear')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rule-learned-001')), findsOneWidget);
  });

  testWidgets('without the engine\'s search the proposed rules\' text is searched', (tester) async {
    await pumpInbox(tester, five());
    await tester.enterText(find.byKey(const Key('search')), 'proposal 3');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rule-learned-003')), findsOneWidget);
    expect(find.byKey(const Key('rule-learned-001')), findsNothing);
    await tester.enterText(find.byKey(const Key('search')), 'nothing like it');
    await tester.pump(const Duration(milliseconds: 310));
    await tester.pumpAndSettle();
    expect(find.text('No to-do matches.'), findsOneWidget);
  });
}
