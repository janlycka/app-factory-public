// Source: Idea to Repo, lib/ui/idea_screen.dart (commit f6dc56b). Changed for App Factory.
// M50 D1, D2: sketch 4, "voice first" (docs/milestones/M50/details.png).
// M55 D1, D2: the glass card is the new idea page's composer: dictation,
// Shape and Send happen on this page; no other page is opened.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../github/github_api.dart';
import '../ideas/bug.dart';
import '../ideas/catalog.dart';
import '../ideas/idea.dart';
import '../new_idea/cards.dart';
import '../new_idea/composer.dart';
import '../new_idea/dictation.dart';
import '../new_idea/idea_draft.dart';
import '../new_idea/idea_refiner.dart';
import '../new_idea/new_idea_screen.dart';
import '../settings/settings.dart';
import '../speech/speech_setup.dart';
import 'kit.dart';
import 'status_chip.dart';

/// One idea: what it is, and a fix or a feature to say for the app the
/// factory built from it.
class IdeaScreen extends StatefulWidget {
  const IdeaScreen({
    super.key,
    required this.id,
    required this.catalog,
    required this.settings,
    this.request,
    this.speech,
  });

  final String id;
  final Catalog catalog;
  final SettingsController settings;

  /// The fix or feature page's settings; null: not offered. M55: the page
  /// is no longer opened; it carries what the composer here needs (the AI
  /// that shapes, the speech set-up, what is still to be set).
  final NewIdeaScreen Function(
    Idea target, {
    required BugKind report,
    bool listen,
  })?
  request;

  /// The mic permission and the speech model; null: typing only.
  final SpeechSetup? speech;

  /// The mic while the switcher says Fix ([sendFixKey]) or Feature
  /// ([askFeatureKey]): the keys of the old buttons, kept for tests.
  static const sendFixKey = Key('send-fix');
  static const askFeatureKey = Key('ask-feature');

  static const backKey = Key('idea-back');
  static const repoKey = Key('idea-repo');
  static const titleKey = Key('idea-title');
  static const factsKey = Key('idea-facts');
  static const summaryKey = Key('idea-summary');
  static const noteKey = Key('idea-note');
  static const voiceCardKey = Key('idea-voice-card');
  static const switcherKey = Key('idea-kind-switcher');
  static const textKey = Key('idea-words');
  static const shapeKey = Key('idea-shape');
  static const sendKey = Key('idea-send');
  static const listeningKey = Key('idea-listening');
  static const sentKey = Key('idea-sent');
  static const shapedKey = Key('idea-shaped');

  /// A delivered idea's app icon, next to the title (M55 C2).
  static const iconKey = Key('idea-icon');

  /// The summary's size (M50 D1, as the New idea page's).
  static const summarySize = 16.5;

  /// The Fix / Feature switcher's height (M50 D2: "slightly taller").
  static const switcherHeight = 40.0;

  /// What the line over the mic says for each kind.
  static String prompt(BugKind kind) =>
      kind == BugKind.feature ? 'Say what to add' : 'Say what goes wrong';

  @override
  State<IdeaScreen> createState() => _IdeaScreenState();
}

/// `2026-12-03` → `03.12.26`, as the sketch writes dates; anything else as
/// it is.
String shortDate(String ymd) {
  final m = RegExp(r'^\d{2}(\d{2})-(\d{2})-(\d{2})').firstMatch(ymd);
  return m == null ? ymd : '${m[3]}.${m[2]}.${m[1]}';
}

class _IdeaScreenState extends State<IdeaScreen> {
  /// "Fix sent." after one was sent: shown in place, at the top of the
  /// white card (house style: no SnackBar).
  String? _sent;

  BugKind _kind = BugKind.bug;

  /// "Repo link copied" shows in the title for a moment (house style:
  /// messages in place, never SnackBars).
  bool _copied = false;
  Timer? _copiedTimer;

  // ---- the composer (M55 D1, D2) ----
  final _text = TextEditingController();
  final _title = TextEditingController();
  final _description = TextEditingController();

  /// Set up at the first build with the idea (null: no composer).
  NewIdeaScreen? _config;
  Dictation? _dictation;
  BugReporter? _reporter;

  /// The shaped fix or feature; its title is in [_title], its description
  /// in [_description].
  BugDraft? _bug;
  final _edits = <String, String>{};
  String _refinedText = '';
  String _seenText = '';
  bool _refining = false;
  bool _saving = false;
  String? _error;
  Timer? _refineTimer;

  @override
  void initState() {
    super.initState();
    _text.addListener(_textChanged);
  }

