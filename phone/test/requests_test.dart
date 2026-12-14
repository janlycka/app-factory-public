// A fix or a feature for an idea's app (M17 C15): offered on the idea's
// screen, shaped into a title and description, sent as one commit adding a
// `bugs` row, then listed as "Sent". Nothing of Idea to Repo's other idea
// controls is left anywhere. M55 D1, D2: said, shaped and sent on the
// idea's own page; no other page opens.
import 'dart:io';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/home_screen.dart';
import 'package:app_factory_phone/ui/idea_screen.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_github.dart';
import 'm55_details_voice_test.dart' show HeldSpeech;
import 'fixtures.dart';
import 'settle_catalog.dart';

const _complete = AppSettings(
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

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('requests_test');
    gh = FakeGitHub(smallDb(dir))..token = _complete.gitHubToken;
    settings = SettingsController(MemorySettingsStore(_complete));
    await settings.load();
    catalog = Catalog(
      () => GitHubBackend(
        ideas: IdeasRepo(
          api: GitHubApi(token: settings.value.gitHubToken, client: gh.client),
          cache: Directory('${dir.path}/cache'),
          owner: 'someone',
          repo: 'ideas',
        ),
      ),
    );
  });
  tearDown(() => dir.deleteSync(recursive: true));

  /// Lets the real I/O run until nothing is loading or busy, then settles.
  Future<void> settle(WidgetTester tester) => settleCatalog(tester, catalog);

  Future<void> tapButton(WidgetTester tester, Finder f) async {
    await tester.tap(f);
    await settle(tester);
  }

  /// The app with a new-idea screen whose AI shapes fixes and features.
  Widget app() => AppFactoryPhone(
    catalog: catalog,
    settings: settings,
    speech: SpeechSetup(HeldSpeech()),
    newIdea: (openSettings, {target, report, resume, listen = false}) =>
        NewIdeaScreen(
          catalog: catalog,
          target: target,
          openSettings: openSettings,
          missing: () => settings.value.missing,
          refineDelay: const Duration(milliseconds: 10),
          refine: (text, {edits = const {}}) => throw UnimplementedError(),
          report: report,
          refineBug:
              (
                text, {
                required idea,
                required spec,
                edits = const {},
                kind = BugKind.bug,
              }) async => kind == BugKind.feature
              ? BugDraft(
                  title: 'Rockets in the dark',
                  description: 'The rockets should glow at night.',
                  missing: const ['Which colour?'],
                )
              : BugDraft(
                  title: 'Pasted text has no confirm',
                  description: 'Pasting an email as text confirms nothing.',
                  missing: const ['Which screen?'],
                ),
        ),
  );

  Future<void> openRocketGarden(WidgetTester tester) async {
    // A phone (M55: the composer takes the page's lower part).
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(app());
    await tester.runAsync(catalog.start);
    await settle(tester);
    await tapButton(tester, find.text('Rocket Garden'));
  }

  /// The "Fixes and features" list's line for [title].
  Finder sentLine(String title) => find.descendant(
    of: find.widgetWithText(PearlRow, title),
    matching: find.textContaining('Sent'),
  );

  // M50 D2: the two buttons became a Fix / Feature switcher over one mic.
  testWidgets('both are offered: the Fix / Feature switcher and the mic', (
    tester,
  ) async {
    await openRocketGarden(tester);
    expect(find.byKey(Switcher.keyFor('Fix')), findsOneWidget);
    expect(find.byKey(Switcher.keyFor('Feature')), findsOneWidget);
    expect(find.byKey(IdeaScreen.sendFixKey), findsOneWidget);
    expect(find.text('Say what goes wrong'), findsOneWidget);
    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    expect(find.byKey(IdeaScreen.askFeatureKey), findsOneWidget);
    expect(find.text('Say what to add'), findsOneWidget);
  });

  testWidgets('Send a fix: a bugs row, a section in the spec, "Sent"', (
    tester,
  ) async {
    await openRocketGarden(tester);
    final commits = gh.messages.length;
    // M55: typed into the composer on the idea's page.
    await tester.enterText(
      find.byKey(IdeaScreen.textKey),
      'when i paste an email there is no button',
    );
    await tester.pump(const Duration(milliseconds: 20));
    await settle(tester);
    expect(find.text('Pasted text has no confirm'), findsOneWidget);
    expect(find.textContaining('Which screen?'), findsOneWidget);
    await tapButton(tester, find.byKey(IdeaScreen.sendKey));
    expect(find.byType(NewIdeaScreen), findsNothing);
    await settle(tester);

    expect(gh.messages.length, commits + 1, reason: 'one commit');
    final b = (await tester.runAsync(() => readBugs(gh.db, temp: dir)))!.single;
    expect(
      (b.title, b.kind, b.status),
      ('Pasted text has no confirm', BugKind.bug, BugStatus.open),
    );
    expect(b.ideaId, 'idea-001');
    final spec = gh.fileText('personal/rocket-garden.md')!;
    expect(spec, contains('## Bug ('));
    expect(spec, contains('): Pasted text has no confirm'));
    expect(gh.messages.last, endsWith('From the App Factory phone app.'));
    expect(find.text('Fixes and features'), findsOneWidget);
    expect(sentLine('Pasted text has no confirm'), findsOneWidget);
    // Said in place, not in a SnackBar (house style).
    expect(find.text('Fix sent.'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
  });

  testWidgets('Ask for a feature: a bugs row, the spec untouched, "Sent"', (
    tester,
  ) async {
    final specBefore = gh.fileText('personal/rocket-garden.md');
    await openRocketGarden(tester);
    final commits = gh.messages.length;
    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    await tester.enterText(
      find.byKey(IdeaScreen.textKey),
      'make the rockets glow at night',
    );
    await tester.pump(const Duration(milliseconds: 20));
    await settle(tester);
    expect(find.text('Rockets in the dark'), findsOneWidget);
    await tapButton(tester, find.byKey(IdeaScreen.sendKey));
    expect(find.byType(NewIdeaScreen), findsNothing);
    await settle(tester);

    expect(gh.messages.length, commits + 1, reason: 'one commit');
    final f = (await tester.runAsync(() => readBugs(gh.db, temp: dir)))!.single;
    expect(
      (f.title, f.kind, f.status),
      ('Rockets in the dark', BugKind.feature, BugStatus.open),
    );
    expect(f.description, startsWith('The rockets should glow'));
    expect(
      gh.fileText('personal/rocket-garden.md'),
      specBefore,
      reason: 'a feature stays out of the spec',
    );
    expect(sentLine('Rockets in the dark'), findsOneWidget);
    expect(find.text('Feature sent.'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
  });

  test('a commit refused for a read-only token: the setup page\'s words, '
      'and the check cleared', () async {
    var cleared = 0;
    final c = Catalog(
      () => GitHubBackend(
        ideas: IdeasRepo(
          api: GitHubApi(token: _complete.gitHubToken, client: gh.client),
          cache: Directory('${dir.path}/cache-ro'),
          owner: 'someone',
          repo: 'ideas',
        ),
      ),
      onReadOnly: () async => cleared++,
    );
    await c.refresh();
    final idea = c.byId('idea-001')!;
    gh.canWrite = false;
    Object? error;
    try {
      await c.reportBug(
        idea,
        BugDraft(title: 'A fix', description: 'Something broke.'),
        kind: BugKind.bug,
        words: 'something broke',
      );
    } on GitHubException catch (e) {
      error = e;
    }
    final e = error! as GitHubException;
    expect(e.message, GitHubException.cannotWrite('someone/ideas'));
    expect(
      e.message,
      'The token cannot write to someone/ideas: give it Contents: Read and '
      'write.',
    );
    expect(e.readOnly, isTrue);
    expect(cleared, 1);
  });

  testWidgets('none of the removed controls is anywhere', (tester) async {
    const gone = [
      'Create repo',
      'Make repo',
      'Mark done',
      'Mark as done',
      'Rename',
      'References',
      'Link a repo',
      'House theme',
      'Open issues',
      'Add info',
      'Change status',
    ];
    void noneHere(String where) {
      for (final label in gone) {
        expect(find.textContaining(label), findsNothing, reason: where);
        expect(find.byTooltip(label), findsNothing, reason: where);
      }
      expect(find.byType(PopupMenuButton<String>), findsNothing, reason: where);
    }

    await tester.pumpWidget(app());
    await tester.runAsync(catalog.start);
    await settle(tester);
    noneHere('home');

    // Every idea, whatever its status.
    for (final title in ['Rocket Garden', 'Tea Timer', 'New Listener']) {
      await tapButton(tester, find.text(title));
      noneHere(title);
      await tester.pageBack();
      await settle(tester);
    }

    await tapButton(tester, find.byKey(HomeScreen.addKey));
    noneHere('new idea');
    await tester.pageBack();
    await settle(tester);
    await tapButton(tester, find.byTooltip('Settings'));
    noneHere('settings');
  });
}
