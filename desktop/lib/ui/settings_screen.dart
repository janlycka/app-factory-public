// The Settings screen (D12, ADR-004 sections 6 and 10): which model server the engine
// uses, OpenRouter, a local or other OpenAI-compatible server, or Anthropic or OpenAI with
// the user's own API key (ADR-008 section 5, D15: fixed address, shown as text), and the
// two model ids. A server kind from a newer engine is shown and saved as it is.
// Save writes the desktop's settings (PUT, all four fields), "Back to .env" removes them
// (DELETE), "Test the connection" makes one tiny call (POST, live mode only). Keys never
// pass through here: the screen only says whether one is set in .env.
// When the engine refuses the stored settings (422), the error names the fields and
// offers "Try again" and "Back to .env", the one action that removes a bad settings file.
// Under it, "Model per stage" (ADR-018 section 3.5): cheap, balanced or best for shape,
// build, review and learn; hidden when the engine has no such route.
// M18 task 4 (ADR-021 section 4): the image model, with the model server's list, under
// the light model; saved at once on its own route.
// M26 D4: each group a section with a DocumentHeading and its (i) right of it.
// M63 (Jan, 14 Dec): as the phone's Settings: one window as Runs (GlassWindow), at most New
// idea's width and centred (W2). The glass
// pane holds the search and the setup checklist (its parts stacked, one line each); the
// white sheet shows the drawers This app, Model and Engine connection, a drawer's page with
// a back arrow, or, while searching, every matching setting as a card of its real control.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import '../engine/connection.dart';
import '../engine/details_models.dart';
import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'app_icon.dart';
import 'app_theme.dart';
import 'apps_screen.dart' show controlPanelWidth;
import 'card_grid.dart' show PanelRule;
import 'dashboard_screen.dart' show pearlRow;
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'new_idea_screen.dart' show NewIdeaScreen;
import 'ribbon.dart';
import 'settings_search.dart';
import 'setup_checklist.dart';
import 'view_level.dart';
import 'words.dart';

const openRouterUrl = 'https://openrouter.ai/api/v1';
const ollamaUrl = 'http://127.0.0.1:11434/v1';
const anthropicUrl = 'https://api.anthropic.com';
const openAiUrl = 'https://api.openai.com/v1';

/// The servers whose address is fixed (ADR-008 section 1).
const fixedUrls = {'anthropic': anthropicUrl, 'openai': openAiUrl};

/// The `.env` variable that holds each named server's key.
const keyNames = {
  'openrouter': 'OPENROUTER_API_KEY',
  'anthropic': 'ANTHROPIC_API_KEY',
  'openai': 'OPENAI_API_KEY',
};

/// Anthropic's default model ids (ADR-008 section 1); OpenAI has none.
const anthropicBuilder = 'claude-opus-5-5';
const anthropicLight = 'claude-haiku-5-5';

String missingKeyWords(String name) =>
    '$name missing in .env. Add it there, or choose another server.';

/// An engine field name in plain words.
String settingsFieldWords(String field) {
  final name = field.split('.').last;
  return switch (name) {
    'server' => 'model server',
    'base_url' => 'base URL',
    'builder_model' => 'builder model',
    'light_model' => 'light model',
    'model_settings' => 'settings file',
    _ => name,
  };
}

/// What the screen says when a settings route refuses.
String settingsErrorWords(Object e) {
  if (e is TimeoutException) return 'No answer from the engine in time. Try again.';
  if (e is! EngineRefused) return '$e';
  switch (e.statusCode) {
    case 409:
      return 'The engine runs scripted: there is no model to test. Set FACTORY_MODE=live '
          'in .env and restart the engine.';
    case 429:
      return 'Tested a moment ago: wait a few seconds and try again.';
    case 422:
      for (final name in keyNames.values) {
        if (e.fields.contains(name)) return missingKeyWords(name);
      }
      if (e.fields.isEmpty) return 'The engine did not accept these settings.';
      final names = e.fields.map(settingsFieldWords).join(', ');
      return 'The engine did not accept the $names. Check what you typed.';
  }
  return e.message;
}

/// True when the engine refused values that come from `.env` (`FACTORY_MODEL_*`).
bool _envFields(List<String> fields) => fields.any((f) => f.startsWith('FACTORY_MODEL_'));

/// What the screen says when reading the settings fails: a 422 names the bad fields, and
/// says where to fix them.
String settingsLoadErrorWords(Object e) {
  if (e is! EngineRefused || e.statusCode != 422) return settingsErrorWords(e);
  final names = e.fields.map(settingsFieldWords).join(', ');
  if (_envFields(e.fields)) {
    return 'These values in .env are not valid: $names. Fix the FACTORY_MODEL_ lines in '
        '.env and restart the engine.';
  }
  final which = names.isEmpty ? '' : ': $names';
  return 'The model settings saved here are not valid$which. "Back to .env" removes them '
      'and uses the values from .env.';
}

/// What the screen says when "Back to .env" fails: a 422 means the `.env` values are bad.
String resetErrorWords(Object e) {
  if (e is! EngineRefused || e.statusCode != 422) return settingsErrorWords(e);
  final names = e.fields.map(settingsFieldWords).join(', ');
  final which = names.isEmpty ? '' : ' ($names)';
  return 'Fix the FACTORY_MODEL_ lines in .env and restart the engine$which.';
}

/// Whether a custom server counts as local (its calls cost $0), and who said so (M24 C1);
/// null for the other servers and a custom server that is not local.
String? localWords(ModelSettings m) {
  if (m.server != 'custom' || !m.local) return null;
  if (m.localSetBy != null) {
    return 'This server counts as local (set by ${m.localSetBy}): its calls cost \$0.';
  }
  return 'This server counts as local: its calls cost \$0.';
}

