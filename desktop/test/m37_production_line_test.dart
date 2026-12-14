// M37 L1 (docs/milestones/M37.criteria.md): the production line's highlight colours more
// saturated; the Delivered tray a round seal with Icons.verified and the count inside.
import 'dart:math';

import 'package:app_factory_desktop/ui/production_line.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm34_production_line_test.dart' as m34;

void main() {
  test('L1 the highlight colours are saturated', () {
    for (final c in productionHighlights) {
      expect(HSVColor.fromColor(c).saturation, greaterThanOrEqualTo(0.8), reason: '$c');
    }
  });

  testWidgets('L1 the Delivered tray is a green jagged stamp with the count inside', (tester) async {
    await m34.pumpLine(tester, m34.floor());
    final tray = find.byKey(const Key('delivered-tray'));
    expect(tray, findsOneWidget);
    final r = tester.getRect(tray);
    expect(r.width, closeTo(r.height, 0.5));
    final paint = tester.widget<CustomPaint>(find.descendant(of: tray, matching: find.byType(CustomPaint)).first);
    final stamp = paint.painter! as StampPainter;
    expect(stamp.color, deliveredGreen);
    // Jagged: the outline's radius rises and falls around the disc.
    final path = stamp.outline(const Size(100, 100));
    final c = const Offset(50, 50);
    final radii = [
      for (var i = 0; i < 360; i += 3)
        () {
          final a = i * 3.14159265 / 180;
          var lo = 0.0, hi = 60.0;
          for (var k = 0; k < 30; k++) {
            final m = (lo + hi) / 2;
            path.contains(c + Offset(m * cos(a), m * sin(a))) ? lo = m : hi = m;
          }
          return lo;
        }(),
    ];
    expect(radii.reduce(max) - radii.reduce(min), greaterThan(4), reason: 'scalloped, not a circle');
    // The count, white, in its centre; no tick, no box.
    final count = find.descendant(of: tray, matching: find.byKey(const Key('delivered-count')));
    expect(count, findsOneWidget);
    expect((tester.widget<Text>(count).style?.color), Colors.white);
    expect(tester.getCenter(count).dx, closeTo(r.center.dx, 2));
    expect(find.descendant(of: tray, matching: find.byIcon(Icons.verified)), findsNothing);
    expect(find.descendant(of: tray, matching: find.byIcon(Icons.inventory_2_outlined)), findsNothing);
  });
}
