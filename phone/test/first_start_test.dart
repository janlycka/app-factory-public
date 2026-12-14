// First start (M17 C13): the setup page first, then the mic permission,
// then the speech model, one at a time; later launches open home with a
// "Set up: …" line while something is missing. Check and Test connection
// are fakes here; the real ones are tested in repo_setup_test and
// model_server_test.
import 'dart:io';
import 'dart:isolate';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/github/repo_setup.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/settings/first_start_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/home_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_github.dart';
import 'fixtures.dart';
import 'settle_catalog.dart';

/// Check, answering [states] one after another (the last one again after
/// that).
class FakeRepoSetup implements RepoSetup {
  FakeRepoSetup(this.states, {this.messages = const {}});

  final List<RepoState> states;
  final Map<RepoState, String> messages;
  var checks = 0;
  var creates = 0;
  RepoState? last;

  @override
  Future<RepoState> check() async {
    last = states[checks < states.length ? checks : states.length - 1];
    checks++;
    return last!;
  }

  @override
  Future<void> createIdeasDb() async => creates++;

  @override
  String get message => messages[last] ?? '';

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// The model's side of dictation, without a model: never downloaded.
class _Speech implements SpeechInput {
  @override
  Future<bool> isModelReady() async => false;
  @override
  Future<bool> isModelDownloading() async => false;
  @override
  Future<bool> isMetered() async => false;
  @override
  int get modelBytes => 377000000;
  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {}
  @override
  bool get canMoveModel => false;
  @override
  Future<bool> saveModel({void Function(double)? onProgress}) async => false;
  @override
  Future<bool> openModel({void Function(double)? onProgress}) async => false;
  @override
  Future<SpeechSession> start() => throw UnimplementedError();
}

/// The real backend, its pull held up by [delay] of real time (in another
/// isolate: the test's own clock is fake), as on a busy machine.
class _SlowPull implements IdeasBackend {
  _SlowPull(this.inner, this.delay);

  final IdeasBackend inner;
  final Duration Function() delay;

  @override
  Future<List<Idea>?> cached() => inner.cached();

  @override
  Future<List<Idea>> pull() async {
    final d = delay();
    if (d > Duration.zero) await Isolate.run(() => sleep(d));
    return inner.pull();
  }

  @override
  Future<List<Bug>> bugs() => inner.bugs();

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

const _token = 'github_pat_canary1';
const _key = 'sk-or-canary1';

const _complete = AppSettings(
  ideasRepo: 'someone/ideas',
  checkedRepo: 'someone/ideas',
  gitHubToken: _token,
  model: 'some/model',
  modelKey: _key,
);

void main() {
  late Directory dir;
  late Catalog catalog;
  late SettingsController settings;
  late MemorySettingsStore store;
  late List<String> asked;
  late SpeechSetup speech;
  late FakeRepoSetup repo;
  late List<AppSettings> tested;
  late String? testAnswer;
  late MemorySetupSeen seen;
  var slowPull = Duration.zero;

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('first_start_test');
    final gh = FakeGitHub(smallDb(dir))..token = _token;
    store = MemorySettingsStore();
    settings = SettingsController(store);
    await settings.load();
    slowPull = Duration.zero;
    catalog = Catalog(
      () => _SlowPull(
        GitHubBackend(
          ideas: IdeasRepo(
            api: GitHubApi(
              token: settings.value.gitHubToken,
              client: gh.client,
            ),
            cache: Directory('${dir.path}/cache'),
            owner: 'someone',
            repo: 'ideas',
          ),
        ),
        () => slowPull,
      ),
    );
    asked = [];
    speech = SpeechSetup(
      _Speech(),
      askMicrophone: () async {
        asked.add('mic');
        return true;
      },
    );
    repo = FakeRepoSetup([RepoState.noIdeasDb, RepoState.ready]);
    tested = [];
    testAnswer = null;
    seen = MemorySetupSeen();
  });
  tearDown(() => dir.deleteSync(recursive: true));

  SetupTools tools() => SetupTools(
    repoSetup: (_) => repo,
    testModel: (s) async {
      tested.add(s);
      return testAnswer;
    },
  );