/// A failed test's error class with a few plain words in front.
String testErrorWords(String? error) {
  final what = switch (error) {
    'AuthenticationError' => 'the server refused the key',
    'PermissionDeniedError' => 'the server refused the key',
    'APIConnectionError' => 'the server could not be reached',
    'APITimeoutError' => 'no answer in time',
    'NotFoundError' => 'the server does not know this model or address',
    'RateLimitError' => 'the server says too many requests',
    _ => 'the call failed',
  };
  return error == null ? what : '$what ($error)';
}

Future<String> connectionTestWords(EngineClient client) async {
  try {
    final result = await client.testModelConnection();
    return result.ok
        ? 'Connection ok: ${result.modelId ?? 'the model'} answered in ${formatDuration(result.durationMs)}.'
        : 'No connection: ${testErrorWords(result.error)}.';
  } on Object catch (e) {
    return settingsErrorWords(e);
  }
}

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    required this.client,
    this.onChanged,
    this.onViewChanged,
    this.openAtModel = false,
    this.openAtConnection = false,
    this.systemNotifications = true,
    this.onSystemNotificationsChanged,
    this.connection,
    this.onConnect,
    this.darkMode = false,
    this.onDarkModeChanged,
  });

  /// M64 D1: the "Dark mode" switch on This app's page; shown only with [onDarkModeChanged].
  final bool darkMode;
  final ValueChanged<bool>? onDarkModeChanged;

  /// The engine's address and token now; with [onConnect] the Engine connection drawer shows.
  final ConnectionSettings? connection;
  final ValueChanged<ConnectionSettings>? onConnect;

  /// Opens with the Engine connection drawer open.
  final bool openAtConnection;

  /// M23 S4: the "System notifications" setting; the switch shows only with
  /// [onSystemNotificationsChanged].
  final bool systemNotifications;
  final ValueChanged<bool>? onSystemNotificationsChanged;

  final EngineClient client;

  /// Called after a save or a reset, so the banner re-reads the engine's state.
  final VoidCallback? onChanged;
  final ValueChanged<DesktopView>? onViewChanged;

  /// Opens with the Model drawer open.
  final bool openAtModel;

  static const paneKey = Key('settings-pane');
  static const sheetKey = Key('settings-sheet');
  static const searchKey = Key('settings-search');
  static const clearKey = Key('settings-search-clear');
  static const backKey = Key('settings-back');
  static const categoryTitleKey = Key('settings-category-title');

  /// The drawers' ids: `app`, `model`, `connection`.
  static Key drawerKey(String id) => Key('settings-drawer-$id');
  static Key summaryKey(String id) => Key('settings-summary-$id');
  static Key pageKey(String id) => Key('settings-page-$id');

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

/// M63 C1: one drawer: its icon, title, one-line summary, the (i) at its page's top, and
/// what its page shows.
typedef _Category = ({
  String id,
  String title,
  IconData icon,
  String summary,
  HelpTopic? help,
  List<Widget> Function() page,
});

/// A model server's name on screen.
String serverWords(String server) => switch (server) {
  'openrouter' => 'OpenRouter',
  'custom' => 'Local or other server',
  'anthropic' => 'Anthropic',
  'openai' => 'OpenAI',
  _ => server,
};

class _SettingsScreenState extends State<SettingsScreen> {
  ModelSettings? _loaded;
  String? _notifyError;
  String? _loadError;
  bool _loadRefused = false;
  String _server = 'openrouter';
  final _baseUrl = TextEditingController();
  final _builder = TextEditingController();
  final _light = TextEditingController();
  bool _busy = false;
  String? _message;

  /// The search card whose Save or Back to .env said [_message]; null: a drawer's page.
  String? _messageAt;
  String? _testResult;
  String? _viewError;
  String? _darkError;
  final _query = TextEditingController();

  /// M63 C1: the open drawer's id; null shows the drawers.
  late String? _open = widget.openAtConnection && widget.onConnect != null && widget.connection != null
      ? 'connection'
      : widget.openAtModel
          ? 'model'
          : null;

  @override
  void initState() {
    super.initState();
    for (final c in [_baseUrl, _builder, _light, _query]) {
      c.addListener(_changed);
    }
    _load();
  }

