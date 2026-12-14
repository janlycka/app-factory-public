// M31 (Jan, 12 December; docs/milestones/M31.criteria.md): on Apps the legend sits right
// of the list/grid switcher, the trust table's "Shown only…" line is gone, and the trust
// table is in a rounded box as tall as "New idea", at the line's right end, only as wide
// as the table, its rows filling the box.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm26_apps_test.dart' show apps, pumpApps;
import 'm29_trust_table_test.dart' show trust;

/// M34: a list screen's page sits in a sheet; positions count from the sheet's edge.
Rect pageSheet(WidgetTester tester) => tester.getRect(find.byKey(const Key('page-sheet')));

void main() {
  setUp(resetSeq);

  // M37 P1 (Jan, 13 December): C1 and C3 are retired: the legend (a vertical list) and
  // the trust table (the column's full width) moved into the control panel, a glass
  // column left of the apps (m37_apps_test).

  for (final width in [1600.0, 800.0]) {
    testWidgets('C2: no "Shown only…" line at $width px', (tester) async {
      await pumpApps(tester, apps(3)..trustValue = trust, size: Size(width, 1200));
      expect(find.textContaining('Shown only'), findsNothing);
      expect(find.byKey(const Key('trust-footnote')), findsNothing);
    });
  }

  testWidgets('C3: nothing overflows at 800 px', (tester) async {
    await pumpApps(tester, apps(3)..trustValue = trust, size: const Size(800, 1200));
    expect(tester.takeException(), isNull);
  });
}
