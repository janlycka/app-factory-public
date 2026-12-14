// M36 G1–G3 (docs/milestones/M36.criteria.md): one glass look (GlassPanel) for the
// Dashboard sidebar, the production line band and the side rail, its texts readable
// (WCAG 4.5:1 against the lightest spot of the glass over navy, measured on a rendered
// panel); the sidebar in the top-right corner level with the band; Rules its own indicator
// and the indicators spread over the sidebar's full height.
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/production_line.dart' show AppMarker;
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart' show summary;
import 'm23_helpers.dart';
import 'm34_dashboard_test.dart' show filled, pumpDashboard;
import 'm34_theme_test.dart' show contrast, luminance;

final sidebar = find.byKey(const Key('dashboard-sidebar'));
final band = find.byKey(const Key('production-line'));

const indicatorKeys = [
  'indicator-delivered',
  'indicator-cost',
  'indicator-runs',
  'indicator-local',
  'indicator-tokens',
  'indicator-median',
  'indicator-apps',
  'indicator-rules',
];

/// The stacked units top to bottom (M40 C2: the four carousels).
const unitKeys = ['doughnut-carousel', 'cost-carousel', 'runs-carousel', 'apps-carousel'];

/// The lightest pixel of an empty [GlassPanel] of [size] on the navy page (the 2 px edge
/// left out: no text sits on it).
Future<Color> lightestGlass(WidgetTester tester, Size size, {BorderRadius? radius}) async {
  final key = GlobalKey();
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(),
    home: Align(
      alignment: Alignment.topLeft,
      child: RepaintBoundary(
        key: key,
        child: ColoredBox(
          color: AppTheme.navy,
          child: SizedBox.fromSize(
            size: size,
            child: GlassPanel(
              padding: EdgeInsets.zero,
              borderRadius: radius ?? const BorderRadius.all(Radius.circular(GlassPanel.radius)),
              child: const SizedBox.expand(),
            ),
          ),
        ),
      ),
    ),
  ));
  final bytes = (await tester.runAsync(() async {
    final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await boundary.toImage();
    final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    return (data!, image.width, image.height);
  }))!;
  final (ByteData data, int w, int h) = bytes;
  final inset = (radius == BorderRadius.zero ? 2 : GlassPanel.radius).toInt();
  var best = AppTheme.navy;
  var bestL = luminance(best);
  for (var y = inset; y < h - inset; y += 2) {
    for (var x = inset; x < w - inset; x += 2) {
      final i = (y * w + x) * 4;
      final c = Color.fromARGB(255, data.getUint8(i), data.getUint8(i + 1), data.getUint8(i + 2));
      final l = luminance(c);
      if (l > bestL) {
        best = c;
        bestL = l;
      }
    }
  }
  return best;
}

/// Every run of text under [within] with the colour it paints in (a span without its own
/// colour takes its parent's), leaving out icons and text inside [skip]'s keys, badges,
/// markers and trays (they draw their own coloured background).
List<(String, Color)> texts(WidgetTester tester, Finder within, {Set<String> skip = const {}}) {
  final out = <(String, Color)>[];
  final top = within.evaluate().single;
  for (final element in find.descendant(of: within, matching: find.byType(RichText)).evaluate()) {
    var skipped = false;
    element.visitAncestorElements((a) {
      final k = a.widget.key;
      if (a.widget is Badge || a.widget is AppMarker || a.widget is Icon) skipped = true;
      if (k is ValueKey<String> && (skip.contains(k.value) || k.value.startsWith('stopped-tray'))) skipped = true;
      if (k is ValueKey<String> && k.value == 'delivered-tray') skipped = true;
      return !skipped && a != top;
    });
    if (skipped) continue;
    final paragraph = element.renderObject! as RenderParagraph;
    void walk(InlineSpan span, Color? inherited) {
      final color = span.style?.color ?? inherited;
      if (span is TextSpan) {
        if ((span.text ?? '').trim().isNotEmpty && color != null) out.add((span.text!, color));
        for (final c in span.children ?? const <InlineSpan>[]) {
          walk(c, color);
        }
      }
    }

    walk(paragraph.text, null);
  }
  return out;
}

