// Jan, 12 December: the (i) of "Test the connection" sits on the same line as its button,
// right of it (it used to sit alone under the buttons).
import 'package:app_factory_desktop/ui/help.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'settings_screen_test.dart' show openSettings;

void main() {
  setUp(resetSeq);

  testWidgets("the test's (i) is on the button's line, right of it", (tester) async {
    await openSettings(tester, FakeEngineClient(mode: 'live'), full: true);
    final button = tester.getRect(find.byKey(const Key('test-connection')));
    final tip = find.byWidgetPredicate((w) => w is HelpTip && w.topic == HelpTopic.testConnection);
    expect(tip, findsOneWidget);
    final r = tester.getRect(tip);
    expect((r.center.dy - button.center.dy).abs(), lessThan(2));
    expect(r.left, greaterThanOrEqualTo(button.right));
    expect(r.left - button.right, lessThan(16));
  });
}
