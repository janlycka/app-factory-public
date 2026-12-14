// D3 (M14, ADR-018 section 1.1): on the result approval, passing check lines, the
// information-only lines and the dropped-findings line are inside the closed
// `result-details` section; failing checks, criteria, findings, overrides, assumptions and
// cost stay outside. "Open the run's details" opens the Details screen. App page rows no
// longer show the run id.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

ResultPending full() => ResultPending.fromJson({
      'kind': 'result',
      'build': {'summary': 'round 1: wrote index.html'},
      'checks': {
        'passed': false,
        'items': [
          {'name': 'loads', 'passed': true, 'detail': ''},
          {'name': 'console', 'passed': true, 'detail': ''},
          {'name': 'html-valid', 'passed': false, 'detail': 'missing title'},
          {'name': 'criterion:c01', 'passed': true, 'detail': ''},
          {'name': 'criterion:c02', 'passed': false, 'detail': 'no match'},
        ],
        'info': [
          {'name': 'wireframe-order', 'passed': true, 'detail': ''},
        ],
      },
      'findings': [
        {'rule_id': 'R-007', 'what': 'No heading', 'reason': 'Pages need a title'},
      ],
      'dropped': 2,
      'overridden': [
        {'rule_id': 'demo-004', 'principle': 'Confirm a delete', 'why': 'the spec says undo'},
      ],
      'assumptions': ['a single static page is enough'],
      'cost': {'known_usd': 0.42, 'unknown_calls': 0},
      'criteria': [
        {'id': 'c01', 'says': 'Adding an item shows it', 'steps': [], 'expect': []},
        {'id': 'c02', 'says': 'Items survive a reload', 'steps': [], 'expect': []},
      ],
    });

Future<FakeEngineClient> pumpResult(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1200, 2000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {
    'r1': RunView(summary: summary('r1', status: 'waiting'), stages: const []),
  });
  await tester.pumpWidget(
      MaterialApp(home: ApproveResultScreen(client: fake, runId: 'r1', result: full())));
  await tester.pumpAndSettle();
  return fake;
}

/// Opens the result approval's closed "Details" section.
Future<void> openDetails(WidgetTester tester) async {
  final tile = find.byKey(const Key('result-details'));
  await tester.ensureVisible(tile);
  await tester.tap(find.descendant(of: tile, matching: find.text('Details')).first);
  await tester.pumpAndSettle();
}

const inside = [
  '✓ loads',
  '✓ console',
  '✓ wireframe-order (for information)',
  '2 findings were dropped: they cited no approved rule.',
  "Open the run's details",
];

const outside = [
  'Build: round 1: wrote index.html',
  'Checks: some failed',
  '✗ html-valid: missing title',
  'Criteria: 1 of 2 passed',
  '✓ Adding an item shows it',
  '✗ Items survive a reload: no match',
  'No heading',
  'rule R-007: Pages need a title',
  'Rules this run did not apply',
  'demo-004: Confirm a delete',
  '• a single static page is enough',
  'Cost so far: \$0.42',
];

void main() {
  testWidgets('closed: only failing checks and the decisions show', (tester) async {
    await pumpResult(tester);
    final details = find.byKey(const Key('result-details'));
    expect(details, findsOneWidget);
    expect(tester.widget<ExpansionTile>(details).initiallyExpanded, isFalse);
    for (final t in inside) {
      expect(find.text(t), findsNothing, reason: '"$t" must be inside the closed Details');
    }
    expect(find.byKey(const Key('info-wireframe-order')), findsNothing);
    expect(find.byKey(const Key('dropped')), findsNothing);
    for (final t in outside) {
      expect(find.text(t), findsOneWidget, reason: '"$t" stays on the screen');
      expect(find.descendant(of: details, matching: find.text(t)), findsNothing);
    }
  });

  testWidgets('opened: the passing checks, info lines and dropped line show inside', (tester) async {
    await pumpResult(tester);
    final details = find.byKey(const Key('result-details'));
    await openDetails(tester);
    for (final t in inside) {
      expect(find.descendant(of: details, matching: find.text(t)), findsOneWidget, reason: t);
    }
    expect(find.descendant(of: details, matching: find.byKey(const Key('info-wireframe-order'))),
        findsOneWidget);
    expect(find.descendant(of: details, matching: find.byKey(const Key('dropped'))), findsOneWidget);
    expect(find.descendant(of: details, matching: find.text('✗ html-valid: missing title')),
        findsNothing);
  });

  // M27 N3: the Details screen is retired; the button opens the run page, which holds
  // Stages and Trace.
  testWidgets("\"Open the run's details\" opens the run page", (tester) async {
    await pumpResult(tester);
    await openDetails(tester);
    await tester.tap(find.byKey(const Key('open-run-details')));
    await tester.pumpAndSettle();
    expect(find.byType(RunViewScreen), findsOneWidget);
    expect(find.byKey(const Key('show-stages')), findsOneWidget);
    expect(find.text('Run r1'), findsOneWidget);
  });

  testWidgets('app page rows show status, cost and time, no run id', (tester) async {
    tester.view.physicalSize = const Size(1200, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    const appId = 'a-20261205-abcdef';
    final fake = FakeEngineClient();
    fake.appViews[appId] = appView(appId, runs: [
      summary('r-20261205-111111', status: 'delivered', appId: appId, idea: 'a todo app', cost: 0.1),
      summary('r-20261206-222222',
          status: 'stopped', appId: appId, kind: 'fix', request: 'fix the date', cost: 0.05,
          createdAt: DateTime.utc(2026, 12, 6)),
    ]);
    await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: fake, appId: appId)));
    await tester.pumpAndSettle();
    // M57 P3: the rows are the Runs view's table: status, cost and dates in their columns.
    await tester.tap(find.byKey(const Key('show-runs')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-run-r-20261205-111111')), findsOneWidget);
    expect(find.textContaining('r-20261205-111111'), findsNothing);
    expect(find.textContaining('r-20261206-222222'), findsNothing);
    final row = find.byKey(const Key('app-run-r-20261205-111111'));
    expect(find.descendant(of: row, matching: find.text('delivered')), findsOneWidget);
    expect(find.descendant(of: row, matching: find.text(r'$0.10')), findsOneWidget);
  });
}
