// Source: Idea to Repo, lib/new_idea/new_idea_screen.dart (commit f6dc56b). Changed for App Factory.
// A new idea, spoken or typed: the words go to the AI, which shapes them
// into an idea for the catalog and flags what important is still missing.
// The flags never block: → adds the idea as it stands. The mic runs Whisper
// on the phone; the text is shaped after a pause, as strict JSON. The same
// screen sends a fix or a feature for an idea's app.
// M50 (N1-N3): on navy, the shaped idea in a white card, the words in a
// glass composer with Shape, the silver mic and Send; listening, the
// composer grows to the top bar.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../github/github_api.dart';
import '../ideas/bug.dart';
import '../ideas/catalog.dart';
import '../ideas/idea.dart';
import '../speech/speech_input.dart';
import '../speech/speech_setup.dart';
import '../ui/kit.dart';
import 'cards.dart';
import 'composer.dart';
import 'dictation.dart';
import 'drafts.dart';
import 'idea_draft.dart';
import 'idea_refiner.dart';

export 'composer.dart' show RefineBug;

/// Refines [text]; [edits] are the fields set by hand (kept as they are).
typedef Refine = Future<IdeaDraft> Function(
  String text, {
  Map<String, String> edits,
});

/// Builds the screen: for a new idea, or (with [target] and [report]) a fix
/// or a feature for [target]'s app; [resume]: a new idea saved as a draft,
/// to go on with.
typedef NewIdeaBuilder = NewIdeaScreen Function(
  Future<void> Function() openSettings, {
  Idea? target,
  BugKind? report,
  SavedDraft? resume,
  bool listen,
});

/// What was sent or saved when the editor closed.
typedef NewIdeaResult = ({Idea? sent, bool savedDraft});

class NewIdeaScreen extends StatefulWidget {
  const NewIdeaScreen({
    super.key,
    required this.catalog,
    required this.refine,
    this.refineBug,
    this.target,
    this.report,
    this.speech,
    this.setup,
    this.openSettings,
    this.drafts,
    this.resume,
    this.missing,
    this.openIdea,
    this.listenAtOnce = false,
    this.refineDelay = const Duration(milliseconds: 1500),
  });

  final Catalog catalog;
  final Refine refine;

  /// For fixes and features; null: that is not offered.
  final RefineBug? refineBug;

  /// The idea whose app the fix or feature is for (with [report]).
  final Idea? target;

  /// A fix or a feature for [target]'s app. Null: a new idea.
  final BugKind? report;

  /// Null where there is no dictation (tests, desktop): typing only.
  final SpeechInput? speech;

  /// The mic permission and the speech model, shared with the start screen
  /// and Settings (a download started there shows here). Null: one of its
  /// own for [speech].
  final SpeechSetup? setup;
  final Future<void> Function()? openSettings;

  /// Where a new idea can be kept as a draft, on the phone; null: no drafts.
  final Drafts? drafts;

  /// The draft this screen goes on with.
  final SavedDraft? resume;

  /// What is still to be set before anything can be sent ("the ideas
  /// repository", …); empty when complete. Null: nothing is missing.
  final List<String> Function()? missing;

  /// Opens an overlapping idea's details (its id); null: the overlaps are
  /// listed without an Open button.
  final void Function(BuildContext context, String id)? openIdea;

  /// M50 D2: dictation starts as soon as the page is up (the details page's
  /// mic opens a fix or feature page this way).
  final bool listenAtOnce;

  /// How long after the last keystroke the text is refined.
  final Duration refineDelay;

  static const textKey = Composer.defaultTextKey;
  static const nameKey = Key('new-idea-name');
  static const pitchKey = Key('new-idea-pitch');
  static const saveKey = Composer.defaultSendKey;
  static const micKey = Composer.defaultMicKey;
  static const bugTitleKey = BugCard.titleKey;
  static const bugDescriptionKey = BugCard.descriptionKey;
  static const saveDraftKey = Key('new-idea-save-draft');
  static const shapeKey = Composer.defaultShapeKey;
  static const setUpLineKey = SetUpLine.lineKey;
  static const whiteCardKey = Key('new-idea-white-card');
  static const composerKey = Key('new-idea-composer');
  static const listeningKey = Composer.defaultListeningKey;
  static const hintKey = Key('new-idea-hint');
  static const folderKey = Key('new-idea-folder');
  static const missingKey = StillOpen.boxKey;
  static const summaryKey = Key('new-idea-summary');
  static Key overlapKey(String id) => Key('new-idea-overlap-$id');

