// M44 W1–W3 (docs/milestones/M44.criteria.md): the Dashboard's milky glass (M38 M1) for
// every white sheet and column: the shared light sheet (PageSheet, DocumentSheet, an
// opened run's view, the Production sheet) draws as MilkyGlass, its text stays dark on
// light at 4.5:1 or more, and no screen keeps an opaque white page column.
import 'dart:ui' as ui;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/board_view.dart' show SheetBevel;
import 'package:app_factory_desktop/ui/document_page.dart' show OnPage;
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart' show RuleDetailScreen;
import 'package:app_factory_desktop/ui/setup_checklist.dart' show SetupChecklistScreen;
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_spec_document_test.dart' show fullSpec;
import 'fake_engine_client.dart';
import 'm23_helpers.dart' show everyKind;
import 'approve_result_screenshot_test.dart' show png, settleImages;
import 'm25_result_document_test.dart' show result;
import 'm34_theme_test.dart' show contrast;
import 'm41_run_view_test.dart' show pumpRun;

const size = Size(1920, 1200);

/// The top-level tabs, by their rail key. Apps and the Rulebook have no white container
/// since M37 P1/B1 (their cards are glass straight on the navy page): nothing there to turn
/// milky, and nothing white may come back.
const tabs = {
  'nav-dashboard': true,
  'nav-production': true,
  'nav-new-idea': true,
  'nav-apps': false,
  'nav-runs': true,
  'nav-inbox': true,
  'nav-rulebook': false,
  'nav-settings': true,
};

Future<void> pumpTabs(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
      home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake)),
    ),
  );
  await tester.pumpAndSettle();
}

/// The page's own content: the main view beside the rail (the topmost FactoryScaffold).
Finder content() => find.byType(FactoryScaffold).last;

/// The milky glass on the page.
Finder milk() => find.descendant(of: content(), matching: find.byType(MilkyGlass));

/// The colour a widget fills its box with, when it is a surface; null otherwise.
Color? fillOf(Element e) {
  final w = e.widget;
  return switch (w) {
    Material(type: MaterialType.transparency) => null,
    Material(:final color, :final type) =>
      color ?? (type == MaterialType.canvas ? Theme.of(e).canvasColor : null),
    Card(:final color) => color ?? Theme.of(e).cardTheme.color ?? Theme.of(e).colorScheme.surfaceContainerLow,
    ColoredBox(:final color) => color,
    DecoratedBox(decoration: BoxDecoration(:final color)) => color,
    DecoratedBox(decoration: ShapeDecoration(:final color)) => color,
    _ => null,
  };
}

/// Every opaque white or near-white surface at least as large as a page column (a sheet's
/// least width, DocumentStyle.minSheet; the To-dos' tinted cards are smaller).
List<String> opaqueWhiteColumns(WidgetTester tester) {
  final found = <String>[];
  for (final e in find.byWidgetPredicate((w) => w is Material || w is Card || w is ColoredBox || w is DecoratedBox).evaluate()) {
    final c = fillOf(e);
    if (c == null || c.a < 0.99 || c.computeLuminance() < 0.8) continue;
    final box = e.renderObject;
    if (box is! RenderBox || !box.hasSize) continue;
    // Under the navy page (a Scaffold's canvas): hidden, not a white column.
    if (find.descendant(of: find.byElementPredicate((x) => x == e), matching: find.byType(OnPage)).evaluate().isNotEmpty) {
      continue;
    }
    if (box.size.width >= 560 && box.size.height >= 300) {
      found.add('${e.widget.runtimeType} ${box.size} $c (${e.widget.key})');
    }
  }
  return found;
}

