// M27 C1, C2, I1 (docs/milestones/M27.criteria.md, ADR-028 sections 3 and 4): list cards of
// one width and one height per list whatever their text (Apps list and grid, Rulebook,
// Inbox, Runs, the dashboard's Recent apps and Recent runs); each card in its state's
// colour from status_colors.dart (a stripe on its left edge and a tint; a dot on a grid
// tile); a legend under the search bar naming only the colours used, its (i) on the right;
// Inbox cards as small documents.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/card_grid.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';

const window = Size(1920, 1200);

final long = List.filled(60, 'a long word').join(' ');

Future<void> pump(WidgetTester tester, Widget screen) async {
  tester.view.physicalSize = window;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: screen));
  await tester.pumpAndSettle();
}

/// Every card's size, by key.
Map<String, Size> sizes(WidgetTester tester, List<String> keys) =>
    {for (final k in keys) k: tester.getSize(find.byKey(Key(k)))};

void expectOneSize(Map<String, Size> sizes, {double? width}) {
  final first = sizes.values.first;
  sizes.forEach((k, s) => expect(s, first, reason: '$k as big as ${sizes.keys.first}'));
  if (width != null) expect(first.width, width);
}

/// The colour a card carries: its [StatusCard]'s, its tint the card's background, its
/// stripe on the left edge, 4 to 6 px wide.
StatusColor cardColor(WidgetTester tester, String key) {
  final card = find.byKey(Key(key));
  final status = tester.widget<StatusCard>(card).color;
  final material = find.descendant(of: card, matching: find.byType(Card)).first;
  expect(tester.widget<Card>(material).color, status.tint, reason: '$key tint');
  final stripe = find.descendant(of: card, matching: find.byKey(const Key('status-stripe')));
  expect(tester.widget<ColoredBox>(stripe).color, status.stripe, reason: '$key stripe');
  final s = tester.getRect(stripe), c = tester.getRect(card);
  expect(s.left, c.left, reason: '$key: the stripe on the left edge');
  expect(s.height, c.height, reason: '$key: the stripe runs the full height');
  expect(s.width, inInclusiveRange(4, 6));
  return status;
}

/// M37 P1: an Apps card is tinted glass; the [StatusColor] whose stripe tints it.
StatusColor glassColor(WidgetTester tester, String key) {
  final glass = tester.widget<GlassPanel>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(GlassPanel)));
  return [for (final (c, _) in StatusColor.legend) c].singleWhere((c) => c.stripe == glass.tint, orElse: () => fail(key));
}

/// M52: the [StatusColor] of the state dot in [key]'s card or row.
StatusColor dotColor(WidgetTester tester, String key) {
  final dot = tester.widget<StateDot>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(StateDot)));
  return [for (final (c, _) in StatusColor.legend) c]
      .firstWhere((c) => PearlCard.dotColor(c.stripe) == dot.color, orElse: () => fail(key));
}

/// The legend's words, left to right, and whether its (i) is right of the last one.
List<String> legend(WidgetTester tester) {
  final words = [
    for (final (c, _) in StatusColor.legend)
      if (find.byKey(Key('legend-${c.name}')).evaluate().isNotEmpty) c.name,
  ];
  if (words.isEmpty) return words;
  // M37 P1: Apps' legend is a vertical list, its (i) right of its heading.
  final heading = find.byKey(const Key('legend-heading'));
  final last = tester.getRect(heading.evaluate().isNotEmpty ? heading : find.byKey(Key('legend-${words.last}')));
  final tip = tester.getRect(find.descendant(
      of: find.byKey(const Key('legend')), matching: find.byKey(const Key('help-statusColors'))));
  expect(tip.left, greaterThanOrEqualTo(last.right), reason: 'the (i) right of the legend');
  // Under the search bar.
  expect(tester.getRect(find.byKey(const Key('legend'))).top,
      greaterThanOrEqualTo(tester.getRect(find.byKey(const Key('search'))).bottom));
  return words;
}

