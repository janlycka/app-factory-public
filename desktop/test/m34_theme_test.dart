// M34 T1–T3 (docs/milestones/M34.criteria.md): the navy theme. T1: navy behind the page
// columns, white sheets with radius 12, a light bevel and a light shadow, text on the navy
// readable (WCAG contrast at least 4.5:1). T2: one button radius of 12, set in the theme.
// T3: the side rail's selected tab runs into the navy main view, with 5 px curves.
// M36 R1 (docs/milestones/M36.criteria.md): the rail is on glass and the ribbon has no
// "App Factory"; the rail's checks here follow (the glass's own are in m36_*_test.dart).
import 'dart:math' as math;
import 'dart:ui' show PictureRecorder, Tristate;

import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/board_view.dart' show SheetBevel, SheetBevelPainter;
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// WCAG 2 relative luminance and contrast ratio (https://www.w3.org/TR/WCAG21/#dfn-contrast-ratio).
double luminance(Color c) {
  double channel(double v) => v <= 0.03928 ? v / 12.92 : math.pow((v + 0.055) / 1.055, 2.4).toDouble();
  return 0.2126 * channel(c.r) + 0.7152 * channel(c.g) + 0.0722 * channel(c.b);
}

double contrast(Color a, Color b) {
  final la = luminance(a), lb = luminance(b);
  return (math.max(la, lb) + 0.05) / (math.min(la, lb) + 0.05);
}

/// [fg] over [bg], with [fg]'s alpha blended in.
double contrastOver(Color fg, Color bg) => contrast(Color.alphaBlend(fg, bg), bg);

Widget app(Widget home, {ThemeData? theme}) =>
    MaterialApp(theme: theme ?? AppTheme.light(), home: home);

/// The colour a rendered text paints in.
Color textColor(WidgetTester tester, Finder text) {
  final paragraph = tester.renderObject<RenderParagraph>(find.descendant(of: text, matching: find.byType(RichText)).first);
  return paragraph.text.style!.color!;
}

FontWeight? textWeight(WidgetTester tester, Finder text) {
  final paragraph = tester.renderObject<RenderParagraph>(find.descendant(of: text, matching: find.byType(RichText)).first);
  return paragraph.text.style!.fontWeight;
}

BorderRadius radiusOf(ShapeBorder? shape) => switch (shape) {
  RoundedRectangleBorder(:final borderRadius) => borderRadius.resolve(TextDirection.ltr),
  _ => throw StateError('not a rounded rectangle: $shape'),
};

// M48 R1: the rail's tabs take the white cards' radius (12 px, was 5 px).
const tabRadius = Radius.circular(DocumentStyle.radius);

/// M44: the milky sheet's darkest paper over the navy: its milk with the bevel's inner shade.
final milkOnNavy =
    Color.alphaBlend(SheetBevelPainter.innerBottom, Color.alphaBlend(MilkyGlass.fill.last, AppTheme.navy));

/// A screen with the shell's rail (four tabs, [selected] chosen) and a document page.
Widget shell({int selected = 1, ValueChanged<int>? onSelect}) => ShellRail(
  railFor: (_) => NavigationRail(
    selectedIndex: selected,
    labelType: NavigationRailLabelType.all,
    onDestinationSelected: onSelect,
    destinations: const [
      NavigationRailDestination(icon: Icon(Icons.dashboard_outlined, key: Key('nav-a')), label: Text('Dashboard')),
      NavigationRailDestination(icon: Icon(Icons.apps, key: Key('nav-b')), label: Text('Apps')),
      NavigationRailDestination(icon: Icon(Icons.inbox_outlined, key: Key('nav-c')), label: Text('Inbox')),
      NavigationRailDestination(icon: Icon(Icons.tune, key: Key('nav-d')), label: Text('Settings')),
    ],
  ),
  child: const FactoryScaffold(
    title: 'Page',
    body: DocumentPage(left: [DocumentTitle('A title'), Text('Body text', key: Key('body'))]),
  ),
);