/// The darkest pixel of an empty milky sheet (the shared one, with the bevel) on the navy.
Future<Color> darkestSheet(WidgetTester tester) async {
  final key = GlobalKey();
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light(),
      home: Align(
        alignment: Alignment.topLeft,
        child: RepaintBoundary(
          key: key,
          child: const ColoredBox(
            color: AppTheme.navy,
            child: SizedBox(width: 480, height: 320, child: MilkyPanel(child: SizedBox.expand())),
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
  // The rounded corners and the edge left out: no text sits there.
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

/// The text painted straight on milky glass (not on a card, button or chip on it): each
/// paragraph's colours, by its text.
Map<String, List<Color>> textOnMilk(WidgetTester tester) {
  final out = <String, List<Color>>{};
  for (final glass in milk().evaluate()) {
    for (final e in find.descendant(of: find.byElementPredicate((x) => x == glass), matching: find.byType(RichText)).evaluate()) {
      // A surface between the text and the glass (a card, a filled button, a chip): its
      // own colours, checked by its own milestone.
      var onSurface = false;
      e.visitAncestorElements((a) {
        if (a == glass) return false;
        final w = a.widget;
        final fill = fillOf(a);
        if ((fill != null && fill.a > 0) ||
            w is GlassPanel ||
            w is PearlCard ||
            w is GlassButton ||
            w is Opacity ||
            (w is CustomPaint && w.painter != null && w.painter is! MilkyTexturePainter && w.painter is! OuterShadowPainter) ||
            (w is ButtonStyleButton && !w.enabled)) {
          onSurface = true;
          return false;
        }
        return true;
      });
      if (onSurface) continue;
      final p = e.renderObject! as RenderParagraph;
      final colors = <Color>[];
      p.text.visitChildren((span) {
        final c = span.style?.color;
        if (c != null && (span is! TextSpan || (span.text ?? '').trim().isNotEmpty)) colors.add(c);
        return true;
      });
      if (colors.isEmpty && p.text.style?.color != null) colors.add(p.text.style!.color!);
      final text = p.text.toPlainText().trim();
      if (text.isNotEmpty) out[text] = colors;
    }
  }
  return out;
}

/// W1–W3 for the screen on show: milky glass under its content (when [white] it had a white
/// container), the glass as the Dashboard's (blur where it is cheap, texture, edge, bevel,
/// shadow), no opaque white column, and text on the glass at 4.5:1 or more.
void expectMilky(WidgetTester tester, String what, {required bool white, required Color darkest}) {
  expect(opaqueWhiteColumns(tester), isEmpty, reason: '$what: no opaque white page column');
  if (!white) return;
  expect(milk(), findsWidgets, reason: '$what: milky glass under the content');
  for (final glass in milk().evaluate()) {
    final g = find.byElementPredicate((x) => x == glass);
    final painters = [
      for (final e in find.descendant(of: g, matching: find.byType(CustomPaint)).evaluate())
        (e.widget as CustomPaint).painter,
      for (final e in find.ancestor(of: g, matching: find.byType(CustomPaint)).evaluate())
        (e.widget as CustomPaint).foregroundPainter,
      // M48 W1: a sheet in a GlassWindow has the window's one shadow, round the whole.
      for (final e in find.ancestor(of: g, matching: find.byType(GlassWindow)).evaluate())
        for (final c in find.descendant(of: find.byElementPredicate((x) => x == e), matching: find.byKey(const Key('glass-window'))).evaluate())
          (c.widget as CustomPaint).painter,
    ];
    expect(painters.whereType<MilkyTexturePainter>(), isNotEmpty, reason: '$what: textured');
    expect(painters.whereType<OuterShadowPainter>(), isNotEmpty, reason: '$what: a shadow outside');
    expect(find.ancestor(of: g, matching: find.byType(SheetBevel)), findsWidgets, reason: '$what: the bevel');
  }
  // Runs' sheet holds only its cards: no text straight on the glass there.
  final texts = textOnMilk(tester);
  for (final MapEntry(key: text, value: colors) in texts.entries) {
    for (final c in colors) {
      final ratio = contrast(Color.alphaBlend(c, darkest), darkest);
      expect(ratio, greaterThanOrEqualTo(4.5), reason: '$what: "$text" in $c reads at ${ratio.toStringAsFixed(2)}:1');
    }
  }
}

void main() {
  setUp(resetSeq);

  testWidgets('W1–W3 every top-level tab: milky glass, no white column, dark text', (tester) async {
    final darkest = await darkestSheet(tester);
    expect(darkest.computeLuminance(), greaterThan(0.7), reason: 'milky white, not grey (the bevel shades it a little)');
    final fake = everyKind()..setupValue = const SetupStatus(complete: true, items: []);
    fake.runList = [summary('r-1', status: 'delivered', appId: 'a-2')];
    await pumpTabs(tester, fake);
    for (final MapEntry(key: tab, value: white) in tabs.entries) {
      await tester.tap(find.byKey(Key(tab)));
      await tester.pumpAndSettle();
      expectMilky(tester, tab, white: white, darkest: darkest);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('W1, W3 the list screens\' sheet and a document page\'s sheets are milky glass', (tester) async {
    final fake = everyKind()..setupValue = const SetupStatus(complete: true, items: []);
    await pumpTabs(tester, fake);
    await tester.tap(find.byKey(const Key('nav-inbox')));
    await tester.pumpAndSettle();
    // PageSheet: the glass is the sheet, with the 24 px navy margin.
    final sheet = find.byKey(const Key('page-sheet'));
    expect(tester.widget(sheet), isA<MilkyPanel>());
    final glass = find.descendant(of: sheet, matching: find.byType(MilkyGlass));
    expect(tester.getRect(glass), tester.getRect(sheet));
    // M47 S1: no backdrop blur, a fixed sheet included.
    expect(find.descendant(of: glass, matching: find.byType(BackdropFilter)), findsNothing);
    await tester.tap(find.byKey(const Key('nav-settings')));
    await tester.pumpAndSettle();
    final settings = find.byKey(const Key('settings-sheet'));
    final paper = find.descendant(of: settings, matching: find.byType(MilkyGlass));
    expect(tester.getRect(paper), tester.getRect(settings), reason: 'the glass is the sheet');
    // A sheet that scrolls with its page over the flat navy: no blur (it would show
    // nothing there and cost a pass every frame).
    expect(find.descendant(of: paper, matching: find.byType(BackdropFilter)), findsNothing);
  });

  testWidgets('W1 the setup checklist', (tester) async {
    final darkest = await darkestSheet(tester);
    // The start-up checklist shows while there is no app and the setup is not complete.
    final fake = everyKind()
      ..appList = []
      ..setupValue = const SetupStatus(
        complete: false,
        items: [SetupItem(id: 'model', ok: false, optional: false, label: 'Model server answers', todo: 'Start it')],
      );
    await pumpTabs(tester, fake);
    expect(find.byType(SetupChecklistScreen), findsOneWidget);
    expectMilky(tester, 'setup checklist', white: true, darkest: darkest);
  });

  testWidgets('W1–W3 an opened app', (tester) async {
    final darkest = await darkestSheet(tester);
    final fake = everyKind()..setupValue = const SetupStatus(complete: true, items: []);
    await pumpTabs(tester, fake);
    await tester.tap(find.byKey(const Key('nav-apps')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('app-a-2')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-sheet')), findsOneWidget); // M57 P1: one white sheet
    expectMilky(tester, 'app', white: true, darkest: darkest);
  });

  testWidgets('W1–W3 an opened run: the view beside the glass column is milky', (tester) async {
    final darkest = await darkestSheet(tester);
    await pumpRun(tester);
    final pane = find.byKey(const Key('run-view-pane'));
    expect(tester.widget(pane), isA<MilkyPanel>());
    expectMilky(tester, 'run', white: true, darkest: darkest);
  });

  testWidgets('W1–W3 the documents: the spec, the result and a rule', (tester) async {
    final darkest = await darkestSheet(tester);
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = FakeEngineClient()..screenshots['r1/1'] = png;
    Future<void> show(Widget page, String what) async {
      await tester.pumpWidget(MaterialApp(theme: AppTheme.light(), home: page));
      await tester.pumpAndSettle();
      await settleImages(tester);
      expectMilky(tester, what, white: true, darkest: darkest);
    }

    await show(ApproveSpecScreen(client: fake, runId: 'r1', spec: fullSpec()), 'spec');
    await show(
      ApproveResultScreen(client: fake, runId: 'r1', result: result(), appTitle: 'Gym log'),
      'result',
    );
    fake.ruleList = [makeRule('learned-001', principle: 'Buttons say what they do.')];
    await show(RuleDetailScreen(client: fake, ruleId: 'learned-001'), 'rule');
  });

  testWidgets('W2 small cards on a milky sheet keep their own look; dialogs their surface', (tester) async {
    final fake = everyKind()..setupValue = const SetupStatus(complete: true, items: []);
    await pumpTabs(tester, fake);
    await tester.tap(find.byKey(const Key('nav-inbox')));
    await tester.pumpAndSettle();
    // M58 T1: the To-dos' rows are pearl cards (as the Dashboard's), not milky glass.
    final sheet = find.byKey(const Key('page-sheet'));
    expect(find.descendant(of: sheet, matching: find.byType(PearlCard)), findsWidgets);
    expect(find.descendant(of: find.descendant(of: sheet, matching: find.byType(PearlCard)), matching: find.byType(MilkyGlass)), findsNothing);
    // A dialog keeps its own surface (no milky glass inside it).
    showDialog<void>(
      context: tester.element(sheet),
      builder: (_) => const AlertDialog(content: Text('A dialog', key: Key('dialog-text'))),
    );
    await tester.pumpAndSettle();
    final dialog = find.byType(AlertDialog);
    expect(find.descendant(of: dialog, matching: find.byType(MilkyGlass)), findsNothing);
    expect(find.ancestor(of: dialog, matching: find.byType(MilkyGlass)), findsNothing);
  });
}
