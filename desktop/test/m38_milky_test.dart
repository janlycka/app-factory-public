// M38 M1, M2 (docs/milestones/M38.criteria.md): the Dashboard's white cards (To do, Usage,
// the running processes) as milky white glass, their text still dark on light and readable;
// the explanation under the Usage chart moved into the Usage (i) (M39: under the trend tiles). M3: the small cards on them
// as frosted pearl (Jan's pick of the ten proposals), the state as a coloured dot.
import 'dart:ui' as ui;

import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart' show VendorColors, vendorOf;
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm34_dashboard_test.dart' show pumpDashboard;
import 'm34_theme_test.dart' show contrast;
import 'fake_engine_client.dart';
import 'm39_trend_test.dart' show sixWeeks, twelve, withTrend;
import 'm37_dashboard_test.dart' show withBoard, work;

// M40 R1: the running processes have no card of their own any more.
const cards = ['dashboard-left', 'dashboard-right'];

/// The darkest pixel of an empty [MilkyGlass] of [size] on the navy page (the 2 px edge left
/// out: no text sits on it).
Future<Color> darkestMilk(WidgetTester tester, Size size) async {
  final key = GlobalKey();
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light(),
      home: Align(
        alignment: Alignment.topLeft,
        child: RepaintBoundary(
          key: key,
          child: ColoredBox(
            color: AppTheme.navy,
            child: SizedBox.fromSize(
              size: size,
              child: const MilkyGlass(child: SizedBox.expand()),
            ),
          ),
        ),
      ),
    ),
  );
  final (data, w, h) = (await tester.runAsync(() async {
    final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await boundary.toImage();
    final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    return (data!, image.width, image.height);
  }))!;
  final inset = MilkyGlass.radius.toInt();
  var darkest = Colors.white;
  for (var y = inset; y < h - inset; y++) {
    for (var x = inset; x < w - inset; x++) {
      final i = (y * w + x) * 4;
      final c = Color.fromARGB(255, data.getUint8(i), data.getUint8(i + 1), data.getUint8(i + 2));
      if (c.computeLuminance() < darkest.computeLuminance()) darkest = c;
    }
  }
  return darkest;
}