  @override
  void dispose() {
    _baseUrl.dispose();
    _builder.dispose();
    _light.dispose();
    _query.dispose();
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  /// Opens a drawer's page (from the checklist in the pane too): the search is cleared.
  void _go(String? id) {
    _query.clear();
    setState(() => _open = id);
  }

  void _show(ModelSettings m) {
    _loaded = m;
    _server = m.server;
    _baseUrl.text = m.server == 'custom' ? m.baseUrl : '';
    _builder.text = m.builderModel;
    _light.text = m.lightModel;
  }

  Future<void> _load() async {
    setState(() {
      _loadError = null;
      _loadRefused = false;
      _message = null;
    });
    try {
      final m = await widget.client.modelSettings();
      if (!mounted) return;
      setState(() => _show(m));
    } on Object catch (e) {
      if (mounted) {
        setState(() {
          _loadError = settingsLoadErrorWords(e);
          _loadRefused = e is EngineRefused && e.statusCode == 422;
        });
      }
    }
  }

  bool get _dirty {
    final m = _loaded;
    if (m == null) return false;
    return _server != m.server ||
        _builder.text.trim() != m.builderModel ||
        _light.text.trim() != m.lightModel ||
        (_server == 'custom' && _baseUrl.text.trim() != m.baseUrl);
  }

  String get _baseUrlToSend {
    if (_server == 'custom') return _baseUrl.text.trim();
    final fixed = fixedUrls[_server];
    if (fixed != null) return fixed;
    final m = _loaded;
    if (m != null && m.server == _server) return m.baseUrl;
    return openRouterUrl;
  }

  /// OpenAI has no default model ids: both must be typed.
  bool get _modelsMissing =>
      _server == 'openai' && (_builder.text.trim().isEmpty || _light.text.trim().isEmpty);

  /// Choose a server. Back to the saved one: its saved values. Anthropic: its defaults.
  /// OpenAI: empty model fields.
  void _select(String kind) {
    if (kind == _server) return;
    setState(() {
      _server = kind;
      final m = _loaded;
      if (m != null && m.server == kind) {
        _builder.text = m.builderModel;
        _light.text = m.lightModel;
        if (kind == 'custom') _baseUrl.text = m.baseUrl;
      } else if (kind == 'anthropic') {
        _builder.text = anthropicBuilder;
        _light.text = anthropicLight;
      } else if (kind == 'openai') {
        _builder.clear();
        _light.clear();
      }
    });
  }

  Future<void> _change(
    Future<ModelSettings> Function() call,
    String done, {
    String Function(Object) errorWords = settingsErrorWords,
    String? at,
  }) async {
    setState(() {
      _busy = true;
      _message = null;
      _messageAt = at;
      _testResult = null;
    });
    try {
      final m = await call();
      if (!mounted) return;
      setState(() {
        _show(m);
        _message = done;
      });
      widget.onChanged?.call();
    } on Object catch (e) {
      if (mounted) setState(() => _message = errorWords(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save({String? at}) => _change(
    () => widget.client.saveModelSettings(
      server: _server,
      baseUrl: _baseUrlToSend,
      builderModel: _builder.text.trim(),
      lightModel: _light.text.trim(),
    ),
    'Saved. The next run uses these settings.',
    at: at,
  );

  Future<void> _reset({String? at}) => _change(
    widget.client.resetModelSettings,
    'Back to .env. The next run uses the values from .env.',
    errorWords: resetErrorWords,
    at: at,
  );

  /// "Back to .env" from the error state: on success, read the settings and /info again.
  Future<void> _resetFromError() async {
    setState(() {
      _busy = true;
      _message = null;
      _messageAt = null;
    });
    try {
      await widget.client.resetModelSettings();
      if (!mounted) return;
      await _load();
      if (!mounted) return;
      if (_loadError == null) {
        setState(() => _message = 'Back to .env. The next run uses the values from .env.');
      }
      widget.onChanged?.call();
    } on Object catch (e) {
      if (mounted) setState(() => _message = resetErrorWords(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _test() async {
    setState(() {
      _busy = true;
      _testResult = 'Testing…';
    });
    final text = await connectionTestWords(widget.client);
    if (mounted) {
      setState(() {
        _testResult = text;
        _busy = false;
      });
    }
  }

  void _changeView(bool full) {
    try {
      widget.onViewChanged?.call(full ? DesktopView.full : DesktopView.easy);
      if (_viewError != null) setState(() => _viewError = null);
    } on FileSystemException {
      setState(() => _viewError = 'Could not save the view. Try again.');
    }
  }

  String _keyWords(ModelSettings m) {
    final saved = m.server == _server && m.keyPresent;
    if (_server == 'anthropic' || _server == 'openai') {
      final name = keyNames[_server]!;
      return saved ? '$name set in .env' : missingKeyWords(name);
    }
    if (_server != 'openrouter' && _server != 'custom') {
      return saved ? 'Key found in .env' : 'No key found in .env';
    }
    if (_server == 'openrouter') {
      return m.server == 'openrouter' && m.keyPresent
          ? 'Key found in .env'
          : 'OPENROUTER_API_KEY missing in .env';
    }
    return m.server == 'custom' && m.keyPresent
        ? 'Key found in .env'
        : 'No key set — put FACTORY_MODEL_API_KEY in .env if your server needs one';
  }

  bool get _hasApp =>
      widget.onViewChanged != null || widget.onSystemNotificationsChanged != null || widget.onDarkModeChanged != null;

  ConnectionSettings? get _connection => widget.onConnect == null ? null : widget.connection;

  /// M63 C1: the drawers, in the order of the old page's sections.
  List<_Category> _categories(bool full) => [
    if (_hasApp)
      (
        id: 'app',
        title: 'This app',
        icon: Icons.desktop_windows_outlined,
        summary: [
          if (widget.onViewChanged != null) full ? 'Full view' : 'Easy view',
          if (widget.onSystemNotificationsChanged != null)
            'System notifications ${widget.systemNotifications ? 'on' : 'off'}',
          if (widget.onDarkModeChanged != null && widget.darkMode) 'Dark mode',
        ].join(' · '),
        help: HelpTopic.settingsApp,
        page: () => _appSettings(full),
      ),
    (
      id: 'model',
      title: 'Model',
      icon: Icons.smart_toy_outlined,
      summary: _modelSummary(),
      // Its sections keep their own (i).
      help: null,
      page: () => _model(context, full),
    ),
    if (_connection case final c?)
      (
        id: 'connection',
        title: 'Engine connection',
        icon: Icons.link,
        summary: '${c.baseUrl} · token from ${c.tokenSource}',
        help: HelpTopic.settingsConnection,
        page: () => [
          ConnectionSection(key: ValueKey(c), current: c, onConnect: widget.onConnect!, showHeading: false),
        ],
      ),
  ];

  String _modelSummary() {
    if (_loadError != null) return 'Could not read the model settings';
    final m = _loaded;
    if (m == null) return 'Reading…';
    return [
      m.mode == 'live' ? 'Live' : 'Scripted',
      serverWords(m.server),
      if (m.builderModel.isNotEmpty) m.builderModel,
    ].join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final full = ViewLevel.of(context) == DesktopView.full;
    final categories = _categories(full);
    final open = categories.where((c) => c.id == _open).firstOrNull;
    return FactoryScaffold(
      title: 'Settings',
      // M63 W1 (Jan): one window as Runs, the glass pane left and the white sheet right, its
      // top at the title bar's bottom.
      // M63 W2 (Jan): at most New idea's width, centred.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: NewIdeaScreen.maxWindowWidth),
            child: SizedBox.expand(
              child: GlassWindow(
                paneWidth: controlPanelWidth,
                paneKey: SettingsScreen.paneKey,
                sheetKey: SettingsScreen.sheetKey,
                pane: _pane(),
                sheet: _sheet(context, full, categories, open),
              ),
            ),
          ),
        ),
      ),
    );
  }

  /// M63 S1, T1: the search, then the setup's parts stacked, with the checklist's actions.
  Widget _pane() => SingleChildScrollView(
    padding: const EdgeInsets.all(24),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SearchField(_query),
        const PanelRule(),
        SetupChecklistView(
          client: widget.client,
          onGlass: true,
          onOpenModelSettings: () => _go('model'),
          onOpenConnection: _connection == null ? null : () => _go('connection'),
        ),
      ],
    ),
  );

  Widget _sheet(BuildContext context, bool full, List<_Category> categories, _Category? open) {
    final query = _query.text.trim();
    if (query.isNotEmpty) {
      return ListView(
        key: const Key('settings-results'),
        padding: const EdgeInsets.fromLTRB(32, 24, 32, 32),
        children: [SettingsSearchResults(query: query, entries: _entries(context, full))],
      );
    }
    if (open == null) {
      return ListView(
        key: const Key('settings-drawers'),
        padding: const EdgeInsets.fromLTRB(32, 24, 32, 32),
        children: [for (final c in categories) _drawer(c)],
      );
    }
    final style = DocumentStyle.of(context);
    return Column(
      key: SettingsScreen.pageKey(open.id),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 32, 0),
          child: Row(
            children: [
              IconButton(
                key: SettingsScreen.backKey,
                tooltip: 'Back to Settings',
                icon: const Icon(Icons.arrow_back),
                onPressed: () => _go(null),
              ),
              const SizedBox(width: 8),
              Flexible(
                child: Text(open.title, key: SettingsScreen.categoryTitleKey, style: style.heading.copyWith(fontSize: 22)),
              ),
              if (open.help case final help?) ...[const SizedBox(width: 4), HelpTip(help)],
            ],
          ),
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(64, 0, 32, 32),
            children: [
              Align(
                alignment: Alignment.topLeft,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: DocumentStyle.textSheet),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: open.page()),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// M63 C1: a drawer as a pearl row: its icon, its title, the summary on one line, a chevron.
  Widget _drawer(_Category c) => pearlRow(
    ListTile(
      key: SettingsScreen.drawerKey(c.id),
      contentPadding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
      leading: Container(
        width: 44,
        height: 44,
        decoration: BoxDecoration(color: SettingsSearchResults.tileOf(context), borderRadius: BorderRadius.circular(10)),
        child: Icon(c.icon, color: SheetPalette.of(context).ink ? PearlCard.textOf(context) : AppTheme.navy),
      ),
      title: Text(c.title),
      subtitle: Text(c.summary, key: SettingsScreen.summaryKey(c.id), maxLines: 1, overflow: TextOverflow.ellipsis),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => _go(c.id),
    ),
  );

  Widget _viewSwitch(bool full) => SwitchListTile(
    key: const Key('view-level'),
    contentPadding: EdgeInsets.zero,
    title: const Row(
      children: [
        Flexible(child: Text('Show everything (the full view)')),
        SizedBox(width: 4),
        HelpTip(HelpTopic.viewLevel, dense: true),
      ],
    ),
    subtitle: _viewError == null ? null : Text(_viewError!),
    value: full,
    onChanged: _changeView,
  );

  Widget _notificationsSwitch(ValueChanged<bool> changed) => SwitchListTile(
    key: const Key('system-notifications'),
    contentPadding: EdgeInsets.zero,
    title: const Row(
      children: [
        // M34: Flexible as the row above it; the rail's Production tab leaves less room.
        Flexible(child: Text('System notifications')),
        SizedBox(width: 4),
        HelpTip(HelpTopic.systemNotifications),
      ],
    ),
    subtitle: _notifyError == null ? null : Text(_notifyError!),
    value: widget.systemNotifications,
    onChanged: (on) {
      try {
        changed(on);
        if (_notifyError != null) setState(() => _notifyError = null);
      } on FileSystemException {
        setState(() => _notifyError = 'Could not save the setting. Try again.');
      }
    },
  );

  /// M64 D1: dark mode, applied at once by the app.
  Widget _darkSwitch(ValueChanged<bool> changed) => SwitchListTile(
    key: const Key('dark-mode'),
    contentPadding: EdgeInsets.zero,
    title: const Row(
      children: [
        Flexible(child: Text('Dark mode')),
        SizedBox(width: 4),
        HelpTip(HelpTopic.darkMode, dense: true),
      ],
    ),
    subtitle: _darkError == null ? null : Text(_darkError!),
    value: widget.darkMode,
    onChanged: (on) {
      try {
        changed(on);
        if (_darkError != null) setState(() => _darkError = null);
      } on FileSystemException {
        setState(() => _darkError = 'Could not save the setting. Try again.');
      }
    },
  );

  List<Widget> _appSettings(bool full) => [
    const SizedBox(height: 8),
    if (widget.onViewChanged != null) _viewSwitch(full),
    if (widget.onSystemNotificationsChanged case final changed?) _notificationsSwitch(changed),
    if (widget.onDarkModeChanged case final changed?) _darkSwitch(changed),
  ];

  Widget _serverChips() => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: [
      for (final (kind, label) in const [
        ('openrouter', 'OpenRouter'),
        ('custom', 'Local or other server (OpenAI-compatible)'),
        ('anthropic', 'Anthropic (your API key)'),
        ('openai', 'OpenAI (your API key)'),
      ])
        ChoiceChip(
          key: Key('server-$kind'),
          label: Text(label),
          selected: _server == kind,
          onSelected: _busy ? null : (_) => _select(kind),
        ),
    ],
  );

  Widget _baseUrlField() => TextField(
    key: const Key('base-url'),
    controller: _baseUrl,
    decoration: const InputDecoration(
      labelText: 'Base URL',
      hintText: ollamaUrl,
      helperText:
          'For Ollama on this computer: $ollamaUrl. For a server on your '
          'network: http://<IP>:<port>/v1.',
      helperMaxLines: 2,
    ),
  );

  Widget _builderField() => TextField(
    key: const Key('builder-model'),
    controller: _builder,
    decoration: const InputDecoration(
      labelText: 'Builder model',
      helperText: 'Writes the app.',
      suffixIcon: HelpTip(HelpTopic.builderModel),
    ),
  );

  Widget _lightField() => TextField(
    key: const Key('light-model'),
    controller: _light,
    decoration: const InputDecoration(
      labelText: 'Light model',
      helperText: 'Shapes the spec, reviews, learns rules.',
      suffixIcon: HelpTip(HelpTopic.lightModel),
    ),
  );

  Widget _testButton(bool canTest) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      OutlinedButton(
        key: const Key('test-connection'),
        onPressed: canTest ? _test : null,
        child: const Text('Test the connection'),
      ),
      const SizedBox(width: 4),
      const HelpTip(HelpTopic.testConnection, dense: true),
    ],
  );

  /// The model server's sections: the load error, the wait, or Mode, Model server and
  /// Model per stage.
  List<Widget> _model(BuildContext context, bool full) {
    final m = _loaded;
    if (_loadError != null) {
      return [
        const SizedBox(height: 16),
        Text(_loadError!, key: const Key('settings-load-error')),
        const SizedBox(height: 12),
        Wrap(
          spacing: 12,
          runSpacing: 12,
          children: [
            OutlinedButton(onPressed: _busy ? null : _load, child: const Text('Try again')),
            if (_loadRefused)
              OutlinedButton(
                key: const Key('reset-models'),
                onPressed: _busy ? null : _resetFromError,
                child: const Text('Back to .env'),
              ),
          ],
        ),
        if (_message != null) ...[
          const SizedBox(height: 16),
          Text(_message!, key: const Key('settings-message')),
        ],
      ];
    }
    if (m == null) {
      return const [
        SizedBox(height: DocumentStyle.section),
        Center(child: CircularProgressIndicator()),
      ];
    }
    final live = m.mode == 'live';
    final theme = Theme.of(context);
    final canTest = live && !_dirty && !_busy;
    return [
      if (full) ...[
        const DocumentHeading('Mode', key: Key('section-mode'), help: HelpTopic.settingsMode),
        Text(
          live ? 'Mode: live — model calls are made' : 'Mode: scripted — no model, no cost',
          key: const Key('settings-mode'),
        ),
        Text(
          'Restart the engine to change it (FACTORY_MODE in .env).',
          style: theme.textTheme.bodySmall,
        ),
      ],
      const DocumentHeading('Model server', help: HelpTopic.modelServer),
      const SizedBox(height: 4),
      _serverChips(),
      if (fixedUrls[_server] case final url?) ...[
        const SizedBox(height: 16),
        Text('Address: $url (fixed)', key: const Key('fixed-url')),
      ],
      if (_server == 'custom') ...[
        const SizedBox(height: 16),
        _baseUrlField(),
      ],
      const SizedBox(height: 16),
      _builderField(),
      const SizedBox(height: 12),
      _lightField(),
      // ADR-021 section 4: the image model that draws each phone app's icon
      ImageModelSection(client: widget.client),
      const SizedBox(height: 16),
      Text(
        m.fromSettingsFile
            ? 'These values are set here (they win over .env).'
            : 'These values come from .env (or the defaults).',
        key: const Key('settings-source'),
      ),
      if (localWords(m) case final words?) ...[
        const SizedBox(height: 4),
        Text(words, key: const Key('local-status')),
      ],
      const SizedBox(height: 4),
      Text(_keyWords(m), key: const Key('key-status')),
      const SizedBox(height: 24),
      Wrap(
        spacing: 12,
        runSpacing: 12,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          FilledButton(
            key: const Key('save-models'),
            onPressed: _busy || _modelsMissing ? null : _save,
            child: const Text('Save'),
          ),
          OutlinedButton(
            key: const Key('reset-models'),
            onPressed: _busy || !m.fromSettingsFile ? null : _reset,
            child: const Text('Back to .env'),
          ),
          // Jan, 12 December: the test's (i) on the same line, right of its button; the
          // two wrap together, never apart.
          _testButton(canTest),
        ],
      ),
      if (_modelsMissing)
        Text('OpenAI needs both model ids: type them above.', style: theme.textTheme.bodySmall),
      if (!live)
        Text('The test needs live mode.', style: theme.textTheme.bodySmall)
      else if (_dirty)
        Text('Save first: the test uses the saved settings.', style: theme.textTheme.bodySmall),
      if (_message != null) ...[
        const SizedBox(height: 16),
        Text(_message!, key: const Key('settings-message')),
      ],
      if (_testResult != null) ...[
        const SizedBox(height: 16),
        Text(_testResult!, key: const Key('test-result')),
      ],
      if (full) StageModelsSection(client: widget.client),
    ];
  }

  /// A search card's Save for the model server's values, and what it said.
  Widget _saveRow(String id) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const SizedBox(height: 12),
      Wrap(
        spacing: 12,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          FilledButton(
            key: Key('search-save-$id'),
            onPressed: _busy || _modelsMissing || !_dirty ? null : () => _save(at: id),
            child: const Text('Save'),
          ),
          if (_dirty) const Text('Not saved yet.'),
        ],
      ),
      if (_message != null && _messageAt == id) ...[
        const SizedBox(height: 8),
        Text(_message!, key: const Key('settings-message')),
      ],
    ],
  );

  /// M63 S1: every setting one level below the drawers, with its real control.
  List<SettingEntry> _entries(BuildContext context, bool full) {
    const app = 'This app', model = 'Model', engine = 'Engine connection';
    final m = _loaded;
    return [
      if (widget.onViewChanged != null)
        SettingEntry(
          id: 'view',
          category: app,
          name: 'Full view',
          description: 'Show everything: Runs, the trace, the mode and the model per stage; off is the easy view.',
          synonyms: const ['easy', 'everything', 'level', 'simple', 'show'],
          value: full ? 'full view on' : 'easy view',
          titled: true,
          build: (_) => _viewSwitch(full),
        ),
      if (widget.onSystemNotificationsChanged case final changed?)
        SettingEntry(
          id: 'notifications',
          category: app,
          name: 'System notifications',
          description: 'A desktop notification when something waits for you.',
          synonyms: const ['notify', 'popup', 'desktop', 'bell'],
          value: widget.systemNotifications ? 'on' : 'off',
          titled: true,
          build: (_) => _notificationsSwitch(changed),
        ),
      if (widget.onDarkModeChanged case final changed?)
        SettingEntry(
          id: 'dark',
          category: app,
          name: 'Dark mode',
          description: 'The white sheets and cards turn dark ink with light text.',
          synonyms: const ['night', 'black', 'theme', 'colour', 'color', 'ink'],
          value: widget.darkMode ? 'on' : 'off',
          titled: true,
          build: (_) => _darkSwitch(changed),
        ),
      if (m == null)
        SettingEntry(
          id: 'server',
          category: model,
          name: 'Model server',
          description: 'Where the models run.',
          synonyms: const ['provider', 'host', 'openrouter', 'anthropic', 'openai', 'llm', 'key', 'url'],
          value: _loadError ?? 'reading',
          build: (context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _model(context, full)),
        )
      else ...[
        if (full)
          SettingEntry(
            id: 'mode',
            category: model,
            name: 'Mode',
            description: 'Live makes model calls; scripted makes none. Set by FACTORY_MODE in .env; restart the engine to change it.',
            synonyms: const ['live', 'scripted', 'cost'],
            value: m.mode,
            build: (_) => Text(
              m.mode == 'live' ? 'Mode: live — model calls are made' : 'Mode: scripted — no model, no cost',
              key: const Key('settings-mode'),
            ),
          ),
        SettingEntry(
          id: 'server',
          category: model,
          name: 'Model server',
          description: 'Where the models run: OpenRouter, a local or other OpenAI-compatible server, '
              'or Anthropic or OpenAI with your own API key.',
          synonyms: const ['provider', 'host', 'openrouter', 'anthropic', 'openai'],
          value: serverWords(_server),
          build: (_) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _serverChips(),
              if (fixedUrls[_server] case final url?) ...[
                const SizedBox(height: 12),
                Text('Address: $url (fixed)', key: const Key('fixed-url')),
              ],
              _saveRow('server'),
            ],
          ),
        ),
        SettingEntry(
          id: 'address',
          category: model,
          name: 'Server address',
          description: 'The base URL of a local or other server, such as $ollamaUrl for Ollama on this computer.',
          synonyms: const ['ip', 'port', 'base'],
          value: _server == 'custom' ? _baseUrl.text : '',
          build: (_) => _server == 'custom'
              ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_baseUrlField(), _saveRow('address')])
              : const Text('Choose "Local or other server" under Model server to set one.'),
        ),
        SettingEntry(
          id: 'builder',
          category: model,
          name: 'Builder model',
          description: 'The model id that writes the app.',
          synonyms: const ['id', 'build', 'writes'],
          value: _builder.text,
          build: (_) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_builderField(), _saveRow('builder')]),
        ),
        SettingEntry(
          id: 'light',
          category: model,
          name: 'Light model',
          description: 'The model id that shapes the spec, reviews and learns rules.',
          synonyms: const ['id', 'shape', 'review', 'learn', 'cheap'],
          value: _light.text,
          build: (_) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_lightField(), _saveRow('light')]),
        ),
        SettingEntry(
          id: 'image',
          category: model,
          name: 'Image model',
          description: 'Draws the icon of every phone app; saved at once.',
          synonyms: const ['icon', 'picture', 'draw'],
          value: '',
          titled: true,
          build: (_) => ImageModelSection(client: widget.client),
        ),
        SettingEntry(
          id: 'key',
          category: model,
          name: 'Model server key',
          description: 'Kept in .env, never here: OPENROUTER_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY '
              'or FACTORY_MODEL_API_KEY.',
          synonyms: const ['secret', 'api', 'password', 'env'],
          value: m.keyPresent ? 'set' : 'not set',
          build: (_) => Text(_keyWords(m), key: const Key('key-status')),
        ),
        SettingEntry(
          id: 'source',
          category: model,
          name: 'Where the values come from',
          description: 'Values saved here win over .env; Back to .env removes them.',
          synonyms: const ['env', 'reset', 'defaults', 'file'],
          value: m.fromSettingsFile ? 'set here' : 'from .env',
          build: (_) => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                m.fromSettingsFile
                    ? 'These values are set here (they win over .env).'
                    : 'These values come from .env (or the defaults).',
                key: const Key('settings-source'),
              ),
              if (localWords(m) case final words?) Text(words, key: const Key('local-status')),
              const SizedBox(height: 12),
              OutlinedButton(
                key: const Key('reset-models'),
                onPressed: _busy || !m.fromSettingsFile ? null : () => _reset(at: 'source'),
                child: const Text('Back to .env'),
              ),
              if (_message != null && _messageAt == 'source') ...[
                const SizedBox(height: 8),
                Text(_message!, key: const Key('settings-message')),
              ],
            ],
          ),
        ),
        SettingEntry(
          id: 'test',
          category: model,
          name: 'Test the connection',
          description: 'One tiny call to the saved model server; live mode only.',
          synonyms: const ['check', 'ping', 'try'],
          value: '',
          build: (_) => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _testButton(m.mode == 'live' && !_dirty && !_busy),
              if (_testResult != null) ...[
                const SizedBox(height: 8),
                Text(_testResult!, key: const Key('test-result')),
              ],
            ],
          ),
        ),
        if (full)
          SettingEntry(
            id: 'stages',
            category: model,
            name: 'Model per stage',
            description: 'Cheap, balanced or best for shape, build, review and learn.',
            synonyms: const ['tier', 'cheap', 'balanced', 'best', 'stage', 'shape', 'build', 'review', 'learn'],
            value: '',
            build: (_) => StageModelsSection(client: widget.client, showHeading: false),
          ),
      ],
      if (_connection case final c?)
        SettingEntry(
          id: 'connection',
          category: engine,
          name: 'Engine address and token',
          description: 'Where this app finds the engine, and the token it answers to.',
          synonyms: const ['url', 'port', 'connect', 'api'],
          // Never the token itself: only where it came from.
          value: '${c.baseUrl} token from ${c.tokenSource}',
          build: (_) => ConnectionSection(key: ValueKey(c), current: c, onConnect: widget.onConnect!, showHeading: false),
        ),
    ];
  }
}

