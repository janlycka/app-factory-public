// M47 S1–S4 (docs/milestones/M47.criteria.md): no live backdrop blur anywhere (it hung the
// laptop's Intel GPU on 13 Dec while the carousels and the line's glow animated under it),
// and the moving parts in their own repaint layers.
import 'dart:io';

import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/indicator_carousel.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_helpers.dart' show everyKind;
import 'm34_dashboard_test.dart' show filled, pumpDashboard;
import 'm41_run_view_test.dart' show pumpRun;
import 'm44_milky_everywhere_test.dart' show pumpTabs, tabs;

void main() {
  test('S1 no backdrop blur in the desktop app\'s code', () {
    final hits = <String>[];
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
      if (!f.path.endsWith('.dart')) continue;
      final lines = f.readAsLinesSync();
      for (final (i, line) in lines.indexed) {
        if (line.trimLeft().startsWith('//')) continue;
        if (line.contains('BackdropFilter') || line.contains('ImageFilter.blur')) hits.add('${f.path}:${i + 1}');
      }
    }
    expect(hits, isEmpty);
  });

  group('S2 no BackdropFilter on any screen', () {
    for (final width in [1920.0, 1100.0]) {
      testWidgets('the Dashboard at $width px', (tester) async {
        await pumpDashboard(tester, filled(), size: Size(width, 1200));
        expect(find.byType(BackdropFilter), findsNothing);
      });
    }

    testWidgets('every tab', (tester) async {
      await pumpTabs(tester, everyKind());
      for (final tab in tabs.keys) {
        await tester.tap(find.byKey(Key(tab)));
        await tester.pumpAndSettle();
        expect(find.byType(BackdropFilter), findsNothing, reason: tab);
      }
    });

    testWidgets('a run\'s view', (tester) async {
      await pumpRun(tester);
      expect(find.byType(BackdropFilter), findsNothing);
    });
  });

  testWidgets('S3 a GlassPanel\'s content is its own repaint layer', (tester) async {
    const inner = Key('inner');
    await tester.pumpWidget(
      const MaterialApp(home: Center(child: SizedBox(width: 300, height: 200, child: GlassPanel(child: SizedBox(key: inner))))),
    );
    final layer = find.ancestor(of: find.byKey(inner), matching: find.byType(RepaintBoundary));
    // The nearest boundary above the content lies inside the glass.
    expect(find.descendant(of: find.byType(GlassPanel), matching: layer.first), findsOneWidget);
  });

  testWidgets('S4 each sidebar carousel is its own repaint layer', (tester) async {
    await pumpDashboard(tester, filled(), size: const Size(1920, 1200));
    final carousels = find.byType(IndicatorCarousel);
    expect(carousels, findsWidgets);
    for (final e in carousels.evaluate()) {
      final own = find.descendant(of: find.byWidget(e.widget), matching: find.byType(RepaintBoundary));
      expect(own, findsWidgets);
      // The carousel's first descendant layer wraps its whole slide stack.
      expect(tester.getRect(own.first), tester.getRect(find.byWidget(e.widget)));
    }
  });

  test('G1 the glows are drawn soft', () {
    expect(GlowPainter.spread, 1.25);
    expect(GlowPainter.stops.length, GlowPainter.shares.length);
    expect(GlowPainter.stops.first, 0);
    expect(GlowPainter.stops.last, 1);
    expect(GlowPainter.shares.first, 0.8);
    expect(GlowPainter.shares.last, 0);
    for (var i = 1; i < GlowPainter.shares.length; i++) {
      expect(GlowPainter.shares[i], lessThanOrEqualTo(GlowPainter.shares[i - 1]));
      expect(GlowPainter.stops[i], greaterThan(GlowPainter.stops[i - 1]));
    }
  });

  test('G2 a pearl card\'s shadow is small', () {
    expect(PearlCard.shadow.blurRadius, 3);
    expect(PearlCard.shadow.offset, const Offset(0, 1));
    expect(PearlCard.shadow.spreadRadius, 0);
  });

  testWidgets('G3 the glass button has no shadow: painted on the card', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Center(child: GlassButton(onPressed: () {}, child: const Text('Finish')))));
    expect(find.descendant(of: find.byType(GlassButton), matching: find.byType(CustomPaint)), findsNothing);
    final boxes = tester
        .widgetList<DecoratedBox>(find.descendant(of: find.byType(GlassButton), matching: find.byType(DecoratedBox)))
        .map((d) => d.decoration as BoxDecoration);
    for (final b in boxes) {
      expect(b.boxShadow, isNull);
    }
  });

  test('G3 the glass button is dark navy', () {
    expect(GlassButton.fill, AppTheme.navy);
    expect(GlassButton.sheen, lessThanOrEqualTo(0.05));
    final top = Color.lerp(GlassButton.fill, Colors.white, GlassButton.sheen)!;
    final (a, b) = (GlassButton.text.computeLuminance(), top.computeLuminance());
    expect((a + 0.05) / (b + 0.05), greaterThanOrEqualTo(4.5));
  });
}
