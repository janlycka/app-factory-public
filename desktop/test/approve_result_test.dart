// D6: the result approval screen shows checks, remaining findings (each with its rule
// id), the builder's assumptions and the cost; Accept sends accept; Correct needs both a
// correction and a reason before it is enabled.
// D11: the remaining findings are grouped as Taste and House, code-found ones are marked,
// and the screen says how many findings were dropped for citing no approved rule.
// D13: the screen lists the rules this run did not apply (`overridden`).
// D16 (ADR-009): the screen lists the run's criteria, each passed, failed (with the
// detail) or not run, from the matching `criterion:<id>` check item.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'result_details_test.dart' show openDetails;

ResultPending result({double? known = 0.42, int unknown = 0}) => ResultPending.fromJson({
      'kind': 'result',
      'build': {'summary': 'round 1: wrote index.html', 'assumptions': ['one page']},
      'checks': {
        'passed': false,
        'items': [
          {'name': 'index-exists', 'passed': true, 'detail': ''},
          {'name': 'html-valid', 'passed': false, 'detail': 'missing title'},
        ],
      },
      'findings': [
        {'rule_id': 'R-007', 'what': 'No heading', 'reason': 'Pages need a title'},
      ],
      'assumptions': ['a single static page is enough'],
      'cost': {'known_usd': known, 'unknown_calls': unknown},
    });

Future<FakeEngineClient> pumpResult(WidgetTester tester, ResultPending r) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(home: ApproveResultScreen(client: fake, runId: 'r1', result: r)));
  await tester.pumpAndSettle();
  return fake;
}

bool enabled(WidgetTester tester, String key) =>
    tester.widget<ButtonStyleButton>(find.byKey(Key(key))).onPressed != null;

