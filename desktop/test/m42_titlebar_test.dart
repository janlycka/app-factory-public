// M42 H1–H4 (docs/milestones/M42.criteria.md, ADR-032): one navy title bar drawn by the
// app on Linux, macOS and Windows. window_manager hides the system's title bar; the app's
// bar holds the title "App Factory" in its centre and, at the right, the cloud, Refresh,
// the bell and the (i), left of the window buttons (Windows and Linux: minimise,
// maximise/restore, close drawn by the app; macOS: the system's traffic lights, with room
// left for them). Every window call goes through [WindowControls]; here a fake.
import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/scripted_banner.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_helpers.dart' show tapKey;
import 'm26_ribbon_test.dart' show push;
import 'm27_shell_test.dart' show fakeWithEverything;
import 'fake_engine_client.dart';

/// Records every window call instead of making it.
class FakeWindowControls extends WindowControls {
  final calls = <String>[];
  final _maximized = ValueNotifier(false);

  @override
  ValueListenable<bool> get maximized => _maximized;

  @override
  void minimize() => calls.add('minimize');

  @override
  void toggleMaximize() {
    calls.add('toggleMaximize');
    _maximized.value = !_maximized.value;
  }

  @override
  void close() => calls.add('close');

  @override
  void startDragging() => calls.add('startDragging');

  @override
  void titleBarDoubleClick() {
    calls.add('doubleClick');
    _maximized.value = !_maximized.value;
  }
}

final bar = find.byKey(const Key('title-bar'));
Finder inBar(String key) => find.descendant(of: bar, matching: find.byKey(Key(key)));

Future<FakeWindowControls> pumpWindow(WidgetTester tester, FakeEngineClient fake) async {
  final window = FakeWindowControls();
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    builder: (context, child) => AppWindow(controls: window, child: EngineModeScope(client: fake, child: child!)),
    home: HomeShell(client: fake),
  ));
  await tester.pumpAndSettle();
  return window;
}