void expectReadable(List<(String, Color)> found, Color background, String where) {
  expect(found, isNotEmpty, reason: where);
  for (final (text, color) in found) {
    final ratio = contrast(Color.alphaBlend(color, background), background);
    expect(ratio, greaterThanOrEqualTo(4.5), reason: '$where: "$text" ${ratio.toStringAsFixed(2)}:1');
  }
}

/// The recipe: a blur, a translucent white tint, a 1 px light edge.
void expectGlass(WidgetTester tester, Finder panel, String where) {
  final glass = find.descendant(of: panel, matching: find.byType(GlassPanel), matchRoot: true);
  expect(glass, findsOneWidget, reason: '$where on GlassPanel');
  // M47 S1: no backdrop blur.
  expect(find.descendant(of: glass, matching: find.byType(BackdropFilter)), findsNothing, reason: '$where blur');
  final box = tester
      .widgetList<DecoratedBox>(find.descendant(of: glass, matching: find.byType(DecoratedBox)))
      .map((d) => d.decoration)
      .whereType<BoxDecoration>()
      .firstWhere((d) => d.border != null);
  // M48 R2: the rail's glass keeps its edge only on the right; the others all round.
  final border = box.border! as Border;
  final edge = border.top.width > 0 ? border.top : border.right;
  expect(edge.width, 1, reason: where);
  expect(edge.color.computeLuminance(), greaterThan(0.5), reason: '$where light edge');
  final tint = (box.gradient! as LinearGradient).colors.first;
  expect(tint.a, inExclusiveRange(0.05, 0.6), reason: '$where translucent');
  expect(tint.computeLuminance(), greaterThan(0.8), reason: '$where white');
}