/// M63 S1: the search on the glass: light text, a search icon, and a clear button while
/// there is text. Copied from phone/lib/ui/settings_screen.dart (`_SearchField`), in the
/// desktop's glass colours.
class _SearchField extends StatelessWidget {
  const _SearchField(this.controller);

  final TextEditingController controller;

  static const _edge = OutlineInputBorder(
    borderRadius: BorderRadius.all(Radius.circular(24)),
    borderSide: BorderSide(color: Color(0x4DFFFFFF)),
  );

  @override
  Widget build(BuildContext context) => TextField(
    key: SettingsScreen.searchKey,
    controller: controller,
    autocorrect: false,
    enableSuggestions: false,
    cursorColor: GlassColors.text,
    style: DocumentStyle.of(context).body.copyWith(color: GlassColors.text),
    decoration: InputDecoration(
      isDense: true,
      hintText: 'Search settings',
      hintStyle: DocumentStyle.of(context).body.copyWith(color: GlassColors.faint),
      prefixIcon: const Icon(Icons.search, color: GlassColors.muted),
      suffixIcon: controller.text.isEmpty
          ? null
          : IconButton(
              key: SettingsScreen.clearKey,
              tooltip: 'Clear the search',
              icon: const Icon(Icons.close, color: GlassColors.muted),
              onPressed: controller.clear,
            ),
      filled: true,
      fillColor: const Color(0x1AFFFFFF),
      contentPadding: const EdgeInsets.symmetric(vertical: 12),
      border: _edge,
      enabledBorder: _edge,
      focusedBorder: _edge.copyWith(borderSide: const BorderSide(color: Color(0x99FFFFFF))),
    ),
  );
}