FakeEngineClient mixedApps() => FakeEngineClient()
  ..appList = [
    appSummary('a-done', title: 'Todo', state: 'delivered'),
    appSummary('a-long', title: 'Delivered $long', state: 'delivered', runs: 12, waiting: 3, cost: null, unknown: 2),
    appSummary('a-needs', title: 'Timer', state: 'delivered', outstanding: [item('result', appId: 'a-needs', runId: 'r-1')]),
    appSummary('a-needs2', title: 'Notes $long', state: 'building',
        outstanding: [item('spec', appId: 'a-needs2', runId: 'r-2'), item('resume', appId: 'a-needs2', runId: 'r-3')]),
    appSummary('a-build', title: 'Clock', state: 'building'),
    appSummary('a-stop', title: 'Old', state: 'stopped'),
  ];

const appKeys = ['app-a-done', 'app-a-long', 'app-a-needs', 'app-a-needs2', 'app-a-build', 'app-a-stop'];

FakeEngineClient book() => FakeEngineClient()
  ..ruleList = [
    makeRule('demo-001', principle: 'Short.', status: 'approved', from: 'demo'),
    makeRule('demo-002', principle: 'Long $long', reason: long, appliesWhen: long, status: 'approved',
        example: {'wrong': long, 'fix': long, 'more': long}, card: ruleCardJson()),
    makeRule('learned-001', principle: 'Proposed.', scope: null),
    makeRule('old-001', principle: 'Retired $long', status: 'retired', example: null),
  ];

FakeEngineClient inbox() => FakeEngineClient()
  ..ruleList = [
    makeRule('learned-001', principle: 'Short.', appliesWhen: 'the app has a single page'),
    makeRule('learned-002', principle: 'Long $long', reason: long, appliesWhen: long, scope: null,
        example: {'wrong': long, 'fix': long, 'more': long},
        nearest: [
          for (var i = 0; i < 4; i++) {'id': 'demo-00$i', 'principle': long, 'status': 'approved'},
        ]),
    makeRule('learned-003', principle: 'No example.', example: null),
  ];

FakeEngineClient runs() => FakeEngineClient(runList: [
      summary('r-run', status: 'running', stage: 'build'),
      summary('r-wait', status: 'waiting', stage: 'shape', cost: 0, unknown: 1),
      summary('r-done', status: 'delivered', stage: 'deliver'),
      summary('r-stop-$long'.replaceAll(' ', '-'), status: 'stopped', stopReason: 'cap:cost'),
      summary('r-phone', status: 'interrupted',
          source: RunSource.phone('idea-007', long)),
    ]);