void main() {
  group('G1 one glass look', () {
    testWidgets('the sidebar, the production line (in ink, M61) and the rail are all on GlassPanel', (tester) async {
      await pumpShell(tester, filled(), size: const Size(1920, 1200));
      expectGlass(tester, sidebar, 'the sidebar');
      // M61 I1 (Jan): the band is the ink panel now: a GlassPanel with a solid near-black
      // fill and a faint edge, no tint (m61_ink_test.dart checks the rest).
      expect(find.descendant(of: band, matching: find.byType(GlassPanel), matchRoot: true), findsOneWidget);
      expect(tester.widget<GlassPanel>(band).fill, const Color(0xFF070B16));
      expectGlass(tester, find.byKey(const Key('rail')), 'the rail');
      // The band is no longer a white sheet.
      expect(find.descendant(of: band, matching: find.byWidgetPredicate(
          (w) => w is Material && (w.color?.computeLuminance() ?? 0) > 0.8)), findsNothing);
      // The sidebar and the band share the soft outer shadow.
      for (final panel in [sidebar, band]) {
        final shadow = tester
            .widgetList<CustomPaint>(find.descendant(of: panel, matching: find.byType(CustomPaint), matchRoot: true))
            .map((p) => p.painter)
            .whereType<OuterShadowPainter>()
            .single
            .shadow;
        expect(shadow.blurRadius, greaterThanOrEqualTo(12));
      }
    });

    testWidgets('texts on the glass read at 4.5:1 or more on its lightest spot', (tester) async {
      final fake = filled();
      // Something on the line: two stations holding an app, a stop (a running one would animate).
      fake.runList = [
        summary('r-a', status: 'waiting', stage: 'build', appId: 'a-0', createdAt: DateTime.utc(2026, 12, 12)),
        summary('r-b', status: 'interrupted', stage: 'shape', appId: 'a-1', createdAt: DateTime.utc(2026, 12, 12)),
        summary('r-c', status: 'stopped', stage: 'tests', appId: 'a-2', createdAt: DateTime.utc(2026, 12, 12)),
        ...fake.runList,
      ];
      await pumpShell(tester, fake, size: const Size(1920, 1200));
      final sideSize = tester.getSize(sidebar);
      final bandSize = tester.getSize(band);
      final railSize = tester.getSize(find.byKey(const Key('rail')));
      final sideTexts = texts(tester, sidebar);
      final bandTexts = texts(tester, band);
      // The selected tab (Dashboard) sits on navy, not glass.
      final railTexts = texts(tester, find.byKey(const Key('rail')), skip: {'rail-tab-0'});
      final selected = texts(tester, find.byKey(const Key('rail-tab-0')));
      // M46 P1: the band has no name, only its (i).
      expect(bandTexts.map((t) => t.$1), containsAll(['Intake', 'Build', 'Delivered']));
      expect(railTexts.map((t) => t.$1), contains('Apps'));

      expectReadable(sideTexts, await lightestGlass(tester, sideSize), 'the sidebar');
      expectReadable(bandTexts, await lightestGlass(tester, bandSize), 'the production line');
      expectReadable(railTexts, await lightestGlass(tester, railSize, radius: BorderRadius.zero), 'the rail');
      expectReadable(selected, AppTheme.navy, 'the selected tab');
    });
  });

  group('G2 the sidebar in the top-right corner', () {
    for (final size in [const Size(1920, 1200), const Size(1600, 1000), const Size(2560, 1440)]) {
      testWidgets('at ${size.width.toInt()} px: level with the band, at the right margin, the rest left of it',
          (tester) async {
        await pumpDashboard(tester, filled(), size: size);
        final side = tester.getRect(sidebar);
        final line = tester.getRect(band);
        final left = tester.getRect(find.byKey(const Key('dashboard-left')));
        final right = tester.getRect(find.byKey(const Key('dashboard-right')));
        expect(side.width, inInclusiveRange(200, 240));
        expect(side.top, moreOrLessEquals(line.top, epsilon: 1), reason: 'top level with the band');
        expect(side.right, moreOrLessEquals(size.width - 32, epsilon: 1), reason: 'at the page margin');
        expect(line.right, lessThanOrEqualTo(side.left - 24), reason: 'the band left of it');
        expect(right.right, lessThanOrEqualTo(side.left - 24), reason: 'the columns left of it');
        expect(line.left, moreOrLessEquals(left.left, epsilon: 1), reason: 'the band spans the columns');
        expect(line.right, moreOrLessEquals(right.right, epsilon: 1));
        expect(line.bottom, lessThan(left.top));
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('narrow, it stays a row under the band (M35 S2)', (tester) async {
      await pumpDashboard(tester, filled(), size: const Size(1300, 1000));
      final side = tester.getRect(sidebar);
      final line = tester.getRect(band);
      expect(side.top, greaterThanOrEqualTo(line.bottom));
      expect(side.left, moreOrLessEquals(line.left, epsilon: 1));
      expect(side.bottom, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('dashboard-left'))).top));
    });
  });

  group('G3 the indicators', () {
    // M37 D6's Apps-and-Rules unit was replaced by M40 C2: each its own slide.

    // M37 D5, D7 add two indicators: the sidebar's natural height passes 1200 px, so the
    // windows here are taller.
    for (final size in [const Size(1920, 1500), const Size(1920, 1800)]) {
      testWidgets('at ${size.height.toInt()} px tall they fill the sidebar, spaced around (M51 D2)', (tester) async {
        await pumpDashboard(tester, filled(), size: size);
        final side = tester.getRect(sidebar);
        // The sidebar reaches the window's foot, less the title bar's height (M46 T1).
        expect(side.bottom, moreOrLessEquals(size.height - FactoryTitleBar.height, epsilon: 1));
        // M51 D2 (was M40 C2's even shares): the Waiting tile and the four carousels spaced
        // around: each gap between two twice the gap at the head and at the foot.
        final rects = [
          tester.getRect(find.byKey(const Key('indicator-waiting'))),
          for (final k in unitKeys) tester.getRect(find.byKey(Key(k))),
        ];
        final gaps = [for (var i = 1; i < rects.length; i++) rects[i].top - rects[i - 1].bottom];
        final head = rects.first.top - (side.top + 22);
        final foot = side.bottom - 22 - rects.last.bottom;
        expect(foot, moreOrLessEquals(head, epsilon: 1), reason: 'as much room at the head as at the foot');
        for (final g in gaps) {
          expect(g, moreOrLessEquals(2 * head, epsilon: 1), reason: 'spaced around: $gaps, ends $head');
        }
        expect(tester.takeException(), isNull);
      });
    }
  });
}