  Widget app({bool firstStart = true}) => AppFactoryPhone(
    catalog: catalog,
    settings: settings,
    speech: speech,
    setupTools: tools(),
    firstStart: firstStart,
    onSetupSeen: seen.markSeen,
  );

  /// Lets real I/O (the catalog's sqlite) run, then settles.
  Future<void> settle(WidgetTester tester, {bool Function()? until}) =>
      settleCatalog(tester, catalog, until: until);

  /// Done or Later starts the catalog's first load.
  bool loaded() => catalog.all != null || catalog.error != null;

  Finder tick(String step) => find.byKey(ValueKey('step-$step-done'));

  /// A tall phone, so the whole setup page is built at once.
  Future<void> open(WidgetTester tester, Widget widget) async {
    tester.view.devicePixelRatio = 2.5;
    tester.view.physicalSize = const Size(1080, 6000);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(widget);
  }

  Future<void> tapOn(WidgetTester tester, Finder f) async {
    await tester.ensureVisible(f);
    await tester.pumpAndSettle();
    await tester.tap(f);
    await tester.pumpAndSettle();
  }

  testWidgets('first start: the setup page before any permission prompt', (
    tester,
  ) async {
    await open(tester, app());
    await tester.pumpAndSettle();
    expect(find.text('Set up App Factory'), findsOneWidget);
    expect(find.text('Ideas repository'), findsOneWidget);
    expect(find.text('GitHub token'), findsOneWidget);
    expect(find.text('Model for shaping'), findsOneWidget);
    for (final step in ['repo', 'token', 'model']) {
      expect(tick(step), findsNothing, reason: step);
    }
    expect(asked, isEmpty, reason: 'no permission prompt yet');
    expect(find.text('Download the speech model?'), findsNothing);
    expect(find.byType(HomeScreen), findsNothing);
  });

  testWidgets('each row ticks once filled; Check sets the repository up', (
    tester,
  ) async {
    await open(tester, app());
    await tester.pumpAndSettle();

    // 1. The repository: owner/name only.
    await tester.enterText(find.byKey(RepoField.fieldKey), 'not a repo');
    await tapOn(tester, find.byKey(RepoField.saveKey));
    expect(
      find.text('The repository must be owner/name, like someone/ideas.'),
      findsOneWidget,
    );
    expect(tick('repo'), findsNothing);
    // The settings' own rule, not a second copy of it: `..` is refused.
    await tester.enterText(find.byKey(RepoField.fieldKey), 'someone/..');
    await tapOn(tester, find.byKey(RepoField.saveKey));
    expect(
      find.text('The repository must be owner/name, like someone/ideas.'),
      findsOneWidget,
    );
    expect(settings.value.ideasRepo, isEmpty);
    await tester.enterText(find.byKey(RepoField.fieldKey), 'someone/ideas');
    await tapOn(tester, find.byKey(RepoField.saveKey));
    expect(settings.value.ideasRepo, 'someone/ideas');
    expect(tick('repo'), findsOneWidget);

    // 2. The token: a classic one is refused, a fine-grained one kept.
    await tester.enterText(find.byKey(TokenField.fieldKey), 'ghp_canary1');
    await tapOn(tester, find.byKey(TokenField.saveKey));
    expect(find.text(AppSettings.tokenProblem('ghp_canary1')!), findsOneWidget);
    expect(settings.value.gitHubToken, isEmpty);
    await tester.enterText(find.byKey(TokenField.fieldKey), _token);
    await tapOn(tester, find.byKey(TokenField.saveKey));
    expect(settings.value.gitHubToken, _token);
    expect(tick('token'), findsNothing, reason: 'not checked yet');

    // Check: no ideas.db yet, so it offers to set the repository up.
    await tapOn(tester, find.byKey(TokenField.checkKey));
    expect(repo.checks, 1);
    expect(find.text('Set up this repository'), findsOneWidget);
    expect(tick('token'), findsNothing);
    await tapOn(tester, find.text('Set up this repository'));
    expect(repo.creates, 1);
    expect(repo.checks, 2);
    expect(settings.value.checkedRepo, 'someone/ideas');
    expect(tick('token'), findsOneWidget);
    expect(find.text('Set up this repository'), findsNothing);

    // 3. The model: OpenRouter, with a suggested model id.
    final model = tester.widget<TextField>(find.byKey(ModelFields.modelKey));
    expect(model.controller!.text, 'anthropic/claude-haiku-5.5');
    await tester.enterText(find.byKey(ModelFields.keyKey), _key);
    await tapOn(tester, find.byKey(ModelFields.saveKey));
    expect(settings.value.modelKey, _key);
    expect(settings.value.model, 'anthropic/claude-haiku-5.5');
    expect(tick('model'), findsOneWidget);

    // Test connection: the server's own reason, in place.
    testAnswer = 'No endpoints found for this model';
    await tapOn(tester, find.byKey(ModelFields.testKey));
    expect(tested.single.modelKey, _key);
    expect(find.text('No endpoints found for this model'), findsOneWidget);
    testAnswer = null;
    await tapOn(tester, find.byKey(ModelFields.testKey));
    expect(find.text('It answers.'), findsOneWidget);

    expect(settings.value.complete, isTrue);
    expect(find.byType(SnackBar), findsNothing, reason: 'messages in place');
  });

