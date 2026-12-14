// M50 S3 and S4: the settings search. Every setting one level below the
// categories is an entry in [settingEntries]: its crumb, name, description,
// words that mean the same, its current value, and a card with its real,
// working control. Matching ([searchSettings]) ignores case, knows a small
// table of synonyms and forgives one wrong, missing or extra letter in
// words of five letters or more.
import 'package:material_ui/material_ui.dart';

import '../settings/first_start_screen.dart';
import '../settings/settings.dart';
import '../speech/speech_setup.dart';
import 'kit.dart';
import 'settings_pages.dart';

/// What a setting's card needs to work.
class SettingsDeps {
  const SettingsDeps({required this.settings, this.speech, this.tools});

  final SettingsController settings;
  final SpeechSetup? speech;
  final SetupTools? tools;
}

/// One setting, one level below its category.
class SettingEntry {
  const SettingEntry({
    required this.id,
    required this.category,
    required this.name,
    required this.description,
    required this.value,
    required this.build,
    this.synonyms = const [],
    this.needsSpeech = false,
  });

  final String id;

  /// The category's title, as on the category row.
  final String category;
  final String name;
  final String description;

  /// More words it is found by.
  final List<String> synonyms;

  /// The current value, in words; a token or key reads only "saved" or
  /// "not set", so the search never reveals it.
  final String Function(AppSettings s, SpeechSetup? speech) value;

  /// The card's control: the real one, which saves.
  final Widget Function(BuildContext context, SettingsDeps deps) build;

  /// Only on a phone with dictation.
  final bool needsSpeech;

  String get crumb => '$category › $name';

  /// Everything the search looks at.
  String text(AppSettings s, SpeechSetup? speech) =>
      [category, name, description, ...synonyms, value(s, speech)].join(' ');
}

/// Words that mean the same (criteria S4).
const synonymGroups = [
  {'key', 'token'},
  {'llm', 'gpt', 'model'},
  {'voice', 'whisper', 'dictation', 'speech'},
  {'repo', 'repository', 'github'},
];

String _saved(String secret) => secret.trim().isEmpty ? 'not set' : 'saved';

final List<SettingEntry> settingEntries = [
  SettingEntry(
    id: 'repo',
    category: SettingsTitles.repository,
    name: 'Repository',
    description: 'owner/name of the private GitHub repository ideas go to.',
    synonyms: const ['owner', 'where'],
    value: (s, _) => s.ideasRepo,
    build: (context, d) => RepoField(settings: d.settings),
  ),
  SettingEntry(
    id: 'token',
    category: SettingsTitles.repository,
    name: 'GitHub token',
    description:
        'A fine-grained token for the ideas repository, and Check that it '
        'can write.',
    synonyms: const ['pat', 'check', 'access', 'password', 'secret'],
    value: (s, _) =>
        [_saved(s.gitHubToken), if (tokenStepDone(s)) 'checked'].join(' '),
    build: (context, d) => TokenField(settings: d.settings, tools: d.tools),
  ),
  SettingEntry(
    id: 'server',
    category: SettingsTitles.ai,
    name: 'Model server',
    description:
        'Where ideas are shaped: OpenRouter (hosted models, paid per call) '
        'or your own server.',
    synonyms: const ['local', 'ollama', 'host', 'provider'],
    value: (s, _) => switch (s.server) {
      ModelServerKind.openRouter => 'OpenRouter',
      ModelServerKind.own => 'Own server',
    },
    build: (context, d) => _ServerCard(d.settings),
  ),
  SettingEntry(
    id: 'address',
    category: SettingsTitles.ai,
    name: 'Server address',
    description:
        "Your own server's OpenAI-style base URL, such as "
        'http://192.168.1.20:11434/v1 for Ollama.',
    synonyms: const ['url', 'ip', 'endpoint'],
    value: (s, _) => s.serverUrl,
    build: (context, d) => _AddressCard(d.settings),
  ),
  SettingEntry(
    id: 'key',
    category: SettingsTitles.ai,
    name: 'OpenRouter key',
    description:
        "From openrouter.ai/keys; or your own server's key, if it needs one.",
    synonyms: const ['secret', 'password', 'api'],
    value: (s, _) => _saved(s.modelKey),
    build: (context, d) => _KeyCard(d.settings),
  ),
  SettingEntry(
    id: 'model',
    category: SettingsTitles.ai,
    name: 'Model',
    description: 'The model id that shapes ideas, from the OpenRouter list.',
    synonyms: const ['id', 'shaping'],
    value: (s, _) => s.model,
    build: (context, d) => _ModelCard(d.settings),
  ),
  SettingEntry(
    id: 'language',
    category: SettingsTitles.voice,
    name: 'Language',
    description: 'What the mic listens for.',
    synonyms: const ['mic', 'microphone', 'locale'],
    value: (s, _) =>
        AppSettings.dictationLanguages[s.dictationLanguage] ??
        s.dictationLanguage,
    build: (context, d) => LanguageField(settings: d.settings),
  ),
  SettingEntry(
    id: 'speech-model',
    category: SettingsTitles.voice,
    name: 'Speech model',
    description:
        'Whisper small, on the phone: download it, save it to a file or open '
        'it from one.',
    synonyms: const ['download', 'offline', 'mic'],
    needsSpeech: true,
    value: (_, speech) => switch (speech?.ready) {
      true => 'on the phone',
      false => 'not downloaded',
      null => '',
    },
    build: (context, d) => SpeechModelRow(d.speech!),
  ),
];

