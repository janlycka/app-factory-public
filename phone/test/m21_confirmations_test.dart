import 'dart:async';

import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/new_idea/drafts.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/dictated_field.dart';
import 'package:app_factory_phone/ui/home_screen.dart';
import 'package:app_factory_phone/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late Catalog catalog;
  late SettingsController settings;
  late Drafts drafts;

  setUp(() {
    catalog = Catalog(_IdeaRepo.new);
    settings = SettingsController(
      MemorySettingsStore(
        const AppSettings(
          ideasRepo: 'example/ideas',
          checkedRepo: 'example/ideas',
          gitHubToken: 'github_pat_test',
          model: 'test/model',
          modelKey: 'test-key',
        ),
      ),
    );
    drafts = Drafts(MemoryDraftStore());
  });

  NewIdeaScreen newIdea({SpeechSetup? speech, SavedDraft? resume}) =>
      NewIdeaScreen(
        catalog: catalog,
        drafts: drafts,
        setup: speech,
        resume: resume,
        refineDelay: const Duration(milliseconds: 10),
        refine: (_, {edits = const {}}) async => const IdeaDraft(
          name: 'Moon Clock',
          slug: 'moon-clock',
          folder: 'throwaway',
          pitch: 'Show the time on the moon.',
          summary: 'A clock for the moon.',
        ),
      );

  Future<void> startHome(WidgetTester tester, {SpeechSetup? speech}) async {
    await settings.load();
    await catalog.start();
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        drafts: drafts,
        speech: speech,
        newIdea: (_, {target, report, resume, listen = false}) =>
            newIdea(speech: speech, resume: resume),
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> enterIdea(WidgetTester tester) async {
    await tester.tap(find.byKey(HomeScreen.addKey));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(NewIdeaScreen.textKey),
      'A clock for the moon',
    );
    await tester.pump(const Duration(milliseconds: 20));
    await tester.pumpAndSettle();
  }

  testWidgets('the draft confirmation stays with the drafts on home', (
    tester,
  ) async {
    await startHome(tester);
    await enterIdea(tester);
    await tester.tap(find.byKey(NewIdeaScreen.saveDraftKey));
    await tester.pumpAndSettle();

    expect(drafts.all.single.words, 'A clock for the moon');
    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(find.text('Drafts 1'), findsOneWidget);
    await _staysInBody(tester, 'Kept as a draft on this phone.');
  });

  testWidgets('the added idea confirmation keeps its Open action', (
    tester,
  ) async {
    await startHome(tester);
    await enterIdea(tester);
    await tester.tap(find.byKey(NewIdeaScreen.saveKey));
    await tester.pumpAndSettle();

    await _staysInBody(tester, 'Added idea-001 Moon Clock');
    await tester.tap(find.byKey(HomeScreen.addedOpenKey));
    await tester.pumpAndSettle();
    expect(find.text('idea-001'), findsOneWidget);
  });

  testWidgets('a microphone error stays by the new idea mic', (tester) async {
    final speech = SpeechSetup(_Speech(ready: true));
    addTearDown(speech.dispose);
    await tester.pumpWidget(MaterialApp(home: newIdea(speech: speech)));
    await tester.pumpAndSettle();

    final mic = find.byKey(NewIdeaScreen.micKey);
    await tester.tap(mic);
    await tester.pumpAndSettle();

    await _staysInBody(tester, const MicPermissionDenied().message, below: mic);
  });

  testWidgets('a dictated field keeps its own microphone error', (
    tester,
  ) async {
    final speech = SpeechSetup(_Speech(ready: true));
    addTearDown(speech.dispose);
    await speech.check();
    final controller = TextEditingController();
    addTearDown(controller.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DictatedField(
            controller: controller,
            label: 'Note',
            speech: speech,
          ),
        ),
      ),
    );

    final mic = find.byKey(DictatedField.micKey);
    await tester.tap(mic);
    await tester.pumpAndSettle();

    await _staysInBody(tester, const MicPermissionDenied().message, below: mic);
  });

  testWidgets('the startup offer confirms an opened model on home', (
    tester,
  ) async {
    final speech = SpeechSetup(_Speech());
    addTearDown(speech.dispose);
    await startHome(tester, speech: speech);
    await tester.tap(find.byTooltip('More'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Open from a file…'));
    await tester.pumpAndSettle();

    expect(speech.ready, isTrue);
    await _staysInBody(tester, 'The speech model is ready.');
  });

  testWidgets('the download error stays by the mic that offered it', (
    tester,
  ) async {
    final speech = SpeechSetup(_Speech(failDownload: true));
    addTearDown(speech.dispose);
    await tester.pumpWidget(MaterialApp(home: newIdea(speech: speech)));
    await tester.pumpAndSettle();

    final mic = find.byKey(NewIdeaScreen.micKey);
    await tester.tap(mic);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Download'));
    await tester.pumpAndSettle();

    await _staysInBody(tester, 'The download stopped.', below: mic);
  });

  testWidgets('the model save confirmation stays in Voice settings', (
    tester,
  ) async {
    final speech = SpeechSetup(_Speech(ready: true));
    addTearDown(speech.dispose);
    await startHome(tester, speech: speech);
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(SettingsScreen.categoryKey('voice')));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Speech model'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save to a file…'));
    await tester.pumpAndSettle();

    final row = find.widgetWithText(ListTile, 'Speech model');
    await _staysInBody(tester, 'The speech model was saved.');
    expect(
      find.descendant(
        of: row,
        matching: find.text('The speech model was saved.'),
      ),
      findsOneWidget,
    );
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('The speech model was saved.'), findsNothing);
  });

  for (final openIdea in [false, true]) {
    testWidgets(
      'the added confirmation clears after opening ${openIdea ? 'the idea' : 'a new editor'}',
      (tester) async {
        await startHome(tester);
        await enterIdea(tester);
        await tester.tap(find.byKey(NewIdeaScreen.saveKey));
        await tester.pumpAndSettle();
        final added = find.text('Added idea-001 Moon Clock');
        expect(added, findsOneWidget);

        await tester.tap(
          openIdea
              ? find.byKey(HomeScreen.addedOpenKey)
              : find.byKey(HomeScreen.addKey),
        );
        await tester.pumpAndSettle();
        await tester.pageBack();
        await tester.pumpAndSettle();

        expect(find.byType(HomeScreen), findsOneWidget);
        expect(added, findsNothing);
        expect(find.byKey(HomeScreen.addedOpenKey), findsNothing);
      },
    );
  }

  testWidgets('the draft confirmation clears after discarding reopened edits', (
    tester,
  ) async {
    await startHome(tester);
    await enterIdea(tester);
    await tester.tap(find.byKey(NewIdeaScreen.saveDraftKey));
    await tester.pumpAndSettle();
    final kept = find.text('Kept as a draft on this phone.');
    expect(kept, findsOneWidget);

    await tester.tap(find.text('Drafts 1'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Moon Clock'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(NewIdeaScreen.textKey), 'A changed idea');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('Discard'));
    await tester.pumpAndSettle();

    expect(drafts.all.single.words, 'A clock for the moon');
    expect(kept, findsNothing);
  });

  testWidgets('a retry in Voice replaces the startup download error', (
    tester,
  ) async {
    final input = _ControlledSpeech();
    final speech = SpeechSetup(input);
    addTearDown(speech.dispose);
    await startHome(tester, speech: speech);
    await tester.tap(find.text('Download'));
    await tester.pumpAndSettle();
    input.downloads.single.completeError(_stopped);
    await tester.pumpAndSettle();
    final stopped = find.text(_stopped.message);
    expect(stopped, findsOneWidget);

    await _openVoice(tester);
    await tester.tap(find.byTooltip('Speech model'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Download'));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(speech.downloading, isTrue);
    expect(stopped, findsNothing);
    input.downloads.last.complete();
    await tester.pumpAndSettle();
    expect(speech.ready, isTrue);
    expect(stopped, findsNothing);
    expect(find.text('The speech model is ready.'), findsOneWidget);
  });

  testWidgets('the speech model ready notice clears on home interaction', (
    tester,
  ) async {
    final speech = SpeechSetup(_Speech());
    addTearDown(speech.dispose);
    await startHome(tester, speech: speech);
    await tester.tap(find.byTooltip('More'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Open from a file…'));
    await tester.pumpAndSettle();
    final ready = find.text('The speech model is ready.');
    expect(ready, findsOneWidget);

    await tester.tap(find.byKey(HomeScreen.addKey));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(speech.ready, isTrue);
    expect(ready, findsNothing);
  });

  for (final andSave in [false, true]) {
    final choice = andSave ? 'Download and save to a file…' : 'Download';
    testWidgets('$choice failure follows the user after leaving the mic', (
      tester,
    ) async {
      final input = _ControlledSpeech();
      final speech = SpeechSetup(input);
      addTearDown(speech.dispose);
      await startHome(tester, speech: speech);
      await tester.tap(find.text('Not now'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(HomeScreen.addKey));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(NewIdeaScreen.micKey));
      await tester.pumpAndSettle();
      if (andSave) {
        await tester.tap(find.byTooltip('More'));
        await tester.pumpAndSettle();
      }
      await tester.tap(find.text(choice));
      await tester.pumpAndSettle();
      expect(speech.downloading, isTrue);

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.byType(NewIdeaScreen, skipOffstage: false), findsNothing);
      input.downloads.single.completeError(_stopped);
      await tester.pumpAndSettle();
      await _staysInBody(tester, _stopped.message);

      await _openVoice(tester);
      expect(
        find.descendant(
          of: find.widgetWithText(ListTile, 'Speech model'),
          matching: find.text(_stopped.message),
        ),
        findsOneWidget,
      );
      expect(find.byType(SnackBar), findsNothing);
    });
  }
}

Future<void> _openVoice(WidgetTester tester) async {
  await tester.tap(find.byTooltip('Settings'));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(SettingsScreen.categoryKey('voice')));
  await tester.pumpAndSettle();
}

Future<void> _staysInBody(
  WidgetTester tester,
  String text, {
  Finder? below,
}) async {
  final body = tester.widget<Scaffold>(find.byType(Scaffold)).body!;
  final message = find.descendant(
    of: find.byWidget(body),
    matching: find.text(text),
  );
  expect(find.byType(SnackBar), findsNothing);
  expect(message, findsOneWidget);
  await tester.pump(const Duration(seconds: 10));
  await tester.pumpAndSettle();
  expect(message, findsOneWidget);
  expect(find.byType(SnackBar), findsNothing);
  if (below != null) {
    expect(
      tester.getTopLeft(message).dy,
      greaterThanOrEqualTo(tester.getBottomLeft(below).dy),
    );
  }
}

class _IdeaRepo implements IdeasBackend {
  @override
  Future<List<Idea>?> cached() async => [];

  @override
  Future<List<Idea>> pull() async => [];

  @override
  Future<List<Bug>> bugs() async => [];

  @override
  Future<(Idea, List<Idea>)> add(
    NewIdea draft,
    String Function(Idea) markdown,
  ) async {
    const idea = Idea(
      id: 'idea-001',
      name: 'Moon Clock',
      slug: 'moon-clock',
      folder: 'throwaway',
      path: 'throwaway/moon-clock.md',
      summary: 'Show the time on the moon.',
      status: IdeaStatus.pending,
      loggedOn: '2026-01-01',
      updatedOn: '2026-01-01',
    );
    return (idea, [idea]);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Speech implements SpeechInput {
  _Speech({this.ready = false, this.failDownload = false});

  bool ready;
  final bool failDownload;

  @override
  bool get canMoveModel => true;
  @override
  int get modelBytes => 377000000;
  @override
  Future<bool> isModelReady() async => ready;
  @override
  Future<bool> isModelDownloading() async => false;
  @override
  Future<bool> isMetered() async => false;
  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {
    if (failDownload) throw ModelDownloadError('The download stopped.');
    ready = true;
  }

  @override
  Future<bool> openModel({void Function(double)? onProgress}) async {
    ready = true;
    return true;
  }

  @override
  Future<bool> saveModel({void Function(double)? onProgress}) async => true;
  @override
  Future<SpeechSession> start() async => throw const MicPermissionDenied();
}

final _stopped = ModelDownloadError('The download stopped.');

class _ControlledSpeech extends _Speech {
  final downloads = <Completer<void>>[];

  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {
    final download = Completer<void>();
    downloads.add(download);
    await download.future;
    ready = true;
  }
}
