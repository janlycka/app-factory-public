// M26 Task 3 (docs/milestones/M26.criteria.md P1–P5, ADR-027 section 3): Apps with the
// phone ideas in the ribbon (M37 P1: gone), a search bar, a list/grid toggle kept between starts,
// one (i) per action button (M52: no buttons), the trust section as a floating card, cards of one width.
import 'dart:convert';
import 'dart:io';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/search_models.dart';
import 'package:app_factory_desktop/ui/app_thumb.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

/// M34: a list screen's page sits in a sheet; positions count from the sheet's edge.
Rect pageSheet(WidgetTester tester) => tester.getRect(find.byKey(const Key('page-sheet')));

const window = Size(1920, 1200);

Future<void> pumpApps(WidgetTester tester, FakeEngineClient fake,
    {AppSearch? search, ViewPreferences? preferences, Size size = window}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: AppsScreen(key: UniqueKey(), client: fake, search: search, preferences: preferences),
  ));
  await tester.pumpAndSettle();
}

/// [n] apps, newest first a-0, a-1, …; [withItems] of them have something to do.
FakeEngineClient apps(int n, {Map<String, List<Outstanding>> items = const {}}) => FakeEngineClient()
  ..appList = [
    for (var i = 0; i < n; i++)
      appSummary('a-$i', title: 'App $i', updatedAt: DateTime.utc(2026, 12, 11, 12).subtract(Duration(minutes: i)),
          outstanding: items['a-$i'] ?? const []),
  ];

Finder inRibbon(Finder f) => find.descendant(of: find.byKey(const Key('page-header')), matching: f);
Finder tip(HelpTopic t) => find.byKey(Key('help-${t.name}'));
Rect rectOf(WidgetTester tester, Finder f) => tester.getRect(f);

/// The shown apps' ids in reading order (top to bottom, then left to right).
List<String> readingOrder(WidgetTester tester) {
  final cards = find.byWidgetPredicate((w) => w.key is ValueKey<String> &&
      RegExp(r'^app-a-\d+$').hasMatch((w.key! as ValueKey<String>).value));
  final found = [
    for (final e in cards.evaluate())
      ((e.widget.key! as ValueKey<String>).value.substring(4), tester.getTopLeft(find.byWidget(e.widget))),
  ]..sort((a, b) => a.$2.dy != b.$2.dy ? a.$2.dy.compareTo(b.$2.dy) : a.$2.dx.compareTo(b.$2.dx));
  return [for (final f in found) f.$1];
}

String newPreferencesPath([String? content]) {
  final directory = Directory.systemTemp.createTempSync('app-factory-m26-');
  addTearDown(() => directory.deleteSync(recursive: true));
  final path = '${directory.path}/desktop.json';
  if (content != null) File(path).writeAsStringSync(content);
  return path;
}