void main() {
  group('T1 the navy page', () {
    test('the page colour is navy: blue clearly above red and green, lightness under 25%', () {
      final navy = DocumentStyle.pageColor(AppTheme.light().colorScheme);
      expect(navy, AppTheme.navy);
      expect(navy, const Color(0xFF14213D));
      final r = navy.r, g = navy.g, b = navy.b;
      expect(b - math.max(r, g), greaterThan(0.06), reason: 'blue clearly above red and green');
      final lightness = (math.max(r, math.max(g, b)) + math.min(r, math.min(g, b))) / 2;
      expect(lightness, lessThan(0.25));
    });

    testWidgets('a document page paints navy behind its sheets', (tester) async {
      await tester.pumpWidget(app(const Scaffold(body: DocumentPage(left: [Text('x')]))));
      final boxes = tester.widgetList<ColoredBox>(
        find.ancestor(of: find.byType(DocumentSheet), matching: find.byType(ColoredBox)),
      );
      expect(boxes.map((b) => b.color), contains(AppTheme.navy));
    });

    testWidgets('a sheet: radius 12, a lighter top-left edge, a darker bottom-right one, a light shadow', (tester) async {
      await tester.pumpWidget(app(const Scaffold(body: DocumentPage(left: [Text('x')]))));
      // M44 W1: the sheet is the Dashboard's milky glass with the M37 D8 bevel inside its edge.
      final sheet = find.byType(DocumentSheet);
      expect(find.descendant(of: sheet, matching: find.byType(MilkyGlass)), findsOneWidget);
      final bevel = tester.widget<SheetBevel>(find.descendant(of: sheet, matching: find.byType(SheetBevel)));
      expect(bevel.inset, MilkyGlass.edgeWidth);
      expect(DocumentStyle.radius, 12);
      expect(MilkyGlass.radius, DocumentStyle.radius);
      final paper = milkOnNavy;
      expect(luminance(SheetBevelPainter.highlight), greaterThan(luminance(paper)), reason: 'the top-left edge is lighter');
      final dark = Color.alphaBlend(SheetBevelPainter.shade, paper);
      expect(luminance(dark), lessThan(luminance(paper)), reason: 'the bottom-right edge is darker');
      // Light, not a strong light-to-dark rim (house style: subtle bevels).
      expect(contrast(dark, paper), lessThan(1.8));
      expect(MilkyGlass.shadow.blurRadius, greaterThan(0), reason: 'a light shadow');
      expect(MilkyGlass.shadow.color.a, lessThanOrEqualTo(0.6));
    });

    test('the bevel paints its two edges', () {
      final recorder = PictureRecorder();
      const border = BevelBorder(
        borderRadius: BorderRadius.all(Radius.circular(12)),
        light: Colors.white,
        dark: Colors.black,
      );
      border.paint(Canvas(recorder), const Rect.fromLTWH(0, 0, 200, 100));
      expect(recorder.endRecording(), isNotNull);
      expect(border.copyWith(), isA<BevelBorder>());
      expect(border.scale(2), isA<BevelBorder>());
    });

    test('the page theme keeps the platform and the density (scrollbars behave the same)', () {
      final light = ThemeData(platform: TargetPlatform.linux, visualDensity: VisualDensity.compact);
      final page = AppTheme.onNavy(light);
      expect(page.platform, TargetPlatform.linux);
      expect(page.visualDensity, VisualDensity.compact);
    });

    testWidgets('a list screen sits in one light sheet with a 24 px navy margin', (tester) async {
      await tester.pumpWidget(app(const FactoryScaffold(title: 'List', onSheet: true, body: Text('row', key: Key('row')))));
      // M44 W1: the sheet is milky glass (radius 12, the bevel, a light shadow).
      expect(tester.widget(find.byKey(const Key('page-sheet'))), isA<MilkyPanel>());
      expect(find.descendant(of: find.byKey(const Key('page-sheet')), matching: find.byType(MilkyGlass)), findsOneWidget);
      final rect = tester.getRect(find.byKey(const Key('page-sheet')));
      // M37 S1: under the page's header (its title and the glass cluster), not a ribbon.
      final header = tester.getRect(find.byKey(const Key('page-header')));
      expect(rect.left, 24);
      expect(rect.top, header.bottom + 24);
      expect(Theme.of(tester.element(find.byKey(const Key('row')))).brightness, Brightness.light);
      expect(contrastOver(textColor(tester, find.byKey(const Key('row'))), milkOnNavy), greaterThanOrEqualTo(4.5));
      final page = tester.widgetList<ColoredBox>(
        find.ancestor(of: find.byKey(const Key('page-sheet')), matching: find.byType(ColoredBox)),
      );
      expect(page.map((b) => b.color), contains(AppTheme.navy));
    });

    test('text and accents on the navy read at 4.5:1 or more', () {
      final page = AppTheme.onNavy(AppTheme.light());
      final c = page.colorScheme;
      expect(c.surface, AppTheme.navy);
      for (final (name, colour) in [
        ('onSurface', c.onSurface),
        ('onSurfaceVariant', c.onSurfaceVariant),
        ('primary (buttons, progress bars)', c.primary),
        ('error', c.error),
        ('titleMedium', page.textTheme.titleMedium!.color!),
        ('bodyLarge', page.textTheme.bodyLarge!.color!),
      ]) {
        expect(contrastOver(colour, AppTheme.navy), greaterThanOrEqualTo(4.5), reason: name);
      }
    });

    testWidgets('text put straight on the navy (outside a sheet) is light; text in a sheet stays dark', (tester) async {
      await tester.pumpWidget(app(Scaffold(
        body: OnPage(
          child: Column(children: [
            const Text('On the page', key: Key('on-page')),
            const LinearProgressIndicator(key: Key('bar')),
            DocumentSheet(padding: 8, children: const [Text('In a sheet', key: Key('in-sheet'))]),
          ]),
        ),
      )));
      expect(contrastOver(textColor(tester, find.byKey(const Key('on-page'))), AppTheme.navy),
          greaterThanOrEqualTo(4.5));
      final bar = Theme.of(tester.element(find.byKey(const Key('bar')))).colorScheme.primary;
      expect(contrastOver(bar, AppTheme.navy), greaterThanOrEqualTo(4.5), reason: 'the progress bar');
      expect(contrastOver(textColor(tester, find.byKey(const Key('in-sheet'))), milkOnNavy),
          greaterThanOrEqualTo(4.5));
      expect(Theme.of(tester.element(find.byKey(const Key('in-sheet')))).brightness, Brightness.light,
          reason: 'a sheet takes the app theme back');
    });

    testWidgets('the page header and the rail read at 4.5:1 or more', (tester) async {
      // M37 S1: no ribbon; a page's title sits on the navy page.
      await tester.pumpWidget(app(const FactoryScaffold(title: 'Page', body: SizedBox())));
      expect(contrastOver(textColor(tester, find.byKey(const Key('ribbon-title'))), AppTheme.navy),
          greaterThanOrEqualTo(4.5));
      await tester.pumpWidget(app(shell()));
      // M36 R1: the rail is glass over navy (its lightest spot is measured in m36_glass_test).
      final rail = Color.alphaBlend(GlassColors.tintTop, AppTheme.navy);
      expect(contrastOver(textColor(tester, find.text('Inbox')), rail), greaterThanOrEqualTo(4.5));
      expect(contrastOver(textColor(tester, find.text('Apps')), AppTheme.navy), greaterThanOrEqualTo(4.5));
    });

    testWidgets('a dialog stays light', (tester) async {
      await tester.pumpWidget(app(const Scaffold(body: DocumentPage(left: [Text('x')]))));
      final style = DocumentStyle.of(tester.element(find.text('x')));
      expect(luminance(style.sheet), greaterThan(0.85));
    });
  });

  group('T2 one button radius', () {
    final twelve = BorderRadius.circular(12);

    test('every button theme has radius 12', () {
      for (final theme in [AppTheme.light(), AppTheme.onNavy(AppTheme.light())]) {
        final states = <WidgetState>{};
        for (final (name, style) in [
          ('filled', theme.filledButtonTheme.style),
          ('outlined', theme.outlinedButtonTheme.style),
          ('text', theme.textButtonTheme.style),
          ('elevated', theme.elevatedButtonTheme.style),
          ('segmented', theme.segmentedButtonTheme.style),
          ('icon', theme.iconButtonTheme.style),
        ]) {
          expect(radiusOf(style!.shape!.resolve(states)), twelve, reason: name);
        }
        expect(radiusOf(theme.floatingActionButtonTheme.shape), twelve, reason: 'FAB');
        expect(radiusOf(theme.chipTheme.shape), twelve, reason: 'chips');
      }
    });

    testWidgets('rendered buttons of every kind have radius 12', (tester) async {
      void noop() {}
      final buttons = <String, Widget>{
        'filled': FilledButton(onPressed: noop, child: const Text('a')),
        'tonal': FilledButton.tonal(onPressed: noop, child: const Text('a')),
        'outlined': OutlinedButton(onPressed: noop, child: const Text('a')),
        'text': TextButton(onPressed: noop, child: const Text('a')),
        'elevated': ElevatedButton(onPressed: noop, child: const Text('a')),
        'icon-filled': IconButton.filled(onPressed: noop, icon: const Icon(Icons.add)),
        'icon-tonal': IconButton.filledTonal(onPressed: noop, icon: const Icon(Icons.add)),
        'icon-outlined': IconButton.outlined(onPressed: noop, icon: const Icon(Icons.add)),
        'fab': FloatingActionButton.extended(onPressed: noop, label: const Text('a')),
      };
      await tester.pumpWidget(app(Scaffold(
        body: Wrap(children: [
          for (final e in buttons.entries) KeyedSubtree(key: Key(e.key), child: e.value),
          SegmentedButton<int>(
            key: const Key('segmented'),
            segments: const [ButtonSegment(value: 1, label: Text('a')), ButtonSegment(value: 2, label: Text('b'))],
            selected: const {1},
            onSelectionChanged: (_) {},
          ),
        ]),
      )));
      // The segmented button draws one outline around its segments, from the theme's shape.
      final segmented = tester.widget(find.byWidgetPredicate(
        (w) => w.runtimeType.toString().startsWith('_SegmentedButtonRenderWidget'),
      ));
      expect(radiusOf((segmented as dynamic).enabledBorder as ShapeBorder), twelve, reason: 'segmented');
      for (final key in buttons.keys) {
        // The button's own Material (the one with a shape; the FAB's has one more inside).
        final shapes = [
          for (final m in tester.widgetList<Material>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(Material))))
            ?m.shape,
        ];
        expect(shapes, isNotEmpty, reason: key);
        expect(radiusOf(shapes.first), twelve, reason: key);
      }
    });
  });

  group('T3 the side rail', () {
    // M36 R1: where the rail's glass is, in the rail's own coordinates.
    Path railGlass(WidgetTester tester) {
      final clip = tester.widget<ClipPath>(find.descendant(of: find.byKey(const Key('rail')), matching: find.byType(ClipPath)).first);
      return clip.clipper!.getClip(tester.getSize(find.byKey(const Key('rail'))));
    }

    Offset centreInRail(WidgetTester tester, int i) =>
        tester.getCenter(find.byKey(Key('rail-tab-$i'))) - tester.getRect(find.byKey(const Key('rail'))).topLeft;

    Material tabMaterial(WidgetTester tester, int i) => tester.widget<Material>(
      find.descendant(of: find.byKey(Key('rail-tab-$i')), matching: find.byType(Material)).first,
    );

    testWidgets('the selected tab is navy, white and bold, its left corners rounded 12 px (M48 R1)', (tester) async {
      await tester.pumpWidget(app(shell()));
      final tab = tabMaterial(tester, 1);
      expect(tab.color, AppTheme.navy);
      expect(radiusOf(tab.shape), const BorderRadius.horizontal(left: tabRadius));
      final icon = IconTheme.of(tester.element(find.byKey(const Key('nav-b'))));
      expect(icon.color, Colors.white);
      expect(textColor(tester, find.text('Apps')), Colors.white);
      expect(textWeight(tester, find.text('Apps')), FontWeight.w700);
    });

    testWidgets('unselected tabs keep the rail colour and normal weight', (tester) async {
      await tester.pumpWidget(app(shell()));
      // M36 R1: the rail's colour is its glass, which shows through the unselected tabs.
      for (final i in [0, 2, 3]) {
        expect(tabMaterial(tester, i).color, Colors.transparent, reason: 'tab $i');
        expect(railGlass(tester).contains(centreInRail(tester, i)), isTrue, reason: 'tab $i on glass');
      }
      expect(textWeight(tester, find.text('Inbox')), FontWeight.w400);
      expect(IconTheme.of(tester.element(find.byKey(const Key('nav-c')))).color, isNot(Colors.white));
    });

    testWidgets('the neighbours curve into the navy: bottom-right above, top-right below', (tester) async {
      await tester.pumpWidget(app(shell()));
      expect(radiusOf(tabMaterial(tester, 0).shape), const BorderRadius.only(bottomRight: tabRadius));
      expect(radiusOf(tabMaterial(tester, 2).shape), const BorderRadius.only(topRight: tabRadius));
      expect(radiusOf(tabMaterial(tester, 3).shape), BorderRadius.zero);
      // Navy behind a neighbour's rounded corner: M36 R1 cuts the glass away there.
      final rail = tester.getRect(find.byKey(const Key('rail')));
      final above = tester.getRect(find.byKey(const Key('rail-tab-0'))).bottomRight - rail.topLeft;
      final below = tester.getRect(find.byKey(const Key('rail-tab-2'))).topRight - rail.topLeft;
      expect(railGlass(tester).contains(above + const Offset(-0.5, -0.5)), isFalse, reason: 'the corner above');
      expect(railGlass(tester).contains(below + const Offset(-0.5, 0.5)), isFalse, reason: 'the corner below');
      // M48 R1: past the 12 px corner (was 6 px past a 5 px one).
      expect(railGlass(tester).contains(above + const Offset(-DocumentStyle.radius - 1, -0.5)), isTrue);
    });

    testWidgets('no border or gap: the selected tab runs into the main view, whose corners are square (M35)', (tester) async {
      await tester.pumpWidget(app(shell()));
      expect(find.byWidgetPredicate((w) => w is VerticalDivider && w.key != const Key('ribbon-divider')), findsNothing);
      final tab = tester.getRect(find.byKey(const Key('rail-tab-1')));
      final main = tester.getRect(find.byKey(const Key('main-view')));
      expect(tab.right, main.left);
      // M35 (Jan, 12 December): no rounded corners on the navy main view.
      expect(find.descendant(of: find.byKey(const Key('main-view')), matching: find.byWidgetPredicate(
          (w) => w is ClipRRect && w.borderRadius == const BorderRadius.horizontal(left: tabRadius))), findsNothing);
      // The page inside is the navy one.
      expect(
        tester.widgetList<ColoredBox>(find.descendant(of: find.byKey(const Key('main-view')), matching: find.byType(ColoredBox))).map((b) => b.color),
        contains(AppTheme.navy),
      );
    });

    testWidgets('the first or last tab selected: the space above or below curves too', (tester) async {
      await tester.pumpWidget(app(shell(selected: 0)));
      expect(radiusOf(tabMaterial(tester, 0).shape), const BorderRadius.horizontal(left: tabRadius));
      expect(radiusOf(tabMaterial(tester, 1).shape), const BorderRadius.only(topRight: tabRadius));
      // M41 (Jan): glass above the first tab, curving into the selected first tab.
      // M45 (Jan): the rail runs up beside the title bar, so its top strip is the bar's height more.
      // M46 T3 (Jan): the first tab's top at the bar's bottom, level with the sidebar's.
      expect(tester.getRect(find.byKey(const Key('rail-top'))).height, FactoryTitleBar.height);
      expect(tester.getRect(find.byKey(const Key('rail-tab-0'))).top - tester.getRect(find.byKey(const Key('rail'))).top,
          FactoryTitleBar.height);
      await tester.pumpWidget(app(shell(selected: 3)));
      final end = tester.widget<Material>(
        find.descendant(of: find.byKey(const Key('rail-end')), matching: find.byType(Material)).first,
      );
      expect(radiusOf(end.shape), const BorderRadius.only(topRight: tabRadius));
    });

    testWidgets('a tap selects its tab; the keys of the icons stay', (tester) async {
      int? picked;
      await tester.pumpWidget(app(shell(onSelect: (i) => picked = i)));
      await tester.tap(find.byKey(const Key('nav-c')));
      expect(picked, 2);
      final rail = tester.widget<FactoryRail>(find.byType(FactoryRail));
      expect(rail.selectedIndex, 1);
      expect([for (final d in rail.destinations) (d.label as Text).data], ['Dashboard', 'Apps', 'Inbox', 'Settings']);
      final selected = tester.getSemantics(find.byKey(const Key('rail-tab-1')));
      expect(selected.flagsCollection.isSelected, Tristate.isTrue);
    });
  });
}