void main() {
  setUp(resetSeq);

  group('C1 one width and one height per list', () {
    testWidgets('Apps cards, short and long titles, with and without things to do', (tester) async {
      await pump(tester, AppsScreen(client: mixedApps()));
      // M52 A2: the Recent apps cards share the white sheet's width.
      expectOneSize(sizes(tester, appKeys));
      expect(tester.getSize(find.byKey(Key(appKeys.first))).width, greaterThanOrEqualTo(appCardWidth));
    });

    // M57 V3 (was M52 A2: the same cards): home-screen tiles, all one size, short and long
    // titles alike.
    testWidgets('Apps grid', (tester) async {
      await pump(tester, AppsScreen(client: mixedApps()));
      await tester.tap(find.byKey(const Key('layout-grid')));
      await tester.pumpAndSettle();
      expectOneSize(sizes(tester, appKeys));
      expect(tester.getSize(find.byKey(Key(appKeys.first))).width, appTileWidth);
    });

    testWidgets('Rulebook', (tester) async {
      await pump(tester, RulebookScreen(client: book()));
      // M52 R2: table rows, all one size.
      expectOneSize(sizes(tester, ['rule-demo-001', 'rule-demo-002', 'rule-learned-001', 'rule-old-001']));
    });

    // M58 T1: the requests are rows of the To-dos list, all one size.
    testWidgets('Inbox', (tester) async {
      await pump(tester, InboxScreen(client: inbox()));
      expectOneSize(sizes(tester, ['rule-learned-001', 'rule-learned-002', 'rule-learned-003']));
    });

    testWidgets('Runs', (tester) async {
      final fake = runs();
      await pump(tester, RunsScreen(client: fake));
      // M48 T1: the runs are table rows, all one size.
      expectOneSize(sizes(tester, [for (final r in fake.runList) 'run-${r.runId}']));
    });
  });

  group('C2 colours by state', () {
    // M52 A2: Apps' cards are the Dashboard's pearl rows; appColor is the dot before the state.
    testWidgets('Apps: each card\'s dot in appColor; the legend lists only the colours used',
        (tester) async {
      await pump(tester, AppsScreen(client: mixedApps()));
      expect(dotColor(tester, 'app-a-done'), StatusColor.done);
      expect(dotColor(tester, 'app-a-long'), StatusColor.done);
      expect(dotColor(tester, 'app-a-needs'), StatusColor.attention);
      expect(dotColor(tester, 'app-a-needs2'), StatusColor.attention, reason: 'something to do wins');
      expect(dotColor(tester, 'app-a-build'), StatusColor.building);
      expect(dotColor(tester, 'app-a-stop'), StatusColor.error);
      expect(legend(tester), ['done', 'attention', 'building', 'error']);
    });

    // M52 A2 (was 'Apps grid: a small dot'): the card's dot is small; no stripe.
    testWidgets('Apps: a small dot, no stripe', (tester) async {
      await pump(tester, AppsScreen(client: mixedApps()));
      for (final id in ['a-done', 'a-needs', 'a-build', 'a-stop']) {
        expect(tester.getSize(find.byKey(Key('app-dot-$id'))).width, lessThanOrEqualTo(16), reason: 'a small dot');
      }
      expect(find.byKey(const Key('status-stripe')), findsNothing);
    });

    testWidgets('the legend follows the search: only the colours of the apps shown',
        (tester) async {
      await pump(tester, AppsScreen(client: mixedApps()));
      await tester.enterText(find.byKey(const Key('search')), 'Clock');
      await tester.pump(const Duration(milliseconds: 310));
      await tester.pumpAndSettle();
      expect(legend(tester), ['building']);
    });

    testWidgets('Rulebook: approved green, proposed blue, retired grey', (tester) async {
      await pump(tester, RulebookScreen(client: book()));
      // M52 R2: a table row; the state's colour is the dot before its status.
      expect(dotColor(tester, 'rule-demo-001'), StatusColor.done);
      expect(dotColor(tester, 'rule-learned-001'), StatusColor.attention);
      expect(dotColor(tester, 'rule-old-001'), StatusColor.idle);
      expect(legend(tester), ['done', 'attention', 'idle']);
    });

    testWidgets('Rulebook: only approved rules, only green in the legend', (tester) async {
      await pump(
          tester,
          RulebookScreen(
              client: FakeEngineClient()..ruleList = [makeRule('demo-001', status: 'approved')]));
      expect(legend(tester), ['done']);
    });

    // M58 T2: a request is a pearl row of the To-dos list, marked by its Request tag, not
    // by a colour; the page has no colour legend.
    testWidgets('Inbox: a request is marked by its tag; no legend', (tester) async {
      await pump(tester, InboxScreen(client: inbox()));
      expect(find.byKey(const Key('request-tag-learned-001')), findsOneWidget);
      expect(find.ancestor(of: find.byKey(const Key('rule-learned-001')), matching: find.byType(PearlCard)),
          findsOneWidget);
      expect(legend(tester), isEmpty);
    });

    testWidgets('Runs: runColor per status', (tester) async {
      final fake = runs();
      await pump(tester, RunsScreen(client: fake));
      // M48 T1: a run is a table row; its state's colour is the dot before its state.
      for (final r in fake.runList) {
        final dot = find.descendant(of: find.byKey(Key('run-${r.runId}')), matching: find.byType(StateDot));
        expect(tester.widget<StateDot>(dot).color, PearlCard.dotColor(runColor(r.status).stripe), reason: r.runId);
      }
    });

    testWidgets("the dashboard's rows: equal heights, appColor and runColor", (tester) async {
      final fake = mixedApps()..runList = runs().runList;
      await pumpShell(tester, fake, size: window);
      // M37 D2: the rows are tinted glass in their state's colour (no StatusCard). M38 M3: frosted
      // pearl, the state's colour as the dot.
      Finder pearl(String key) => find.ancestor(of: find.byKey(Key(key)), matching: find.byType(PearlCard)).first;
      Color dot(String key) =>
          tester.widget<StateDot>(find.descendant(of: pearl(key), matching: find.byType(StateDot))).color;
      Size sizeAround(String key) => tester.getSize(pearl(key));
      // M34 D2: the Dashboard shows 3 of each; check the rows that are there.
      bool shown(String key) => find.byKey(Key(key)).evaluate().isNotEmpty;
      final apps = [for (final a in fake.appList) if (shown('recent-${a.appId}')) a];
      final shownRuns = [for (final r in fake.runList) if (shown('recent-run-${r.runId}')) r];
      expect(apps.length, 3);
      expect(shownRuns.length, 3);
      for (final a in apps) {
        expect(dot('recent-${a.appId}'), PearlCard.dotColor(appColor(state: a.state, outstanding: a.outstanding.length).stripe));
        expect(sizeAround('recent-${a.appId}'), sizeAround('recent-${apps.first.appId}'));
      }
      for (final r in shownRuns) {
        expect(dot('recent-run-${r.runId}'), PearlCard.dotColor(runColor(r.status).stripe));
        expect(sizeAround('recent-run-${r.runId}'), sizeAround('recent-run-${shownRuns.first.runId}'));
      }
    });
  });

  // M58 T3: the request's parts moved from its card into its dialog, a document as every
  // dialog (M27 S3).
  group('I1 Inbox cards as small documents', () {
    testWidgets('the principle as the title, headed parts, the buttons at the foot', (tester) async {
      await pump(tester, InboxScreen(client: inbox()));
      await tester.tap(find.byKey(const Key('rule-learned-001')));
      await tester.pumpAndSettle();
      final card = find.byKey(const Key('request-dialog'));
      Finder inCard(Finder f) => find.descendant(of: card, matching: f);
      final doc = DocumentStyle(Theme.of(tester.element(card)));

      final title = inCard(find.text('Short.'));
      expect(tester.widget<Text>(title).style, doc.dialogTitle);
      final headings = [
        for (final h in [InboxScreen.appliesHeading, InboxScreen.whyHeading, InboxScreen.correctionHeading])
          inCard(find.text(h)),
      ];
      var above = tester.getRect(title).bottom;
      for (final h in headings) {
        expect(tester.widget<Text>(h).style, doc.heading);
        final top = tester.getRect(h).top;
        expect(top, greaterThanOrEqualTo(above), reason: 'parts in order under the title');
        above = top;
      }
      expect(inCard(find.text('the app has a single page')), findsOneWidget);
      expect(inCard(find.text('I could not tell what it did')), findsOneWidget);
      expect(inCard(find.text('run_id: r-1\ncorrection: add a title')), findsOneWidget);

      final foot = tester.getRect(find.byKey(const Key('document-dialog-actions')));
      final buttons = [for (final a in ['approve', 'edit', 'reject']) tester.getRect(find.byKey(Key('$a-learned-001')))];
      final texts = [
        for (final e in find.descendant(of: find.byKey(const Key('document-dialog-scroll')), matching: find.byType(Text)).evaluate())
          tester.getRect(find.byWidget(e.widget).first),
      ];
      for (final b in buttons) {
        expect(b.center.dy, closeTo(buttons.first.center.dy, 1), reason: 'one row');
        expect(foot.contains(b.center), isTrue, reason: "at the foot: the dialog's actions");
      }
      final lowestText = texts.map((t) => t.bottom).reduce((a, b) => a > b ? a : b);
      expect(buttons.first.top, greaterThanOrEqualTo(lowestText), reason: 'the buttons under the text');
    });
  });
}
