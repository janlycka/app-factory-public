// M29 A1 (docs/milestones/M29.criteria.md): the right-hand group (mode, Refresh, bell)
// ends at the same place on every screen. M37 S1 retired the ribbon; M42 put the group in
// the app's title bar, just left of the window buttons (m42_titlebar_test).
import 'package:app_factory_desktop/engine/connection.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'full_app.dart';
import 'm23_helpers.dart';

const settings = ConnectionSettings(baseUrl: defaultBaseUrl, token: 't', tokenSource: 'test');

final cluster = find.byKey(const Key('title-bar-actions'));
Finder inCluster(Finder f) => find.descendant(of: cluster, matching: f);

void main() {
  for (final width in [1300.0, 1800.0, 2560.0]) {
    testWidgets('$width px: the cluster ends at the same place on every rail page', (tester) async {
      await pumpFullApp(tester, everyKind(), settings);
      tester.view.physicalSize = Size(width, 1200);
      await tester.pumpAndSettle();
      for (final key in ['nav-apps', 'nav-runs', 'nav-rulebook', 'nav-settings']) {
        await tapKey(tester, key);
        expect(inCluster(find.byKey(const Key('mode-chip'))), findsOneWidget, reason: key);
        final buttons = tester.getRect(find.byKey(const Key('window-minimize')));
        expect(tester.getRect(cluster).right, closeTo(buttons.left - 12, 0.5), reason: key);
        expect(buttons.right + 2 * buttons.width, width, reason: key);
        // M49 C1: the cloud is Refresh.
        expect(inCluster(find.descendant(of: find.byKey(const Key('mode-chip')), matching: find.byKey(const Key('ribbon-refresh')))),
            findsOneWidget, reason: key);
        expect(
          tester.getRect(inCluster(find.byKey(const Key('ribbon-refresh')))).right,
          lessThanOrEqualTo(tester.getRect(inCluster(find.byKey(const Key('bell')))).left),
          reason: key,
        );
      }
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a narrow window: nothing overflows', (tester) async {
    await pumpFullApp(tester, everyKind(), settings);
    tester.view.physicalSize = const Size(1000, 1000);
    await tester.pumpAndSettle();
    for (final key in ['nav-apps', 'nav-rulebook', 'nav-dashboard']) {
      await tapKey(tester, key);
      expect(tester.takeException(), isNull, reason: key);
    }
  });
}
