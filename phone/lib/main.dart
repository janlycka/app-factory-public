// Source: Idea to Repo, lib/main.dart (commit f6dc56b). Changed for App Factory.
import 'dart:async';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';

import 'github/github_api.dart';
import 'github/ideas_repo.dart';
import 'github/repo_setup.dart';
import 'ideas/bug.dart';
import 'ideas/catalog.dart';
import 'new_idea/drafts.dart';
import 'new_idea/idea_refiner.dart';
import 'new_idea/new_idea_screen.dart';
import 'llm/model_server.dart';
import 'settings/first_start_screen.dart';
import 'settings/settings.dart';
import 'ui/idea_screen.dart';
import 'speech/android_downloads.dart';
import 'speech/model_files.dart';
import 'speech/speech_input.dart';
import 'speech/speech_setup.dart';
import 'ui/home_screen.dart';
import 'ui/kit.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final settings = SettingsController(DeviceSettingsStore.app());
  await settings.load();
  final dir = await getApplicationSupportDirectory();

  // One client for every call, so connections stay open.
  final client = http.Client();
  // Built at each use: the token and repository may change in Settings.
  IdeasRepo ideasFor(AppSettings s) => IdeasRepo(
    api: GitHubApi(token: s.gitHubToken.trim(), client: client),
    cache: Directory('${dir.path}/ideas/${s.ideasOwner}/${s.ideasName}'),
    owner: s.ideasOwner,
    repo: s.ideasName,
  );
  final catalog = Catalog(
    () => GitHubBackend(ideas: ideasFor(settings.value)),
    // GitHub's read-only 403 on a write: the repository check no longer holds.
    onReadOnly: () => settings.update(settings.value.copyWith(checkedRepo: '')),
  );
  // The setup page opens first on the first launch; later launches open
  // home, with a "Set up" line while something is missing.
  final seen = FileSetupSeen.app();
  final firstStart = !await seen.seen();
  if (!firstStart) unawaited(catalog.start());
  final setupTools = SetupTools(
    repoSetup: (s) => RepoSetup(ideasFor(s), settings: settings),
    testModel: (s) => ModelServer.fromSettings(s, client: client).test(),
  );

  // Whisper on the phone: nothing said leaves it. The model is downloaded by
  // Android's download service, or opened from a file saved earlier.
  final drafts = Drafts(FileDraftStore());
  unawaited(drafts.load());
  final speech = WhisperSpeechInput(
    language: () => settings.value.dictationLanguage,
    downloads: Platform.isAndroid ? const AndroidDownloads() : null,
    files: Platform.isAndroid ? AndroidModelFiles() : null,
    downloadTitle: () => 'App Factory: speech model',
  );
  // The mic permission and the model are asked for at start, not at the
  // first press, one after the other, and after the setup page.
  final setup = SpeechSetup(
    speech,
    askMicrophone: () async {
      final recorder = AudioRecorder();
      try {
        return await recorder.hasPermission();
      } finally {
        await recorder.dispose();
      }
    },
  );

  runApp(
    AppFactoryPhone(
      catalog: catalog,
      settings: settings,
      drafts: drafts,
      speech: setup,
      setupTools: setupTools,
      firstStart: firstStart,
      onSetupSeen: seen.markSeen,
      newIdea: (openSettings, {target, report, resume, listen = false}) =>
          NewIdeaScreen(
            listenAtOnce: listen,
            // M50 N1: an overlap's Open shows that idea's details page.
            openIdea: (context, id) => Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => IdeaScreen(
                  id: id,
                  catalog: catalog,
                  settings: settings,
                  speech: setup,
                ),
              ),
            ),
            catalog: catalog,
            missing: () => settings.value.missing,
            target: target,
            report: report,
            drafts: drafts,
            resume: resume,
            speech: speech,
            setup: setup,
            openSettings: openSettings,
            // Built at each use: the key and model may change in Settings.
            refine: (text, {edits = const {}}) => IdeaRefiner.fromSettings(
              settings.value,
              client: client,
            ).refine(text, known: catalog.all ?? const [], edits: edits),
            refineBug:
                (
                  text, {
                  required idea,
                  required spec,
                  edits = const {},
                  kind = BugKind.bug,
                }) => IdeaRefiner.fromSettings(settings.value, client: client)
                    .refineBug(
                      text,
                      idea: idea,
                      spec: spec,
                      edits: edits,
                      kind: kind,
                    ),
          ),
    ),
  );
}

class AppFactoryPhone extends StatelessWidget {
  const AppFactoryPhone({
    super.key,
    required this.catalog,
    required this.settings,
    this.newIdea,
    this.drafts,
    this.speech,
    this.setupTools,
    this.firstStart = false,
    this.onSetupSeen,
  });

  final Catalog catalog;
  final SettingsController settings;
  final NewIdeaBuilder? newIdea;

  /// Check and Test connection on the setup page and in Settings; null:
  /// not offered.
  final SetupTools? setupTools;

  /// The first launch: the setup page opens first, and home (with the mic
  /// permission and the speech model) only after Done or Later.
  final bool firstStart;

  /// Remembers that the setup page was left, so later launches open home.
  final Future<void> Function()? onSetupSeen;

  /// New ideas kept on the phone; null: no drafts.
  final Drafts? drafts;

  /// The mic permission and the speech model, asked for at start; null:
  /// no dictation.
  final SpeechSetup? speech;

  /// M50: one dark navy theme in light and dark mode alike.
  static final ThemeData navyTheme = ThemeData(
    colorScheme: ColorScheme.fromSeed(
      seedColor: navy,
      brightness: Brightness.dark,
      surface: navy,
    ),
    scaffoldBackgroundColor: navy,
    appBarTheme: const AppBarTheme(
      backgroundColor: navy,
      foregroundColor: Colors.white,
    ),
  );

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'App Factory',
    debugShowCheckedModeBanner: false,
    theme: navyTheme,
    darkTheme: navyTheme,
    builder: (context, child) => keepClearOfSystemBars(context, child),
    home: firstStart
        ? FirstStartScreen(
            settings: settings,
            tools: setupTools,
            onFinished: (context) async {
              await onSetupSeen?.call();
              unawaited(catalog.start());
              if (!context.mounted) return;
              unawaited(
                Navigator.of(context).pushReplacement(
                  MaterialPageRoute<void>(builder: (_) => _home()),
                ),
              );
            },
          )
        : _home(),
  );

  HomeScreen _home() => HomeScreen(
    catalog: catalog,
    settings: settings,
    newIdea: newIdea,
    drafts: drafts,
    speech: speech,
    setupTools: setupTools,
  );
}

/// The navigation bar never covers page content. Since Android 15 apps draw edge to edge, under the
/// bar, and a screen that forgets a SafeArea gets buttons nobody can tap.
/// So every route (screens, sheets, dialogs) sits above the system bars at
/// the bottom and sides, on the theme's background; the app bars keep the
/// top themselves. Descendants see no bottom padding left to handle.
Widget keepClearOfSystemBars(BuildContext context, Widget? child) => ColoredBox(
  color: Theme.of(context).colorScheme.surface,
  child: SafeArea(top: false, child: child ?? const SizedBox.shrink()),
);
