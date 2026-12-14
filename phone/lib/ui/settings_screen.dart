// Source: Idea to Repo, lib/ui/settings_screen.dart (commit f6dc56b). Changed for App Factory.
// M50 S1–S3: one glass card on top (back, "Settings", the search, the
// three marks Repo / AI / Voice), and a white card below with a row per
// category, or, while searching, every matching setting as its own card.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../settings/first_start_screen.dart';
import '../settings/settings.dart';
import '../speech/speech_setup.dart';
import 'kit.dart';
import 'settings_pages.dart';
import 'settings_search.dart';

/// A summary of each part of Settings, with a page for its controls, and a
/// search over the settings inside them.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    required this.settings,
    this.speech,
    this.tools,
  });

  final SettingsController settings;

  /// The speech model, to download, save to a file or open from one; null:
  /// no dictation.
  final SpeechSetup? speech;

  /// Check and Test connection; null: not offered.
  final SetupTools? tools;

  static const languageKey = DictationSettingsPage.languageKey;
  static const searchKey = Key('settings-search');
  static const clearKey = Key('settings-search-clear');
  static const marksKey = Key('settings-marks');

  /// The categories' ids: `repo`, `ai`, `voice`.
  static Key markKey(String id) => Key('settings-mark-$id');
  static Key categoryKey(String id) => Key('settings-category-$id');
  static Key summaryKey(String id) => Key('settings-summary-$id');
  static Key changeKey(String id) => Key('settings-change-$id');

  /// A tick, or an amber "!".
  static const ready = Color(0xFF3DD68C);
  static const notReady = Color(0xFFF2B33D);

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

/// One category: its mark, its row and its page.
typedef _Category = ({
  String id,
  String mark,
  String title,
  IconData icon,
  bool ok,
  String summary,
  Widget Function() page,
});

class _SettingsScreenState extends State<SettingsScreen> {
  final _query = TextEditingController();

  @override
  void initState() {
    super.initState();
    _checkSpeech();
  }