void main() {
  group('H1 the platforms and the dependency', () {
    test('pubspec.yaml has window_manager', () {
      final pubspec = File('pubspec.yaml').readAsStringSync();
      expect(RegExp(r'^\s+window_manager:', multiLine: true).hasMatch(pubspec), isTrue);
    });

    test('the macos and windows folders, titled "App Factory", with the app icon', () {
      for (final dir in ['linux', 'macos', 'windows']) {
        expect(Directory(dir).existsSync(), isTrue, reason: dir);
      }
      expect(File('macos/Runner/Configs/AppInfo.xcconfig').readAsStringSync(), contains('PRODUCT_NAME = App Factory'));
      expect(File('macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_1024.png').existsSync(), isTrue);
      expect(File('windows/runner/main.cpp').readAsStringSync(), contains('L"App Factory"'));
      expect(File('windows/runner/resources/app_icon.ico').existsSync(), isTrue);
    });

    test('the GTK header bar is gone from the Linux runner; title and icon stay', () {
      final runner = File('linux/runner/my_application.cc').readAsStringSync();
      expect(runner, isNot(contains('gtk_header_bar_new')));
      expect(runner, contains('gtk_window_set_title(window, "App Factory")'));
      expect(runner, contains('gtk_window_set_icon_from_file'));
    });
  });

  group('H2 one navy title bar across the top', () {
    testWidgets('on a tab: 40 px, navy, the title centred, the four buttons at the right', (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      await tapKey(tester, 'nav-apps');
      expect(bar, findsOneWidget);
      final box = tester.getRect(bar);
      expect(box, Rect.fromLTRB(tester.getRect(find.byKey(const Key('rail'))).right, 0, 1600, 40)); // M45
      expect(
        tester.widgetList<ColoredBox>(find.descendant(of: bar, matching: find.byType(ColoredBox))).first.color,
        AppTheme.navy,
      );
      final title = find.descendant(of: bar, matching: find.text('App Factory'));
      expect(title, findsOneWidget);
      expect(tester.getCenter(title).dx, closeTo(box.center.dx, 1));
      expect(tester.getCenter(title).dy, closeTo(box.center.dy, 1));
      // The cloud (also Refresh, M49 C1), the bell and the page's (i), in that order, evenly spaced, in one line.
      expect(find.descendant(of: inBar('mode-chip'), matching: find.byKey(const Key('ribbon-refresh'))), findsOneWidget);
      expect(find.descendant(of: bar, matching: find.byIcon(Icons.refresh)), findsNothing, reason: 'no separate Refresh');
      final items = [for (final k in ['mode-chip', 'bell', 'help-appsList']) tester.getRect(inBar(k))];
      final step = items[1].center.dx - items[0].center.dx;
      expect(step, greaterThan(0));
      for (var i = 1; i < items.length; i++) {
        expect(items[i].center.dx - items[i - 1].center.dx, closeTo(step, 0.5), reason: 'item $i');
        expect(items[i].center.dy, closeTo(box.center.dy, 1), reason: 'item $i');
      }
      expect(items.last.right, lessThanOrEqualTo(tester.getRect(inBar('window-minimize')).left));
      // The cloud keeps its words as the tooltip; the icons are light on navy.
      expect(find.descendant(of: bar, matching: find.byWidgetPredicate((w) => w is Tooltip && w.key == const Key('mode-chip'))),
          findsOneWidget);
      final refresh = tester.widget<Icon>(find.descendant(of: inBar('ribbon-refresh'), matching: find.byType(Icon)));
      final color = refresh.color ?? IconTheme.of(tester.element(find.descendant(of: inBar('ribbon-refresh'), matching: find.byType(Icon)))).color!;
      expect(color.computeLuminance(), greaterThan(0.5));
    });

    testWidgets('the Dashboard and a page opened on top have the same bar', (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      expect(bar, findsOneWidget);
      expect(tester.getRect(bar), Rect.fromLTRB(tester.getRect(find.byKey(const Key('rail'))).right, 0, 1600, 40));
      // No help on the Dashboard: three buttons.
      for (final k in ['mode-chip', 'ribbon-refresh', 'bell']) {
        expect(inBar(k), findsOneWidget, reason: k);
      }
      await push(tester, RunViewScreen(client: fakeWithEverything(), runId: 'r1'));
      expect(bar, findsOneWidget);
      expect(tester.getRect(bar), Rect.fromLTRB(tester.getRect(find.byKey(const Key('rail'))).right, 0, 1600, 40));
      expect(inBar('ribbon-refresh'), findsOneWidget);
      expect(find.byKey(const Key('ribbon-back')), findsOneWidget);
    });

    testWidgets('dragging the bar moves the window; a double-click maximises or restores', (tester) async {
      final window = await pumpWindow(tester, fakeWithEverything());
      final at = tester.getRect(bar).topLeft + const Offset(300, 20);
      await tester.dragFrom(at, const Offset(120, 40));
      await tester.pumpAndSettle();
      expect(window.calls, ['startDragging']);
      window.calls.clear();
      await tester.tapAt(at);
      await tester.pump(kDoubleTapMinTime);
      await tester.tapAt(at);
      await tester.pumpAndSettle();
      expect(window.calls, ['doubleClick']);
    });
  });

  group('H3 the window buttons stay the system\'s', () {
    testWidgets('Windows and Linux: minimise, maximise/restore and close at the right edge', (tester) async {
      final window = await pumpWindow(tester, fakeWithEverything());
      final box = tester.getRect(bar);
      final min = tester.getRect(inBar('window-minimize'));
      final max = tester.getRect(inBar('window-maximize'));
      final close = tester.getRect(inBar('window-close'));
      expect(min.right, lessThanOrEqualTo(max.left));
      expect(max.right, lessThanOrEqualTo(close.left));
      expect(close.right, box.right);
      expect(close.height, box.height);
      await tester.tap(inBar('window-minimize'));
      await tester.tap(inBar('window-maximize'));
      await tester.pumpAndSettle();
      expect(inBar('window-maximize'), findsNothing);
      await tester.tap(inBar('window-restore'));
      await tester.pumpAndSettle();
      expect(inBar('window-maximize'), findsOneWidget);
      await tester.tap(inBar('window-close'));
      expect(window.calls, ['minimize', 'toggleMaximize', 'toggleMaximize', 'close']);
    }, variant: TargetPlatformVariant(const {TargetPlatform.linux, TargetPlatform.windows}));

    testWidgets('macOS: the traffic lights are the system\'s; room for them over the rail\'s top', (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      for (final k in ['window-minimize', 'window-maximize', 'window-restore', 'window-close']) {
        expect(inBar(k), findsNothing, reason: k);
      }
      final box = tester.getRect(bar);
      // M45 (Jan): the rail runs up beside the bar, so the traffic lights sit over the
      // rail's top strip, not in the bar.
      expect(inBar('title-bar-traffic-lights'), findsNothing);
      final top = tester.getRect(find.byKey(const Key('rail-top')));
      expect(top.topLeft, Offset.zero);
      expect(top.width, greaterThanOrEqualTo(72));
      expect(top.height, greaterThanOrEqualTo(FactoryTitleBar.height));
      // The four buttons at the right edge.
      expect(box.right - tester.getRect(inBar('bell')).right, lessThan(60));
    }, variant: TargetPlatformVariant.only(TargetPlatform.macOS));
  });

  group('H4 the four buttons do what the in-page ones did', () {
    testWidgets('Refresh reloads the page and the bell feed', (tester) async {
      final fake = fakeWithEverything();
      await pumpWindow(tester, fake);
      await tapKey(tester, 'nav-apps');
      final apps = fake.appsCalls;
      final outstanding = fake.outstandingCalls;
      await tester.tap(inBar('ribbon-refresh'));
      await tester.pumpAndSettle();
      expect(fake.appsCalls, greaterThan(apps));
      expect(fake.outstandingCalls, greaterThan(outstanding));
    });

    testWidgets('the bell opens its panel under the bar at the right', (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      for (final tab in ['nav-dashboard', 'nav-apps']) {
        await tapKey(tester, tab);
        await tester.tap(inBar('bell'));
        await tester.pumpAndSettle();
        final panel = find.byKey(const Key('bell-panel'));
        expect(panel, findsOneWidget, reason: tab);
        final p = tester.getRect(panel);
        expect(p.top, greaterThanOrEqualTo(tester.getRect(bar).bottom), reason: tab);
        expect(p.top - tester.getRect(bar).bottom, lessThan(16), reason: tab);
        expect(p.right, closeTo(tester.getRect(inBar('bell')).right, 24), reason: tab);
        await tester.tap(find.byKey(const Key('bell-barrier')), warnIfMissed: false);
        await tester.pumpAndSettle();
        expect(panel, findsNothing, reason: tab);
      }
    });

    testWidgets("the (i) opens the page's help", (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      await tapKey(tester, 'nav-apps');
      await tester.tap(inBar('help-appsList'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help-card')), findsOneWidget);
    });

    testWidgets('the cloud keeps its keys and its words', (tester) async {
      await pumpWindow(tester, fakeWithEverything()..mode = 'live');
      expect(inBar('mode-chip-live'), findsOneWidget);
    });

    testWidgets('no in-page cluster, no sidebar top row; the rail beside the bar', (tester) async {
      await pumpWindow(tester, fakeWithEverything());
      for (final tab in ['nav-dashboard', 'nav-apps', 'nav-settings']) {
        await tapKey(tester, tab);
        for (final k in ['shell-cluster', 'shell-actions', 'sidebar-top-actions']) {
          expect(find.byKey(Key(k)), findsNothing, reason: '$tab $k');
        }
        // One of each button in the window: the bar's.
        for (final k in ['mode-chip', 'ribbon-refresh', 'bell']) {
          expect(find.byKey(Key(k)), findsOneWidget, reason: '$tab $k');
        }
        // M45 (Jan): the rail runs to the window's top; the bar spans the main view only.
        final rail = tester.getRect(find.byKey(const Key('rail')));
        final b = tester.getRect(bar);
        expect(rail.top, 0, reason: tab);
        expect(b.top, 0, reason: tab);
        expect(b.left, rail.right, reason: tab);
        expect(tester.getRect(find.byKey(const Key('main-view'))).top, b.bottom, reason: tab);
        // M46 T3: the first tab's top at the bar's bottom.
        expect(tester.getRect(find.byKey(const Key('rail-tab-0'))).top, b.bottom, reason: tab);
      }
    });

    testWidgets("the app root hands its window controls to the bar", (tester) async {
      final window = FakeWindowControls();
      tester.view.physicalSize = const Size(1600, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final dir = Directory.systemTemp.createTempSync('app-factory-m42-');
      addTearDown(() => dir.deleteSync(recursive: true));
      final fake = fakeWithEverything();
      await tester.pumpWidget(AppFactoryApp(
        initial: const ConnectionSettings(baseUrl: 'http://127.0.0.1:8765', token: 't', tokenSource: 'test'),
        clientFactory: (_) => fake,
        preferencesPath: '${dir.path}/desktop.json',
        window: window,
      ));
      await tester.pumpAndSettle();
      await tester.tap(inBar('window-close'));
      expect(window.calls, ['close']);
    });
  });
}
