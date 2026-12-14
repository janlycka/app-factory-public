// M50 I1 and I2: the ideas list on navy, everything above it in one glass
// card, the ideas as pearl rows in one white card.
import 'dart:io';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/new_idea/drafts.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/ui/home_screen.dart';
import 'package:app_factory_phone/ui/idea_screen.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:app_factory_phone/ui/status_chip.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_github.dart';
import 'fixtures.dart';
import 'settle_catalog.dart';

const complete = AppSettings(
  ideasRepo: 'someone/ideas',
  checkedRepo: 'someone/ideas',
  gitHubToken: 'github_pat_canary1',
  model: 'some/model',
  modelKey: 'sk-or-canary1',
);

void main() {
  late Directory dir;
  late FakeGitHub gh;
  late Catalog catalog;
  late SettingsController settings;
  late Drafts drafts;

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('m50_ideas');
    gh = FakeGitHub(smallDb(dir))..token = complete.gitHubToken;
    settings = SettingsController(MemorySettingsStore(complete));
    await settings.load();
    drafts = Drafts(MemoryDraftStore());
    catalog = Catalog(() {
      final api = GitHubApi(
        token: settings.value.gitHubToken,
        client: gh.client,
      );
      return GitHubBackend(
        ideas: IdeasRepo(
          api: api,
          cache: Directory('${dir.path}/cache'),
          owner: 'someone',
          repo: 'ideas',
        ),
      );
    });
  });
  tearDown(() => dir.deleteSync(recursive: true));

  /// The app on a tall phone-like screen, so every row is laid out.
  Future<void> start(WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        drafts: drafts,
        newIdea: (openSettings, {target, report, resume, listen = false}) =>
            NewIdeaScreen(
              catalog: catalog,
              target: target,
              report: report,
              drafts: drafts,
              resume: resume,
              openSettings: openSettings,
              refineDelay: const Duration(hours: 1),
              refine: (text, {edits = const {}}) async => const IdeaDraft(
                name: 'X',
                slug: 'x',
                folder: 'personal',
                pitch: 'p',
                summary: 's',
              ),
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settleCatalog(tester, catalog);
  }

  Finder inTop(Finder f) =>
      find.descendant(of: find.byKey(HomeScreen.topKey), matching: f);
  Finder inList(Finder f) =>
      find.descendant(of: find.byKey(HomeScreen.listKey), matching: f);
  Finder row(String title) =>
      find.ancestor(of: find.text(title), matching: find.byType(PearlRow));
  Finder rowButton(String title) =>
      find.descendant(of: row(title), matching: find.byType(NavyButton));

  group('I1', () {
    testWidgets('the bar holds the title; one glass card the rest, on navy', (
      tester,
    ) async {
      await start(tester);
      expect(tester.widget(find.byKey(HomeScreen.topKey)), isA<GlassCard>());
      // One glass card on the page; M55 F2 made the add button glass too.
      expect(
        find.byWidgetPredicate(
          (w) => w is GlassCard && w.key == HomeScreen.topKey,
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byKey(HomeScreen.addKey),
          matching: find.byType(GlassCard),
        ),
        findsOneWidget,
      );
      expect(find.byType(GlassCard), findsNWidgets(2));
      final page = tester.widget<Scaffold>(
        find
            .ancestor(
              of: find.byKey(HomeScreen.topKey),
              matching: find.byType(Scaffold),
            )
            .first,
      );
      expect(page.backgroundColor, navy);

      // M50: the title and its icons in the foreground bar, as on
      // New idea; the glass holds only the search, switcher and chips.
      final bar = find.byType(AppBar);
      Finder inBar(Finder f) => find.descendant(of: bar, matching: f);
      expect(inBar(find.text('App Factory')), findsOneWidget);
      expect(inBar(find.byTooltip('Refresh')), findsOneWidget);
      expect(inBar(find.byTooltip('Settings')), findsOneWidget);
      expect(inTop(find.text('App Factory')), findsNothing);
      expect(inTop(find.byType(TextField)), findsOneWidget);
      expect(inTop(find.text('Search ideas, or #personal')), findsOneWidget);
      // The switcher, each part with its count; Started is in progress.
      expect(
        tester.widget(find.byKey(HomeScreen.filterKey)),
        isA<Switcher<IdeaFilter?>>(),
      );
      for (final label in ['All 4', 'Pending 1', 'Started 1', 'Done 2']) {
        expect(
          find.descendant(
            of: find.byKey(HomeScreen.filterKey),
            matching: find.text(label),
          ),
          findsOneWidget,
          reason: label,
        );
      }
      expect(find.byType(ChoiceChip), findsNothing);
      // The #folder chips; no Drafts chip without drafts.
      expect(inTop(find.byKey(HomeScreen.folderKey('personal'))), findsOne);
      expect(inTop(find.text('#personal 3')), findsOneWidget);
      expect(inTop(find.text('#throwaway 1')), findsOneWidget);
      expect(find.byKey(HomeScreen.draftsKey), findsNothing);
    });

    testWidgets('Drafts n at the end of the chips shows the drafts', (
      tester,
    ) async {
      await drafts.put(
        SavedDraft(
          id: '1',
          words: 'Rockets on the balcony',
          savedAt: DateTime(2026, 12, 13, 9),
          name: 'Sky Pots',
        ),
      );
      await start(tester);
      expect(inTop(find.byKey(HomeScreen.draftsKey)), findsOneWidget);
      expect(inTop(find.text('Drafts 1')), findsOneWidget);
      // After the folder chips.
      expect(
        tester.getTopLeft(find.byKey(HomeScreen.draftsKey)).dx,
        greaterThan(
          tester.getTopLeft(find.byKey(HomeScreen.folderKey('throwaway'))).dx,
        ),
      );

      await tester.tap(find.text('Drafts 1'));
      await tester.pump();
      expect(inList(find.text('Sky Pots')), findsOneWidget);
      expect(row('Sky Pots'), findsOneWidget);
      expect(find.text('Rocket Garden'), findsNothing);

      // Back to the ideas through the switcher.
      await tester.tap(find.text('All 4'));
      await tester.pump();
      expect(find.text('Sky Pots'), findsNothing);
      expect(inList(find.text('Rocket Garden')), findsOneWidget);
    });
  });

  group('I2', () {
    testWidgets('the ideas as pearl rows in one white card', (tester) async {
      await start(tester);
      expect(tester.widget(find.byKey(HomeScreen.listKey)), isA<WhiteCard>());
      expect(find.byType(WhiteCard), findsOneWidget);
      expect(inList(find.byType(PearlRow)), findsNWidgets(4));
      // The white card is below the glass card.
      expect(
        tester.getTopLeft(find.byKey(HomeScreen.listKey)).dy,
        greaterThan(tester.getBottomLeft(find.byKey(HomeScreen.topKey)).dy),
      );

      final expected = {
        'Rocket Garden': (IdeaStatus.pending, '01.11.26', 'Open'),
        'New Listener': (IdeaStatus.inProgress, '04.11.26', 'Open'),
        'Tea Timer': (IdeaStatus.done, '03.11.26', 'Fix'),
        'Old Listener': (IdeaStatus.merged, '02.11.26', 'View'),
      };
      for (final MapEntry(key: title, value: (status, date, button))
          in expected.entries) {
        final r = row(title);
        expect(r, findsOneWidget, reason: title);
        final t = tester.widget<Text>(
          find.descendant(of: r, matching: find.text(title)),
        );
        expect(t.style?.fontWeight, FontWeight.w600);
        final dot = tester.widget<StatusDot>(
          find.descendant(of: r, matching: find.byType(StatusDot)),
        );
        expect(dot.status, status);
        expect(
          find.descendant(of: r, matching: find.text(status.label)),
          findsOneWidget,
        );
        expect(find.descendant(of: r, matching: find.text(date)), findsOne);
        expect(
          tester.widget<NavyButton>(rowButton(title)).label,
          button,
          reason: title,
        );
        // The dot left of the status, the button on the right.
        expect(
          tester.getCenter(rowButton(title)).dx,
          greaterThan(tester.getCenter(find.text(title)).dx),
        );
      }
      // Each status has its own colour.
      expect(IdeaStatus.values.map(statusColor).toSet(), hasLength(4));
    });

    for (final (title, id) in [
      ('Rocket Garden', 'idea-001'),
      ('New Listener', 'idea-004'),
      ('Old Listener', 'idea-002'),
    ]) {
      testWidgets('$title: its button opens the details page', (tester) async {
        await start(tester);
        await tester.tap(rowButton(title));
        await tester.pumpAndSettle();
        expect(tester.widget<IdeaScreen>(find.byType(IdeaScreen)).id, id);
      });
    }

    testWidgets('tapping a row opens the details page', (tester) async {
      await start(tester);
      await tester.tap(find.text('Tea Timer'));
      await tester.pumpAndSettle();
      expect(tester.widget<IdeaScreen>(find.byType(IdeaScreen)).id, 'idea-003');
    });

    testWidgets('Fix on a done idea opens the fix page', (tester) async {
      await start(tester);
      await tester.tap(rowButton('Tea Timer'));
      await tester.pumpAndSettle();
      final page = tester.widget<NewIdeaScreen>(find.byType(NewIdeaScreen));
      expect(page.report, BugKind.bug);
      expect(page.target?.id, 'idea-003');
      expect(find.byType(IdeaScreen), findsNothing);
    });

    testWidgets('the switcher, the search and the chips filter the list', (
      tester,
    ) async {
      await start(tester);
      await tester.tap(find.text('Started 1'));
      await tester.pump();
      expect(catalog.filter, IdeaFilter.inProgress);
      expect(inList(find.byType(PearlRow)), findsOneWidget);
      expect(inList(find.text('New Listener')), findsOneWidget);

      await tester.tap(find.text('Done 2'));
      await tester.pump();
      expect(inList(find.text('Tea Timer')), findsOneWidget);
      expect(inList(find.text('Old Listener')), findsOneWidget);
      expect(inList(find.byType(PearlRow)), findsNWidgets(2));

      await tester.tap(find.text('All 4'));
      await tester.pump();
      await tester.tap(find.byKey(HomeScreen.folderKey('throwaway')));
      await tester.pump();
      expect(inList(find.byType(PearlRow)), findsOneWidget);
      expect(inList(find.text('Tea Timer')), findsOneWidget);
      expect(inList(find.text('Showing 1 of 4')), findsOneWidget);
      await tester.tap(find.byKey(HomeScreen.folderKey('throwaway')));
      await tester.pump();

      await tester.enterText(find.byType(TextField), 'rocket');
      await tester.pump();
      expect(inList(find.byType(PearlRow)), findsOneWidget);
      expect(inList(find.text('Rocket Garden')), findsOneWidget);

      await tester.enterText(find.byType(TextField), 'zzz');
      await tester.pump();
      expect(inList(find.text('No match for "zzz".')), findsOneWidget);
      expect(inList(find.byType(PearlRow)), findsNothing);
      await tester.tap(find.byTooltip('Clear'));
      await tester.pump();
      expect(inList(find.byType(PearlRow)), findsNWidgets(4));
    });

    testWidgets('the empty state sits in the white card', (tester) async {
      await start(tester);
      await tester.tap(find.text('Pending 1'));
      await tester.pump();
      await tester.enterText(find.byType(TextField), 'tea');
      await tester.pump();
      expect(inList(find.text('No match for "tea".')), findsOneWidget);
    });

    // M55 F2: glass now (m55_list_test.dart checks its look), the words
    // still white.
    testWidgets('the add button stays: glass, white, opens a new idea', (
      tester,
    ) async {
      await start(tester);
      expect(
        tester
            .widget<Icon>(
              find.descendant(
                of: find.byKey(HomeScreen.addKey),
                matching: find.byIcon(Icons.add),
              ),
            )
            .color,
        OnNavy.text,
      );
      await tester.tap(find.byKey(HomeScreen.addKey));
      await tester.pumpAndSettle();
      final page = tester.widget<NewIdeaScreen>(find.byType(NewIdeaScreen));
      expect(page.report, isNull);
    });
  });
}