  @override
  void didUpdateWidget(SettingsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.speech != widget.speech) _checkSpeech();
  }

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  void _checkSpeech() {
    final speech = widget.speech;
    if (speech != null && speech.ready == null && !speech.busy) {
      unawaited(speech.check());
    }
  }

  List<_Category> _categories(AppSettings saved) => [
    (
      id: 'repo',
      mark: 'Repo',
      title: SettingsTitles.repository,
      icon: Icons.folder_outlined,
      ok: repoStepDone(saved) && tokenStepDone(saved),
      summary: saved.ideasName.isEmpty ? 'Not set' : saved.ideasName,
      page: () => RepositorySettingsPage(
        settings: widget.settings,
        tools: widget.tools,
      ),
    ),
    (
      id: 'ai',
      mark: 'AI',
      title: SettingsTitles.ai,
      icon: Icons.smart_toy_outlined,
      ok: modelStepDone(saved),
      summary: _aiSummary(saved),
      page: () =>
          AiSettingsPage(settings: widget.settings, tools: widget.tools),
    ),
    (
      id: 'voice',
      mark: 'Voice',
      title: SettingsTitles.voice,
      icon: Icons.mic_none,
      // The language always has a value; the model must be on the phone.
      ok: widget.speech == null || widget.speech!.ready == true,
      summary: _voiceSummary(saved),
      page: () => DictationSettingsPage(
        settings: widget.settings,
        speech: widget.speech,
      ),
    ),
  ];

  void _open(Widget Function() page) => unawaited(
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => page())),
  );

  @override
  Widget build(BuildContext context) => NavyPage(
    appBar: navyBar(title: 'Settings'),
    child: SafeArea(
      bottom: false,
      child: ListenableBuilder(
        listenable: Listenable.merge([widget.settings, ?widget.speech, _query]),
        builder: (context, _) {
          final categories = _categories(widget.settings.value);
          final query = _query.text.trim();
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 0),
                child: GlassCard(
                  padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Padding(
                        padding: EdgeInsets.zero,
                        child: _SearchField(_query),
                      ),
                      const SizedBox(height: 14),
                      Padding(
                        padding: EdgeInsets.zero,
                        child: Row(
                          key: SettingsScreen.marksKey,
                          children: [
                            for (final c in categories)
                              Expanded(
                                child: Center(child: _Mark(c.id, c.mark, c.ok)),
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  child: WhiteCard(
                    padding: EdgeInsets.zero,
                    child: onWhite(
                      ListView(
                        padding: const EdgeInsets.all(12),
                        children: [
                          if (query.isEmpty)
                            for (final (i, c) in categories.indexed) ...[
                              if (i > 0) const SizedBox(height: 10),
                              _CategoryRow(c, onOpen: () => _open(c.page)),
                            ]
                          else
                            SettingsSearchResults(
                              query: query,
                              deps: SettingsDeps(
                                settings: widget.settings,
                                speech: widget.speech,
                                tools: widget.tools,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    ),
  );

  static String _aiSummary(AppSettings saved) {
    final own = saved.server == ModelServerKind.own;
    final model = saved.model.trim();
    final missing = [
      if (model.isEmpty) 'no model',
      if (!own && saved.modelKey.trim().isEmpty) 'no key',
      if (own && saved.serverUrl.trim().isEmpty) 'no address',
    ];
    return [
      own ? 'Own server' : 'OpenRouter',
      if (missing.isEmpty) 'ready' else ...missing,
      if (model.isNotEmpty) model,
    ].join(' · ');
  }

  String _voiceSummary(AppSettings saved) {
    final language =
        AppSettings.dictationLanguages[saved.dictationLanguage] ??
        saved.dictationLanguage;
    final speech = widget.speech;
    if (speech == null) return language;
    final model = switch (speech.ready) {
      true => 'Model on the phone',
      _ when speech.downloading => 'Downloading model…',
      false => 'Model not downloaded',
      null => 'Checking for the model…',
    };
    return '$language · $model';
  }
}

/// The search on glass: white text, a search icon, and a clear button
/// while there is text.
class _SearchField extends StatelessWidget {
  const _SearchField(this.controller);

  final TextEditingController controller;

  static const _edge = OutlineInputBorder(
    borderRadius: BorderRadius.all(Radius.circular(28)),
    borderSide: BorderSide(color: Color(0x4DFFFFFF)),
  );

  @override
  Widget build(BuildContext context) => TextField(
    key: SettingsScreen.searchKey,
    controller: controller,
    autocorrect: false,
    enableSuggestions: false,
    enableIMEPersonalizedLearning: false,
    textInputAction: TextInputAction.search,
    cursorColor: OnNavy.text,
    style: const TextStyle(color: OnNavy.text, fontSize: 17),
    decoration: InputDecoration(
      hintText: 'Search settings',
      hintStyle: const TextStyle(color: OnNavy.faint, fontSize: 17),
      prefixIcon: const Icon(Icons.search, color: OnNavy.muted),
      suffixIcon: controller.text.isEmpty
          ? null
          : IconButton(
              key: SettingsScreen.clearKey,
              tooltip: 'Clear search',
              icon: const Icon(Icons.close, color: OnNavy.muted),
              onPressed: controller.clear,
            ),
      filled: true,
      fillColor: const Color(0x1AFFFFFF),
      contentPadding: const EdgeInsets.symmetric(vertical: 12),
      border: _edge,
      enabledBorder: _edge,
      focusedBorder: _edge.copyWith(
        borderSide: const BorderSide(color: Color(0x99FFFFFF)),
      ),
    ),
  );
}

/// A green tick, or an amber "!", and the part's short name.
class _Mark extends StatelessWidget {
  const _Mark(this.id, this.label, this.ok);

  final String id;
  final String label;
  final bool ok;

  @override
  Widget build(BuildContext context) => Row(
    key: SettingsScreen.markKey(id),
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(
        ok ? Icons.check_circle : Icons.error,
        size: 22,
        color: ok ? SettingsScreen.ready : SettingsScreen.notReady,
        semanticLabel: ok ? 'set up' : 'not set up',
      ),
      const SizedBox(width: 6),
      Flexible(
        child: Text(
          label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(color: OnNavy.text, fontSize: 16),
        ),
      ),
    ],
  );
}

class _CategoryRow extends StatelessWidget {
  const _CategoryRow(this.category, {required this.onOpen});

  final _Category category;
  final VoidCallback onOpen;

  static const tile = Color(0xFFE6EAF2);
  static const greenDot = Color(0xFF22A559);
  static const amberDot = Color(0xFFE09A1A);

  @override
  Widget build(BuildContext context) {
    final c = category;
    return PearlRow(
      key: SettingsScreen.categoryKey(c.id),
      onTap: onOpen,
      child: Row(
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: tile,
              borderRadius: BorderRadius.circular(10),
            ),
            child: Icon(c.icon, color: navy),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  c.title,
                  style: const TextStyle(
                    color: OnWhite.ink,
                    fontSize: 17,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 4),
                Row(
                  children: [
                    Container(
                      width: 8,
                      height: 8,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: c.ok ? greenDot : amberDot,
                      ),
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        c.summary,
                        key: SettingsScreen.summaryKey(c.id),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: OnWhite.muted,
                          fontSize: 14,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          NavyButton(
            key: SettingsScreen.changeKey(c.id),
            label: 'Change',
            onPressed: onOpen,
          ),
        ],
      ),
    );
  }
}
