// The setup page (ADR-020 section 3): the ideas repository, its token and
// the model that shapes ideas, one row each with a tick. It opens first on
// the first launch, before any permission prompt; later it is reached from
// home's "Set up: …" line. Its rows are also the Settings page's sections.
//
// House style: messages show in place (no SnackBar), text fields learn
// nothing from what is typed, a saved token or key is never shown again.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';

import '../github/github_api.dart';
import '../github/repo_setup.dart';
import '../ui/kit.dart';
import 'settings.dart';

/// Check and Test connection, built from the settings as they are at each
/// press.
class SetupTools {
  const SetupTools({required this.repoSetup, required this.testModel});

  /// The repository check for these settings.
  final RepoSetup Function(AppSettings settings) repoSetup;

  /// One tiny shaping request: null when the server answers, else its
  /// reason.
  final Future<String?> Function(AppSettings settings) testModel;
}

/// Whether the setup page was left once (Done or Later): later launches
/// open home.
abstract interface class SetupSeenStore {
  Future<bool> seen();
  Future<void> markSeen();
}

/// A marker file next to `settings.json`.
class FileSetupSeen implements SetupSeenStore {
  FileSetupSeen(this._file);

  factory FileSetupSeen.app() => FileSetupSeen(() async {
    final dir = await getApplicationSupportDirectory();
    return File('${dir.path}/setup_seen');
  });

  final Future<File> Function() _file;

  @override
  Future<bool> seen() async {
    try {
      return await (await _file()).exists();
    } on Object {
      return false;
    }
  }

  @override
  Future<void> markSeen() async {
    final file = await _file();
    await file.parent.create(recursive: true);
    await file.writeAsString('seen\n');
  }
}

class MemorySetupSeen implements SetupSeenStore {
  var _seen = false;

  @override
  Future<bool> seen() async => _seen;

  @override
  Future<void> markSeen() async => _seen = true;
}

/// The setup notes: on the page and in `phone/README.md`, same words.
const setupNotes = [
  '1. Create a private repository on GitHub with a README.',
  '2. Make a fine-grained token: only that repository, Contents read and '
      'write.',
  "3. On the computer, before the first idea, set in the engine's .env "
      'FACTORY_IDEAS_REPO=<owner>/<name>, a read-only GITHUB_TOKEN for it, '
      'and FACTORY_IDEAS_SINCE=idea-000; or start the engine once after '
      '"Set up this repository" and before sending the first idea. '
      "Otherwise the first idea becomes the engine's starting point and is "
      'never pulled.',
  '4. Install the app, open it, fill the three rows.',
];

/// How to make the token, in four lines.
const tokenHelp = [
  'On GitHub: Settings, Developer settings, Personal access tokens, '
      'Fine-grained tokens, Generate new token.',
  'Repository access: Only select repositories, then the ideas repository.',
  'Permissions: Contents, Read and write (Metadata: read comes with it).',
  'Copy the token (it starts with github_pat_) and paste it here.',
];

/// The model id suggested for OpenRouter; the person can change it.
const suggestedModel = 'anthropic/claude-haiku-5.5';

/// The page. With [onFinished] it is the first page of the first launch
/// and Done or Later hand over to home; without it, it is pushed and pops.
class FirstStartScreen extends StatelessWidget {
  const FirstStartScreen({
    super.key,
    required this.settings,
    this.tools,
    this.onFinished,
  });

  final SettingsController settings;

  /// Check and Test connection; null: not offered.
  final SetupTools? tools;

  /// Called on Done or Later instead of going back.
  final Future<void> Function(BuildContext context)? onFinished;

  static const doneKey = Key('setup-done');
  static const laterKey = Key('setup-later');