  testWidgets('a saved token or key is never shown again', (tester) async {
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    expect(find.byKey(TokenField.fieldKey), findsNothing);
    expect(find.byKey(ModelFields.keyKey), findsNothing);
    expect(find.text('Saved'), findsNWidgets(2));
    expect(find.text('Replace'), findsNWidgets(2));
    expect(find.text('Remove'), findsNWidgets(2));
    for (final e in find.byType(EditableText).evaluate()) {
      final text = (e.widget as EditableText).controller.text;
      expect(text, isNot(contains('canary1')));
    }
    expect(find.textContaining('canary1'), findsNothing);

    // Remove takes the token away, and with it the check.
    await tapOn(tester, find.byKey(TokenField.removeKey));
    expect(settings.value.gitHubToken, isEmpty);
    expect(settings.value.checkedRepo, isEmpty);
    expect(tick('token'), findsNothing);
    expect(find.byKey(TokenField.fieldKey), findsOneWidget);

    // Replace opens an empty field; the saved key stays until a new one
    // is saved.
    await tapOn(tester, find.text('Replace'));
    final field = tester.widget<TextField>(find.byKey(ModelFields.keyKey));
    expect(field.controller!.text, isEmpty);
    expect(settings.value.modelKey, _key);
  });

  testWidgets('a new repository or token needs a new check', (tester) async {
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    expect(tick('token'), findsOneWidget);
    await tester.enterText(find.byKey(RepoField.fieldKey), 'someone/other');
    await tapOn(tester, find.byKey(RepoField.saveKey));
    expect(settings.value.checkedRepo, isEmpty);
    expect(tick('token'), findsNothing);
  });

  testWidgets('a token that cannot write: said in place, no tick', (
    tester,
  ) async {
    repo = FakeRepoSetup(
      [RepoState.readOnly],
      messages: {RepoState.readOnly: 'The token cannot write.'},
    );
    settings.value = _complete.copyWith(checkedRepo: '');
    await open(tester, app());
    await tester.pumpAndSettle();
    await tapOn(tester, find.byKey(TokenField.checkKey));
    expect(find.text('The token cannot write.'), findsOneWidget);
    expect(find.text('Set up this repository'), findsNothing);
    expect(tick('token'), findsNothing);
    expect(settings.value.checkedRepo, isEmpty);
    expect(find.byType(SnackBar), findsNothing);
  });

