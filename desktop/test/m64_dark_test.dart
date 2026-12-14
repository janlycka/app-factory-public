// M64 (docs/milestones/M64.criteria.md, Jan, 14 Dec): a dark mode. D1 a "Dark mode" switch in
// Settings › This app, kept in desktop.json, applied at once, off by default; D2 the white
// sheets and cards turn ink with light text, done once at the theme, the navy page, the glass
// and the rail as they are; D3 every text on a sheet keeps 4.5:1 with what it sits on.
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help_texts.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart' show everyKind;
import 'm48_runs_test.dart' show sixRuns;
import 'setup_checklist_test.dart' show setupBody;

const ink = Color(0xFF070B16);

/// A preferences file in a fresh folder, with [json] in it (none: no file).
String preferences(String? json) {
  final directory = Directory.systemTemp.createTempSync('app-factory-m64-');
  addTearDown(() => directory.deleteSync(recursive: true));
  final path = '${directory.path}/desktop.json';
  if (json != null) File(path).writeAsStringSync(json);
  return path;
}

/// Every kind of item, apps, runs and a checklist: most of what the sheets can show.
FakeEngineClient richFake() {
  // No running run: its moving parts never settle.
  final runs = [for (final r in sixRuns()) if (r.status != 'running') r];
  final fake = everyKind()
    ..metricsValue = metrics
    ..runList = runs
    ..setupValue = SetupStatus.fromJson(setupBody);
  for (final r in runs) {
    fake.views[r.runId] = RunView(summary: r, stages: const []);
  }
  fake.traces['r-c'] = runTrace('r-c', [traceModel(), traceTool()]);
  fake.appList = [
    appSummary('a-1', title: 'Speedometer', updatedAt: DateTime.utc(2026, 12, 11, 12),
        outstanding: [fake.outstandingList.first]),
    appSummary('a-2', title: 'Timer', state: 'delivered', cost: 0.5),
  ];
  return fake;
}

