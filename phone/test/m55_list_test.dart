// M55 F1: the list's add button reads "New Idea", with a bigger +, 84 px
// tall and 2 to 2.5 times as wide. M55 C1 (what the phone can read today):
// a done idea shows Done with its status dot, and reading the list writes
// nothing and reads no repository but the ideas repository.
// M55 F2: the button is the top glass card's look with the white card's
// radius and no shadow. M55 C2: a done idea's app icon, read from the ideas
// repo's icons/<idea-id>.png and cached, is its row's tile and sits next to
// the title on its details page; none there, the status dot as before.
import 'dart:convert';
import 'dart:io';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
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
    dir = Directory.systemTemp.createTempSync('m55_list');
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

  Finder inAdd(Finder f) =>
      find.descendant(of: find.byKey(HomeScreen.addKey), matching: f);

  group('F1', () {
    testWidgets('"New Idea" with a 36 px +, 84 px tall, 2 to 2.5 times wide', (
      tester,
    ) async {
      await start(tester);
      expect(inAdd(find.text('New Idea')), findsOneWidget);
      final icon = tester.widget<Icon>(inAdd(find.byIcon(Icons.add)));
      expect(icon.size, 36);
      final size = tester.getSize(find.byKey(HomeScreen.addKey));
      expect(size.height, 84);
      expect(size.width / size.height, inInclusiveRange(2, 2.5));
      // M55 F2 changed the navy fill to the glass card's; the words stay white.
      expect(
        tester.widget<Icon>(inAdd(find.byIcon(Icons.add))).color,
        OnNavy.text,
      );
      // The words and the + fit inside the button: no overflow was thrown.
      expect(tester.takeException(), isNull);
    });

    testWidgets('it does what the + did: opens a new idea', (tester) async {
      await start(tester);
      await tester.tap(find.byKey(HomeScreen.addKey));
      await tester.pumpAndSettle();
      final page = tester.widget<NewIdeaScreen>(find.byType(NewIdeaScreen));
      expect(page.report, isNull);
      expect(page.target, isNull);
    });
  });

  group('C1', () {
    testWidgets('a done idea shows Done and its dot; nothing is written', (
      tester,
    ) async {
      await start(tester);
      final row = find.ancestor(
        of: find.text('Tea Timer'),
        matching: find.byType(PearlRow),
      );
      expect(
        find.descendant(of: row, matching: find.text('Done')),
        findsOneWidget,
      );
      final dot = tester.widget<StatusDot>(
        find.descendant(of: row, matching: find.byType(StatusDot)),
      );
      expect(dot.status, IdeaStatus.done);
      // No icon in the ideas repo: no tile (M55 C2).
      expect(find.byKey(HomeScreen.iconKey('idea-003')), findsNothing);
      expect(gh.requests, isNotEmpty);
      for (final r in gh.requests) {
        expect(r.method, 'GET');
        expect(r.url.path, startsWith('/repos/someone/ideas'));
      }
    });
  });

  group('F2', () {
    testWidgets('the glass card\'s look, the white card\'s radius, no shadow', (
      tester,
    ) async {
      await start(tester);
      final glass = tester.widget<GlassCard>(inAdd(find.byType(GlassCard)));
      final top = tester.widget<GlassCard>(find.byKey(HomeScreen.topKey));
      final white = tester.widget<WhiteCard>(find.byKey(HomeScreen.listKey));
      expect(glass.radius, white.radius);
      expect(glass.shadow, isFalse);
      expect(top.shadow, isTrue);
      // The same fill, glows and edge as the top card: the same painting,
      // the shadow aside.
      final boxes = tester
          .widgetList<DecoratedBox>(
            find.descendant(
              of: inAdd(find.byType(GlassCard)),
              matching: find.byType(DecoratedBox),
            ),
          )
          .map((b) => b.decoration as BoxDecoration)
          .toList();
      expect(boxes.every((d) => d.boxShadow == null), isTrue);
      expect(boxes.any((d) => d.color == navy), isTrue);
      expect(
        boxes.any(
          (d) =>
              d.border == Border.all(color: GlassCard.edge) &&
              (d.gradient! as LinearGradient).colors.toString() ==
                  GlassCard.tint.toString(),
        ),
        isTrue,
      );
      expect(
        find.descendant(
          of: inAdd(find.byType(GlassCard)),
          matching: find.byType(CustomPaint),
        ),
        findsWidgets,
        reason: 'the glows',
      );
      final size = tester.getSize(find.byKey(HomeScreen.addKey));
      expect(size.height, 84);
      expect(size.width / size.height, 2.25);
    });
  });

  group('C2', () {
    // A 1x1 PNG.
    final png = base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
    );

    testWidgets('a done idea\'s icon from the ideas repo: the row\'s tile and '
        'next to the title; cached; nothing written', (tester) async {
      gh.commitFilesElsewhere({'icons/idea-003.png': png});
      // Not done: never asked for, even when there.
      gh.commitFilesElsewhere({'icons/idea-001.png': png});
      await start(tester);
      final row = find.ancestor(
        of: find.text('Tea Timer'),
        matching: find.byType(PearlRow),
      );
      final tile = find.descendant(
        of: row,
        matching: find.byKey(HomeScreen.iconKey('idea-003')),
      );
      expect(tile, findsOneWidget);
      expect(tester.widget<AppIconTile>(tile).png, png);
      expect(find.byKey(HomeScreen.iconKey('idea-001')), findsNothing);
      // The status line as before: the dot, Done, the date.
      expect(
        find.descendant(of: row, matching: find.byType(StatusDot)),
        findsOneWidget,
      );
      final asked = [
        for (final r in gh.requests)
          if (r.url.path.contains('/contents/icons/')) r.url.path,
      ];
      expect(asked, ['/repos/someone/ideas/contents/icons/idea-003.png']);
      for (final r in gh.requests) {
        expect(r.method, 'GET');
        expect(r.url.path, startsWith('/repos/someone/ideas'));
      }
      expect(
        File('${dir.path}/cache/icons/idea-003.png').readAsBytesSync(),
        png,
      );

      await tester.tap(find.text('Tea Timer'));
      await tester.pumpAndSettle();
      final icon = find.byKey(IdeaScreen.iconKey);
      expect(icon, findsOneWidget);
      final title = tester.getRect(find.byKey(IdeaScreen.titleKey));
      expect(tester.getRect(icon).right, lessThan(title.left));
      expect((tester.getCenter(icon).dy - title.center.dy).abs(), lessThan(2));
    });

    test('the cached icon shows at once; gone from the repo, it is '
        'dropped from the cache too', () async {
      final file = File('${dir.path}/cache/icons/idea-003.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(png);
      // The cached ideas.db, so the list is there before the pull.
      File('${dir.path}/cache/ideas.db').writeAsBytesSync(gh.db);
      final seen = <bool>[];
      catalog.addListener(() {
        final tea = catalog.byId('idea-003');
        if (tea != null) seen.add(catalog.iconOf(tea) != null);
      });
      await catalog.start();
      expect(seen.first, isTrue, reason: 'the cached icon, before the pull');
      // The repo has none: after the pull, the dot again.
      expect(catalog.iconOf(catalog.byId('idea-003')!), isNull);
      expect(file.existsSync(), isFalse);
    });
  });
}