/// M26: the engine's address and token, as the former connection dialog had them: the
/// address (empty means the default), the token (hidden; "Now from" says where the current
/// one came from) and Connect, which hands the new settings to the app. A token left as it
/// was keeps its source.
class ConnectionSection extends StatefulWidget {
  const ConnectionSection({
    super.key,
    required this.current,
    required this.onConnect,
    this.headingKey,
    this.showHeading = true,
  });

  final ConnectionSettings current;
  final ValueChanged<ConnectionSettings> onConnect;
  final Key? headingKey;

  /// M63: off on a drawer's page and in a search card, which name it already.
  final bool showHeading;

  @override
  State<ConnectionSection> createState() => _ConnectionSectionState();
}

class _ConnectionSectionState extends State<ConnectionSection> {
  late final _url = TextEditingController(text: widget.current.baseUrl);
  late final _token = TextEditingController(text: widget.current.token);

  @override
  void dispose() {
    _url.dispose();
    _token.dispose();
    super.dispose();
  }

  void _connect() {
    final changed = _token.text != widget.current.token;
    widget.onConnect(
      ConnectionSettings(
        baseUrl: _url.text.trim().isEmpty ? defaultBaseUrl : _url.text.trim(),
        token: _token.text.trim(),
        tokenSource: changed ? 'the settings field' : widget.current.tokenSource,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      key: const Key('connection-section'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.showHeading)
          DocumentHeading(
            'Connection to the engine',
            key: widget.headingKey,
            help: HelpTopic.settingsConnection,
          )
        else
          const SizedBox(height: 8),
        TextField(
          key: const Key('connection-url'),
          controller: _url,
          decoration: const InputDecoration(labelText: 'Engine address'),
        ),
        const SizedBox(height: 12),
        TextField(
          key: const Key('connection-token'),
          controller: _token,
          obscureText: true,
          decoration: InputDecoration(
            labelText: 'Token',
            helperText: 'Now from: ${widget.current.tokenSource}',
          ),
        ),
        const SizedBox(height: 16),
        Align(
          alignment: Alignment.centerLeft,
          child: FilledButton(
            key: const Key('connection-connect'),
            onPressed: _connect,
            child: const Text('Connect'),
          ),
        ),
      ],
    );
  }
}