void main() {
  group('M1 the white cards as milky glass', () {
    testWidgets('To do, Usage and the running processes sit on milky glass, bevel kept', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0)]), size: const Size(1920, 1200));
      for (final key in cards) {
        final card = find.byKey(Key(key));
        expect(card, findsOneWidget, reason: key);
        final milk = find.ancestor(of: card, matching: find.byType(MilkyGlass));
        expect(milk, findsOneWidget, reason: '$key on milky glass');
        expect(tester.getRect(milk), tester.getRect(card), reason: '$key: the glass is as large as the card');
        // The M37 D8 bevel stays, as large as the card.
        final bevel = find.ancestor(of: card, matching: find.byType(SheetBevel));
        expect(bevel, findsOneWidget, reason: key);
        expect(tester.getRect(bevel), tester.getRect(card), reason: key);
        // M47 S1: no backdrop blur; the texture and a shadow outside.
        final blur = find.descendant(of: milk, matching: find.byType(BackdropFilter));
        expect(blur, findsNothing, reason: '$key has no backdrop blur');
        final painters = [
          for (final e in find.descendant(of: milk, matching: find.byType(CustomPaint)).evaluate())
            (e.widget as CustomPaint).painter,
        ];
        expect(painters.whereType<MilkyTexturePainter>(), isNotEmpty, reason: '$key textured');
        expect(painters.whereType<OuterShadowPainter>(), isNotEmpty, reason: '$key casts a shadow');
        // The sheet itself paints no white over the glass.
        final material = find.descendant(of: card, matching: find.byType(Material)).first;
        expect(tester.widget<Material>(material).type, MaterialType.transparency, reason: key);
      }
      expect(tester.takeException(), isNull);
    });

    test('about 95 % opaque white, a 1 px light edge, a faint texture', () {
      for (final c in MilkyGlass.fill) {
        expect(c.a, inInclusiveRange(0.92, 0.98), reason: 'about 95 % opaque');
        expect(c.computeLuminance(), greaterThan(0.9), reason: 'white');
      }
      expect(MilkyGlass.edgeWidth, 1);
      expect(MilkyGlass.edge.computeLuminance(), greaterThan(0.95), reason: 'a light edge');
      // The edge shows against the glass over the navy: lighter than it.
      final glass = Color.alphaBlend(MilkyGlass.fill.last, AppTheme.navy);
      expect(
        Color.alphaBlend(MilkyGlass.edge, AppTheme.navy).computeLuminance(),
        greaterThan(glass.computeLuminance()),
      );
      // Non-intrusive: no mark of the texture stronger than 6 %.
      expect(MilkyTexturePainter.sheen.a, inExclusiveRange(0, 0.5));
      expect(MilkyTexturePainter.grain.a, inExclusiveRange(0, 0.06));
      expect(MilkyGlass.shadow.blurRadius, greaterThan(0), reason: 'the shadow stays');
    });

    testWidgets('the text inside stays dark on light and reads at 4.5:1 on the darkest spot', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0)]), size: const Size(1920, 1200));
      final styles = <String, DocumentStyle>{
        for (final key in cards)
          key: DocumentStyle.of(
            tester.element(find.descendant(of: find.byKey(Key(key)), matching: find.byType(Column)).first),
          ),
      };
      final darkest = await darkestMilk(tester, const Size(480, 320));
      expect(darkest.computeLuminance(), greaterThan(0.75), reason: 'milky white, not grey');
      for (final MapEntry(:key, value: style) in styles.entries) {
        for (final (what, color) in [('body', style.body.color!), ('note', style.note.color!)]) {
          expect(color.computeLuminance(), lessThan(0.2), reason: '$key $what is dark');
          expect(contrast(color, darkest), greaterThanOrEqualTo(4.5), reason: '$key $what');
        }
      }
    });
  });

  group('M2 the chart\'s explanation in its (i)', () {
    // M39 T3: the chart is now four trend tiles; their explanation is still only in the (i).
    testWidgets('no explanation under the tiles; the (i) has it', (tester) async {
      await pumpDashboard(tester, withBoard()..metricsValue = withTrend(twelve(), sixWeeks()));
      expect(find.byKey(const Key('trend-grid')), findsOneWidget);
      final body = helpText(HelpTopic.dashboardUsage).body;
      for (final words in ['Four measures', 'last 5 finished runs', 'dashed line is last week']) {
        expect(find.textContaining(words), findsNothing, reason: words);
        expect(body, contains(words), reason: words);
      }
      // Per week too: no explanation under the tiles.
      await tester.tap(find.text('Per week'));
      await tester.pumpAndSettle();
      expect(find.textContaining('dashed line'), findsNothing);
      expect(find.textContaining('median, over'), findsNothing);
    });
  });

  group('M3 the small cards as frosted pearl, the state a dot', () {
    /// The pearl a keyed card is drawn on: its own, or around it.
    Finder pearlOf(Finder f) => f.evaluate().single.widget is PearlCard
        ? f
        : find.descendant(of: f, matching: find.byType(PearlCard)).evaluate().isNotEmpty
        ? find.descendant(of: f, matching: find.byType(PearlCard))
        : find.ancestor(of: f, matching: find.byType(PearlCard));

    Future<FakeEngineClient> pump(WidgetTester tester) async {
      final fake = withBoard(
        running: [
          work(0),
          work(1, agent: 'codex'),
        ],
      );
      fake.appList = [
        appSummary('a-0', title: 'Built', state: 'delivered', updatedAt: DateTime.utc(2026, 12, 10, 3)),
        appSummary('a-1', title: 'Building', state: 'building', updatedAt: DateTime.utc(2026, 12, 10, 2)),
        appSummary('a-2', title: 'Stopped', state: 'stopped', updatedAt: DateTime.utc(2026, 12, 10, 1)),
      ];
      fake.runList = [
        summary('r-0', status: 'waiting', createdAt: DateTime.utc(2026, 12, 10, 3)),
        summary('r-1', status: 'delivered', createdAt: DateTime.utc(2026, 12, 10, 2)),
        summary('r-2', status: 'stopped', createdAt: DateTime.utc(2026, 12, 10, 1)),
      ];
      await pumpDashboard(tester, fake, size: const Size(1920, 1400));
      return fake;
    }

    void expectPearl(WidgetTester tester, String key, Color state) {
      final card = find.byKey(Key(key));
      expect(card, findsOneWidget, reason: key);
      final pearl = pearlOf(card);
      expect(pearl, findsOneWidget, reason: '$key on pearl');
      // No tinge, no navy base: no glass of the dark kind around or inside it.
      expect(
        find.ancestor(of: card, matching: find.byType(GlassPanel)),
        findsNothing,
        reason: key,
      );
      expect(
        find.descendant(of: pearl, matching: find.byType(GlassPanel)),
        findsNothing,
        reason: key,
      );
      // One dot, in the state's colour deepened.
      final dots = find.descendant(of: pearl, matching: find.byType(StateDot));
      expect(dots, findsOneWidget, reason: '$key: one dot');
      expect(tester.widget<StateDot>(dots).color, PearlCard.dotColor(state), reason: '$key dot colour');
    }

    testWidgets('Recent apps and Recent runs: pearl, a dot in the state colour', (tester) async {
      final fake = await pump(tester);
      for (final a in fake.appList) {
        expectPearl(tester, 'recent-${a.appId}', appColor(state: a.state, outstanding: 0).stripe);
      }
      for (final r in fake.runList) {
        expectPearl(tester, 'recent-run-${r.runId}', runColor(r.status).stripe);
      }
      // The dot sits before the status word, on its line.
      final dot = tester.getRect(
        find.descendant(of: pearlOf(find.byKey(const Key('recent-a-0'))), matching: find.byType(StateDot)),
      );
      final word = tester.getRect(find.textContaining('delivered').first);
      expect(dot.right, lessThanOrEqualTo(word.left));
      expect(dot.center.dy, moreOrLessEquals(word.center.dy, epsilon: 4));
    });

    testWidgets('the running processes and the accounts: pearl, a dot in the vendor colour', (tester) async {
      await pump(tester);
      // M43 F3: the running items are glass tiles on the navy now, the dot still the vendor's.
      for (final (i, v) in const [(0, 'claude'), (1, 'codex')]) {
        final item = find.byKey(Key('process-$i'));
        expect(find.descendant(of: item, matching: find.byType(GlassPanel)), findsOneWidget);
        expect(find.descendant(of: item, matching: find.byType(PearlCard)), findsNothing);
        expect(
          tester.widget<StateDot>(find.descendant(of: item, matching: find.byType(StateDot))).color,
          PearlCard.dotColor(VendorColors.of(v)),
        );
      }
      for (final (i, worker) in ['claude-bootcamp', 'codex', 'grok'].indexed) {
        expectPearl(tester, 'board-card-$i', VendorColors.of(vendorOf(worker)));
      }
    });

    test('the pearl: light, a light edge, no tinge; the dot reads on it', () {
      for (final c in PearlCard.fill) {
        expect(c.a, 1, reason: 'opaque');
        expect(c.computeLuminance(), greaterThan(0.8), reason: 'light');
        final hsl = HSLColor.fromColor(c);
        expect(hsl.saturation * (1 - (2 * hsl.lightness - 1).abs()), lessThan(0.06), reason: 'no tinge');
      }
      expect(PearlCard.edge.computeLuminance(), greaterThan(0.95));
      final darkest = PearlCard.fill.last;
      for (final s in [
        StatusColor.done,
        StatusColor.attention,
        StatusColor.building,
        StatusColor.error,
        StatusColor.idle,
      ]) {
        expect(contrast(PearlCard.dotColor(s.stripe), darkest), greaterThanOrEqualTo(3), reason: s.name);
      }
      for (final v in ['claude', 'codex', 'grok', 'own']) {
        expect(contrast(PearlCard.dotColor(VendorColors.of(v)), darkest), greaterThanOrEqualTo(3), reason: v);
      }
    });

    testWidgets('every text on the pearl is dark and reads at 4.5:1', (tester) async {
      await pump(tester);
      final darkest = PearlCard.fill.last;
      final pearls = find.byType(PearlCard);
      expect(pearls.evaluate().length, greaterThanOrEqualTo(11));
      var checked = 0;
      for (final e in find.descendant(of: pearls, matching: find.byType(RichText)).evaluate()) {
        final text = e.widget as RichText;
        final plain = text.text.toPlainText().trim();
        if (plain.isEmpty || plain == '–') continue;
        // M43 F5: a To do item's button is its own navy pane on the pearl, light text on it.
        if (e.findAncestorWidgetOfExactType<GlassButton>() != null) continue;
        final color = text.text.style?.color;
        expect(color, isNotNull, reason: plain);
        final what = e.findAncestorWidgetOfExactType<Icon>()?.icon?.toString() ?? '"$plain"';
        expect(contrast(color!, darkest), greaterThanOrEqualTo(4.5), reason: '$what on the pearl');
        checked++;
      }
      expect(checked, greaterThan(30));
    });
  });
}