  // ---- M50 measures (N1-N3), now the composer's (M55) ----
  static const micRadius = Composer.micRadius;
  static const sideRadius = Composer.sideRadius;
  static const fieldToRing = Composer.fieldToRing;
  static const fieldIdleHeight = Composer.fieldIdleHeight;
  static const wordsFontSize = Composer.wordsFontSize;
  static const listeningFontSize = Composer.listeningFontSize;
  static const summaryFontSize = 16.5;
  static const growDuration = ComposerLayout.growDuration;
  static const growCurve = ComposerLayout.growCurve;

  static const pageSide = 12.0;
  static const pageTop = 8.0;
  static const pageBottom = 12.0;
  static const cardGap = 12.0;
  static const composerSide = Composer.side;
  static const composerTop = Composer.top;
  static const composerBottom = Composer.bottom;

  /// The composer's height when not listening.
  static final composerIdleHeight = Composer.idleHeight();

  @override
  State<NewIdeaScreen> createState() => _NewIdeaScreenState();
}

class _NewIdeaScreenState extends State<NewIdeaScreen> {
  final _text = TextEditingController();
  final _name = TextEditingController();
  final _pitch = TextEditingController();

  IdeaDraft? _draft;

  /// The idea a fix or feature is for.
  late final Idea? _target = widget.target;

  /// A fix or feature (bug mode): its title is in [_name], its description in
  /// [_additionText].
  BugDraft? _bug;
  bool get _bugMode => widget.report != null && _target != null;
  bool get _feature => widget.report == BugKind.feature;
  final _additionText = TextEditingController();

  /// Shapes and sends the fix or feature (bug mode).
  late final BugReporter? _reporter = _bugMode
      ? BugReporter(
          catalog: widget.catalog,
          refineBug: widget.refineBug,
          target: _target!,
        )
      : null;

  /// Fields set by hand: kept through every refine.
  final _edits = <String, String>{};

  String _refinedText = '';
  bool _refining = false;
  String? _error;
  Timer? _refineTimer;
  String _seenText = '';
  bool _saving = false;

  // ---- the mic: tap to toggle, hold to talk (M55: [Dictation]) ----
  late final Dictation _dictation = Dictation(
    text: _text,
    setup: widget.setup,
    speech: widget.speech,
    onStarted: () => _refineTimer?.cancel(),
    // What was said is refined right away.
    onEnded: () => unawaited(_refine()),
  );

  /// Null without dictation.
  SpeechSetup? get _setup => _dictation.setup;

  /// The draft this idea is kept as, once saved (or resumed).
  late String? _draftId = widget.resume?.id;

  @override
  void initState() {
    super.initState();
    if (widget.resume case final d?) {
      _edits.addAll(d.edits);
      _name.text = d.name;
      _pitch.text = d.pitch;
      _text.text = d.words;
      // Refined again when the screen is up (the AI's flags were not kept).
      scheduleMicrotask(() {
        if (mounted) unawaited(_refine());
      });
    }
    _text.addListener(_textChanged);
    _dictation.addListener(_dictationChanged);
    final checked = _dictation.check();
    unawaited(checked);
    if (widget.listenAtOnce) {
      unawaited(() async {
        await checked;
        if (mounted) await _dictation.start();
      }());
    }
  }

