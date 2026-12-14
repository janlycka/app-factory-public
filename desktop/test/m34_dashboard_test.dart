// M34 D1–D3 (docs/milestones/M34.criteria.md): the Dashboard has no title and no "New idea"
// button; To do, Recent apps and Recent runs show at most 3 items each, then a "Show all"
// button that calls the shell; Recent apps and Recent runs sit side by side with a gap of
// at least 32 px and a visible divider; a band given to the Dashboard spans both columns
// above them.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/notifications.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';

/// [apps] apps, [runs] runs and [todo] items to do, the newest with the highest number.
FakeEngineClient filled({int apps = 6, int runs = 6, int todo = 7}) {
  final fake = FakeEngineClient()..metricsValue = metrics;
  fake.appList = [
    for (var i = 0; i < apps; i++)
      appSummary('a-$i', title: 'App $i', updatedAt: DateTime.utc(2026, 12, 10, i)),
  ];
  fake.runList = [
    for (var i = 0; i < runs; i++)
      summary('r-$i', status: 'delivered', idea: 'idea $i', createdAt: DateTime.utc(2026, 12, 10, i)),
  ];
  fake.outstandingList = [
    for (var i = 0; i < todo; i++)
      item('setup', id: 'setup:$i', appId: null, detail: 'Step $i',
          since: DateTime.utc(2026, 12, 11, 12 - i)),
  ];
  return fake;
}

/// The Dashboard alone, with the three Show all callbacks recorded in [shown].
Future<OutstandingFeed> pumpDashboard(WidgetTester tester, FakeEngineClient fake,
    {List<String>? shown, Widget? band, Size size = const Size(1600, 1200)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final feed = OutstandingFeed(client: fake);
  addTearDown(feed.dispose);
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    home: DashboardScreen(
      client: fake,
      feed: feed,
      band: band,
      onShowInbox: () => shown?.add('inbox'),
      onShowApps: () => shown?.add('apps'),
      onShowRuns: () => shown?.add('runs'),
    ),
  ));
  await feed.refresh();
  await tester.pumpAndSettle();
  return feed;
}

int countKeys(String prefix) => find
    .byWidgetPredicate((w) => w.key is ValueKey<String> && (w.key as ValueKey<String>).value.startsWith(prefix))
    .evaluate()
    .length;