// ----- Matching (S4) -----

final _word = RegExp(r'[\p{L}\p{N}]+', unicode: true);

/// The words of [text], lower case.
List<String> searchWords(String text) => [
  for (final m in _word.allMatches(text)) m[0]!.toLowerCase(),
];

/// Whether [a] and [b] differ by at most one inserted, deleted or changed
/// letter (Levenshtein distance ≤ 1).
bool withinOneEdit(String a, String b) {
  if (a == b) return true;
  if ((a.length - b.length).abs() > 1) return false;
  final (s, l) = a.length <= b.length ? (a, b) : (b, a);
  var i = 0;
  while (i < s.length && s[i] == l[i]) {
    i++;
  }
  // Same length: one change; else one letter more in the longer.
  return s.length == l.length
      ? s.substring(i + 1) == l.substring(i + 1)
      : s.substring(i) == l.substring(i + 1);
}

/// [query] (one word) found in [word]: [word] starts with it, or, for a
/// query of five letters or more, one edit away.
bool wordMatches(String query, String word) =>
    word.startsWith(query) || (query.length >= 5 && withinOneEdit(query, word));

/// [word] and every word that means the same.
Set<String> searchTerms(String word) => {
  word,
  for (final group in synonymGroups)
    if (group.any((m) => wordMatches(word, m))) ...group,
};

/// The query's words, each with its synonyms.
List<Set<String>> queryTerms(String query) => [
  for (final w in searchWords(query)) searchTerms(w),
];

/// Every query word matches some word of [text].
bool textMatches(String text, String query) {
  final terms = queryTerms(query);
  if (terms.isEmpty) return false;
  final words = searchWords(text);
  return terms.every(
    (t) => t.any((term) => words.any((w) => wordMatches(term, w))),
  );
}

/// The settings [query] finds, in the registry's order.
List<SettingEntry> searchSettings(
  String query,
  AppSettings settings, {
  SpeechSetup? speech,
  List<SettingEntry>? entries,
}) => [
  for (final e in entries ?? settingEntries)
    if ((!e.needsSpeech || speech != null) &&
        textMatches(e.text(settings, speech), query))
      e,
];