  Future<void> _finish(BuildContext context) async {
    FocusManager.instance.primaryFocus?.unfocus();
    if (onFinished case final finish?) return finish(context);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = theme.colorScheme.onSurfaceVariant;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Set up App Factory'),
        automaticallyImplyLeading: onFinished == null,
      ),
      body: ListenableBuilder(
        listenable: settings,
        builder: (context, _) {
          final s = settings.value;
          return Column(
            children: [
              Expanded(
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                  children: [
                    Text(
                      'Three things, then you can send ideas to the factory. '
                      'You can record ideas and keep them as drafts before.',
                      style: theme.textTheme.bodyMedium?.copyWith(color: muted),
                    ),
                    const SizedBox(height: 8),
                    _Step(
                      name: 'repo',
                      title: 'Ideas repository',
                      done: repoStepDone(s),
                      child: RepoField(settings: settings),
                    ),
                    _Step(
                      name: 'token',
                      title: 'GitHub token',
                      done: tokenStepDone(s),
                      child: TokenField(
                        settings: settings,
                        tools: tools,
                        help: true,
                      ),
                    ),
                    _Step(
                      name: 'model',
                      title: 'Model for shaping',
                      done: modelStepDone(s),
                      child: ModelFields(settings: settings, tools: tools),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      'Before the first idea',
                      style: theme.textTheme.titleSmall,
                    ),
                    const SizedBox(height: 4),
                    for (final note in setupNotes)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          note,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: muted,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    TextButton(
                      key: laterKey,
                      onPressed: () => _finish(context),
                      child: const Text('Later'),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      key: doneKey,
                      onPressed: s.complete ? () => _finish(context) : null,
                      child: const Text('Done'),
                    ),
                  ],
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// Row 1 is done: a repository is set.
bool repoStepDone(AppSettings s) => s.ideasRepo.trim().isNotEmpty;

/// Row 2 is done: a token is set and that repository passed Check with it.
bool tokenStepDone(AppSettings s) =>
    s.gitHubToken.isNotEmpty &&
    s.ideasRepo.trim().isNotEmpty &&
    s.checkedRepo == s.ideasRepo.trim();

/// Row 3 is done: a model, and its server's key or address.
bool modelStepDone(AppSettings s) =>
    s.model.trim().isNotEmpty &&
    switch (s.server) {
      ModelServerKind.openRouter => s.modelKey.isNotEmpty,
      ModelServerKind.own => s.serverUrl.trim().isNotEmpty,
    };

class _Step extends StatelessWidget {
  const _Step({
    required this.name,
    required this.title,
    required this.done,
    required this.child,
  });

  final String name;
  final String title;
  final bool done;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              done
                  ? Icon(
                      Icons.check_circle,
                      key: ValueKey('step-$name-done'),
                      color: theme.colorScheme.primary,
                      semanticLabel: 'done',
                    )
                  : Icon(
                      Icons.radio_button_unchecked,
                      key: ValueKey('step-$name-open'),
                      color: theme.colorScheme.onSurfaceVariant,
                      semanticLabel: 'to do',
                    ),
              const SizedBox(width: 8),
              Expanded(child: Text(title, style: theme.textTheme.titleMedium)),
            ],
          ),
          const SizedBox(height: 8),
          child,
        ],
      ),
    );
  }
}

/// A message shown in place, under the control it is about.
class _Say extends StatelessWidget {
  const _Say(this.text, {this.error = false});

  final String? text;
  final bool error;

  @override
  Widget build(BuildContext context) {
    final t = text;
    if (t == null || t.isEmpty) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Text(
        t,
        style: Theme.of(context).textTheme.bodyMedium
            ?.copyWith(color: error ? scheme.error : scheme.onSurfaceVariant),
      ),
    );
  }
}

/// `owner/name` of the ideas repository.
class RepoField extends StatefulWidget {
  const RepoField({super.key, required this.settings});

  final SettingsController settings;

  static const fieldKey = Key('setup-repo');
  static const saveKey = Key('setup-repo-save');

  @override
  State<RepoField> createState() => _RepoFieldState();
}

class _RepoFieldState extends State<RepoField> {
  late final _repo = TextEditingController(
    text: widget.settings.value.ideasRepo,
  );
  String? _message;
  var _error = false;

  @override
  void dispose() {
    _repo.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    // The settings' own rule; a new repository clears the check there.
    final problem = await widget.settings.setIdeasRepo(_repo.text);
    if (!mounted) return;
    if (problem != null) {
      setState(() {
        _message = problem;
        _error = true;
      });
      return;
    }
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _message = 'Saved.';
      _error = false;
    });
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Row(
        children: [
          Expanded(
            child: TextField(
              key: RepoField.fieldKey,
              controller: _repo,
              autocorrect: false,
              enableSuggestions: false,
              enableIMEPersonalizedLearning: false,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(
                labelText: 'Repository (owner/name)',
                helperText:
                    'Create it on GitHub first, private, with a README.',
                helperMaxLines: 3,
              ),
              onSubmitted: (_) => _save(),
            ),
          ),
          const SizedBox(width: 8),
          TextButton(
            key: RepoField.saveKey,
            onPressed: _save,
            child: const Text('Save'),
          ),
        ],
      ),
      _Say(_message, error: _error),
    ],
  );
}

