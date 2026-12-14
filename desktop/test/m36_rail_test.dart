// M36 R1 (docs/milestones/M36.criteria.md): the side rail on glass, each tab at least 72 px
// tall, the selected tab still M34 T3's navy with white bold content and curves, the topmost
// tab flush with the ribbon's bottom when selected; the ribbon without "App Factory". The
// rail's Inbox is called To-dos (M36 T1), key `nav-inbox` kept.
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_helpers.dart';
import 'm34_dashboard_test.dart' show filled;
import 'm34_theme_test.dart' show radiusOf, tabRadius, textColor, textWeight;

final rail = find.byKey(const Key('rail'));

Finder tab(int i) => find.byKey(Key('rail-tab-$i'));

Material tabMaterial(WidgetTester tester, int i) =>
    tester.widget<Material>(find.descendant(of: tab(i), matching: find.byType(Material)).first);

int tabCount() => find.byWidgetPredicate((w) => '${w.key}'.startsWith("[<'rail-tab-")).evaluate().length;

void main() {
  testWidgets('every tab is at least 72 px tall', (tester) async {
    await pumpShell(tester, filled(), size: const Size(1920, 1200));
    final n = tabCount();
    expect(n, greaterThanOrEqualTo(6));
    for (var i = 0; i < n; i++) {
      expect(tester.getSize(tab(i)).height, greaterThanOrEqualTo(72), reason: 'tab $i');
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('the rail is on glass', (tester) async {
    await pumpShell(tester, filled(), size: const Size(1920, 1200));
    expect(find.descendant(of: rail, matching: find.byType(GlassPanel)), findsOneWidget);
    // M47 S1: no backdrop blur.
    expect(find.descendant(of: rail, matching: find.byType(BackdropFilter)), findsNothing);
    // The glass covers the unselected tabs and leaves the selected one navy.
    final clip = tester.widget<ClipPath>(find.descendant(of: rail, matching: find.byType(ClipPath)).first);
    final railRect = tester.getRect(rail);
    final path = clip.clipper!.getClip(railRect.size);
    Offset local(Offset global) => global - railRect.topLeft;
    expect(path.contains(local(tester.getCenter(tab(0)))), isFalse, reason: 'the selected tab is not glass');
    expect(path.contains(local(tester.getCenter(tab(2)))), isTrue, reason: 'an unselected tab is glass');
    expect(path.contains(local(tester.getRect(tab(0)).centerLeft + const Offset(2, 0))), isTrue,
        reason: 'glass left of the selected tab');
  });

  testWidgets('M41: the rail\'s glass reaches the window\'s top (M45); the Dashboard tab is level with the production line',
      (tester) async {
    for (final size in [const Size(1920, 1200), const Size(1500, 900)]) {
      await pumpShell(tester, filled(), size: size);
      expect(tester.widget<FactoryRail>(find.byType(FactoryRail)).selectedIndex, 0);
      // M45 (Jan): the rail runs up to the window's top, beside the title bar.
      expect(tester.getRect(find.byKey(const Key('rail'))).top, 0);
      expect(tester.getRect(find.byKey(const Key('rail-top'))).top, 0);
      expect(tester.getRect(tab(0)).top, closeTo(tester.getRect(find.byKey(const Key('production-line'))).top, 0.5));
    }
  });

  testWidgets('the selected tab keeps M34 T3: navy, white and bold, its curves', (tester) async {
    await pumpShell(tester, filled(), size: const Size(1920, 1200));
    await tapKey(tester, 'nav-apps');
    final i = tester.widget<FactoryRail>(find.byType(FactoryRail)).selectedIndex!;
    expect(tabMaterial(tester, i).color, AppTheme.navy);
    expect(radiusOf(tabMaterial(tester, i).shape), const BorderRadius.horizontal(left: tabRadius));
    expect(radiusOf(tabMaterial(tester, i - 1).shape), const BorderRadius.only(bottomRight: tabRadius));
    expect(radiusOf(tabMaterial(tester, i + 1).shape), const BorderRadius.only(topRight: tabRadius));
    expect(textColor(tester, find.descendant(of: tab(i), matching: find.text('Apps'))), Colors.white);
    expect(textWeight(tester, find.descendant(of: tab(i), matching: find.text('Apps'))), FontWeight.w700);
    expect(textWeight(tester, find.descendant(of: tab(0), matching: find.text('Dashboard'))), FontWeight.w400);
    // It runs into the main view.
    expect(tester.getRect(tab(i)).right, tester.getRect(find.byKey(const Key('main-view'))).left);
  });

  testWidgets('"App Factory" only in the title bar (M42); M37 S1: no ribbon, the rail names the tab', (tester) async {
    await pumpShell(tester, filled(), size: const Size(1920, 1200));
    expect(find.text('App Factory'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('title-bar')), matching: find.text('App Factory')), findsOneWidget);
    expect(find.byKey(const Key('ribbon-app')), findsNothing);
    expect(find.byKey(const Key('ribbon')), findsNothing);
    expect(find.byKey(const Key('ribbon-title')), findsNothing);
  });

  testWidgets('Inbox is To-dos in the rail, its key kept', (tester) async {
    await pumpShell(tester, filled(), size: const Size(1920, 1200));
    expect(find.descendant(of: rail, matching: find.text('To-dos')), findsOneWidget);
    expect(find.descendant(of: rail, matching: find.text('Inbox')), findsNothing);
    expect(find.descendant(of: rail, matching: find.byKey(const Key('nav-inbox'))), findsOneWidget);
  });
}
