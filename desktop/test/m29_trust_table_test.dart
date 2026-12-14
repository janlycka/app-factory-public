// M29 (Jan, 12 December): "Trust, per kind of app" on Apps is no longer a floating card:
// a table (M31: in a rounded box, no shadow) in the header's line on the right, as
// tall as the "New idea" button. One row per kind of app: the kind on the left (the
// heading), its value on the right. Its (i) right of its title. Too narrow a window: it
// goes under the header.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm26_apps_test.dart' show apps, pumpApps, rectOf;

final trust = TrustView(minRuns: 5, kinds: [
  trustKind('web-small'),
  trustKind('flutter-android', first: 0, picked: 0, without: 1, answered: 1, number: null),
  trustKind(null, first: 1, picked: 2, without: 3, answered: 6, number: null),
]);

Finder tip(HelpTopic t) => find.byKey(Key('help-${t.name}'));

void main() {
  setUp(resetSeq);

  // M37 P1 (Jan, 13 December): wide, the trust table is in the control panel, a glass
  // column on the left, across its full width (m37_apps_test checks where).

  // M31 (Jan, 12 December) replaced 'a plain table, no card' with a rounded box:
  // test/m31_apps_header_test.dart.

  // M37 P1: in the control panel each kind over its value (the narrow page keeps the kind
  // on the left, its value on the right).
  testWidgets('one row per kind: the kind (bold), its value under it', (tester) async {
    await pumpApps(tester, apps(3)..trustValue = trust, size: const Size(1600, 1200));
    final table = tester.widget<Table>(find.byKey(const Key('trust-table')));
    for (final row in table.children) {
      expect(row.children, hasLength(1), reason: 'the kind and its value in one cell');
    }
    final style = DocumentStyle.of(tester.element(find.byKey(const Key('trust-table'))));
    for (var i = 0; i < 3; i++) {
      final kind = rectOf(tester, find.byKey(Key('trust-kind-$i')));
      final value = rectOf(tester, find.byKey(Key('trust-value-$i')));
      expect(value.left, closeTo(kind.left, 1), reason: 'row $i: value under its kind');
      expect(value.top, greaterThanOrEqualTo(kind.bottom), reason: 'row $i: value under its kind');
      if (i > 0) {
        expect(kind.top, greaterThanOrEqualTo(rectOf(tester, find.byKey(Key('trust-value-${i - 1}'))).bottom - 1));
      }
      final k = tester.widget<Text>(find.byKey(Key('trust-kind-$i')));
      expect(k.style?.fontWeight, FontWeight.w700);
      expect(k.style?.fontSize, style.body.fontSize, reason: 'DocumentStyle');
      expect(tester.widget<Text>(find.byKey(Key('trust-value-$i'))).style?.fontSize, style.body.fontSize);
    }
    // The (i) right of the title.
    final heading = rectOf(tester, find.text(trustHeading));
    final help = rectOf(tester, tip(HelpTopic.trust));
    expect(help.left, greaterThanOrEqualTo(heading.right));
    expect(help.center.dy, closeTo(heading.center.dy, 2));
    expect(find.byKey(const Key('trust-fold')), findsNothing, reason: 'nothing to fold any more');
  });

  testWidgets('narrow: under the header, nothing overflows', (tester) async {
    await pumpApps(tester, apps(3)..trustValue = trust, size: const Size(800, 900));
    expect(tester.takeException(), isNull);
    // M37 P1, M52 A1: in the glass pane, under the search (no list/grid switch any more).
    final table = rectOf(tester, find.byKey(const Key('trust')));
    final search = rectOf(tester, find.byKey(const Key('search')));
    expect(table.top, greaterThanOrEqualTo(search.bottom));
    expect(table.right, lessThanOrEqualTo(rectOf(tester, find.byKey(const Key('control-panel'))).right));
  });
}