void main() {
  testWidgets('shows checks, findings with rule ids, assumptions and cost', (tester) async {
    await pumpResult(tester, result());
    expect(find.text('Checks: some failed'), findsOneWidget);
    expect(find.text('✓ index-exists'), findsNothing, reason: 'M14: a passing check is in Details');
    await openDetails(tester);
    expect(find.text('✓ index-exists'), findsOneWidget);
    expect(find.text('✗ html-valid: missing title'), findsOneWidget);
    expect(find.text('No heading'), findsOneWidget);
    expect(find.text('rule R-007: Pages need a title'), findsOneWidget);
    expect(find.text('• a single static page is enough'), findsOneWidget);
    expect(find.text('Cost so far: \$0.42'), findsOneWidget);
  });

  testWidgets('an unknown cost is shown as unknown, never 0', (tester) async {
    await pumpResult(tester, result(known: 0, unknown: 2));
    expect(find.text('Cost so far: unknown'), findsOneWidget);
  });

  testWidgets('Accept sends accept', (tester) async {
    final fake = await pumpResult(tester, result());
    await tester.tap(find.byKey(const Key('accept')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.kind, 'result');
    expect(fake.answers.single.answer, {'decision': 'accept'});
  });

  testWidgets('Correct needs a correction and a reason before it is enabled', (tester) async {
    final fake = await pumpResult(tester, result());
    expect(enabled(tester, 'correct'), isFalse);

    await tester.enterText(find.byKey(const Key('correction')), 'Add a heading');
    await tester.pump();
    expect(enabled(tester, 'correct'), isFalse, reason: 'a correction alone is not enough');

    await tester.enterText(find.byKey(const Key('reason')), '   ');
    await tester.pump();
    expect(enabled(tester, 'correct'), isFalse, reason: 'a blank reason is no reason');

    await tester.enterText(find.byKey(const Key('correction')), '');
    await tester.enterText(find.byKey(const Key('reason')), 'Pages need a title');
    await tester.pump();
    expect(enabled(tester, 'correct'), isFalse, reason: 'a reason alone is not enough');

    await tester.enterText(find.byKey(const Key('correction')), 'Add a heading');
    await tester.pump();
    expect(enabled(tester, 'correct'), isTrue);

    await tester.tap(find.byKey(const Key('correct')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {
      'decision': 'correct',
      'correction': 'Add a heading',
      'reason': 'Pages need a title',
    });
  });

  ResultPending grouped({int? dropped = 2}) => ResultPending.fromJson({
        'kind': 'result',
        'build': {'summary': 'wrote index.html'},
        'checks': {'passed': true, 'items': []},
        'findings': [
          {'rule_id': 'demo-001', 'what': 'No heading', 'reason': 'Say what it is for',
           'scope': 'layout', 'group': 'taste', 'source': 'model'},
          {'rule_id': 'demo-009', 'what': 'matches the rule\'s check in index.html',
           'reason': 'Pin versions', 'scope': 'stack', 'group': 'house', 'source': 'code'},
          {'rule_id': 'demo-002', 'what': 'Vague button', 'reason': 'Name the action',
           'scope': 'wording', 'group': 'taste', 'source': 'model'},
        ],
        'dropped': ?dropped,
        'assumptions': [],
        'cost': {'known_usd': 0.0, 'unknown_calls': 0},
      });

  testWidgets('D11: findings grouped as Taste and House, code-found marked, dropped counted',
      (tester) async {
    await pumpResult(tester, grouped());
    expect(find.text('Taste (2)'), findsOneWidget);
    expect(find.text('House (1)'), findsOneWidget);
    final taste = tester.getTopLeft(find.text('Taste (2)')).dy;
    final house = tester.getTopLeft(find.text('House (1)')).dy;
    double y(String t) => tester.getTopLeft(find.text(t)).dy;
    expect(y('No heading'), allOf(greaterThan(taste), lessThan(house)));
    expect(y('Vague button'), allOf(greaterThan(taste), lessThan(house)));
    expect(y("matches the rule's check in index.html"), greaterThan(house));

    expect(find.text('found by code'), findsOneWidget);
    final mark = find.ancestor(of: find.text('found by code'), matching: find.byType(ListTile));
    expect(find.descendant(of: mark, matching: find.text("matches the rule's check in index.html")),
        findsOneWidget);

    await openDetails(tester); // M14: the dropped count is in Details
    expect(find.text('2 findings were dropped: they cited no approved rule.'), findsOneWidget);
  });

  testWidgets('D11: one dropped finding, and none', (tester) async {
    await pumpResult(tester, grouped(dropped: 1));
    await openDetails(tester);
    expect(find.text('1 finding was dropped: it cited no approved rule.'), findsOneWidget);
    await tester.pumpWidget(Container());
    await pumpResult(tester, grouped(dropped: 0));
    await openDetails(tester);
    expect(find.text('No findings were dropped for citing no approved rule.'), findsOneWidget);
  });

  testWidgets('D11: an older engine without group, source or dropped still shows the findings',
      (tester) async {
    await pumpResult(tester, result());
    expect(find.text('No heading'), findsOneWidget);
    expect(find.textContaining('Taste'), findsNothing);
    expect(find.textContaining('dropped'), findsNothing);
    expect(find.text('found by code'), findsNothing);
  });

  testWidgets('D13: lists the rules this run did not apply', (tester) async {
    final r = ResultPending.fromJson({
      'kind': 'result',
      'build': {'summary': 'wrote index.html'},
      'checks': {'passed': true, 'items': []},
      'findings': [],
      'overridden': [
        {'rule_id': 'demo-001', 'principle': 'Every page has a heading',
         'why': 'The idea asks for **no heading**'},
      ],
      'assumptions': [],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });
    await pumpResult(tester, r);
    expect(find.text('Rules this run did not apply'), findsOneWidget);
    expect(find.text('demo-001: Every page has a heading'), findsOneWidget);
    expect(find.text('The idea asks for **no heading**'), findsOneWidget);
  });

  testWidgets('D13: no overridden rule (or an older engine) shows no such section',
      (tester) async {
    await pumpResult(tester, result());
    expect(find.text('Rules this run did not apply'), findsNothing);
  });

  ResultPending withCriteria() => ResultPending.fromJson({
        'kind': 'result',
        'build': {'summary': 'wrote index.html'},
        'checks': {
          'passed': false,
          'items': [
            {'name': 'index-exists', 'passed': true, 'detail': ''},
            {'name': 'criterion:c01', 'passed': true, 'detail': ''},
            {'name': 'criterion:c02', 'passed': false, 'detail': 'expect 1 text: no match'},
          ],
        },
        'findings': [],
        'assumptions': [],
        'cost': {'known_usd': 0.0, 'unknown_calls': 0},
        'criteria': [
          {'id': 'c01', 'says': 'Adding an item shows it', 'steps': [], 'expect': []},
          {'id': 'c02', 'says': 'Items survive a reload', 'steps': [], 'expect': []},
          {'id': 'c03', 'says': 'Done items are struck out', 'steps': [], 'expect': []},
        ],
      });

  testWidgets('D16: criteria passed, failed with detail, and not run', (tester) async {
    await pumpResult(tester, withCriteria());
    expect(find.text('Criteria: 1 of 3 passed'), findsOneWidget);
    expect(find.text('✓ Adding an item shows it'), findsOneWidget);
    expect(find.text('✗ Items survive a reload: expect 1 text: no match'), findsOneWidget);
    expect(find.text('– Done items are struck out: not run'), findsOneWidget);
    // Criterion items are shown once, under the criteria, not again as raw check names.
    expect(find.textContaining('criterion:'), findsNothing);
    await openDetails(tester);
    expect(find.text('✓ index-exists'), findsOneWidget);
    expect(find.textContaining('criterion:'), findsNothing);
  });

  testWidgets('D16: no criteria (an older engine) shows no criteria section', (tester) async {
    await pumpResult(tester, result());
    expect(find.textContaining('Criteria'), findsNothing);
  });
}
