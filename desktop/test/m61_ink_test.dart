// M61 (docs/milestones/M61.criteria.md): the Dashboard's production line in ink (Jan's
// sketch B): a solid near-black band, stations as line drawings, a dark belt.
import 'dart:io';

import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/production_line.dart';
import 'package:material_ui/material_ui.dart';

import 'dart:ui' show instantiateImageCodec;

import 'package:flutter_test/flutter_test.dart';

import 'm34_dashboard_test.dart' show filled, pumpDashboard;

double _contrast(Color a, Color b) {
  final la = a.computeLuminance(), lb = b.computeLuminance();
  final (hi, lo) = la > lb ? (la, lb) : (lb, la);
  return (hi + 0.05) / (lo + 0.05);
}

void main() {
  final band = find.byKey(const Key('production-line'));

  testWidgets('I1: the band is solid ink, no glows, a faint edge', (tester) async {
    await pumpDashboard(tester, filled());
    final panel = tester.widget<GlassPanel>(band);
    expect(panel.fill, InkColors.band);
    expect(InkColors.band, const Color(0xFF070B16));
    expect(panel.glows, isFalse);
    expect(panel.edgeColor, const Color(0x1FFFFFFF));
    final box = tester.widget<DecoratedBox>(find.descendant(of: band, matching: find.byType(DecoratedBox)).first);
    final deco = box.decoration as BoxDecoration;
    expect(deco.color, InkColors.band);
    expect(deco.gradient, isNull, reason: 'solid, no tint gradient');
    expect(
      find.descendant(of: band, matching: find.byWidgetPredicate((w) => w is CustomPaint && w.painter is GlowPainter)),
      findsNothing,
    );
  });

  testWidgets('I2: an idle station is a line drawing: ink inside, a light ring, a white icon', (tester) async {
    await pumpDashboard(tester, filled(runs: 0));
    final station = find.descendant(of: band, matching: find.byKey(const Key('station-shape')));
    expect(station, findsOneWidget);
    final plate = tester.widget<Container>(find.descendant(of: station, matching: find.byType(Container)).first);
    final deco = plate.decoration! as BoxDecoration;
    expect(deco.color, InkColors.band);
    final ring = (deco.border! as Border).top;
    expect(ring.color, const Color(0xFFE1E6F0));
    expect(ring.width, 2);
    final icon = tester.widget<Icon>(find.descendant(of: station, matching: find.byType(Icon)).first);
    expect(icon.color, Colors.white);
  });

  testWidgets('I3: the belt is dark; text on the band stays light, 4.5:1', (tester) async {
    await pumpDashboard(tester, filled(runs: 0));
    expect(InkColors.track, const Color(0xFF181E2E));
    expect(InkColors.roller, const Color(0xFF222A3E));
    final texts = tester.widgetList<Text>(find.descendant(of: band, matching: find.byType(Text)));
    expect(texts, isNotEmpty);
    for (final t in texts) {
      final el = tester.element(find.byWidget(t).first);
      final color = DefaultTextStyle.of(el).style.merge(t.style).color ?? Colors.white;
      final shown = Color.alphaBlend(color, InkColors.band);
      expect(_contrast(shown, InkColors.band), greaterThanOrEqualTo(4.5), reason: '"${t.data}"');
    }
  });

  test('I4: the window icon is the ink version: its top card is near black', () async {
    final bytes = File('assets/icon.png').readAsBytesSync();
    final codec = await instantiateImageCodec(bytes);
    final image = (await codec.getNextFrame()).image;
    final data = (await image.toByteData())!;
    // The top card's middle: about 62% across, 26% down on the 512 px icon.
    final x = (image.width * 0.62).round(), y = (image.height * 0.26).round();
    final i = (y * image.width + x) * 4;
    final (r, g, b) = (data.getUint8(i), data.getUint8(i + 1), data.getUint8(i + 2));
    expect(r + g + b, lessThan(3 * 24), reason: 'ink, not the glowing glass ($r, $g, $b)');
  });
}
