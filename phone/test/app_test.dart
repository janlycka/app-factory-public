// Source: Idea to Repo, test/app_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/ui/home_screen.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:app_factory_phone/settings/first_start_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/ui/settings_screen.dart';
import 'package:app_factory_phone/new_idea/drafts.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/idea_refiner.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_github.dart';
import 'fixtures.dart';
import 'settle_catalog.dart';

/// Everything set: ideas can be sent.
const complete = AppSettings(
  ideasRepo: 'someone/ideas',
  checkedRepo: 'someone/ideas',
  gitHubToken: 'github_pat_canary1',
  model: 'some/model',
  modelKey: 'sk-or-canary1',
);

/// The whole app against the fake GitHub. sqlite and file work run for
/// real, so each step is pumped inside runAsync.
void main() {
  late Directory dir;
  late FakeGitHub gh;
  late Catalog catalog;
  late SettingsController settings;

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('app_test');
    gh = FakeGitHub(smallDb(dir))..token = complete.gitHubToken;
    settings = SettingsController(MemorySettingsStore(complete));
    await settings.load();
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

  /// Lets the real I/O run until nothing is loading or busy, then settles.
  Future<void> settle(WidgetTester tester) => settleCatalog(tester, catalog);

  testWidgets('the navigation bar never covers content (issue #6)', (
    tester,
  ) async {
    // A phone drawing edge to edge: a 48 dp gesture/button bar at the
    // bottom, reported as padding.
    tester.view.padding = FakeViewPadding(
      bottom: 48 * tester.view.devicePixelRatio,
    );
    tester.view.viewPadding = FakeViewPadding(
      bottom: 48 * tester.view.devicePixelRatio,
    );
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    final height =
        tester.view.physicalSize.height / tester.view.devicePixelRatio;
    final barTop = height - 48;
    // The screen, its list and its floating button all end above the bar.
    expect(tester.getRect(find.byType(Scaffold).first).bottom, barTop);
    for (final f in [
      find.byType(FloatingActionButton),
      find.byType(Scrollable),
    ]) {
      for (final e in f.evaluate()) {
        expect(
          tester.getRect(find.byWidget(e.widget)).bottom,
          lessThanOrEqualTo(barTop),
        );
      }
    }
    // And so does a screen opened on top.
    await tester.tap(find.text('Rocket Garden'));
    await settle(tester);
    expect(tester.getRect(find.byType(Scaffold).last).bottom, barTop);
  });

  testWidgets('the status filters', (tester) async {
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);

    // All by default: ready to search.
    expect(find.text('Rocket Garden'), findsOneWidget);
    expect(find.text('Tea Timer'), findsOneWidget);
    expect(find.text('Pending 1'), findsOneWidget);
    expect(find.text('Done 2'), findsOneWidget);

    await tester.tap(find.text('Done 2'));
    await tester.pump();
    expect(find.text('Tea Timer'), findsOneWidget);
    expect(find.text('Old Listener'), findsOneWidget);
    expect(find.text('Rocket Garden'), findsNothing);

    await tester.tap(find.text('Pending 1'));
    await tester.pump();
    expect(find.text('Rocket Garden'), findsOneWidget);
    expect(find.text('Tea Timer'), findsNothing);
  });

  testWidgets('back from an idea: no keyboard, and a way to show all', (
    tester,
  ) async {
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);

    // All comes first (M50: the first part of the status switcher).
    final parts = tester.widgetList<Text>(
      find.descendant(
        of: find.byKey(HomeScreen.filterKey),
        matching: find.byType(Text),
      ),
    );
    expect(parts.first.data, 'All 4');

    await tester.showKeyboard(find.byType(TextField));
    await tester.enterText(find.byType(TextField), 'rocket');
    await tester.pump();
    expect(find.text('Showing 1 of 4'), findsOneWidget);
    expect(tester.testTextInput.isVisible, isTrue);
    await tester.tap(find.text('Rocket Garden'));
    await settle(tester);
    await tester.pageBack();
    await settle(tester);
    // The search field does not take the focus (and the keyboard) back.
    expect(tester.testTextInput.isVisible, isFalse);
    expect(
      FocusManager.instance.primaryFocus?.context?.widget,
      isNot(isA<EditableText>()),
    );
    await tester.tap(find.text('Show all'));
    await tester.pump();
    expect(find.text('Showing 1 of 4'), findsNothing);
    expect(find.text('Tea Timer'), findsOneWidget);
    expect(catalog.query, isEmpty);
  });

  testWidgets('a new idea kept as a draft on the phone, then added', (
    tester,
  ) async {
    final store = MemoryDraftStore();
    final drafts = Drafts(store);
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
              refineDelay: const Duration(milliseconds: 10),
              refine: (text, {edits = const {}}) async => IdeaDraft(
                name: edits['name'] ?? 'Balcony Rockets',
                slug: 'balcony-rockets',
                folder: edits['folder'] ?? 'throwaway',
                pitch: 'Rockets grown on a balcony.',
                summary: 'He wants rockets on his balcony.',
              ),
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    expect(find.textContaining('Drafts'), findsNothing);

    final commits = gh.messages.length;
    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    await tester.enterText(
      find.byKey(NewIdeaScreen.textKey),
      'Rockets on the balcony',
    );
    await settle(tester);
    await tester.enterText(find.byKey(NewIdeaScreen.nameKey), 'Sky Pots');
    await tester.pump();
    await tester.tap(find.byKey(NewIdeaScreen.saveDraftKey));
    await settle(tester);

    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(find.text('Kept as a draft on this phone.'), findsOneWidget);
    expect(store.saved.single.words, 'Rockets on the balcony');
    expect(store.saved.single.edits, {'name': 'Sky Pots'});
    expect(gh.messages.length, commits, reason: 'nothing committed');

    await tester.tap(find.text('Drafts 1'));
    await tester.pump();
    expect(find.text('Sky Pots'), findsOneWidget);
    await tester.tap(find.text('Sky Pots'));
    await settle(tester);
    // Back where it was: the words, and the name set by hand.
    expect(find.text('Rockets on the balcony'), findsOneWidget);
    final name = tester.widget<TextField>(find.byKey(NewIdeaScreen.nameKey));
    expect(name.controller!.text, 'Sky Pots');

    await tester.tap(find.byKey(NewIdeaScreen.saveKey));
    await settle(tester);
    await settle(tester);
    expect(find.text('Added idea-005 Sky Pots'), findsOneWidget);
    expect(store.saved, isEmpty, reason: 'added: the draft goes');
    expect(find.textContaining('Drafts'), findsNothing);

    // Leaving with words offers the draft too; a draft can be deleted.
    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    await tester.enterText(find.byKey(NewIdeaScreen.textKey), 'Moon soup');
    await settle(tester);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save draft'));
    await settle(tester);
    expect(store.saved.single.words, 'Moon soup');
    await tester.tap(find.text('Drafts 1'));
    await tester.pump();
    await tester.tap(find.byTooltip('Delete draft'));
    await tester.pump();
    expect(store.saved, isEmpty);
    expect(find.textContaining('Drafts'), findsNothing);
    // M50: the white card's list is shorter on the 800x600 test screen.
    await tester.scrollUntilVisible(
      find.text('Rocket Garden'),
      80,
      scrollable: find.descendant(
        of: find.byKey(HomeScreen.listKey),
        matching: find.byType(Scrollable),
      ),
    );
    expect(find.text('Rocket Garden'), findsOneWidget, reason: 'ideas again');
  });

  testWidgets('category hashtags filter the list', (tester) async {
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    await tester.tap(find.text('All 4'));
    await tester.pump();
    expect(find.text('#personal 3'), findsOneWidget);
    expect(find.text('#throwaway 1'), findsOneWidget);

    await tester.tap(find.text('#throwaway 1'));
    await tester.pump();
    expect(find.text('Tea Timer'), findsOneWidget);
    expect(find.text('Rocket Garden'), findsNothing);
    expect(find.text('Pending 0'), findsOneWidget, reason: 'counts follow');

    // Both: everything again; off: all.
    await tester.tap(find.text('#personal 3'));
    await tester.pump();
    expect(find.text('Rocket Garden'), findsOneWidget);
    await tester.tap(find.text('#personal 3'));
    await tester.tap(find.text('#throwaway 1'));
    await tester.pump();
    expect(find.text('All 4'), findsOneWidget);

    // Typed into the search, too.
    expect(find.byTooltip('Clear'), findsNothing, reason: 'nothing to clear');
    await tester.enterText(find.byType(TextField), '#throw');
    await tester.pump();
    expect(find.text('Tea Timer'), findsOneWidget);
    expect(find.text('Rocket Garden'), findsNothing);

    // The clear button empties it: everything again.
    await tester.tap(find.byTooltip('Clear'));
    await tester.pump();
    expect(find.text('Rocket Garden'), findsOneWidget);
    expect(find.byTooltip('Clear'), findsNothing);
    final field = tester.widget<TextField>(find.byType(TextField));
    expect(field.controller!.text, isEmpty);
  });

  testWidgets('no token: said plainly, with a way to Settings', (tester) async {
    settings = SettingsController(MemorySettingsStore());
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    expect(find.text(GitHubException.noToken), findsOneWidget);
    await tester.tap(find.text('Settings'));
    await settle(tester);
    expect(find.text('Settings'), findsOneWidget);
    expect(find.byType(TabBar), findsNothing);
    // M50: the rows by key ("AI" is also a mark); "Dictation" reads "Voice".
    for (final (id, category) in [
      ('repo', 'Ideas repository'),
      ('ai', 'AI'),
      ('voice', 'Voice'),
    ]) {
      final row = find.byKey(SettingsScreen.categoryKey(id));
      expect(find.descendant(of: row, matching: find.text(category)), findsOne);
      await tester.tap(row);
      await settle(tester);
      expect(find.widgetWithText(AppBar, category), findsOneWidget);
      expect(find.byType(TabBar), findsNothing);
      await tester.pageBack();
      await settle(tester);
    }
  });

  testWidgets('Settings saves each part in place, never in a SnackBar', (
    tester,
  ) async {
    await tester.pumpWidget(
      AppFactoryPhone(catalog: catalog, settings: settings),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    await tester.tap(find.byTooltip('Settings'));
    await settle(tester);
    await tester.tap(find.text('Ideas repository'));
    await settle(tester);
    await tester.enterText(find.byKey(RepoField.fieldKey), 'someone/other');
    await tester.tap(find.byKey(RepoField.saveKey));
    await settle(tester);
    expect(settings.value.ideasRepo, 'someone/other');
    expect(settings.value.checkedRepo, isEmpty, reason: 'checked again');
    expect(find.text('Saved.'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
    await tester.pageBack();
    await settle(tester);
    await tester.tap(find.byKey(SettingsScreen.categoryKey('voice')));
    await settle(tester);
    await tester.tap(find.byKey(SettingsScreen.languageKey));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Czech').last);
    await settle(tester);
    expect(settings.value.dictationLanguage, 'cs');
    expect(settings.value.ideasRepo, 'someone/other', reason: 'kept');
    expect(find.byType(SnackBar), findsNothing);
  });

  testWidgets('typed, Shape pressed, Send: first in the list, Pending', (
    tester,
  ) async {
    final shaped = <String>[];
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        newIdea: (openSettings, {target, report, resume, listen = false}) =>
            NewIdeaScreen(
              catalog: catalog,
              openSettings: openSettings,
              missing: () => settings.value.missing,
              // Only Shape shapes here: no pause long enough in the test.
              refineDelay: const Duration(hours: 1),
              refine: (text, {edits = const {}}) async {
                shaped.add(text);
                return IdeaDraft(
                  name: edits['name'] ?? 'Tea Counter',
                  slug: 'tea-counter',
                  folder: edits['folder'] ?? 'throwaway',
                  pitch: edits['pitch'] ?? 'Counts the cups of tea.',
                  summary: 'A counter for cups of tea.',
                );
              },
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    expect(
      find.descendant(
        of: find.byType(AppBar),
        matching: find.text('App Factory'),
      ),
      findsOneWidget,
    );

    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    expect(find.byKey(NewIdeaScreen.setUpLineKey), findsNothing);
    await tester.enterText(
      find.byKey(NewIdeaScreen.textKey),
      'count my cups of tea',
    );
    await tester.pump();
    expect(shaped, isEmpty);
    await tester.tap(find.byKey(NewIdeaScreen.shapeKey));
    await settle(tester);
    expect(shaped, ['count my cups of tea']);
    // The shaped name and pitch, editable.
    final name = tester.widget<TextField>(find.byKey(NewIdeaScreen.nameKey));
    final pitch = tester.widget<TextField>(find.byKey(NewIdeaScreen.pitchKey));
    expect(name.controller!.text, 'Tea Counter');
    expect(pitch.controller!.text, 'Counts the cups of tea.');
    await tester.enterText(
      find.byKey(NewIdeaScreen.pitchKey),
      'Cups, counted.',
    );
    await tester.pump();

    await tester.tap(find.byKey(NewIdeaScreen.saveKey));
    await settle(tester);
    await settle(tester);
    expect(find.byType(NewIdeaScreen), findsNothing);
    final first = find.byType(PearlRow).first;
    expect(
      find.descendant(of: first, matching: find.text('Tea Counter')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: first, matching: find.text('Pending')),
      findsOneWidget,
    );
    expect(gh.fileText('throwaway/tea-counter.md'), contains('Cups, counted.'));
  });

  testWidgets('settings incomplete: no Send, what is missing, a draft kept', (
    tester,
  ) async {
    settings.value = complete.copyWith(model: '');
    final store = MemoryDraftStore();
    var drafts = Drafts(store);
    Widget app() => AppFactoryPhone(
      catalog: catalog,
      settings: settings,
      drafts: drafts,
      newIdea: (openSettings, {target, report, resume, listen = false}) =>
          NewIdeaScreen(
            catalog: catalog,
            drafts: drafts,
            resume: resume,
            openSettings: openSettings,
            missing: () => settings.value.missing,
            refineDelay: const Duration(hours: 1),
            refine: (text, {edits = const {}}) => throw UnimplementedError(),
          ),
    );
    await tester.pumpWidget(app());
    await tester.runAsync(catalog.start);
    await settle(tester);
    expect(find.text('Set up: the model'), findsOneWidget);

    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    expect(find.byKey(NewIdeaScreen.saveKey), findsNothing, reason: 'no Send');
    expect(
      find.text('To send, set up: the model. Keep it as a draft meanwhile.'),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byKey(NewIdeaScreen.setUpLineKey),
        matching: find.text('Settings'),
      ),
      findsOneWidget,
    );
    await tester.enterText(find.byKey(NewIdeaScreen.textKey), 'A moon clock');
    await tester.pump();
    await tester.tap(find.byKey(NewIdeaScreen.saveDraftKey));
    await settle(tester);
    expect(store.saved.single.words, 'A moon clock');

    // A restart: the draft is still there.
    drafts = Drafts(store);
    await tester.runAsync(drafts.load);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(app());
    await settle(tester);
    await tester.tap(find.text('Drafts 1'));
    await tester.pump();
    expect(find.text('A moon clock'), findsWidgets);

    // The way to Settings, and back: Send is offered once it is set.
    await tester.tap(find.text('A moon clock').first);
    await settle(tester);
    await tester.tap(
      find.descendant(
        of: find.byKey(NewIdeaScreen.setUpLineKey),
        matching: find.text('Settings'),
      ),
    );
    await settle(tester);
    expect(find.byKey(SettingsScreen.categoryKey('voice')), findsOneWidget);
    settings.value = complete;
    await tester.pageBack();
    await settle(tester);
    expect(find.byKey(NewIdeaScreen.setUpLineKey), findsNothing);
    expect(find.byKey(NewIdeaScreen.saveKey), findsOneWidget);
  });

  test('the README holds the setup notes', () {
    final readme = File('README.md').readAsStringSync();
    for (final note in setupNotes) {
      expect(readme, contains(note));
    }
    expect(readme, contains('FACTORY_IDEAS_SINCE=idea-000'));
  });

  testWidgets('no speech model: the mic offers it', (tester) async {
    final speech = FakeSpeech('', ready: false);
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        newIdea: (openSettings, {target, report, resume, listen = false}) =>
            NewIdeaScreen(
              catalog: catalog,
              speech: speech,
              refine: (text, {edits = const {}}) => throw UnimplementedError(),
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await settle(tester);
    expect(find.text('Download the speech model?'), findsOneWidget);
    await tester.tap(find.text('Download'));
    await settle(tester);
    // Ready: the mic listens now.
    expect(find.byTooltip('Speak'), findsOneWidget);
  });

  testWidgets('a new idea: spoken, refined, flagged, added', (tester) async {
    final speech = FakeSpeech('A kettle that sings when the tea is ready');
    final refined = <String>[];
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        newIdea: (openSettings, {target, report, resume, listen = false}) =>
            NewIdeaScreen(
              catalog: catalog,
              speech: speech,
              openSettings: openSettings,
              refineDelay: const Duration(milliseconds: 10),
              refine: (text, {edits = const {}}) async {
                refined.add(text);
                return IdeaDraft(
                  name: edits['name'] ?? 'Singing Kettle',
                  slug: 'singing-kettle',
                  folder: edits['folder'] ?? 'personal',
                  pitch: 'A kettle that sings when the tea is ready.',
                  summary: 'He wants a kettle that sings.',
                  missing: const ['Which platform?', 'Who is it for?'],
                  related: const [RelatedIdea(id: 'idea-003', why: 'also tea')],
                );
              },
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);

    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    // Tap to start, tap to stop: what was said is refined at once.
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pump();
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await settle(tester);

    expect(refined, ['A kettle that sings when the tea is ready']);
    // M50: the amber note reads "Still open"; an overlap reads
    // "title · why" on its own pearl row.
    expect(find.text('Still open'), findsOneWidget);
    expect(find.text('• Which platform?'), findsOneWidget);
    expect(find.textContaining('Tea Timer · also tea'), findsOneWidget);

    // Flags never block; a name set by hand is kept.
    await tester.enterText(find.byKey(NewIdeaScreen.nameKey), 'Kettle Song');
    await tester.pump();
    await tester.tap(find.byKey(NewIdeaScreen.saveKey));
    await settle(tester);
    await settle(tester);

    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(find.text('Added idea-005 Kettle Song'), findsOneWidget);
    expect(find.text('Kettle Song'), findsOneWidget, reason: 'in the list');
    final row = await tester.runAsync(
      () async => (await readIdeas(
        gh.db,
        temp: dir,
      )).firstWhere((i) => i.id == 'idea-005'),
    );
    expect(row!.slug, 'singing-kettle');
    expect(row.status, IdeaStatus.pending);
    final tree = gh.trees[gh.commits[gh.head]!['tree']]!;
    final md = String.fromCharCodes(
      gh.blobs[tree['personal/singing-kettle.md']]!,
    );
    expect(md, startsWith('# Kettle Song\n'));
    expect(md, contains('- Which platform?'));
    expect(md, contains('> A kettle that sings when the tea is ready'));
  });

  testWidgets('typed, without a key: said, with a way to Settings', (
    tester,
  ) async {
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        newIdea: (openSettings, {target, report, resume, listen = false}) =>
            NewIdeaScreen(
              catalog: catalog,
              openSettings: openSettings,
              refineDelay: const Duration(milliseconds: 10),
              refine: (text, {edits = const {}}) =>
                  IdeaRefiner(apiKey: '', model: 'some/model').refine(text),
            ),
      ),
    );
    await tester.runAsync(catalog.start);
    await settle(tester);
    await tester.tap(find.byKey(HomeScreen.addKey));
    await settle(tester);
    await tester.enterText(find.byKey(NewIdeaScreen.textKey), 'a tea timer');
    await tester.pump(const Duration(milliseconds: 20));
    await settle(tester);
    expect(find.text(RefineException.noKey), findsOneWidget);
    expect(find.text('Settings'), findsOneWidget);

    // Leaving with words: asked first.
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('Discard this idea?'), findsOneWidget);
    await tester.tap(find.text('Discard'));
    await tester.pumpAndSettle();
    expect(find.byType(NewIdeaScreen), findsNothing);
  });
}

/// Dictation that "hears" [words] and hands them over when stopped.
class FakeSpeech implements SpeechInput {
  FakeSpeech(this.words, {this.ready = true});
  final String words;
  bool ready;

  @override
  Future<bool> isModelReady() async => ready;
  @override
  Future<bool> isModelDownloading() async => false;
  @override
  Future<bool> isMetered() async => false;
  @override
  int get modelBytes => 0;
  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {}
  @override
  bool get canMoveModel => false;
  @override
  Future<bool> saveModel({void Function(double)? onProgress}) async => false;
  @override
  Future<bool> openModel({void Function(double)? onProgress}) async => false;
  @override
  Future<SpeechSession> start() async => _FakeSession(words);
}

class _FakeSession implements SpeechSession {
  _FakeSession(this.words);
  final String words;
  final _phrases = StreamController<String>();

  @override
  Stream<String> get phrases => _phrases.stream;
  @override
  Future<void> stop() async {
    _phrases.add(words);
    await _phrases.close();
  }

  @override
  Future<void> cancel() => _phrases.close();
}
