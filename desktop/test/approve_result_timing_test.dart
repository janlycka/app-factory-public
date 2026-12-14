// Review F10 (M16 task 4): a criterion row carries its check's time when the engine sent
// one ("the checks list shows the items with their times", ADR-019 section 12), passing
// or failing; without a time the row is as before.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:flutter_test/flutter_test.dart';

import 'approve_result_screenshot_test.dart' show item, pumpResult;

ResultPending withCriteria({double? c01, double? c02}) => ResultPending.fromJson({
      'kind': 'result',
      'target': flutterTarget,
      'build': {'summary': 'Built the app.'},
      'checks': {
        'round': 0,
        'passed': false,
        'items': [
          item('criterion:c01', true, seconds: c01),
          item('criterion:c02', false, detail: 'no Add button', seconds: c02),
        ],
      },
      'criteria': [
        {'id': 'c01', 'says': 'Adding a set shows it', 'steps': <Object>[], 'expect': <Object>[]},
        {'id': 'c02', 'says': 'Add is at the bottom', 'steps': <Object>[], 'expect': <Object>[]},
      ],
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });

void main() {
  testWidgets('passing and failing criterion rows show their times', (tester) async {
    await pumpResult(tester, withCriteria(c01: 0.4, c02: 3.2));
    expect(find.text('✓ Adding a set shows it (0.4 s)'), findsOneWidget);
    expect(find.text('✗ Add is at the bottom: no Add button (3.2 s)'), findsOneWidget);
  });

  testWidgets('without a time the rows are as before', (tester) async {
    await pumpResult(tester, withCriteria());
    expect(find.text('✓ Adding a set shows it'), findsOneWidget);
    expect(find.text('✗ Add is at the bottom: no Add button'), findsOneWidget);
  });
}