  testWidgets('a check that fails: the reason in place', (tester) async {
    settings.value = _complete.copyWith(checkedRepo: '');
    await open(
      tester,
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        firstStart: true,
        setupTools: SetupTools(
          repoSetup: (_) => throw const GitHubException('No network.'),
          testModel: (_) async => null,
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tapOn(tester, find.byKey(TokenField.checkKey));
    expect(find.text('No network.'), findsOneWidget);
    expect(tick('token'), findsNothing);
  });

  testWidgets('a check GitHub refuses clears the stored check', (tester) async {
    // A revoked token: 401 on the first request of the real check.
    final gh = FakeGitHub(smallDb(dir))..token = _token;
    gh.failNextWith['GET repos/someone/ideas'] = (401, 'Bad credentials');
    settings.value = _complete;
    await open(
      tester,
      AppFactoryPhone(
        catalog: catalog,
        settings: settings,
        firstStart: true,
        setupTools: SetupTools(
          repoSetup: (s) => RepoSetup(
            IdeasRepo(
              api: GitHubApi(token: s.gitHubToken, client: gh.client),
              cache: Directory('${dir.path}/check'),
              owner: s.ideasOwner,
              repo: s.ideasName,
            ),
          ),
          testModel: (_) async => null,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(tick('token'), findsOneWidget);
    await tester.ensureVisible(find.byKey(TokenField.checkKey));
    await tester.tap(find.byKey(TokenField.checkKey));
    await settle(tester);
    expect(
      find.textContaining('GitHub refused the token: Bad credentials'),
      findsOneWidget,
    );
    expect(settings.value.checkedRepo, isEmpty);
    expect(tick('token'), findsNothing);
  });

  testWidgets('a typed key does not follow a switch of server', (tester) async {
    settings.value = _complete.copyWith(modelKey: '');
    await open(tester, app());
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(ModelFields.keyKey), 'sk-or-canary2');
    await tapOn(tester, find.text('Own server'));
    final field = tester.widget<TextField>(find.byKey(ModelFields.keyKey));
    expect(field.controller!.text, isEmpty);
    await tester.enterText(
      find.byKey(ModelFields.addressKey),
      'http://192.168.1.20:11434/v1',
    );
    await tapOn(tester, find.byKey(ModelFields.saveKey));
    expect(settings.value.server, ModelServerKind.own);
    expect(settings.value.modelKey, isEmpty);
  });

  testWidgets('a key typed after Replace does not follow a switch either', (
    tester,
  ) async {
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Replace').last);
    await tester.enterText(find.byKey(ModelFields.keyKey), 'sk-or-canary2');
    await tapOn(tester, find.text('Own server'));
    await tapOn(tester, find.text('OpenRouter'));
    // Back on OpenRouter: the saved key shows as "Saved" again, the typed
    // one is gone.
    expect(find.byKey(ModelFields.keyKey), findsNothing);
    await tapOn(tester, find.byKey(ModelFields.saveKey));
    expect(settings.value.modelKey, _key);
  });

  testWidgets('an own server: its address, and the key is not carried over', (
    tester,
  ) async {
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Own server'));
    // The OpenRouter key is not offered for the own server.
    expect(find.byKey(ModelFields.keyKey), findsOneWidget);
    await tester.enterText(find.byKey(ModelFields.addressKey), 'ftp://x');
    await tapOn(tester, find.byKey(ModelFields.saveKey));
    expect(
      find.text(
        'The address starts with https://, or http:// on your own network.',
      ),
      findsOneWidget,
    );
    expect(settings.value.server, ModelServerKind.openRouter);
    await tester.enterText(
      find.byKey(ModelFields.addressKey),
      'http://192.168.1.20:11434/v1',
    );
    await tester.enterText(find.byKey(ModelFields.modelKey), 'llama3');
    await tapOn(tester, find.byKey(ModelFields.saveKey));
    expect(settings.value.server, ModelServerKind.own);
    expect(settings.value.serverUrl, 'http://192.168.1.20:11434/v1');
    expect(settings.value.model, 'llama3');
    expect(settings.value.modelKey, isEmpty, reason: 'cleared on a switch');
    expect(tick('model'), findsOneWidget, reason: 'a key is optional');
  });

  testWidgets('text fields learn nothing; secrets get no suggestions', (
    tester,
  ) async {
    await open(tester, app());
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Own server'));
    final fields = tester.widgetList<TextField>(find.byType(TextField));
    expect(fields.length, greaterThanOrEqualTo(5));
    for (final f in fields) {
      expect(f.enableIMEPersonalizedLearning, isFalse, reason: '${f.key}');
    }
    for (final key in [TokenField.fieldKey, ModelFields.keyKey]) {
      final f = tester.widget<TextField>(find.byKey(key));
      expect(f.autocorrect, isFalse);
      expect(f.enableSuggestions, isFalse);
      expect(f.obscureText, isTrue);
    }
  });

  testWidgets('the setup notes', (tester) async {
    await open(tester, app());
    await tester.pumpAndSettle();
    expect(setupNotes, hasLength(4));
    for (final note in setupNotes) {
      await tester.ensureVisible(find.text(note));
      expect(find.text(note), findsOneWidget);
    }
    expect(setupNotes.join('\n'), contains('FACTORY_IDEAS_SINCE=idea-000'));
    expect(setupNotes.join('\n'), contains('with a README'));
  });

  testWidgets('Done: then the mic permission, then the speech model', (
    tester,
  ) async {
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    expect(asked, isEmpty);
    await tester.tap(find.byKey(FirstStartScreen.doneKey));
    await settle(tester, until: loaded);
    expect(find.byType(FirstStartScreen), findsNothing);
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(await seen.seen(), isTrue);
    expect(asked, ['mic']);
    expect(find.text('Download the speech model?'), findsOneWidget);
    expect(find.textContaining('Set up:'), findsNothing);
  });

  testWidgets('Done on a busy machine: home waits for a slow pull', (
    tester,
  ) async {
    // A pull that takes longer in real time than the old fixed count of
    // turns allowed: pumpAndSettle then spun on the progress bar.
    slowPull = const Duration(milliseconds: 1500);
    settings.value = _complete;
    await open(tester, app());
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(FirstStartScreen.doneKey));
    await settle(tester, until: loaded);
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(catalog.all, hasLength(4));
    expect(asked, ['mic']);
    expect(find.text('Download the speech model?'), findsOneWidget);
  });

  testWidgets('Done waits until everything is set; Later does not', (
    tester,
  ) async {
    await open(tester, app());
    await tester.pumpAndSettle();
    final done = tester.widget<FilledButton>(
      find.byKey(FirstStartScreen.doneKey),
    );
    expect(done.onPressed, isNull);
    await tester.tap(find.byKey(FirstStartScreen.laterKey));
    await settle(tester, until: loaded);
    expect(await seen.seen(), isTrue);
    expect(asked, ['mic']);
    expect(find.text('Download the speech model?'), findsOneWidget);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();

    // Home says what is missing, with a way back to the setup page.
    expect(
      find.text(
        'Set up: the ideas repository, the GitHub token, the repository '
        'check, the model, the OpenRouter key',
      ),
      findsOneWidget,
    );
    await tester.tap(find.byKey(HomeScreen.setUpKey));
    await tester.pumpAndSettle();
    expect(find.text('Set up App Factory'), findsOneWidget);
    expect(asked, ['mic'], reason: 'asked once');
  });

  testWidgets('a later launch, incomplete: home with the "Set up" line', (
    tester,
  ) async {
    settings.value = _complete.copyWith(model: '');
    await open(tester, app(firstStart: false));
    await settle(tester);
    expect(find.byType(FirstStartScreen), findsNothing);
    expect(find.text('Set up: the model'), findsOneWidget);
    expect(asked, ['mic']);
  });

  testWidgets('a later launch, complete: home without it', (tester) async {
    settings.value = _complete;
    await open(tester, app(firstStart: false));
    await settle(tester);
    expect(find.byType(FirstStartScreen), findsNothing);
    expect(find.textContaining('Set up:'), findsNothing);
    expect(find.byKey(HomeScreen.setUpKey), findsNothing);
  });

  testWidgets('Done and Later sit above the navigation bar', (tester) async {
    tester.view.devicePixelRatio = 2.5;
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.padding = const FakeViewPadding(bottom: 48 * 2.5);
    tester.view.viewPadding = const FakeViewPadding(bottom: 48 * 2.5);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    final barTop = 2400 / 2.5 - 48;
    for (final key in [FirstStartScreen.doneKey, FirstStartScreen.laterKey]) {
      expect(tester.getRect(find.byKey(key)).bottom, lessThanOrEqualTo(barTop));
    }
    expect(
      tester.getRect(find.byType(ListView)).bottom,
      lessThanOrEqualTo(barTop),
    );
  });

  test('the setup page is seen once, kept in a file', () async {
    final file = File('${dir.path}/setup_seen');
    final store = FileSetupSeen(() async => file);
    expect(await store.seen(), isFalse);
    await store.markSeen();
    expect(await FileSetupSeen(() async => file).seen(), isTrue);
  });
}