void main() {
  setUp(resetSeq);

  group('P1 phone ideas in the ribbon', () {
    // M37 P1 (Jan, 13 December): no status line and no Check now on Apps any more
    // (m37_apps_test checks that); the new ideas still show, with Start.
    testWidgets('the new ideas stay on the page, with Start', (tester) async {
      final fake = apps(1)..ideasValue = ideasStatus(ideas: [phoneIdea('idea-1', 'A timer')]);
      await pumpApps(tester, fake);
      expect(inRibbon(find.byKey(const Key('start-idea-idea-1'))), findsNothing);
      await tester.tap(find.byKey(const Key('start-idea-idea-1')));
      await tester.pumpAndSettle();
      expect(fake.startedIdeas, ['idea-1']);
    });
  });

  group('P2 search', () {
    testWidgets('typing asks the engine after 300 ms and shows only the matches, best first',
        (tester) async {
      final asked = <String>[];
      await pumpApps(tester, apps(5), search: (q) async {
        asked.add(q);
        return SearchResult('hybrid', ['a-3', 'a-unknown', 'a-1']);
      });
      expect(readingOrder(tester), ['a-0', 'a-1', 'a-2', 'a-3', 'a-4']);
      await tester.enterText(find.byKey(const Key('search')), 'timer');
      await tester.pump(const Duration(milliseconds: 250));
      expect(asked, isEmpty, reason: 'debounced');
      await tester.pump(const Duration(milliseconds: 60));
      await tester.pumpAndSettle();
      expect(asked, ['timer']);
      expect(readingOrder(tester), ['a-3', 'a-1'], reason: 'only the matches, in the engine\'s order');

      await tester.tap(find.byKey(const Key('search-clear')));
      await tester.pumpAndSettle();
      expect(readingOrder(tester), ['a-0', 'a-1', 'a-2', 'a-3', 'a-4'], reason: 'clearing shows all');
      expect(asked, ['timer'], reason: 'clearing asks nothing');
    });

    testWidgets('"No app matches" when none; keywords only is said', (tester) async {
      await pumpApps(tester, apps(3), search: (q) async => const SearchResult('keywords', []));
      await tester.enterText(find.byKey(const Key('search')), 'zebra');
      await tester.pump(const Duration(milliseconds: 310));
      await tester.pumpAndSettle();
      expect(find.text('No app matches'), findsOneWidget);
      expect(readingOrder(tester), isEmpty);
      expect(find.byKey(const Key('search-mode')), findsOneWidget);
    });

    testWidgets('without the engine\'s search, the titles are searched', (tester) async {
      await pumpApps(tester, apps(12));
      await tester.enterText(find.byKey(const Key('search')), 'app 1');
      await tester.pump(const Duration(milliseconds: 310));
      await tester.pumpAndSettle();
      expect(readingOrder(tester), ['a-1', 'a-10', 'a-11']);
    });
  });

  group('P3 list and grid', () {
    final four = {
      'a-0': [item('spec', runId: 'r-0', appId: 'a-0'), item('result', runId: 'r-0b', appId: 'a-0')],
      'a-2': [item('resume', runId: 'r-2', appId: 'a-2')],
      'a-4': [item('request', id: 'request:a-4:1', appId: 'a-4', requestId: '1')],
      'a-6': [item('pitch', id: 'pitch:a-6', appId: 'a-6')],
    };

    // M52 A2 (Jan): the list is one Recent apps card per row, the sheet's full width.
    testWidgets('list: one card per row, the full width of the sheet', (tester) async {
      await pumpApps(tester, apps(7, items: four));
      final grid = rectOf(tester, find.byKey(const Key('apps-grid')));
      final rects = [for (var i = 0; i < 7; i++) rectOf(tester, find.byKey(Key('app-a-$i')))];
      for (final r in rects) {
        expect(r.left, grid.left);
        expect(r.width, grid.width);
      }
      expect(readingOrder(tester), ['a-0', 'a-1', 'a-2', 'a-3', 'a-4', 'a-5', 'a-6']);
    });

    // M52 A2 (was M37 P1's ~560 px list cards): the grid's cards share the width there is,
    // each at least appCardWidth.
    // M57 V3 (was: cards of at least appCardWidth): the grid is a home screen, tiles of
    // appTileWidth in as many columns as fit, left-aligned, in reading order.
    testWidgets('grid: home-screen tiles in as many columns as fit, left-aligned', (tester) async {
      await pumpApps(tester, apps(7, items: four));
      await tester.tap(find.byKey(const Key('layout-grid')));
      await tester.pumpAndSettle();
      final rects = [for (var i = 0; i < 7; i++) rectOf(tester, find.byKey(Key('app-a-$i')))];
      for (final r in rects) {
        expect(r.width, appTileWidth);
      }
      final grid = rectOf(tester, find.byKey(const Key('apps-grid')));
      expect(rects.first.left, grid.left, reason: 'left-aligned');
      expect(readingOrder(tester), ['a-0', 'a-1', 'a-2', 'a-3', 'a-4', 'a-5', 'a-6']);
    });

    // M52 A2 (was: the actions on the right, each with its own (i)): the card is the
    // Dashboard's Recent apps row: no buttons; it says how many things wait.
    testWidgets('no action buttons on a card; it says how many things wait', (tester) async {
      await pumpApps(tester, apps(7, items: four));
      expect(find.byKey(const Key('app-item-a-0-spec:r-0')), findsNothing);
      expect(find.byType(OutlinedButton), findsNothing);
      expect(find.text('delivered   ·   1 run   ·   2 things to do'), findsOneWidget);
      expect(find.text('delivered   ·   1 run   ·   1 thing to do'), findsNWidgets(3));
    });

    test('each kind of action has its own text', () {
      const kinds = ['spec', 'result', 'resume', 'request', 'rule', 'pitch', 'setup'];
      final topics = {for (final k in kinds) actionHelp(k)};
      expect(topics, hasLength(kinds.length));
      final bodies = {for (final t in topics) helpText(t).body};
      expect(bodies, hasLength(kinds.length));
      expect(topics, isNot(contains(HelpTopic.appsActions)));
    });

    // M57 V3 (was M52 A2: the same card as the list): the grid is 96 px icons with the
    // name under them, no card; a tile opens its app.
    testWidgets('grid: 96 px icons, no card; a tile opens its app', (tester) async {
      final fake = apps(7, items: four)..appViews['a-3'] = appView('a-3');
      await pumpApps(tester, fake);
      await tester.tap(find.byKey(const Key('layout-grid')));
      await tester.pumpAndSettle();
      expect(find.byType(AppCard), findsNothing);
      expect(find.byType(AppTile), findsNWidgets(7));
      final thumb = find.descendant(of: find.byKey(const Key('app-a-1')), matching: find.byType(AppThumb));
      expect(tester.widget<AppThumb>(thumb).size, 96, reason: 'a home-screen icon');
      await tester.tap(find.byKey(const Key('app-a-3')));
      await tester.pumpAndSettle();
      expect(find.byType(AppViewScreen), findsOneWidget);
    });

    testWidgets('the toggle is kept between starts, and desktop.json keeps its other settings',
        (tester) async {
      final path = newPreferencesPath('{"viewLevel":"full","systemNotifications":false}');
      double width() => tester.getSize(find.byKey(const Key('app-a-0'))).width;
      double sheet() => tester.getSize(find.byKey(const Key('apps-grid'))).width;
      await pumpApps(tester, apps(3), preferences: ViewPreferences(path));
      expect(width(), sheet(), reason: 'list at first');
      await tester.tap(find.byKey(const Key('layout-grid')));
      await tester.pumpAndSettle();
      expect(jsonDecode(File(path).readAsStringSync()),
          {'viewLevel': 'full', 'systemNotifications': false, 'appsLayout': 'grid'});

      await tester.pumpWidget(const SizedBox());
      await pumpApps(tester, apps(3), preferences: ViewPreferences(path));
      expect(width(), lessThan(sheet()), reason: 'grid again');
      await tester.tap(find.byKey(const Key('layout-list')));
      await tester.pumpAndSettle();
      await tester.pumpWidget(const SizedBox());
      await pumpApps(tester, apps(3), preferences: ViewPreferences(path));
      expect(width(), sheet(), reason: 'list again');
    });

    // M27 (Jan): the toggle under the search bar (m27_apps_test checks where; M52: in the
    // glass pane); its (i) on its right.
    testWidgets('the toggle has its (i) on its right', (tester) async {
      await pumpApps(tester, apps(1));
      final toggle = rectOf(tester, find.byKey(const Key('apps-layout')));
      final help = rectOf(tester, tip(HelpTopic.appsLayout));
      expect(help.left, greaterThanOrEqualTo(toggle.right));
      expect(help.center.dy, closeTo(toggle.center.dy, 2));
    });
  });

  // P4 the trust card: since M29 (Jan, 12 December) a plain table on the header's line,
  // nothing to fold; m29_trust_table_test checks it.

  group('P5 one width whatever the number', () {
    for (final layout in ['list', 'grid']) {
      testWidgets('$layout: one app is as wide as among twenty', (tester) async {
        Future<double> widthWith(int n) async {
          await pumpApps(tester, apps(n));
          if (layout == 'grid') {
            await tester.tap(find.byKey(const Key('layout-grid')));
            await tester.pumpAndSettle();
          }
          final w = tester.getSize(find.byKey(const Key('app-a-0'))).width;
          await tester.pumpWidget(const SizedBox());
          return w;
        }

        final one = await widthWith(1);
        final twenty = await widthWith(20);
        expect(one, twenty);
        // M52 A2: the list's cards take the sheet's width; M57 V3: a grid tile appTileWidth.
        expect(one, layout == 'grid' ? appTileWidth : greaterThanOrEqualTo(appCardWidth));
      });
    }
  });
}