  void _dictationChanged() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _refineTimer?.cancel();
    _dictation.removeListener(_dictationChanged);
    _dictation.dispose();
    _text.dispose();
    _name.dispose();
    _pitch.dispose();
    _additionText.dispose();
    super.dispose();
  }

  // ---- refining ------------------------------------------------------------

  void _textChanged() {
    if (_text.text == _seenText) return;
    _seenText = _text.text;
    setState(() {});
    // While dictating, it is refined once the dictation ends.
    if (!_dictation.idle) return;
    _refineTimer?.cancel();
    _refineTimer = Timer(widget.refineDelay, _refine);
  }

  /// Refines the text, unless that is already done. A result for text that
  /// has changed meanwhile is dropped (the next one is on its way).
  Future<void> _refine() async {
    _refineTimer?.cancel();
    final text = _text.text.trim();
    if (text.isEmpty || text == _refinedText) return;
    _refinedText = text;
    setState(() {
      _refining = true;
      _error = null;
    });
    try {
      if (_reporter case final reporter? when widget.refineBug != null) {
        final bug = await reporter.shape(
          text,
          kind: widget.report!,
          edits: _edits,
        );
        if (!mounted || _text.text.trim() != text) return;
        _showBug(bug);
        return;
      }
      final draft = await widget.refine(text, edits: Map.of(_edits));
      if (!mounted || _text.text.trim() != text) return;
      _show(draft);
    } on GitHubException catch (e) {
      if (mounted) setState(() => _error = e.message);
      _refinedText = '';
    } on RefineException catch (e) {
      if (mounted) setState(() => _error = e.message);
      _refinedText = ''; // try again next time
    } catch (e) {
      if (mounted) setState(() => _error = 'Something went wrong: $e');
      _refinedText = '';
    } finally {
      if (mounted) setState(() => _refining = false);
    }
  }

  void _showBug(BugDraft draft) {
    setState(() => _bug = draft);
    if (!_edits.containsKey('title')) _name.text = draft.title;
    if (!_edits.containsKey('description')) {
      _additionText.text = draft.description;
    }
  }

  void _show(IdeaDraft draft) {
    setState(() => _draft = draft);
    if (!_edits.containsKey('name')) _name.text = draft.name;
    if (!_edits.containsKey('pitch')) _pitch.text = draft.pitch;
  }

  void _edit(String field, String value) {
    _edits[field] = value;
    final d = _draft;
    if (d == null) return;
    setState(
      () => _draft = switch (field) {
        'name' => d.copyWith(name: value),
        'pitch' => d.copyWith(pitch: value),
        'folder' => d.copyWith(folder: value),
        _ => d,
      },
    );
  }

  /// What is still to be set before sending; empty when complete.
  List<String> get _missing => widget.missing?.call() ?? const [];

  /// Opens Settings; back here, the line and Send follow what was set.
  Future<void> _settings() async {
    await widget.openSettings?.call();
    if (mounted) setState(() {});
  }

  // ---- saving --------------------------------------------------------------

  bool get _canSave =>
      (_bugMode
          ? _bug != null && _name.text.trim().isNotEmpty
          : _draft != null && _name.text.trim().isNotEmpty) &&
      !_saving &&
      !_refining &&
      _dictation.idle &&
      !widget.catalog.busy &&
      _missing.isEmpty;

  Future<void> _save() async {
    // Words added since the last refine are refined first.
    if (_text.text.trim() != _refinedText) {
      await _refine();
      if (!mounted || _error != null) return;
      if (_bugMode ? _bug == null : _draft == null) return;
    }
    final target = _target;
    if (_bugMode) return _saveBug(target!);
    final draft = _draft!.copyWith(
      name: _name.text.trim(),
      pitch: _pitch.text.trim(),
    );
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final idea = await widget.catalog.add(draft, words: _text.text);
      if (_draftId case final id?) await widget.drafts?.remove(id);
      if (mounted) Navigator.pop(context, (sent: idea, savedDraft: false));
    } on GitHubException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _saveBug(Idea target) async {
    final bug = _bug!.copyWith(
      title: _name.text.trim(),
      description: _additionText.text.trim(),
    );
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await _reporter!.send(bug, words: _text.text, kind: widget.report!);
      if (mounted) Navigator.pop(context, (sent: target, savedDraft: false));
    } on GitHubException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// This screen keeps drafts (a new idea, not a fix or a feature).
  bool get _canDraftHere =>
      widget.drafts != null && _target == null && widget.report == null;

  /// A new idea can be kept as a draft (not a fix or a feature).
  bool get _canDraft =>
      widget.drafts != null &&
      _target == null &&
      widget.report == null &&
      _text.text.trim().isNotEmpty &&
      !_saving;

  /// Keeps the idea as a draft on the phone, then leaves.
  Future<void> _saveDraft() async {
    final id = _draftId ??= '${DateTime.now().millisecondsSinceEpoch}';
    await widget.drafts!.put(
      SavedDraft(
        id: id,
        words: _text.text,
        savedAt: DateTime.now(),
        name: _name.text.trim(),
        folder: _edits['folder'] ?? _draft?.folder,
        pitch: _pitch.text.trim(),
        edits: Map.of(_edits),
      ),
    );
    if (!mounted) return;
    Navigator.pop<NewIdeaResult>(context, (sent: null, savedDraft: true));
  }

  /// Leaving with words not added: asked first (a new idea can be kept as
  /// a draft instead).
  Future<bool> _mayLeave() async {
    if (_text.text.trim().isEmpty || _saving) return true;
    final draft = _canDraft;
    final leave = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(
          _bugMode
              ? 'Discard this ${_feature ? 'feature' : 'fix'}?'
              : 'Discard this idea?',
        ),
        content: Text(
          draft && _draftId != null
              ? 'Changes since the draft was saved are not kept.'
              : 'It has not been added to the ideas repo.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, 'keep'),
            child: const Text('Keep'),
          ),
          if (draft)
            TextButton(
              onPressed: () => Navigator.pop(context, 'draft'),
              child: const Text('Save draft'),
            ),
          TextButton(
            onPressed: () => Navigator.pop(context, 'discard'),
            child: const Text('Discard'),
          ),
        ],
      ),
    );
    if (leave == 'draft') {
      await _saveDraft();
      return false; // _saveDraft has left already
    }
    return leave == 'discard';
  }

  // ---- layout --------------------------------------------------------------

  @override
  Widget build(BuildContext context) {
    // Grown while the mic is on (and while the last words come in).
    final grown = _dictation.grown;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) return;
        final navigator = Navigator.of(context);
        if (await _mayLeave() && mounted) navigator.pop();
      },
      child: ListenableBuilder(
        listenable: widget.catalog,
        builder: (context, _) => NavyPage(
          appBar: AppBar(
            backgroundColor: navy,
            foregroundColor: OnNavy.text,
            surfaceTintColor: Colors.transparent,
            elevation: 0,
            scrolledUnderElevation: 0,
            title: Text(
              _bugMode
                  ? '${_feature ? 'Feature for' : 'Fix for'} ${_target!.title}'
                  : 'New idea',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            actions: [
              if (widget.drafts != null && !_bugMode)
                IconButton(
                  key: NewIdeaScreen.saveDraftKey,
                  tooltip: 'Save draft',
                  onPressed: _canDraft ? _saveDraft : null,
                  color: OnNavy.text,
                  disabledColor: OnNavy.faint,
                  icon: const Icon(Icons.bookmark_add_outlined),
                ),
            ],
            bottom: PreferredSize(
              preferredSize: const Size.fromHeight(4),
              child: _refining || _saving
                  ? const LinearProgressIndicator(minHeight: 4)
                  : const SizedBox(height: 4),
            ),
          ),
          // Above Android's navigation bar (the app is drawn edge to edge).
          child: SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(
                NewIdeaScreen.pageSide,
                NewIdeaScreen.pageTop,
                NewIdeaScreen.pageSide,
                NewIdeaScreen.pageBottom,
              ),
              child: ComposerLayout(
                grown: grown,
                gap: NewIdeaScreen.cardGap,
                composerIdleHeight: NewIdeaScreen.composerIdleHeight,
                white: _whiteCard(),
                composer: _composer(),
              ),
            ),
          ),
        ),
      ),
    );
  }

  /// The white card: the shaped idea (or the fix or feature), the set-up
  /// line and errors; before shaping, the hint.
  Widget _whiteCard() => Theme(
    data: _onWhiteTheme,
    child: WhiteCard(
      key: NewIdeaScreen.whiteCardKey,
      padding: EdgeInsets.zero,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
        children: [
          if (_missing case final missing when missing.isNotEmpty)
            SetUpLine(
              missing: missing,
              draft: _canDraftHere,
              onSettings: widget.openSettings == null ? null : _settings,
            ),
          if (_error case final error?)
            ErrorBanner(
              text: error,
              action:
                  error == RefineException.noKey && widget.openSettings != null
                  ? (
                      'Settings',
                      () async {
                        await widget.openSettings!();
                        if (!mounted) return;
                        setState(() => _error = null);
                        unawaited(_refine());
                      },
                    )
                  : null,
            ),
          if (_bugMode)
            BugCard(
              target: _target!,
              bug: _bug,
              feature: _feature,
              title: _name,
              description: _additionText,
              enabled: !_saving,
              onEdit: (field, value) {
                _edits[field] = value;
                setState(() {});
              },
            )
          else if (_draft case final draft?)
            _DraftCard(
              draft: draft,
              name: _name,
              pitch: _pitch,
              catalog: widget.catalog,
              enabled: !_saving,
              onEdit: _edit,
              onOpen: widget.openIdea == null
                  ? null
                  : (id) => widget.openIdea!(context, id),
            )
          else if (!_refining)
            Padding(
              key: NewIdeaScreen.hintKey,
              padding: const EdgeInsets.fromLTRB(8, 32, 8, 0),
              child: Text(
                _setup == null
                    ? 'Type the idea below, in your own words.'
                    : 'Hold the mic and say the idea, or tap it '
                          'to start and again to stop. Or type it '
                          'below.',
                textAlign: TextAlign.center,
                style: const TextStyle(
                  color: OnWhite.muted,
                  fontSize: 16,
                  height: 1.4,
                ),
              ),
            ),
        ],
      ),
    ),
  );

  /// The glass composer (M55: [Composer]).
  Widget _composer() => Composer(
    cardKey: NewIdeaScreen.composerKey,
    text: _text,
    dictation: _dictation,
    hint: _feature
        ? 'What to add, in your words'
        : widget.report != null
        ? 'What goes wrong, in your words'
        : 'The idea, in your words',
    shaping: _refining,
    onShape:
        _text.text.trim().isEmpty || _refining || _saving || !_dictation.idle
        ? null
        : _refine,
    sending: _saving,
    showSend: _missing.isEmpty,
    onSend: _canSave ? _save : null,
  );
}

