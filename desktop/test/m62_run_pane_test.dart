// M62 (docs/milestones/M62.criteria.md): the run id and the stage log on the run's glass
// pane (Jan, 14 Dec).
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm41_run_view_test.dart' show pumpRun;

void main() {
  final pane = find.byKey(const Key('run-document'));
  final sheet = find.byKey(const Key('run-view-pane'));

  testWidgets('H1: the run id is under the title, in the pane, not on the sheet', (tester) async {
    await pumpRun(tester);
    final header = find.byKey(const Key('run-header'));
    final id = find.descendant(of: header, matching: find.textContaining(RegExp(r'^Run r-'), findRichText: true));
    expect(id, findsWidgets, reason: 'the id under the title, in the pane');
    expect(find.descendant(of: sheet, matching: find.textContaining('Run r-', findRichText: true)), findsNothing);
    final title = find.descendant(of: header, matching: find.byType(Text)).first;
    expect(tester.getRect(id.first).top, greaterThanOrEqualTo(tester.getRect(title).bottom - 1));
  });

  testWidgets('L1: Stage log sits on the glass and opens the log', (tester) async {
    await pumpRun(tester);
    final button = find.descendant(of: pane, matching: find.byKey(const Key('stage-log')));
    expect(button, findsOneWidget);
    expect(find.descendant(of: sheet, matching: find.text('Stage log')), findsNothing);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text('Stage log (newest first)'), findsOneWidget);
    expect(find.byKey(const Key('log')), findsOneWidget);
  });
}