Future<void> pumpApp(WidgetTester tester, FakeEngineClient fake, String path) async {
  tester.view.physicalSize = const Size(1854, 1168);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(AppFactoryApp(initial: d7.settings, clientFactory: (_) => fake, preferencesPath: path));
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

// ----- Contrast (D3) -----

double contrast(Color a, Color b) {
  final la = a.computeLuminance(), lb = b.computeLuminance();
  return (math.max(la, lb) + 0.05) / (math.min(la, lb) + 0.05);
}

Color opaque(Color c) => c.withValues(alpha: 1);

/// The colours [element] sits on: its nearest painted ancestors, composed up to the first
/// opaque one (a gradient gives one colour per stop). Null: not on a sheet (the glass, the
/// navy page).
List<Color>? backgroundOf(Element element) {
  final layers = <List<Color>>[];
  List<Color>? base;
  bool onSheet = false;
  void add(List<Color> colors) {
    if (base != null) return;
    if (colors.every((c) => c.a >= 0.99)) {
      base = colors;
    } else {
      layers.add(colors);
    }
  }

  element.visitAncestorElements((e) {
    final w = e.widget;
    switch (w) {
      case GlassPanel():
        return false; // on the glass: not a sheet
      case PearlCard():
        add(SheetPalette.of(e).pearlFill);
        onSheet = true;
      case MilkyGlass():
        add(SheetPalette.of(e).milkFill);
        onSheet = true;
      case Dialog():
        onSheet = true;
        if (w.backgroundColor case final c?) add([c]);
      case Material(type: final type, color: final color?) when type != MaterialType.transparency:
        add([color]);
      case ColoredBox(color: final color):
        add([color]);
      case DecoratedBox(decoration: BoxDecoration(color: final color?)):
        add([color]);
      case DecoratedBox(decoration: BoxDecoration(gradient: final Gradient gradient)):
        add(gradient.colors);
      case DecoratedBox(decoration: ShapeDecoration(color: final color?)):
        add([color]);
      default:
        break;
    }
    return base == null || !onSheet ? true : false;
  });
  if (!onSheet || base == null) return null;
  var colors = base!;
  for (final layer in layers.reversed) {
    colors = [for (final b in colors) for (final l in layer) Color.alphaBlend(l, b)];
  }
  return colors;
}

/// A disabled control's words are faded on purpose (as in light mode): not checked.
bool disabled(Element element) {
  var off = false;
  element.visitAncestorElements((e) {
    final w = e.widget;
    if (w is ButtonStyleButton && w.onPressed == null) off = true;
    if (w is ChoiceChip && w.onSelected == null) off = true;
    if (w is SegmentedButton && (w as dynamic).onSelectionChanged == null) off = true;
    if (w is ListTile && w.enabled == false) off = true;
    return !off;
  });
  return off;
}

bool isIcon(Element element) {
  var icon = false, depth = 0;
  element.visitAncestorElements((e) {
    icon = e.widget is Icon;
    return !icon && ++depth < 4;
  });
  return icon;
}

/// How many texts each screen checked: a screen with none would pass by mistake.
final checked = <String, int>{};

/// Every text on a sheet below 4.5:1 (an icon below 3:1), as "screen: words (ratio)".
List<String> lowContrast(WidgetTester tester, String screen) {
  final found = <String>[];
  for (final element in find.byType(RichText).evaluate()) {
    final box = element.renderObject;
    if (box is! RenderBox || !box.hasSize || box.size.isEmpty) continue;
    if (disabled(element)) continue;
    final background = backgroundOf(element);
    if (background == null) continue;
    checked[screen] = (checked[screen] ?? 0) + 1;
    // An icon font's glyph (the private use area) is an icon too: 3:1, WCAG's figure for a graphic.
    final glyph = (element.widget as RichText).text.toPlainText().runes.every((r) => r >= 0xE000 && r <= 0xF8FF);
    final icon = isIcon(element) || glyph;
    final need = icon ? 3.0 : 4.5;
    final root = (element.widget as RichText).text;
    void visit(InlineSpan span, TextStyle? inherited) {
      final style = inherited?.merge(span.style) ?? span.style;
      if (span is TextSpan) {
        final text = span.text ?? '';
        final color = style?.color;
        if (text.trim().isNotEmpty && color != null && style?.foreground == null) {
          final under = style?.backgroundColor;
          for (final b in background) {
            final bg = under == null ? b : Color.alphaBlend(under, b);
            final ratio = contrast(Color.alphaBlend(color, bg), bg);
            if (ratio < need) {
              found.add('$screen: "${icon ? 'icon' : text.trim()}" ${ratio.toStringAsFixed(2)}');
              break;
            }
          }
        }
        for (final child in span.children ?? const <InlineSpan>[]) {
          visit(child, style);
        }
      }
    }

    visit(root, null);
  }
  return found;
}

void main() {
  setUp(resetSeq);

  group('D1 the Dark mode switch', () {
    testWidgets('in Settings › This app with its (i), off by default, kept and applied at once',
        (tester) async {
      final path = preferences(null);
      await pumpApp(tester, richFake(), path);
      expect(Theme.of(tester.element(find.byType(HomeShell))).brightness, Brightness.light);
      await tapKey(tester, 'nav-settings');
      await tapKey(tester, 'settings-drawer-app');
      final tile = find.byKey(const Key('dark-mode'));
      expect(tester.widget<SwitchListTile>(tile).value, isFalse, reason: 'off by default');
      expect(find.descendant(of: tile, matching: find.byKey(Key('help-${HelpTopic.darkMode.name}'))),
          findsOneWidget);
      await tester.tap(find.descendant(of: tile, matching: find.byType(Switch)));
      await tester.pumpAndSettle();
      expect(tester.widget<SwitchListTile>(tile).value, isTrue);
      expect(jsonDecode(File(path).readAsStringSync())['darkMode'], true);
      // At once: the sheet Settings is on turns ink, no restart.
      expect(SheetPalette.of(tester.element(find.byKey(SettingsScreen.sheetKey))).milkFill.first, ink);
      // A new start reads it back.
      await tester.pumpWidget(const SizedBox.shrink());
      await pumpApp(tester, richFake(), path);
      expect(SheetPalette.of(tester.element(find.byKey(const Key('dashboard-left')))).ink, isTrue);
    });
  });

  group('D2 ink sheets, the navy, the glass and the rail as they are', () {
    testWidgets('sheets and pearl cards are ink with light text; the glass theme is unchanged',
        (tester) async {
      await pumpApp(tester, richFake(), preferences('{"viewLevel":"full"}'));
      final light = SheetPalette.of(tester.element(find.byKey(const Key('dashboard-left'))));
      final lightGlass = GlassPanel.themeOf(tester.element(find.byType(GlassPanel).first)).colorScheme;
      expect(light.ink, isFalse);

      await tester.pumpWidget(const SizedBox.shrink());
      await pumpApp(tester, richFake(), preferences('{"viewLevel":"full","darkMode":true}'));
      final sheet = tester.element(find.byKey(const Key('dashboard-left')));
      final dark = SheetPalette.of(sheet);
      expect(dark.ink, isTrue);
      expect(dark.milkFill, everyElement(ink));
      expect(dark.pearlFill.first, const Color(0xFF111827));
      expect(dark.pearlText.computeLuminance(), greaterThan(0.7), reason: 'light text');
      expect(DocumentStyle(OnPage.sheetTheme(sheet)).sheet, ink, reason: 'dialogs and document sheets');
      expect(OnPage.sheetTheme(sheet).colorScheme.onSurface.computeLuminance(), greaterThan(0.7));
      expect(DocumentStyle(OnPage.sheetTheme(sheet)).page, AppTheme.navy, reason: 'the navy page');
      final darkGlass = GlassPanel.themeOf(tester.element(find.byType(GlassPanel).first)).colorScheme;
      expect(darkGlass, lightGlass, reason: 'the glass (and the rail on it) as it is');
      expect(find.byType(BackdropFilter), findsNothing);
    });
  });

  testWidgets('D3 every text on a sheet keeps 4.5:1 on the Dashboard, Runs, a run, Apps, To-dos and Settings',
      (tester) async {
    await pumpApp(tester, richFake(), preferences('{"viewLevel":"full","darkMode":true}'));
    final low = <String>[...lowContrast(tester, 'Dashboard')];
    await tapKey(tester, 'nav-runs');
    low.addAll(lowContrast(tester, 'Runs'));
    await tapKey(tester, 'run-r-c');
    low.addAll(lowContrast(tester, 'a run › Stages'));
    // M62 moved the stage log and run id to glass. Trace has the run's text table on the sheet.
    await tapKey(tester, 'show-trace');
    expect(find.byKey(const Key('trace-row-0')).hitTestable(), findsOneWidget);
    low.addAll(lowContrast(tester, 'a run › Trace'));
    await tapKey(tester, 'nav-apps');
    low.addAll(lowContrast(tester, 'Apps'));
    await tapKey(tester, 'nav-inbox');
    low.addAll(lowContrast(tester, 'To-dos'));
    await tapKey(tester, 'nav-settings');
    low.addAll(lowContrast(tester, 'Settings'));
    for (final id in ['app', 'model', 'connection']) {
      await tapKey(tester, 'settings-drawer-$id');
      low.addAll(lowContrast(tester, 'Settings › $id'));
      await tapKey(tester, 'settings-back');
    }
    await tester.enterText(find.byKey(SettingsScreen.searchKey), 'model');
    await tester.pumpAndSettle();
    low.addAll(lowContrast(tester, 'Settings search'));
    for (final screen in ['Dashboard', 'Runs', 'a run › Trace', 'Apps', 'To-dos', 'Settings', 'Settings › model']) {
      expect(checked[screen], greaterThan(5), reason: '$screen: texts on a sheet were checked');
    }
    expect(low, isEmpty, reason: '\n${low.join('\n')}');
    expect(find.byType(BackdropFilter), findsNothing);
  });
}