/// [text] with the words [query] matched marked.
List<InlineSpan> highlightSpans(String text, String query, TextStyle mark) {
  final terms = [for (final t in queryTerms(query)) ...t];
  final spans = <InlineSpan>[];
  var at = 0;
  for (final m in _word.allMatches(text)) {
    final w = m[0]!.toLowerCase();
    var len = 0;
    for (final term in terms) {
      if (w.startsWith(term)) {
        if (term.length > len) len = term.length;
      } else if (term.length >= 5 && withinOneEdit(term, w)) {
        len = w.length;
      }
    }
    if (len == 0) continue;
    if (m.start > at) spans.add(TextSpan(text: text.substring(at, m.start)));
    spans.add(
      TextSpan(text: text.substring(m.start, m.start + len), style: mark),
    );
    at = m.start + len;
  }
  if (at < text.length) spans.add(TextSpan(text: text.substring(at)));
  return spans;
}

// ----- The results (S3) -----

/// The settings [query] finds, each as its own card under its crumb, with
/// "n settings for "q"" above; or that none matches.
class SettingsSearchResults extends StatelessWidget {
  const SettingsSearchResults({
    super.key,
    required this.query,
    required this.deps,
  });

  final String query;
  final SettingsDeps deps;

  static const countKey = Key('settings-search-count');
  static Key resultKey(String id) => Key('setting-$id');
  static Key nameKey(String id) => Key('setting-name-$id');

  static const markStyle = TextStyle(backgroundColor: Color(0xFFFCE38A));

  @override
  Widget build(BuildContext context) {
    final q = query.trim();
    final found = searchSettings(q, deps.settings.value, speech: deps.speech);
    if (found.isEmpty) {
      return Padding(
        padding: const EdgeInsets.all(8),
        child: Text(
          'No setting matches "$q"',
          key: countKey,
          style: const TextStyle(color: OnWhite.muted, fontSize: 15),
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 4, 8, 12),
          child: Text(
            '${found.length} ${found.length == 1 ? 'setting' : 'settings'} '
            'for "$q"',
            key: countKey,
            style: const TextStyle(color: OnWhite.muted, fontSize: 15),
          ),
        ),
        for (final e in found) _ResultCard(e, q, deps, key: resultKey(e.id)),
        const _AlsoSearches(),
      ],
    );
  }
}

class _ResultCard extends StatelessWidget {
  const _ResultCard(this.entry, this.query, this.deps, {super.key});

  final SettingEntry entry;
  final String query;
  final SettingsDeps deps;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 14),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 0, 8, 6),
          child: Text(
            entry.crumb,
            style: const TextStyle(
              color: OnWhite.faint,
              fontSize: 12.5,
              fontWeight: FontWeight.w600,
              letterSpacing: 0.4,
            ),
          ),
        ),
        PearlRow(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text.rich(
                key: SettingsSearchResults.nameKey(entry.id),
                TextSpan(
                  children: highlightSpans(
                    entry.name,
                    query,
                    SettingsSearchResults.markStyle,
                  ),
                ),
                style: const TextStyle(
                  color: OnWhite.ink,
                  fontSize: 16.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 8),
              entry.build(context, deps),
              const SizedBox(height: 6),
              Text(
                entry.description,
                style: const TextStyle(color: OnWhite.muted, fontSize: 13),
              ),
            ],
          ),
        ),
      ],
    ),
  );
}

class _AlsoSearches extends StatelessWidget {
  const _AlsoSearches();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: const Color(0xFFE6EAF2),
      borderRadius: BorderRadius.circular(12),
    ),
    child: const Text(
      'Also searches values and words that mean the same: "key", "token", '
      '"llm", "voice", "whisper", "gpt", "repo"; small typos too '
      '("opnrouter").',
      style: TextStyle(color: OnWhite.muted, fontSize: 13),
    ),
  );
}

// ----- The controls that only the search shows on their own -----

/// A message in place, under its control.
class _Said extends StatelessWidget {
  const _Said(this.text, {this.error = false});

  final String? text;
  final bool error;