  @override
  void dispose() {
    _copiedTimer?.cancel();
    _refineTimer?.cancel();
    _dictation?.removeListener(_changed);
    _dictation?.dispose();
    _text.dispose();
    _title.dispose();
    _description.dispose();
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  /// The composer's parts, once there is an idea to send for.
  void _setUp(Idea idea) {
    if (_config != null) return;
    final config = widget.request!(idea, report: _kind);
    _config = config;
    _reporter = BugReporter(
      catalog: widget.catalog,
      refineBug: config.refineBug,
      target: idea,
    );
    final dictation = Dictation(
      text: _text,
      setup: widget.speech ?? config.setup,
      speech: config.speech,
      onStarted: () => _refineTimer?.cancel(),
      onEnded: () => unawaited(_refine()),
    );
    _dictation = dictation;
    dictation.addListener(_changed);
    // Not during this build: the check may notify at once.
    scheduleMicrotask(() {
      if (mounted) unawaited(dictation.check());
    });
  }

  List<String> get _missing => _config?.missing?.call() ?? const [];

  void _textChanged() {
    if (_text.text == _seenText) return;
    _seenText = _text.text;
    setState(() {});
    // While dictating, it is shaped once the dictation ends.
    if (!(_dictation?.idle ?? true)) return;
    _refineTimer?.cancel();
    final delay = _config?.refineDelay;
    if (delay != null && _text.text.trim().isNotEmpty) {
      _refineTimer = Timer(delay, _refine);
    }
  }

  /// Shapes the words as a fix or a feature (whichever the switcher says).
  /// A result for words that changed meanwhile is dropped.
  Future<void> _refine() async {
    _refineTimer?.cancel();
    final reporter = _reporter;
    final text = _text.text.trim();
    if (reporter == null || reporter.refineBug == null) return;
    if (text.isEmpty || text == _refinedText) return;
    _refinedText = text;
    final kind = _kind;
    setState(() {
      _refining = true;
      _error = null;
      _sent = null;
    });
    try {
      final bug = await reporter.shape(text, kind: kind, edits: _edits);
      if (!mounted || _text.text.trim() != text || _kind != kind) return;
      setState(() => _bug = bug);
      if (!_edits.containsKey('title')) _title.text = bug.title;
      if (!_edits.containsKey('description')) {
        _description.text = bug.description;
      }
    } on GitHubException catch (e) {
      if (mounted) setState(() => _error = e.message);
      _refinedText = '';
    } on RefineException catch (e) {
      if (mounted) setState(() => _error = e.message);
      _refinedText = '';
    } catch (e) {
      if (mounted) setState(() => _error = 'Something went wrong: $e');
      _refinedText = '';
    } finally {
      if (mounted) setState(() => _refining = false);
    }
  }

  bool get _canSend =>
      _bug != null &&
      _title.text.trim().isNotEmpty &&
      !_saving &&
      !_refining &&
      (_dictation?.idle ?? true) &&
      !widget.catalog.busy &&
      _missing.isEmpty;

  /// Sends the fix or feature from here: one commit; then its line and its
  /// row in "Fixes and features", and the composer empty again.
  Future<void> _send() async {
    // Words added since the last shaping are shaped first.
    if (_text.text.trim() != _refinedText) {
      await _refine();
      if (!mounted || _error != null || _bug == null) return;
    }
    final kind = _kind;
    final bug = _bug!.copyWith(
      title: _title.text.trim(),
      description: _description.text.trim(),
    );
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await _reporter!.send(bug, words: _text.text, kind: kind);
      if (!mounted) return;
      _reset();
      setState(
        () => _sent = kind == BugKind.feature ? 'Feature sent.' : 'Fix sent.',
      );
    } on GitHubException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Forgets the shaped fix or feature (the words: only with [words]).
  void _reset({bool words = true}) {
    _refineTimer?.cancel();
    _bug = null;
    _edits.clear();
    _refinedText = '';
    _title.clear();
    _description.clear();
    if (words) _text.clear();
  }

  // The phone app has no URL opener (no link-opening package in the stack): the repo
  // icon copies the link and says so in the title for two seconds.
  Future<void> _copyRepo(String url) async {
    await Clipboard.setData(ClipboardData(text: url));
    if (!mounted) return;
    _copiedTimer?.cancel();
    setState(() => _copied = true);
    _copiedTimer = Timer(const Duration(seconds: 2), () {
      if (mounted) setState(() => _copied = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.catalog,
      builder: (context, _) {
        final idea = widget.catalog.byId(widget.id);
        if (idea == null) {
          return NavyPage(
            child: SafeArea(
              child: Column(
                children: [
                  _bar(context, null),
                  const Expanded(
                    child: Center(
                      child: Text(
                        'This idea is no longer in ideas.db.',
                        style: TextStyle(color: OnNavy.text),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        }
        final busyHere = widget.catalog.busyId == idea.id;
        final voice =
            widget.request != null && idea.status != IdeaStatus.merged;
        if (voice) _setUp(idea);
        final white = WhiteCard(
          padding: EdgeInsets.zero,
          child: _details(context, idea, busyHere, voice),
        );
        return NavyPage(
          child: SafeArea(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _bar(context, idea),
                SizedBox(
                  height: 4,
                  child: busyHere
                      ? const LinearProgressIndicator(minHeight: 4)
                      : null,
                ),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                    child: voice
                        ? ComposerLayout(
                            grown: _dictation!.grown,
                            composerIdleHeight: Composer.idleHeight(
                              headerHeight: IdeaScreen.switcherHeight,
                            ),
                            white: white,
                            composer: _composer(),
                          )
                        : white,
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _bar(BuildContext context, Idea? idea) {
    final repo = idea?.repoUrl;
    final icon = idea == null ? null : widget.catalog.iconOf(idea);
    return SizedBox(
      height: 64,
      child: Row(
        children: [
          const SizedBox(width: 4),
          IconButton(
            key: IdeaScreen.backKey,
            tooltip: 'Back',
            color: OnNavy.text,
            icon: const Icon(Icons.arrow_back),
            onPressed: () => Navigator.maybePop(context),
          ),
          const SizedBox(width: 4),
          if (icon case final png?) ...[
            AppIconTile(key: IdeaScreen.iconKey, png: png, size: 36),
            const SizedBox(width: 10),
          ],
          Expanded(
            child: Text(
              _copied ? 'Repo link copied' : (idea?.title ?? ''),
              key: IdeaScreen.titleKey,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: OnNavy.text,
                fontSize: 22,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          if (repo != null)
            IconButton(
              key: IdeaScreen.repoKey,
              tooltip: 'Copy the repo link',
              color: OnNavy.text,
              icon: const Icon(Icons.open_in_new),
              onPressed: () => _copyRepo(repo),
            ),
          const SizedBox(width: 8),
        ],
      ),
    );
  }

  Widget _details(BuildContext context, Idea idea, bool busyHere, bool voice) {
    const muted = TextStyle(color: OnWhite.muted, fontSize: 14);
    Widget fact(String s) => Text(s, maxLines: 1, style: muted);
    final bugs = widget.catalog.bugsOf(idea);
    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 16, 18, 20),
      children: [
        if (voice) ..._sending(idea),
        // "Space around" (M50 D1): equal space around each part, half at the
        // ends, so a long date is never cut while the id is short.
        // At least the card's width (so space around has room); shrunk to
        // fit when the parts are wider than a narrow phone.
        LayoutBuilder(
          key: IdeaScreen.factsKey,
          builder: (context, c) => FittedBox(
            fit: BoxFit.scaleDown,
            child: ConstrainedBox(
              constraints: BoxConstraints(minWidth: c.maxWidth),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceAround,
                children: [
                  StatusChip(status: idea.status),
                  fact(idea.label),
                  fact(idea.folder),
                  fact('logged ${shortDate(idea.loggedOn)}'),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 18),
        const Text(
          'SUMMARY',
          style: TextStyle(
            color: OnWhite.muted,
            fontSize: 12,
            fontWeight: FontWeight.w600,
            letterSpacing: 0.6,
          ),
        ),
        const SizedBox(height: 4),
        SelectableText(
          idea.summary,
          key: IdeaScreen.summaryKey,
          style: const TextStyle(
            color: OnWhite.ink,
            fontSize: IdeaScreen.summarySize,
            height: 1.45,
          ),
        ),
        if (idea.note?.trim().isNotEmpty ?? false) ...[
          const SizedBox(height: 12),
          Container(
            key: IdeaScreen.noteKey,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            decoration: BoxDecoration(
              color: const Color(0xFFE6E9EF),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Text(
              idea.note!,
              style: const TextStyle(
                color: OnWhite.muted,
                fontStyle: FontStyle.italic,
                fontSize: 14,
              ),
            ),
          ),
        ],
        if (busyHere) ...[
          const SizedBox(height: 16),
          Text(
            widget.catalog.busyStep ?? '',
            textAlign: TextAlign.center,
            style: muted,
          ),
        ],
        if (bugs.isNotEmpty) ...[
          const SizedBox(height: 20),
          Row(
            children: [
              const Expanded(
                child: Text(
                  'Fixes and features',
                  style: TextStyle(
                    color: OnWhite.ink,
                    fontSize: 18,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              Text('${bugs.length} sent', style: muted),
            ],
          ),
          const SizedBox(height: 8),
          for (final b in bugs)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: _BugRow(bug: b),
            ),
        ],
      ],
    );
  }

  /// Over the details, what the composer has to say: the set-up line, an
  /// error, the shaped fix or feature, "Fix sent.".
  List<Widget> _sending(Idea idea) => [
    if (_missing case final missing when missing.isNotEmpty)
      SetUpLine(
        missing: missing,
        draft: false,
        onSettings: _config?.openSettings == null
            ? null
            : () async {
                await _config!.openSettings!();
                if (mounted) setState(() {});
              },
      ),
    if (_error case final error?) ErrorBanner(text: error),
    if (_bug != null)
      Padding(
        key: IdeaScreen.shapedKey,
        padding: const EdgeInsets.only(bottom: 16),
        child: Theme(
          data: _onWhiteTheme,
          child: BugCard(
            target: idea,
            bug: _bug,
            feature: _kind == BugKind.feature,
            showTarget: false,
            title: _title,
            description: _description,
            enabled: !_saving,
            onEdit: (field, value) {
              _edits[field] = value;
              setState(() {});
            },
          ),
        ),
      ),
    if (_sent case final sent?)
      Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Text(
          sent,
          key: IdeaScreen.sentKey,
          textAlign: TextAlign.center,
          style: const TextStyle(color: OnWhite.ink, fontSize: 15),
        ),
      ),
  ];

  /// The glass composer of the new idea page, with the Fix / Feature
  /// switcher over the words (M55 D1, D2).
  Widget _composer() {
    final dictation = _dictation!;
    final idle = dictation.idle;
    return Composer(
      cardKey: IdeaScreen.voiceCardKey,
      text: _text,
      dictation: dictation,
      hint: IdeaScreen.prompt(_kind),
      micKey: _kind == BugKind.feature
          ? IdeaScreen.askFeatureKey
          : IdeaScreen.sendFixKey,
      textKey: IdeaScreen.textKey,
      shapeKey: IdeaScreen.shapeKey,
      sendKey: IdeaScreen.sendKey,
      listeningKey: IdeaScreen.listeningKey,
      header: Switcher<BugKind>(
        key: IdeaScreen.switcherKey,
        height: IdeaScreen.switcherHeight,
        segments: const [(BugKind.bug, 'Fix'), (BugKind.feature, 'Feature')],
        selected: _kind,
        onChanged: idle && !_saving
            ? (k) => setState(() {
                if (k == _kind) return;
                _kind = k;
                _sent = null;
                _error = null;
                // Shaped again for the new kind; the words stay.
                _reset(words: false);
              })
            : null,
      ),
      shaping: _refining,
      onShape:
          _text.text.trim().isEmpty ||
              _refining ||
              _saving ||
              !idle ||
              _reporter?.refineBug == null
          ? null
          : _refine,
      sending: _saving,
      showSend: _missing.isEmpty,
      onSend: _canSend ? _send : null,
    );
  }
}

/// The light theme of what sits on the white card (the app's theme is navy).
final _onWhiteTheme = ThemeData(
  colorScheme: ColorScheme.fromSeed(seedColor: navy, primary: navy),
);

/// One fix or feature: an icon tile, the title, "● Sent · date".
class _BugRow extends StatelessWidget {
  const _BugRow({required this.bug});

  final Bug bug;

  static const dot = Color(0xFF3B6FE0);

  @override
  Widget build(BuildContext context) {
    return PearlRow(
      key: ValueKey('bug-${bug.id}'),
      child: Row(
        children: [
          Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: const Color(0xFFE3E7EF),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Icon(
              bug.kind == BugKind.feature
                  ? Icons.add_task
                  : Icons.bug_report_outlined,
              color: OnWhite.ink,
              size: 22,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  bug.title,
                  style: const TextStyle(color: OnWhite.ink, fontSize: 16),
                ),
                const SizedBox(height: 2),
                Row(
                  children: [
                    Container(
                      width: 8,
                      height: 8,
                      decoration: const BoxDecoration(
                        color: dot,
                        shape: BoxShape.circle,
                      ),
                    ),
                    const SizedBox(width: 6),
                    // The phone cannot see what the factory did with it:
                    // "Sent", whatever its status (ADR-020).
                    Text(
                      '${bug.status.label} · ${shortDate(bug.reportedOn)}',
                      style: const TextStyle(
                        color: OnWhite.muted,
                        fontSize: 14,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
