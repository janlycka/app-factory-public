// Source: Idea to Repo, test/speech_setup_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/speech/whisper_model.dart';
import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/settings/first_start_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:material_ui/material_ui.dart';

/// The model's side of dictation, without a model.
class _Speech implements SpeechInput {
  bool ready = false;
  bool downloadingAlready = false;

  /// What the file picker answers (false: cancelled); null: no files.
  bool? picks;
  var downloads = 0;
  var saved = 0;
  var opened = 0;
  Completer<void>? download;

  @override
  Future<bool> isModelReady() async => ready;
  @override
  Future<bool> isModelDownloading() async => downloadingAlready;
  @override
  Future<bool> isMetered() async => true;
  @override
  int get modelBytes => 377000000;
  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {
    downloads++;
    onProgress?.call(0.5);
    await download?.future;
    ready = true;
  }

  @override
  bool get canMoveModel => picks != null;
  @override
  Future<bool> saveModel({void Function(double)? onProgress}) async {
    onProgress?.call(0.5);
    if (picks == true) saved++;
    return picks ?? false;
  }

  @override
  Future<bool> openModel({void Function(double)? onProgress}) async {
    onProgress?.call(0.5);
    opened++;
    if (picks == true) ready = true;
    return picks ?? false;
  }

  @override
  Future<SpeechSession> start() => throw UnimplementedError();
}

void main() {
  late _Speech speech;
  late List<String> asked;
  late SpeechSetup setup;

  setUp(() {
    speech = _Speech();
    asked = [];
    setup = SpeechSetup(
      speech,
      askMicrophone: () async {
        asked.add('mic');
        return true;
      },
    );
  });

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) {
            WidgetsBinding.instance.addPostFrameCallback(
              (_) => unawaited(setup.atStart(context)),
            );
            return const Scaffold(body: Text('home'));
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('at start: the mic permission, then the offer of the model', (
    tester,
  ) async {
    await start(tester);
    expect(asked, ['mic']);
    expect(find.text('Download the speech model?'), findsOneWidget);
    expect(find.textContaining('377 MB'), findsOneWidget);
    expect(find.textContaining('mobile data'), findsOneWidget);
    await tester.tap(find.text('Download'));
    await tester.pumpAndSettle();
    expect(speech.downloads, 1);
    expect(setup.ready, isTrue);

    // Once per run.
    await start(tester);
    expect(asked, ['mic']);
  });

  testWidgets('a model already there is not offered', (tester) async {
    speech.ready = true;
    await start(tester);
    expect(asked, ['mic']);
    expect(find.text('Download the speech model?'), findsNothing);
  });

  testWidgets('a download already running is followed, not offered again', (
    tester,
  ) async {
    speech.downloadingAlready = true;
    speech.download = Completer();
    await start(tester);
    expect(find.text('Download the speech model?'), findsNothing);
    expect(speech.downloads, 1);
    expect(setup.downloading, isTrue);
    expect(setup.progress, 0.5);
    speech.download!.complete();
    await tester.pumpAndSettle();
    expect(setup.ready, isTrue);
    expect(setup.busy, isFalse);
  });

  testWidgets('without file support there is no "…" in the offer', (
    tester,
  ) async {
    await start(tester);
    expect(find.byKey(const Key('model options')), findsNothing);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    expect(speech.downloads, 0);
    expect(setup.ready, isFalse);
  });

  testWidgets('opened from a file instead of downloaded', (tester) async {
    speech.picks = true;
    await start(tester);
    await tester.tap(find.byKey(const Key('model options')));
    await tester.pumpAndSettle();
    expect(find.text('Download and save to a file…'), findsOneWidget);
    await tester.tap(find.text('Open from a file…'));
    await tester.pumpAndSettle();
    expect(speech.opened, 1);
    expect(speech.downloads, 0);
    expect(setup.ready, isTrue);
    expect(find.text('The speech model is ready.'), findsOneWidget);
  });

  testWidgets('a file picker cancelled: still missing, offered again', (
    tester,
  ) async {
    speech.picks = false;
    await start(tester);
    await tester.tap(find.byKey(const Key('model options')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Open from a file…'));
    await tester.pumpAndSettle();
    expect(setup.ready, isFalse);
    expect(setup.busy, isFalse);
  });

  testWidgets('downloaded, then saved to a file', (tester) async {
    speech.picks = true;
    await start(tester);
    await tester.tap(find.byKey(const Key('model options')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Download and save to a file…'));
    await tester.pumpAndSettle();
    expect(speech.downloads, 1);
    expect(speech.saved, 1);
    expect(setup.ready, isTrue);
    expect(find.text('The speech model was saved.'), findsOneWidget);
  });

  testWidgets('after the setup page: the mic, then the model, one at a time', (
    tester,
  ) async {
    // The permission prompt stays open until answered.
    final permission = Completer<bool>();
    setup = SpeechSetup(
      speech,
      askMicrophone: () {
        asked.add('mic');
        return permission.future;
      },
    );
    final settings = SettingsController(MemorySettingsStore());
    await tester.pumpWidget(
      AppFactoryPhone(
        catalog: Catalog(_NoIdeas.new),
        settings: settings,
        speech: setup,
        firstStart: true,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Set up App Factory'), findsOneWidget);
    expect(asked, isEmpty, reason: 'nothing over the setup page');

    await tester.tap(find.byKey(FirstStartScreen.laterKey));
    await tester.pumpAndSettle();
    expect(asked, ['mic']);
    expect(
      find.text('Download the speech model?'),
      findsNothing,
      reason: 'not while the permission prompt is open',
    );

    permission.complete(true);
    await tester.pumpAndSettle();
    expect(find.text('Download the speech model?'), findsOneWidget);
    expect(find.textContaining('377 MB'), findsOneWidget);
    expect(find.textContaining('mobile data'), findsOneWidget);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    expect(asked, ['mic'], reason: 'asked once');
  });

  test('a saved model is a file named for App Factory', () {
    expect(WhisperModel.savedName, 'app-factory-speech-model.zip');
  });
}

/// No ideas repository set yet: nothing to read.
class _NoIdeas implements IdeasBackend {
  @override
  Future<List<Idea>?> cached() async => null;
  @override
  Future<List<Idea>> pull() async =>
      throw const GitHubException(GitHubException.noToken);
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