  @override
  Widget build(BuildContext context) {
    final t = text;
    if (t == null || t.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Text(
        t,
        style: TextStyle(
          color: error ? const Color(0xFFB3261E) : OnWhite.muted,
          fontSize: 13.5,
        ),
      ),
    );
  }
}

/// OpenRouter or an own server: the Switcher saves the choice at once. As
/// everywhere, a key never follows to another server: it is cleared.
class _ServerCard extends StatelessWidget {
  const _ServerCard(this.settings);

  final SettingsController settings;

  static const switchKey = Key('search-server');

  Future<void> _choose(ModelServerKind kind) async {
    final s = settings.value;
    if (kind == s.server) return;
    await settings.update(
      s.copyWith(
        server: kind,
        serverUrl: kind == ModelServerKind.own ? s.serverUrl : '',
      ),
    );
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: settings,
    builder: (context, _) {
      final s = settings.value;
      final needs = [
        if (s.model.trim().isEmpty) 'the model',
        if (s.server == ModelServerKind.openRouter && s.modelKey.isEmpty)
          'the OpenRouter key',
        if (s.server == ModelServerKind.own && s.serverUrl.trim().isEmpty)
          "the server's address",
      ];
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Switcher<ModelServerKind>(
            key: switchKey,
            segments: const [
              (ModelServerKind.openRouter, 'OpenRouter'),
              (ModelServerKind.own, 'Own server'),
            ],
            selected: s.server,
            onGlass: false,
            height: 40,
            onChanged: _choose,
          ),
          _Said(
            needs.isEmpty ? 'Ready.' : 'Still to set: ${needs.join(', ')}.',
          ),
        ],
      );
    },
  );
}

/// A text field with Save beside it.
class _FieldRow extends StatelessWidget {
  const _FieldRow({
    required this.fieldKey,
    required this.saveKey,
    required this.controller,
    required this.label,
    required this.onSave,
    this.enabled = true,
    this.obscure = false,
    this.url = false,
  });

  final Key fieldKey;
  final Key saveKey;
  final TextEditingController controller;
  final String label;
  final VoidCallback onSave;
  final bool enabled;
  final bool obscure;
  final bool url;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: TextField(
          key: fieldKey,
          controller: controller,
          enabled: enabled,
          obscureText: obscure,
          autocorrect: false,
          enableSuggestions: false,
          enableIMEPersonalizedLearning: false,
          keyboardType: obscure
              ? TextInputType.visiblePassword
              : (url ? TextInputType.url : TextInputType.text),
          decoration: InputDecoration(labelText: label),
          onSubmitted: enabled ? (_) => onSave() : null,
        ),
      ),
      const SizedBox(width: 10),
      NavyButton(
        key: saveKey,
        label: 'Save',
        onPressed: enabled ? onSave : null,
      ),
    ],
  );
}

/// The model server's key: "Saved" with Replace and Remove, or a field.
class _KeyCard extends StatefulWidget {
  const _KeyCard(this.settings);

  final SettingsController settings;

  static const fieldKey = Key('search-model-key');
  static const saveKey = Key('search-model-key-save');
  static const removeKey = Key('search-model-key-remove');

  @override
  State<_KeyCard> createState() => _KeyCardState();
}

class _KeyCardState extends State<_KeyCard> {
  final _key = TextEditingController();
  var _replacing = false;
  String? _message;
  var _error = false;

  @override
  void dispose() {
    _key.dispose();
    super.dispose();
  }

  void _say(String text, {bool error = false}) {
    if (mounted) {
      setState(() {
        _message = text;
        _error = error;
      });
    }
  }

  Future<void> _save() async {
    final typed = _key.text.trim();
    if (typed.isEmpty) return _say('Paste the key first.', error: true);
    await widget.settings.update(
      widget.settings.value.copyWith(modelKey: typed),
    );
    _key.clear();
    FocusManager.instance.primaryFocus?.unfocus();
    if (mounted) setState(() => _replacing = false);
    _say('Saved.');
  }