void main() {
  testWidgets('D1 no "Dashboard" title and no "New idea" button on the page', (tester) async {
    await pumpShell(tester, filled());
    expect(find.byType(DashboardScreen), findsOneWidget);
    expect(find.byKey(const Key('dashboard-new-idea')), findsNothing);
    expect(find.descendant(of: find.byType(DocumentPage), matching: find.byType(DocumentTitle)), findsNothing);
    expect(find.descendant(of: find.byType(DocumentPage), matching: find.text('Dashboard')), findsNothing);
    expect(find.descendant(of: find.byType(DocumentPage), matching: find.text('New idea')), findsNothing);
  });

  testWidgets('D2 at most 3 each, newest first, then Show all, each calling its tab', (tester) async {
    final shown = <String>[];
    await pumpDashboard(tester, filled(), shown: shown);
    expect(countKeys('todo-setup:'), 3);
    expect(countKeys('recent-a-'), 3);
    expect(countKeys('recent-run-'), 3);
    for (final k in ['todo-setup:0', 'recent-a-5', 'recent-a-3', 'recent-run-r-5', 'recent-run-r-3']) {
      expect(find.byKey(Key(k)), findsOneWidget, reason: k);
    }
    expect(find.byKey(const Key('recent-a-2')), findsNothing);
    expect(find.byKey(const Key('recent-run-r-2')), findsNothing);
    for (final (key, section) in [
      ('show-all-todo', 'todo'),
      ('show-all-apps', 'recent-apps'),
      ('show-all-runs', 'recent-runs'),
    ]) {
      final button = find.byKey(Key(key));
      expect(button, findsOneWidget);
      expect(find.descendant(of: find.byKey(Key(section)), matching: button), findsOneWidget,
          reason: '$key closes its own list');
      expect(find.descendant(of: button, matching: find.text('Show all')), findsOneWidget);
      // Below the list's last item.
      final last = find.descendant(of: find.byKey(Key(section)), matching: find.byType(ListTile)).last;
      expect(tester.getRect(button).top, greaterThan(tester.getRect(last).bottom - 1), reason: key);
    }
    await tapKey(tester, 'show-all-todo');
    await tapKey(tester, 'show-all-apps');
    await tapKey(tester, 'show-all-runs');
    expect(shown, ['inbox', 'apps', 'runs']);
  });

  testWidgets('D2 with 3 items or fewer the Show all buttons are still there', (tester) async {
    final shown = <String>[];
    await pumpDashboard(tester, filled(apps: 2, runs: 1, todo: 0), shown: shown);
    expect(countKeys('recent-a-'), 2);
    expect(countKeys('recent-run-'), 1);
    for (final key in ['show-all-todo', 'show-all-apps', 'show-all-runs']) {
      expect(find.byKey(Key(key)), findsOneWidget, reason: key);
    }
    await tapKey(tester, 'show-all-apps');
    expect(shown, ['apps']);
  });

  for (final size in [const Size(1600, 1200), const Size(1000, 900)]) {
    testWidgets('D3 Recent apps and Recent runs side by side, 32 px apart, a divider between '
        '(${size.width.toInt()} wide)', (tester) async {
      await pumpDashboard(tester, filled(), size: size);
      final apps = tester.getRect(find.byKey(const Key('recent-apps')));
      final runs = tester.getRect(find.byKey(const Key('recent-runs')));
      expect(runs.top, moreOrLessEquals(apps.top), reason: 'same top');
      expect(runs.left - apps.right, greaterThanOrEqualTo(32));
      expect(apps.width, greaterThan(200));
      expect(runs.width, moreOrLessEquals(apps.width, epsilon: 1), reason: 'equal halves');
      // M37 D2: the rows are glass cards (M38 M3: frosted pearl).
      Rect card(String key) =>
          tester.getRect(find.ancestor(of: find.byKey(Key(key)), matching: find.byType(PearlCard)).first);
      expect(card('recent-run-r-5').height, moreOrLessEquals(card('recent-a-5').height),
          reason: 'rows as tall on both sides');
      expect(card('recent-run-r-5').top, moreOrLessEquals(card('recent-a-5').top));
      final divider = find.byKey(const Key('recent-divider'));
      expect(divider, findsOneWidget);
      final d = tester.getRect(divider);
      expect(d.left, greaterThanOrEqualTo(apps.right));
      expect(d.right, lessThanOrEqualTo(runs.left));
      expect(d.width, greaterThanOrEqualTo(1));
      expect(d.height, greaterThanOrEqualTo(0.8 * apps.height), reason: 'as tall as the lists');
      final colour = (tester.widget<ColoredBox>(
              find.descendant(of: divider, matching: find.byType(ColoredBox)).first))
          .color;
      expect(colour.a, greaterThan(0.5), reason: 'visible');
      // Not the sheet's own colour.
      final sheet = DocumentStyle.sheetColor(Theme.of(tester.element(divider)).colorScheme);
      expect(colour, isNot(sheet));
    });
  }

  testWidgets('D2 a band given to the Dashboard spans both columns, above them', (tester) async {
    await pumpDashboard(tester, filled(),
        band: const SizedBox(key: Key('test-band'), height: 120, child: Placeholder()));
    final band = tester.getRect(find.byKey(const Key('test-band')));
    final left = tester.getRect(find.byKey(const Key('dashboard-left')));
    final right = tester.getRect(find.byKey(const Key('dashboard-right')));
    expect(band.bottom, lessThan(left.top));
    expect(band.left, moreOrLessEquals(left.left, epsilon: 1));
    expect(band.right, moreOrLessEquals(right.right, epsilon: 1));
  });

  testWidgets('D6 without a band given, the production line is the band, above the columns', (tester) async {
    await pumpDashboard(tester, filled());
    expect(find.byKey(const Key('test-band')), findsNothing);
    final line = tester.getRect(find.byKey(const Key('production-line')));
    expect(line.bottom, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('dashboard-left'))).top));
    expect(line.bottom, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('dashboard-right'))).top));
  });

  // M35 U2: the table left Usage for the sidebar; Usage itself stays in the right column.
  testWidgets('D2 Usage stays in the right column (its table left in M35 U2)', (tester) async {
    await pumpDashboard(tester, filled());
    expect(find.descendant(of: find.byKey(const Key('dashboard-right')), matching: find.byKey(const Key('usage'))),
        findsOneWidget);
    expect(find.byKey(const Key('usage-table')), findsNothing);
    expect(find.byType(DashboardScreen), findsOneWidget);
    expect(const Metrics().daily, isNull);
  });

  // M36 G1: the band is on glass now, no longer a white sheet: its texts are light (their
  // contrast on the glass is measured in m36_glass_test.dart).
  testWidgets('M36: the production line\'s texts are light on its glass', (tester) async {
    await pumpDashboard(tester, filled());
    final paragraphs = tester.renderObjectList<RenderParagraph>(
        find.descendant(of: find.byKey(const Key('production-line')), matching: find.byType(RichText)));
    expect(paragraphs, isNotEmpty);
    // The delivered tray and the icons keep their own colours.
    final own = {
      ...tester.renderObjectList<RenderParagraph>(
          find.descendant(of: find.byKey(const Key('delivered-tray')), matching: find.byType(RichText))),
      ...tester.renderObjectList<RenderParagraph>(find.descendant(
          of: find.descendant(of: find.byKey(const Key('production-line')), matching: find.byType(Icon)),
          matching: find.byType(RichText))),
    };
    for (final p in paragraphs) {
      final color = p.text.style?.color;
      if (color == null || own.contains(p)) continue;
      expect(color.computeLuminance(), greaterThan(0.5), reason: '"${p.text.toPlainText()}" too dark');
    }
  });
}