/// A stage's name on screen.
const stageLabels = {'shape': 'Shape', 'build': 'Build', 'review': 'Review', 'learn': 'Learn'};

/// A field the engine named in a refused model-per-stage setting, in plain words.
String stageFieldWords(String field) {
  final name = field.split('.').last;
  if (name == 'stage_models') return 'settings file';
  return stageLabels[name] ?? name;
}

/// What the section says when the engine refuses the model per stage.
String stageErrorWords(Object e, {required bool loading}) {
  if (e is TimeoutException) return 'No answer from the engine in time. Try again.';
  if (e is! EngineRefused) return '$e';
  if (e.statusCode != 422) return e.message;
  final names = e.fields.map(stageFieldWords).join(', ');
  final which = names.isEmpty ? '' : ': $names';
  return loading
      ? 'The model per stage saved in the engine is not valid$which. No run starts until '
            'it is fixed; Save writes a new one.'
      : 'The engine did not accept the model per stage$which.';
}

/// "cheap: claude-haiku · balanced: claude-haiku · best: claude-opus".
String tierModelsWords(Map<String, String> models) => [
  for (final t in tierNames)
    if (models[t] case final m?) '$t: $m',
].join(' · ');

/// "Model per stage" (ADR-018 section 3.5): one row per stage with cheap, balanced and
/// best, the model each means, and Save, which sends all four. Applies to runs started
/// after saving. Hidden when the engine has no such route.
class StageModelsSection extends StatefulWidget {
  const StageModelsSection({super.key, required this.client, this.showHeading = true});