  Future<void> _remove() async {
    await widget.settings.update(widget.settings.value.copyWith(modelKey: ''));
    _say('Removed.');
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.settings,
    builder: (context, _) {
      final s = widget.settings.value;
      final own = s.server == ModelServerKind.own;
      final saved = s.modelKey.isNotEmpty && !_replacing;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (saved)
            Row(
              children: [
                Expanded(
                  child: Text(
                    own ? 'Saved, for your own server' : 'Saved',
                    style: const TextStyle(color: OnWhite.ink, fontSize: 16),
                  ),
                ),
                NavyButton(
                  label: 'Replace',
                  onPressed: () => setState(() => _replacing = true),
                ),
                TextButton(
                  key: _KeyCard.removeKey,
                  onPressed: _remove,
                  child: const Text('Remove'),
                ),
              ],
            )
          else
            _FieldRow(
              fieldKey: _KeyCard.fieldKey,
              saveKey: _KeyCard.saveKey,
              controller: _key,
              label: own ? 'Key (if the server needs one)' : 'OpenRouter key',
              obscure: true,
              onSave: _save,
            ),
          _Said(_message, error: _error),
        ],
      );
    },
  );
}

/// The model id.
class _ModelCard extends StatefulWidget {
  const _ModelCard(this.settings);

  final SettingsController settings;

  static const fieldKey = Key('search-model');
  static const saveKey = Key('search-model-save');

  @override
  State<_ModelCard> createState() => _ModelCardState();
}

class _ModelCardState extends State<_ModelCard> {
  late final _model = TextEditingController(text: widget.settings.value.model);
  String? _message;
  var _error = false;

  @override
  void dispose() {
    _model.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final model = _model.text.trim();
    if (model.isEmpty) {
      setState(() {
        _message = 'Type the model id.';
        _error = true;
      });
      return;
    }
    await widget.settings.update(widget.settings.value.copyWith(model: model));
    FocusManager.instance.primaryFocus?.unfocus();
    if (mounted) {
      setState(() {
        _message = 'Saved.';
        _error = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      _FieldRow(
        fieldKey: _ModelCard.fieldKey,
        saveKey: _ModelCard.saveKey,
        controller: _model,
        label: 'Model id',
        onSave: _save,
      ),
      _Said(_message, error: _error),
    ],
  );
}

/// An own server's address; only with Own server chosen.
class _AddressCard extends StatefulWidget {
  const _AddressCard(this.settings);

  final SettingsController settings;

  static const fieldKey = Key('search-address');
  static const saveKey = Key('search-address-save');

  @override
  State<_AddressCard> createState() => _AddressCardState();
}

class _AddressCardState extends State<_AddressCard> {
  late final _address = TextEditingController(
    text: widget.settings.value.serverUrl,
  );
  String? _message;
  var _error = false;

  @override
  void dispose() {
    _address.dispose();
    super.dispose();
  }

  void _say(String text, {bool error = false}) {
    if (mounted) {
      setState(() {
        _message = text;
        _error = error;
      });
    }
  }

  Future<void> _save() async {
    final url = _address.text.trim();
    if (!(url.startsWith('https://') || url.startsWith('http://'))) {
      return _say(
        'The address starts with https://, or http:// on your own network.',
        error: true,
      );
    }
    // A new address clears a key saved for the old one (AppSettings.guarded).
    await widget.settings.update(
      widget.settings.value.copyWith(serverUrl: url),
    );
    FocusManager.instance.primaryFocus?.unfocus();
    _say('Saved.');
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.settings,
    builder: (context, _) {
      final own = widget.settings.value.server == ModelServerKind.own;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _FieldRow(
            fieldKey: _AddressCard.fieldKey,
            saveKey: _AddressCard.saveKey,
            controller: _address,
            label: 'Address',
            url: true,
            enabled: own,
            onSave: _save,
          ),
          if (own)
            _Said(_message, error: _error)
          else
            const _Said('Choose Own server under Model server to set one.'),
        ],
      );
    },
  );
}
