// Review F5 (M16 task 4): a restore in an earlier repair round shows on the result
// approval: the engine sends the run-wide `protected_changes`, and the screen says
// "restored 1 time" although the latest build and checks restored nothing.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:flutter_test/flutter_test.dart';

import 'approve_result_screenshot_test.dart' show pumpResult;

void main() {
  testWidgets('a round 0 restore, then a clean round 1: "restored 1 time"', (tester) async {
    final r = ResultPending.fromJson({
      'kind': 'result',
      'target': flutterTarget,
      'protected_changes': 1,
      'build': {'summary': 'Repaired.', 'protected_restored': 0},
      'checks': {'round': 1, 'passed': true, 'items': <Object>[], 'protected_restored': <String>[]},
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });
    expect(r.testsRestored, 1);
    await pumpResult(tester, r);
    expect(find.text('Criteria tests written by App Factory before the build, restored 1 time'),
        findsOneWidget);
  });
}
