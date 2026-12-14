// M29 (Jan, 12 December), the app page as the run page: its state is the same coloured
// chip (StatusChip in the app's colour, as its card on Apps), and its dates read
// dd.MM.yy HH:mm as every list does.
import 'package:app_factory_desktop/ui/dates.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_app_page_test.dart' show appId, phoneApp, pumpPage, textsIn;

void main() {
  setUp(resetSeq);

  testWidgets('the state as a chip in the app\'s colour', (tester) async {
    await pumpPage(tester, phoneApp());
    final chip = tester.widget<StatusChip>(find.byKey(const Key('app-state')));
    expect(chip.label, 'Delivered');
    // The fake app has one outstanding item: blue, as its card on Apps.
    expect(chip.color, appColor(state: 'delivered', outstanding: 1));
  });

  testWidgets('a delivered app without outstanding items is green', (tester) async {
    final fake = FakeEngineClient()..appViews[appId] = appView(appId, title: 'Speedometer');
    await pumpPage(tester, fake);
    expect(tester.widget<StatusChip>(find.byKey(const Key('app-state'))).color, StatusColor.done);
  });

  testWidgets('dates as dd.MM.yy HH:mm', (tester) async {
    await pumpPage(tester, phoneApp());
    // The delivered run's last change: 10 December, 09:01 UTC.
    expect(textsIn(tester, find.byKey(const Key('app-delivered-at'))),
        'Delivered: ${shortDate(DateTime.utc(2026, 12, 10, 9, 1))}');
    expect(find.textContaining('2026-12-'), findsNothing, reason: 'no long dates left');
  });
}