/// A secret that is never shown again once saved: "Saved", with Replace
/// and Remove; or a field to type it into.
class _Secret extends StatelessWidget {
  const _Secret({
    required this.fieldKey,
    required this.removeKey,
    required this.label,
    required this.controller,
    required this.saved,
    required this.onReplace,
    required this.onRemove,
    this.helper,
    this.trailing,
  });

  final Key fieldKey;
  final Key removeKey;
  final String label;
  final TextEditingController controller;

  /// Shows "Saved" instead of the field.
  final bool saved;
  final VoidCallback onReplace;
  final VoidCallback onRemove;
  final String? helper;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    if (saved) {
      return Row(
        children: [
          Expanded(
            child: Text('Saved', style: Theme.of(context).textTheme.bodyLarge),
          ),
          TextButton(onPressed: onReplace, child: const Text('Replace')),
          TextButton(
            key: removeKey,
            onPressed: onRemove,
            child: const Text('Remove'),
          ),
        ],
      );
    }
    return Row(
      children: [
        Expanded(
          child: TextField(
            key: fieldKey,
            controller: controller,
            obscureText: true,
            autocorrect: false,
            enableSuggestions: false,
            enableIMEPersonalizedLearning: false,
            keyboardType: TextInputType.visiblePassword,
            decoration: InputDecoration(
              labelText: label,
              helperText: helper,
              helperMaxLines: 3,
            ),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

/// The GitHub token, and Check: whether it reaches the repository and can
/// write, with "Set up this repository" when `main` has no ideas.db yet.
class TokenField extends StatefulWidget {
  const TokenField({
    super.key,
    required this.settings,
    this.tools,
    this.help = false,
  });

  final SettingsController settings;
  final SetupTools? tools;

  /// Shows how to make the token.
  final bool help;

  static const fieldKey = Key('setup-token');
  static const saveKey = Key('setup-token-save');
  static const removeKey = Key('setup-token-remove');
  static const checkKey = Key('setup-check');
  static const setUpRepoKey = Key('setup-create-ideas-db');

  @override
  State<TokenField> createState() => _TokenFieldState();
}

class _TokenFieldState extends State<TokenField> {
  final _token = TextEditingController();
  var _replacing = false;
  String? _message;
  var _error = false;
  var _busy = false;

  /// The check that found no ideas.db: its "Set up this repository".
  RepoSetup? _offer;

  AppSettings get _s => widget.settings.value;

  @override
  void dispose() {
    _token.dispose();
    super.dispose();
  }

  void _say(String? text, {bool error = false}) {
    if (!mounted) return;
    setState(() {
      _message = text;
      _error = error;
    });
  }

  Future<void> _save() async {
    final token = _token.text.trim();
    if (token.isEmpty) return _say('Paste the token first.', error: true);
    // The settings' own rule; a new token clears the check there.
    final problem = await widget.settings.setGitHubToken(token);
    if (problem != null) return _say(problem, error: true);
    _token.clear();
    FocusManager.instance.primaryFocus?.unfocus();
    if (!mounted) return;
    setState(() {
      _replacing = false;
      _offer = null;
    });
    _say(widget.tools == null ? 'Saved.' : 'Saved. Now Check the repository.');
  }

  Future<void> _remove() async {
    await widget.settings.update(_s.copyWith(gitHubToken: '', checkedRepo: ''));
    if (!mounted) return;
    setState(() => _offer = null);
    _say('Removed.');
  }

  /// Runs [work] (a check, or setting up), then says what it found. The
  /// repository and token are taken when it starts: a result for settings
  /// that changed meanwhile is dropped.
  Future<void> _run(
    Future<RepoState> Function(RepoSetup setup) work, {
    RepoSetup? setup,
  }) async {
    final at = _s;
    setState(() {
      _busy = true;
      _offer = null;
      _message = null;
    });
    try {
      final s = setup ?? widget.tools!.repoSetup(at);
      final state = await work(s);
      final now = _s;
      if (now.ideasRepo != at.ideasRepo || now.gitHubToken != at.gitHubToken) {
        return;
      }
      final repo = at.ideasRepo.trim();
      switch (state) {
        case RepoState.ready:
          await widget.settings.update(now.copyWith(checkedRepo: repo));
          _say('Ready: ideas go to $repo.');
        case RepoState.noIdeasDb:
          if (now.checkedRepo.isNotEmpty) {
            await widget.settings.update(now.copyWith(checkedRepo: ''));
          }
          if (mounted) setState(() => _offer = s);
          _say(
            'The token can write $repo, but it has no ideas.db yet. Set it '
            'up for App Factory: one commit that adds an empty ideas.db.',
          );
        case RepoState.notFound ||
            RepoState.readOnly ||
            RepoState.notFineGrained:
          if (now.checkedRepo.isNotEmpty) {
            await widget.settings.update(now.copyWith(checkedRepo: ''));
          }
          _say(_messageOf(s, state), error: true);
      }
    } on GitHubException catch (e) {
      await _uncheck(at);
      _say(e.message, error: true);
    } on Object catch (e) {
      await _uncheck(at);
      _say('The check failed: $e', error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// A check that failed proves nothing: the stored one is cleared, while
  /// the settings are still those it ran for.
  Future<void> _uncheck(AppSettings at) async {
    final now = _s;
    if (now.ideasRepo == at.ideasRepo &&
        now.gitHubToken == at.gitHubToken &&
        now.checkedRepo.isNotEmpty) {
      await widget.settings.update(now.copyWith(checkedRepo: ''));
    }
  }

  static String _messageOf(RepoSetup setup, RepoState state) {
    try {
      final m = setup.message;
      if (m.trim().isNotEmpty) return m;
    } on Object {
      // The plain words below.
    }
    return switch (state) {
      RepoState.notFound => 'Not found, or the token cannot see it.',
      RepoState.readOnly => 'The token cannot write.',
      RepoState.notFineGrained => 'This needs a fine-grained token.',
      _ => '',
    };
  }

  Future<void> _check() => _run((setup) => setup.check());

  Future<void> _setUp(RepoSetup setup) => _run((s) async {
    await s.createIdeasDb();
    return s.check();
  }, setup: setup);

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = theme.colorScheme.onSurfaceVariant;
    final s = _s;
    final canCheck =
        widget.tools != null &&
        !_busy &&
        s.gitHubToken.isNotEmpty &&
        AppSettings.repoProblem(s.ideasRepo) == null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.help)
          for (final line in tokenHelp)
            Padding(
              padding: const EdgeInsets.only(bottom: 2),
              child: Text(
                line,
                style: theme.textTheme.bodySmall?.copyWith(color: muted),
              ),
            ),
        _Secret(
          fieldKey: TokenField.fieldKey,
          removeKey: TokenField.removeKey,
          label: 'Fine-grained token',
          controller: _token,
          saved: s.gitHubToken.isNotEmpty && !_replacing,
          onReplace: () => setState(() => _replacing = true),
          onRemove: _remove,
          helper: 'Only the ideas repository, Contents: read and write.',
          trailing: Padding(
            padding: const EdgeInsets.only(left: 8),
            child: TextButton(
              key: TokenField.saveKey,
              onPressed: _save,
              child: const Text('Save'),
            ),
          ),
        ),
        if (widget.tools != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                OutlinedButton(
                  key: TokenField.checkKey,
                  onPressed: canCheck ? _check : null,
                  child: const Text('Check'),
                ),
                if (_offer case final setup?)
                  FilledButton(
                    key: TokenField.setUpRepoKey,
                    onPressed: _busy ? null : () => _setUp(setup),
                    child: const Text('Set up this repository'),
                  ),
                if (_busy)
                  const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
              ],
            ),
          ),
        _Say(_message, error: _error),
      ],
    );
  }
}

/// Where the model runs, its key, the model id, and Test connection.
class ModelFields extends StatefulWidget {
  const ModelFields({super.key, required this.settings, this.tools});

  final SettingsController settings;
  final SetupTools? tools;

  static const serverKey = Key('setup-server');
  static const addressKey = Key('setup-address');
  static const keyKey = Key('setup-model-key');
  static const removeKey = Key('setup-model-key-remove');
  static const modelKey = Key('setup-model');
  static const saveKey = Key('setup-model-save');
  static const testKey = Key('setup-test');

  @override
  State<ModelFields> createState() => _ModelFieldsState();
}

class _ModelFieldsState extends State<ModelFields> {
  AppSettings get _s => widget.settings.value;

  late ModelServerKind _server = _s.server;
  late final _address = TextEditingController(text: _s.serverUrl);
  final _key = TextEditingController();
  late final _model = TextEditingController(
    text: _s.model.isEmpty && _s.server == ModelServerKind.openRouter
        ? suggestedModel
        : _s.model,
  );
  var _replacing = false;
  String? _message;
  var _error = false;
  var _busy = false;

  @override
  void dispose() {
    _address.dispose();
    _key.dispose();
    _model.dispose();
    super.dispose();
  }

  void _say(String? text, {bool error = false}) {
    if (!mounted) return;
    setState(() {
      _message = text;
      _error = error;
    });
  }

  String get _url => _server == ModelServerKind.own ? _address.text.trim() : '';

  /// The saved key belongs to the server chosen here.
  bool get _sameServer => _server == _s.server && _url == _s.serverUrl;

  /// Saves what is typed; false when something is not right (said).
  Future<bool> _save() async {
    final url = _url;
    final model = _model.text.trim();
    if (_server == ModelServerKind.own &&
        !(url.startsWith('https://') || url.startsWith('http://'))) {
      _say(
        'The address starts with https://, or http:// on your own network.',
        error: true,
      );
      return false;
    }
    if (model.isEmpty) {
      _say('Type the model id.', error: true);
      return false;
    }
    final typed = _key.text.trim();
    // Against the settings as they are now. A key never moves to another
    // server: it is cleared when the server or its address changes.
    final s = _s;
    final changed = _server != s.server || url != s.serverUrl;
    await widget.settings.update(
      s.copyWith(
        server: _server,
        serverUrl: url,
        model: model,
        modelKey: typed.isNotEmpty ? typed : (changed ? '' : s.modelKey),
      ),
    );
    _key.clear();
    FocusManager.instance.primaryFocus?.unfocus();
    if (mounted) setState(() => _replacing = false);
    return true;
  }

  Future<void> _saveOnly() async {
    if (await _save()) _say('Saved.');
  }

  Future<void> _test() async {
    if (!await _save()) return;
    setState(() {
      _busy = true;
      _message = 'Asking the model…';
      _error = false;
    });
    try {
      final reason = await widget.tools!.testModel(_s);
      if (reason == null) {
        _say('It answers.');
      } else {
        _say(reason, error: true);
      }
    } on Object catch (e) {
      _say('The test failed: $e', error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _removeKey() async {
    await widget.settings.update(_s.copyWith(modelKey: ''));
    _say('Removed.');
  }

  @override
  Widget build(BuildContext context) {
    final own = _server == ModelServerKind.own;
    final s = _s;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // M50 S2: the kit's Switcher, on white in Settings and on glass
        // (the dark theme) on the setup page.
        Switcher<ModelServerKind>(
          key: ModelFields.serverKey,
          segments: const [
            (ModelServerKind.openRouter, 'OpenRouter'),
            (ModelServerKind.own, 'Own server'),
          ],
          selected: _server,
          onGlass: Theme.of(context).brightness == Brightness.dark,
          height: 40,
          // A key typed for one server never follows to another.
          onChanged: (v) => setState(() {
            _server = v;
            _message = null;
            _key.clear();
            _replacing = false;
          }),
        ),
        if (own)
          TextField(
            key: ModelFields.addressKey,
            controller: _address,
            autocorrect: false,
            enableSuggestions: false,
            enableIMEPersonalizedLearning: false,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: 'Address',
              helperText:
                  'An OpenAI-style base URL, such as '
                  'http://192.168.1.20:11434/v1 for Ollama.',
              helperMaxLines: 3,
            ),
          ),
        const SizedBox(height: 8),
        _Secret(
          fieldKey: ModelFields.keyKey,
          removeKey: ModelFields.removeKey,
          label: own ? 'Key (if the server needs one)' : 'OpenRouter key',
          controller: _key,
          saved: s.modelKey.isNotEmpty && _sameServer && !_replacing,
          onReplace: () => setState(() => _replacing = true),
          onRemove: _removeKey,
          helper: own ? null : 'From openrouter.ai/keys.',
        ),
        TextField(
          key: ModelFields.modelKey,
          controller: _model,
          autocorrect: false,
          enableSuggestions: false,
          enableIMEPersonalizedLearning: false,
          decoration: const InputDecoration(
            labelText: 'Model id',
            helperText: 'Any model that answers in JSON.',
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            TextButton(
              key: ModelFields.saveKey,
              onPressed: _busy ? null : _saveOnly,
              child: const Text('Save'),
            ),
            if (widget.tools != null)
              OutlinedButton(
                key: ModelFields.testKey,
                onPressed: _busy ? null : _test,
                child: const Text('Test connection'),
              ),
            if (_busy)
              const SizedBox.square(
                dimension: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
          ],
        ),
        _Say(_message, error: _error),
      ],
    );
  }
}
