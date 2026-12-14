// M27 A1, A2 (docs/milestones/M27.criteria.md, ADR-028): on Apps the search bar sits right
// of "New idea" on the same line; "Trust, per kind of app" is a table inside the floating
// card, one column per kind, row 1 the kind's name (bold), row 2 its value in short words,
// the footnote under it, foldable as before (M29: a plain table, one row per kind, not
// foldable; m29_trust_table_test). Jan, later: "New idea" twice as tall, the
// list/grid toggle under the search bar instead of in the ribbon.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm26_apps_test.dart' show apps, pumpApps, rectOf;

const shownOnly =
    'Shown only. Every build still waits for your approval of the spec and of the result.';

final trust = TrustView(minRuns: 5, kinds: [
  trustKind('web-small'),
  trustKind('flutter-android', first: 0, picked: 0, without: 1, answered: 1, number: null),
  trustKind(null, first: 1, picked: 2, without: 3, answered: 6, number: null),
]);

void main() {
  setUp(resetSeq);

  // A1's "New idea" button left of the search bar was dropped in M33 (Jan, 12 December):
  // test/m33_apps_rulebook_test.dart.

  // M52 (Jan, 13 December): the toggle stays, in the glass pane, under the search bar.
  testWidgets('the list/grid toggle under the search bar, left-aligned with it, (i) on its right; '
      'not in the ribbon', (tester) async {
    await pumpApps(tester, apps(3)..ideasValue = ideasStatus(lastPollAt: DateTime(2026, 12, 11, 18, 7)));
    final search = rectOf(tester, find.byKey(const Key('search')));
    final toggle = rectOf(tester, find.byKey(const Key('apps-layout')));
    expect(toggle.top, greaterThanOrEqualTo(search.bottom));
    expect(toggle.top - search.bottom, lessThan(24), reason: 'just under it');
    expect(toggle.left, closeTo(search.left, 1));
    final help = rectOf(tester, find.byKey(const Key('help-appsLayout')));
    expect(help.left, greaterThanOrEqualTo(toggle.right));
    expect(help.center.dy, closeTo(toggle.center.dy, 2));
    final ribbon = find.byKey(const Key('page-header')); // M37 S1: the ribbon's controls sit in the page's header
    expect(find.descendant(of: ribbon, matching: find.byKey(const Key('apps-layout'))), findsNothing);
    expect(find.descendant(of: find.byKey(const Key('control-panel')), matching: find.byKey(const Key('apps-layout'))),
        findsOneWidget);
    // M37 P1 (Jan, 13 December): no Check now and no phone ideas' line on Apps any more.
    expect(find.byKey(const Key('check-now')), findsNothing);
    expect(find.byKey(const Key('ideas-line')), findsNothing);
    // It still switches: M52, the grid's cards narrower than the list's one per row.
    final list = tester.getSize(find.byKey(const Key('app-a-0'))).width;
    await tester.tap(find.byKey(const Key('layout-grid')));
    await tester.pumpAndSettle();
    expect(tester.getSize(find.byKey(const Key('app-a-0'))).width, lessThan(list));
  });

  testWidgets('A2 a table: the kinds\' names (bold) and their values in short words', (tester) async {
    await pumpApps(tester, apps(3)..trustValue = trust);
    // M29 (Jan, 12 December): transposed, one row per kind (m29_trust_table_test checks
    // the layout); the words are as M27 A2 set them.
    final names = [for (var i = 0; i < 3; i++) tester.widget<Text>(find.byKey(Key('trust-kind-$i')))];
    expect([for (final n in names) n.data], ['Small web apps', 'Android apps (Flutter)', 'Kind not recorded (earlier runs)']);
    for (final n in names) {
      expect(n.style?.fontWeight, FontWeight.w700);
    }
    expect([for (var i = 0; i < 3; i++) tester.widget<Text>(find.byKey(Key('trust-value-$i'))).data], [
      '0.78: first layout 4 of 5, accepted as is 7 of 9',
      'not enough runs: 0 of 5 layout picks, 1 of 5 answers',
      'not enough runs: 2 of 5 layout picks, 6 answers',
    ]);
    // M31 (Jan, 12 December): no footnote any more.
    expect(find.text(shownOnly), findsNothing);
  });

  test('A2 a value in short words', () {
    expect(trustValueWords(trustKind('x', picked: 1, answered: 1, number: null), 5),
        'not enough runs: 1 of 5 layout picks, 1 of 5 answers');
  });
}