  final EngineClient client;

  /// M63: off in a search card, which names it already.
  final bool showHeading;

  @override
  State<StageModelsSection> createState() => _StageModelsSectionState();
}

class _StageModelsSectionState extends State<StageModelsSection> {
  bool _loading = true;
  bool _missing = false;
  StageModels? _saved;
  Map<String, String> _tiers = {for (final s in stageNames) s: 'balanced'};
  bool _busy = false;
  String? _message;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final m = await widget.client.stageModels();
      if (!mounted) return;
      setState(() {
        _loading = false;
        _missing = m == null;
        if (m != null) _show(m);
      });
    } on Object catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _message = stageErrorWords(e, loading: true);
        });
      }
    }
  }

  void _show(StageModels m) {
    _saved = m;
    _tiers = {for (final s in stageNames) s: m.stages[s] ?? 'balanced'};
  }

  /// Unsaved changes; true when nothing valid was read (Save then writes a new file).
  bool get _dirty {
    final m = _saved;
    if (m == null) return true;
    return stageNames.any((s) => _tiers[s] != (m.stages[s] ?? 'balanced'));
  }

  Future<void> _save() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final m = await widget.client.putStageModels({for (final s in stageNames) s: _tiers[s]!});
      if (!mounted) return;
      setState(() {
        _show(m);
        _message = 'Saved. Runs started from now on use these models.';
      });
    } on Object catch (e) {
      if (mounted) setState(() => _message = stageErrorWords(e, loading: false));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _row(BuildContext context, String stage) {
    final small = Theme.of(context).textTheme.bodySmall;
    final models = _saved?.models[stage];
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(stageLabels[stage] ?? stage, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 4),
          SegmentedButton<String>(
            key: Key('tiers-$stage'),
            showSelectedIcon: false,
            segments: [
              for (final t in tierNames)
                ButtonSegment(
                  value: t,
                  label: Text(t, key: Key('tier-$stage-$t')),
                ),
            ],
            selected: {_tiers[stage]!},
            onSelectionChanged: _busy
                ? null
                : (picked) => setState(() => _tiers = {..._tiers, stage: picked.first}),
          ),
          if (models != null && models.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(tierModelsWords(models), key: Key('tier-models-$stage'), style: small),
          ],
          if (stage == 'build')
            Text(
              'Build applies to the built-in builder only; an outside builder uses its own '
              'model setup.',
              key: const Key('build-tier-note'),
              style: small,
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading || _missing) return const SizedBox.shrink();
    final theme = Theme.of(context);
    return Column(
      key: const Key('stage-models'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (widget.showHeading) const DocumentHeading('Model per stage', help: HelpTopic.stageModels),
        Text(
          'Cheap uses the light model, best the builder model, balanced what the stage '
          'uses by default.',
          style: theme.textTheme.bodySmall,
        ),
        const SizedBox(height: 12),
        for (final s in stageNames) _row(context, s),
        const Text('Applies to runs started after saving.', key: Key('stages-applies')),
        const SizedBox(height: 12),
        FilledButton(
          key: const Key('save-stages'),
          onPressed: _busy || !_dirty ? null : _save,
          child: const Text('Save'),
        ),
        if (_message != null) ...[
          const SizedBox(height: 12),
          Text(_message!, key: const Key('stages-message')),
        ],
      ],
    );
  }
}
