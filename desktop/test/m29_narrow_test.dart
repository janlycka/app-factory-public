// M29 (Jan, 12 December): at a window about 700 px wide the Apps page overflowed (the
// yellow-black stripes) in the search bar's line and in the colour legend under it. The
// side rail takes part of the window, so the page is narrower than the window. Every rail
// page, at 640 to 1000 px, lays out without an overflow.
import 'package:app_factory_desktop/engine/connection.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'full_app.dart';
import 'm23_helpers.dart';

const settings = ConnectionSettings(baseUrl: defaultBaseUrl, token: 't', tokenSource: 'test');

void main() {
  for (final width in [640.0, 700.0, 800.0, 1000.0]) {
    testWidgets('$width px: no rail page overflows', (tester) async {
      await pumpFullApp(tester, everyKind(), settings);
      tester.view.physicalSize = Size(width, 900);
      await tester.pumpAndSettle();
      for (final key in ['nav-apps', 'nav-runs', 'nav-rulebook', 'nav-inbox', 'nav-dashboard', 'nav-settings']) {
        await tapKey(tester, key);
        expect(tester.takeException(), isNull, reason: '$width px, $key');
      }
    });
  }
}