/// The light theme of what sits on the white card (the app's theme is navy).
final _onWhiteTheme = ThemeData(
  colorScheme: ColorScheme.fromSeed(seedColor: navy, primary: navy),
);

/// A small grey caps label on the white card ("NAME", "PITCH").
class _Label extends StatelessWidget {
  const _Label(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Text(
    text.toUpperCase(),
    style: const TextStyle(
      color: OnWhite.faint,
      fontSize: 12,
      fontWeight: FontWeight.w600,
      letterSpacing: 0.6,
    ),
  );
}

/// The shaped idea: Name, folder, pitch, what is still open, overlaps and
/// the summary.
class _DraftCard extends StatelessWidget {
  const _DraftCard({
    required this.draft,
    required this.name,
    required this.pitch,
    required this.catalog,
    required this.enabled,
    required this.onEdit,
    this.onOpen,
  });

  final IdeaDraft draft;
  final TextEditingController name;
  final TextEditingController pitch;
  final Catalog catalog;
  final bool enabled;
  final void Function(String field, String value) onEdit;

  /// Opens an overlapping idea's details; null: no Open buttons.
  final void Function(String id)? onOpen;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Label('Name'),
        TextField(
          key: NewIdeaScreen.nameKey,
          controller: name,
          enabled: enabled,
          style: const TextStyle(
            color: OnWhite.ink,
            fontSize: 26,
            fontWeight: FontWeight.w600,
          ),
          textCapitalization: TextCapitalization.words,
          decoration: const InputDecoration(
            isDense: true,
            contentPadding: EdgeInsets.symmetric(vertical: 4),
            border: InputBorder.none,
          ),
          onChanged: (v) => onEdit('name', v),
        ),
        const SizedBox(height: 8),
        Switcher<String>(
          key: NewIdeaScreen.folderKey,
          onGlass: false,
          height: 34,
          segments: [for (final f in IdeaDraft.folders) (f, f)],
          selected: draft.folder,
          onChanged: enabled ? (f) => onEdit('folder', f) : null,
        ),
        const SizedBox(height: 14),
        PearlRow(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 6),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const _Label('Pitch'),
              TextField(
                key: NewIdeaScreen.pitchKey,
                controller: pitch,
                enabled: enabled,
                minLines: 1,
                maxLines: 4,
                style: const TextStyle(color: OnWhite.ink, fontSize: 16),
                decoration: const InputDecoration(
                  isDense: true,
                  contentPadding: EdgeInsets.symmetric(vertical: 6),
                  border: InputBorder.none,
                ),
                onChanged: (v) => onEdit('pitch', v),
              ),
            ],
          ),
        ),
        if (draft.missing.isNotEmpty) ...[
          const SizedBox(height: 12),
          StillOpen(items: draft.missing),
        ],
        for (final r in draft.related) ...[
          const SizedBox(height: 12),
          PearlRow(
            key: NewIdeaScreen.overlapKey(r.id),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const _Label('Overlaps with'),
                      const SizedBox(height: 4),
                      Text(
                        '${catalog.byId(r.id)?.title ?? r.id} · ${r.why}',
                        style: const TextStyle(
                          color: OnWhite.muted,
                          fontSize: 15,
                        ),
                      ),
                    ],
                  ),
                ),
                if (onOpen != null) ...[
                  const SizedBox(width: 8),
                  NavyButton(label: 'Open', onPressed: () => onOpen!(r.id)),
                ],
              ],
            ),
          ),
        ],
        const SizedBox(height: 16),
        const _Label('Summary'),
        const SizedBox(height: 6),
        Text(
          draft.summary,
          key: NewIdeaScreen.summaryKey,
          style: const TextStyle(
            color: OnWhite.ink,
            fontSize: NewIdeaScreen.summaryFontSize,
            height: 1.45,
          ),
        ),
        const SizedBox(height: 8),
      ],
    );
  }
}

/// Opens [NewIdeaScreen]. A null result means the editor closed without saving.
Future<NewIdeaResult?> openNewIdea(
  BuildContext context,
  NewIdeaScreen screen,
) => Navigator.push<NewIdeaResult>(
  context,
  MaterialPageRoute(builder: (_) => screen),
);
