// M23 S5 (docs/milestones/M23.criteria.md): the one "New idea" page. The rail's New idea
// tab shows it.
// M53 (docs/milestones/M53.criteria.md, Jan, 13 December): as the phone's New idea, in
// Runs' window (M48): a glass pane on the left, a white sheet on the right, right under
// the title bar, at most maxWindowWidth wide and centred. W1, P1: the pane holds the title,
// the Raw / Brief switcher, the help and the messages, and at its bottom one row as on the
// phone: Shape, the silver mic, Send. R1: Raw is a plain document editor of the idea's
// words, its side margins equal to its top margin. B1: Shape starts the run with
// the words (`POST /runs`) and switches to Brief, which says "Shaping…" until the run's
// spec is there, then shows it as the phone's shaped idea (name, pitch, still open,
// overlaps, summary), each editable in place. B2: Send answers the run's approve-spec
// step with the edited spec (the approve screen's answer, approve_spec.dart's
// specApproval) and opens the run. M1: the mic dictates on this computer (the phone's
// Whisper, lib/speech/); while it listens a blue field covers the sheet and the words
// appear there; when it stops they land in Raw at the cursor.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import '../speech/speech_input.dart';
import '../speech/speech_setup.dart';
import 'apps_screen.dart' show controlPanelWidth;
import 'approve_spec.dart' show approveBlocked, firstBuilder, firstLayout, pickedBuilder, specApproval;
import 'composer_kit.dart';
import 'paragraph_text.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'ribbon.dart';
import 'routes.dart';
import 'run_view.dart';

/// Raw: the idea's words; Brief: the spec the run's Shape stage wrote.
enum IdeaMode { raw, brief }

class NewIdeaScreen extends StatefulWidget {
  const NewIdeaScreen({
    super.key,
    required this.client,
    this.speech,
    this.setup,
    this.pollEvery = const Duration(seconds: 2),
  });

  final EngineClient client;

  /// Dictation on this computer; null: no mic (an app without it).
  final SpeechInput? speech;

  /// M59: the app's speech setup, kept by the shell so a model download goes on while you move
  /// around the app. Given, it is used instead of [speech] and not disposed here.
  final SpeechSetup? setup;

  /// How often a shaping run is asked for its spec, besides its events.
  final Duration pollEvery;

  // ---- keys ----
  static const paneKey = Key('new-idea-pane');
  static const sheetKey = Key('page-sheet');
  static const wordsKey = Key('idea-text');
  static const micKey = Key('new-idea-mic');

  /// M59: the buttons' shortcuts.
  static const micShortcut = SingleActivator(LogicalKeyboardKey.keyM, control: true);
  static const shapeShortcut = SingleActivator(LogicalKeyboardKey.enter, control: true);
  static const sendShortcut = SingleActivator(LogicalKeyboardKey.enter, control: true, shift: true);
  static const shapeKey = Key('new-idea-shape');
  static const sendKey = Key('new-idea-send');
  static const messageKey = Key('new-idea-message');
  static const listeningKey = Key('new-idea-listening');
  static const listeningLineKey = Key('new-idea-listening-line');
  static const liveKey = Key('new-idea-live');
  static const shapingKey = Key('brief-shaping');
  static const briefEmptyKey = Key('brief-empty');
  static const nameKey = Key('brief-name');
  static const pitchKey = Key('brief-pitch');
  static const stillOpenKey = Key('brief-still-open');
  static const summaryKey = Key('brief-summary');
  static Key answerKey(int i) => Key('brief-answer-$i');
  static Key overlapKey(String ruleId) => Key('brief-overlap-$ruleId');

  // ---- measures ----
  /// The silver mic's radius (the phone's); Shape and Send: glass circles of [sideRadius].
  static const micRadius = 48.0;
  static const sideRadius = 24.0;

  /// M53 W1 (Jan: "the whole aggregate should be narrower than the screen and centered"):
  /// the pane and the sheet together are at most this wide, centred; narrower windows fill.
  static const maxWindowWidth = 1280.0;

  /// The pane's padding.
  static const panePadding = 24.0;

  /// The sheet's document margins. M53 R1 (Jan: "the word panel (white) should have equal
  /// side margins as the top margin"): left, right and top are the same.
  static const margin = 48.0;
  static const pageMargin = EdgeInsets.all(margin);

  /// The words' size and line height in Raw, and while listening (as the phone's).
  static const wordsFontSize = 17.0;
  static const listeningFontSize = 19.0;

  /// How the blue field grows over the sheet while listening, and shrinks back.
  static const growDuration = Duration(milliseconds: 250);
  static const growCurve = Curves.easeOut;

  /// The blue field: the navy glass of the phone's composer.
  static const listeningFill = [Color(0xFF1B2C52), navy];

  @override
  State<NewIdeaScreen> createState() => _NewIdeaScreenState();
}

class _NewIdeaScreenState extends State<NewIdeaScreen> {
  // M59: Enter starts a paragraph, drawn with a gap (paragraph_text.dart).
  final _words = ParagraphController();
  late final _wordsFocus = FocusNode(onKeyEvent: _words.onKey);
  IdeaMode _mode = IdeaMode.raw;

  // ---- the run and its brief ----
  bool _starting = false;
  String? _runId;

  /// The words the run was started with: Shape is off again until they change.
  String? _shapedWords;
  SpecPending? _spec;
  StreamSubscription<EngineEvent>? _events;
  Timer? _poll;
  bool _sending = false;
  String? _message;
  final _name = TextEditingController();
  final _pitch = TextEditingController();
  final _summary = TextEditingController();
  List<TextEditingController> _answers = const [];

  // ---- the mic ----
  // M59: the app's own setup when it gives one (the download outlives this page); else this page's.
  late final bool _ownSetup = widget.setup == null;
  late final SpeechSetup? _setup = widget.setup ?? (widget.speech == null ? null : SpeechSetup(widget.speech!));
  var _mic = MicState.idle;
  SpeechSession? _session;
  bool _stopWhenStarted = false;
  String _live = '';
  TextSelection? _insertAt;
  String? _speechMessage;
  int _listenSeconds = 0;
  Timer? _listenTicker;

  bool get _shaping => _runId != null && _spec == null;

  @override
  void initState() {
    super.initState();
    _words.addListener(_wordsChanged);
    _setup?.addListener(_setupChanged);
    unawaited(_setup?.check());
  }

  void _wordsChanged() {
    if (mounted) setState(() {});
  }

  void _setupChanged() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _stopWatching();
    _listenTicker?.cancel();
    unawaited(_session?.cancel());
    _setup?.removeListener(_setupChanged);
    if (_ownSetup) _setup?.dispose();
    _words.dispose();
    _wordsFocus.dispose();
    _name.dispose();
    _pitch.dispose();
    _summary.dispose();
    for (final a in _answers) {
      a.dispose();
    }
    super.dispose();
  }

  // ---- Shape: start the run, then follow it until its spec is there ----

  bool get _canShape {
    final words = _words.text.trim();
    return words.isNotEmpty && !_starting && !_sending && _mic == MicState.idle && words != _shapedWords;
  }

  Future<void> _shape() async {
    final idea = _words.text.trim();
    if (idea.isEmpty) return;
    _stopWatching();
    setState(() {
      _starting = true;
      _message = null; // a new try: the last failure no longer holds
    });
    try {
      final runId = await widget.client.start(idea);
      if (!mounted) return;
      setState(() {
        _starting = false;
        _runId = runId;
        _shapedWords = idea;
        _spec = null;
        _mode = IdeaMode.brief;
      });
      _watch(runId);
    } on Object catch (e) {
      if (mounted) {
        setState(() {
          _starting = false;
          _message = e is EngineRefused ? e.message : '$e';
        });
      }
    }
  }

  /// Asks for the run's spec now, at each of its events and every [pollEvery].
  void _watch(String runId) {
    _events = widget.client.events(runId: runId).listen(
      (e) {
        if (e.runId == runId) unawaited(_fetch(runId));
      },
      onError: (Object _) {}, // the poll carries on
    );
    _poll = Timer.periodic(widget.pollEvery, (_) => unawaited(_fetch(runId)));
    unawaited(_fetch(runId));
  }

  void _stopWatching() {
    unawaited(_events?.cancel());
    _events = null;
    _poll?.cancel();
    _poll = null;
  }

  Future<void> _fetch(String runId) async {
    final RunView view;
    try {
      view = await widget.client.run(runId);
    } on Object catch (_) {
      return; // asked again at the next event or poll
    }
    if (!mounted || runId != _runId || _spec != null) return;
    if (view.specPending case final spec?) {
      _stopWatching();
      setState(() => _takeSpec(spec));
    } else if (view.summary.status == 'stopped') {
      _stopWatching();
      setState(() {
        _runId = null;
        _shapedWords = null;
        _message = 'The run stopped before its spec was written. Shape starts a new one.';
      });
    }
  }

  void _takeSpec(SpecPending spec) {
    _spec = spec;
    _name.text = spec.title;
    _pitch.text = spec.overview?.summary ?? '';
    _summary.text = spec.text;
    for (final a in _answers) {
      a.dispose();
    }
    _answers = [for (final _ in spec.questions) TextEditingController()];
  }

  // ---- Send: approve the spec with the edits, then open the run ----

  String get _builder => _spec == null ? 'native' : firstBuilder(_spec!);

  bool get _blocked => _spec != null && approveBlocked(_spec!, _builder);

  bool get _canSend => _spec != null && !_sending && !_blocked && _mic == MicState.idle;

  /// The spec text as sent: the edited summary, with an edited name or pitch on its first
  /// lines (the approve-spec answer has no field for them); null when nothing changed.
  String? _editedText(SpecPending spec) {
    final name = _name.text.trim(), pitch = _pitch.text.trim();
    final head = [
      if (name != spec.title.trim()) 'Name: $name',
      if (pitch != (spec.overview?.summary ?? '').trim()) 'Pitch: $pitch',
    ];
    if (head.isEmpty && _summary.text == spec.text) return null;
    return [...head, if (head.isNotEmpty) '', _summary.text].join('\n');
  }

  Future<void> _send() async {
    final spec = _spec, runId = _runId;
    if (spec == null || runId == null) return;
    setState(() {
      _sending = true;
      _message = null;
    });
    final answer = specApproval(
      spec,
      editedText: _editedText(spec),
      answers: {
        for (var i = 0; i < spec.questions.length; i++)
          if (_answers[i].text.trim().isNotEmpty) spec.questions[i]: _answers[i].text.trim(),
      },
      layout: firstLayout(spec),
      builder: _builder,
    );
    try {
      await widget.client.answer(runId, 'spec', answer);
    } on Object catch (e) {
      if (mounted) {
        setState(() {
          _sending = false;
          _message = e is EngineRefused ? e.message : '$e';
        });
      }
      return;
    }
    if (!mounted) return;
    // Sent: the page is empty again for the next idea.
    setState(() {
      _sending = false;
      _runId = null;
      _shapedWords = null;
      _spec = null;
      _words.clear();
      _mode = IdeaMode.raw;
    });
    await pushInstant<void>(context, (_) => RunViewScreen(client: widget.client, runId: runId));
  }

  Future<void> _openRun() async {
    final runId = _runId;
    if (runId == null) return;
    await pushInstant<void>(context, (_) => RunViewScreen(client: widget.client, runId: runId));
  }

  // ---- the mic: a click starts, a click stops ----

  bool get _modelReady => _setup?.ready ?? false;

  void _micShortcut() {
    if (_setup == null || _sending || _mic == MicState.finishing) return;
    _onMicDown(const PointerDownEvent());
  }

  void _onMicDown(PointerDownEvent _) {
    switch (_mic) {
      case MicState.idle when !_modelReady:
        unawaited(_setup?.offer(context));
      case MicState.idle:
        _setup?.dismissSuccess();
        unawaited(_startListening());
      case MicState.listening:
        unawaited(_stopListening());
      case MicState.finishing:
        break;
    }
  }

  Future<void> _startListening() async {
    final speech = _setup?.speech;
    if (speech == null || _mic != MicState.idle) return;
    _listenTicker?.cancel();
    final selection = _words.selection;
    setState(() {
      _mic = MicState.listening;
      _listenSeconds = 0;
      _live = '';
      _speechMessage = null;
      _stopWhenStarted = false;
      _insertAt = selection.isValid ? selection : null;
    });
    _listenTicker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _listenSeconds++);
    });
    final SpeechSession session;
    try {
      session = await speech.start();
    } on MicPermissionDenied catch (e) {
      _endListening(e.message);
      return;
    } catch (e) {
      _endListening(_speechError(e));
      return;
    }
    if (!mounted) {
      unawaited(session.cancel());
      return;
    }
    _session = session;
    session.phrases.listen(
      (words) {
        if (mounted) setState(() => _live = _live.isEmpty ? words : '$_live $words');
      },
      onError: (Object e) {
        if (mounted) setState(() => _speechMessage = _speechError(e));
      },
      onDone: () => _endListening(null),
    );
    if (_stopWhenStarted) {
      _stopWhenStarted = false;
      await session.stop();
    }
  }

  /// Stops listening; the rest of what was said is still written down.
  Future<void> _stopListening() async {
    if (_mic != MicState.listening) return;
    setState(() => _mic = MicState.finishing);
    final session = _session;
    if (session == null) {
      _stopWhenStarted = true;
    } else {
      await session.stop();
    }
  }

  void _endListening(String? error) {
    _session = null;
    _listenTicker?.cancel();
    _listenTicker = null;
    if (!mounted) return;
    setState(() {
      _mic = MicState.idle;
      if (error != null) _speechMessage = error;
      _land();
    });
  }

  /// The dictated words go into Raw at the cursor (or the selection, or the end), with a
  /// space either side where words meet; the cursor ends after them.
  void _land() {
    final live = _live.trim();
    _live = '';
    if (live.isEmpty) return;
    final text = _words.text;
    final at = _insertAt;
    final start = at == null ? text.length : at.start.clamp(0, text.length);
    final end = at == null ? text.length : at.end.clamp(start, text.length);
    final before = text.substring(0, start), after = text.substring(end);
    final lead = before.isEmpty || before.trimRight() != before ? '' : ' ';
    final trail = after.isEmpty || after.startsWith(RegExp(r'\s')) ? '' : ' ';
    final inserted = '$lead$live$trail';
    _words.value = TextEditingValue(
      text: '$before$inserted$after',
      selection: TextSelection.collapsed(offset: start + inserted.length),
    );
    _mode = IdeaMode.raw;
  }

  String _speechError(Object e) => switch (e) {
    TranscribeError(:final message) => message,
    ModelDownloadError(:final message) => message,
    _ => 'Dictation failed: $e',
  };

  /// "Listening 0:34" while listening; "Finishing" while the last words are written down.
  String get _listeningLine {
    if (_mic == MicState.finishing) return 'Finishing';
    final m = _listenSeconds ~/ 60;
    final s = (_listenSeconds % 60).toString().padLeft(2, '0');
    return 'Listening $m:$s';
  }

  // ---- layout ----

  @override
  Widget build(BuildContext context) {
    return FactoryScaffold(
      title: 'New idea',
      // M52 U1, M53 W1: one window right under the title bar, as Runs (M48).
      // M53 W1 (Jan): at most maxWindowWidth wide, centred.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: NewIdeaScreen.maxWindowWidth),
            child: SizedBox.expand(
              // M59 (Jan): the buttons have shortcuts: Ctrl+M the mic, Ctrl+Enter Shape,
              // Ctrl+Shift+Enter Send; their tooltips name them.
              child: CallbackShortcuts(
                bindings: {
                  NewIdeaScreen.micShortcut: _micShortcut,
                  NewIdeaScreen.shapeShortcut: () {
                    if (_canShape) unawaited(_shape());
                  },
                  NewIdeaScreen.sendShortcut: () {
                    if (_canSend) unawaited(_send());
                  },
                },
                child: GlassWindow(
                  paneWidth: controlPanelWidth,
                  paneKey: NewIdeaScreen.paneKey,
                  sheetKey: NewIdeaScreen.sheetKey,
                  pane: _pane(context),
                  sheet: _sheet(context),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _pane(BuildContext context) {
    final theme = Theme.of(context);
    final muted = TextStyle(color: OnNavy.muted, fontSize: 14, height: 1.4);
    final setup = _setup;
    final spec = _spec;
    final warning = spec == null ? null : pickedBuilder(spec, _builder)?.warning;
    final notes = <Widget>[
      if (_starting) Text('Starting the run…', style: muted),
      if (_shaping) Text('The engine is shaping the spec.', key: const Key('new-idea-shaping'), style: muted),
      if (_sending) Text('Sending…', style: muted),
      if (spec != null && !_blocked) Text('Send approves the spec as it stands and the build starts.', style: muted),
      if (warning != null)
        Container(
          key: const Key('builder-warning'),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: const Color(0x33F0C46A),
            border: Border.all(color: const Color(0x99F0C46A)),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Text(warning, style: const TextStyle(color: OnNavy.text, fontSize: 13.5, height: 1.4)),
        ),
      if (_blocked) ...[
        Text('This phone app needs a choice on its approval page.', key: const Key('new-idea-blocked'), style: muted),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton(
            key: const Key('new-idea-open-run'),
            onPressed: _openRun,
            child: const Text('Open the run'),
          ),
        ),
      ],
      if (_message case final m?)
        Text(
          m,
          key: NewIdeaScreen.messageKey,
          style: TextStyle(color: theme.colorScheme.error, height: 1.4),
        ),
      if (_speechMessage ?? setup?.message case final m?)
        Semantics(
          liveRegion: true,
          child: Text(m, key: const Key('new-idea-speech-message'), style: muted),
        ),
    ];
    return Padding(
      padding: const EdgeInsets.all(NewIdeaScreen.panePadding),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Row(
                    children: [
                      Flexible(child: DocumentTitle('New idea')),
                      SizedBox(width: 4),
                      Padding(padding: EdgeInsets.only(bottom: 8), child: HelpTip(HelpTopic.newIdea)),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Switcher<IdeaMode>(
                    key: const Key('new-idea-mode'),
                    height: 36,
                    segments: const [(IdeaMode.raw, 'Raw'), (IdeaMode.brief, 'Brief')],
                    selected: _mode,
                    onChanged: _mic == MicState.idle ? (m) => setState(() => _mode = m) : null,
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'Write or say the idea in Raw. Shape starts a run: the engine writes a spec '
                    'from it, shown in Brief, where you can change it. Send approves it.',
                    style: muted,
                  ),
                  for (final n in notes) ...[const SizedBox(height: 12), n],
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          _buttons(),
        ],
      ),
    );
  }

  /// M53 P1 (Jan: "keep the button layout as it is on the phone"): Shape left, the silver
  /// mic in the middle, Send right, their centres on one line, captions under Shape and
  /// Send (phone/lib/new_idea/new_idea_screen.dart's composer row).
  Widget _buttons() {
    final setup = _setup;
    final outer = SilverMic.outerRing(NewIdeaScreen.micRadius);
    Widget busy(Widget button, bool on) => Stack(
      alignment: Alignment.topCenter,
      children: [
        button,
        if (on)
          const IgnorePointer(
            child: SizedBox.square(
              dimension: NewIdeaScreen.sideRadius * 2,
              child: CircularProgressIndicator(strokeWidth: 2, color: OnNavy.text),
            ),
          ),
      ],
    );
    Widget side(Widget button) => Expanded(
      child: Align(
        alignment: Alignment.topCenter,
        child: Padding(
          padding: EdgeInsets.only(top: outer - NewIdeaScreen.sideRadius),
          child: button,
        ),
      ),
    );
    return SizedBox(
      height: outer * 2,
      child: Row(
        children: [
          side(
            busy(
              GlassCircleButton(
                key: NewIdeaScreen.shapeKey,
                icon: Icons.auto_awesome,
                label: 'Shape',
                tooltip: 'Shape (Ctrl+Enter)',
                radius: NewIdeaScreen.sideRadius,
                onPressed: _canShape ? _shape : null,
              ),
              _starting,
            ),
          ),
          if (setup != null)
            ComposerMic(
              key: NewIdeaScreen.micKey,
              radius: NewIdeaScreen.micRadius,
              state: _mic,
              enabled: !_sending && _mic != MicState.finishing,
              greyed: !_modelReady,
              download: setup.progress,
              tooltip: switch (_mic) {
                MicState.idle when setup.busy => 'Downloading the speech model',
                MicState.idle when !_modelReady => 'Download the speech model',
                MicState.idle => 'Speak (Ctrl+M)',
                MicState.listening => 'Stop (Ctrl+M)',
                MicState.finishing => 'Finishing',
              },
              onDown: _onMicDown,
              onUp: (_) {},
            )
          else
            SizedBox(width: outer * 2),
          side(
            busy(
              GlassCircleButton(
                key: NewIdeaScreen.sendKey,
                icon: Icons.send,
                label: 'Send',
                tooltip: 'Send (Ctrl+Shift+Enter)',
                radius: NewIdeaScreen.sideRadius,
                onPressed: _canSend ? _send : null,
              ),
              _sending,
            ),
          ),
        ],
      ),
    );
  }

  Widget _sheet(BuildContext context) {
    final grown = _mic != MicState.idle;
    return Stack(
      fit: StackFit.expand,
      children: [
        IgnorePointer(
          ignoring: grown,
          child: ExcludeSemantics(excluding: grown, child: _mode == IdeaMode.raw ? _raw(context) : _brief(context)),
        ),
        // M1: the blue field grows over the whole sheet while listening, from the bottom.
        AnimatedFractionallySizedBox(
          duration: NewIdeaScreen.growDuration,
          curve: NewIdeaScreen.growCurve,
          alignment: Alignment.bottomCenter,
          heightFactor: grown ? 1 : 0,
          widthFactor: 1,
          child: grown ? _listening() : const SizedBox.shrink(),
        ),
      ],
    );
  }

  /// R1: the idea's words as a document: no field box, page margins, growing down.
  Widget _raw(BuildContext context) {
    final style = DocumentStyle.of(context).body
        .copyWith(fontSize: NewIdeaScreen.wordsFontSize, height: 1.6, color: OnWhite.ink);
    return GestureDetector(
      // A click below the words puts the cursor in them, as in a document.
      behavior: HitTestBehavior.translucent,
      onTap: _wordsFocus.requestFocus,
      child: Padding(
        padding: NewIdeaScreen.pageMargin,
        child: TextField(
          key: NewIdeaScreen.wordsKey,
          controller: _words,
          focusNode: _wordsFocus,
          autofocus: true,
          readOnly: _mic != MicState.idle,
          expands: true,
          minLines: null,
          maxLines: null,
          keyboardType: TextInputType.multiline,
          textAlignVertical: TextAlignVertical.top,
          style: style,
          cursorColor: OnWhite.ink,
          decoration: InputDecoration.collapsed(
            hintText:
                'The idea, in your own words. For example: a speedometer that shows my '
                'speed in km/h and keeps a log of my trips.',
            hintStyle: style.copyWith(color: OnWhite.muted),
          ),
        ),
      ),
    );
  }

  /// B1: the spec as the phone's shaped idea.
  Widget _brief(BuildContext context) {
    final spec = _spec;
    final Widget body;
    if (spec == null) {
      body = _shaping
          ? const Column(
              key: NewIdeaScreen.shapingKey,
              children: [
                SizedBox(height: 32),
                SizedBox.square(dimension: 28, child: CircularProgressIndicator(strokeWidth: 2.5)),
                SizedBox(height: 16),
                Text('Shaping…', style: TextStyle(color: OnWhite.muted, fontSize: 18)),
              ],
            )
          : const Padding(
              key: NewIdeaScreen.briefEmptyKey,
              padding: EdgeInsets.only(top: 32),
              child: Text(
                'Write the idea in Raw, then press Shape. The spec the engine writes shows here.',
                textAlign: TextAlign.center,
                style: TextStyle(color: OnWhite.muted, fontSize: 16, height: 1.4),
              ),
            );
    } else {
      body = _ShapedSpec(
        spec: spec,
        name: _name,
        pitch: _pitch,
        summary: _summary,
        answers: _answers,
        enabled: !_sending,
      );
    }
    return ListView(padding: NewIdeaScreen.pageMargin, children: [body]);
  }

  /// M1: the blue field while listening: the line, then the words as they come.
  Widget _listening() {
    return Container(
      key: NewIdeaScreen.listeningKey,
      decoration: const BoxDecoration(
        // The sheet's own corners: square on the pane's side, rounded on the right.
        borderRadius: GlassWindow.sheetCorners,
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: NewIdeaScreen.listeningFill,
        ),
      ),
      padding: NewIdeaScreen.pageMargin,
      // Clipped while it grows: the words never spill over its edge.
      child: ClipRect(
        child: OverflowBox(
          alignment: Alignment.topCenter,
          minHeight: 0,
          maxHeight: double.infinity,
          child: Align(
            alignment: Alignment.topCenter,
            child: SizedBox(
              width: double.infinity,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Container(
                        width: 10,
                        height: 10,
                        decoration: const BoxDecoration(color: SilverMic.ring, shape: BoxShape.circle),
                      ),
                      const SizedBox(width: 8),
                      Text(
                        _listeningLine,
                        key: NewIdeaScreen.listeningLineKey,
                        style: const TextStyle(color: Color(0xFFF3A9A3), fontSize: 14, fontWeight: FontWeight.w600),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  Text(
                    _live.isEmpty ? 'Speak; the words appear here.' : _live,
                    key: NewIdeaScreen.liveKey,
                    style: TextStyle(
                      color: _live.isEmpty ? OnNavy.faint : OnNavy.text,
                      fontSize: NewIdeaScreen.listeningFontSize,
                      height: 1.5,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A small grey caps label ("NAME", "PITCH"), as the phone's.
class _Label extends StatelessWidget {
  const _Label(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Text(
    text.toUpperCase(),
    style: const TextStyle(color: OnWhite.muted, fontSize: 12, fontWeight: FontWeight.w600, letterSpacing: 0.6),
  );
}

/// The shaped spec, laid out as the phone's shaped idea (phone/lib/new_idea/
/// new_idea_screen.dart's _DraftCard, M50): the name, the pitch on pearl, what is still
/// open in amber, the overlaps on pearl, the summary. Name, pitch, the answers and the
/// summary are edited in place.
class _ShapedSpec extends StatelessWidget {
  const _ShapedSpec({
    required this.spec,
    required this.name,
    required this.pitch,
    required this.summary,
    required this.answers,
    required this.enabled,
  });

  final SpecPending spec;
  final TextEditingController name;
  final TextEditingController pitch;
  final TextEditingController summary;
  final List<TextEditingController> answers;
  final bool enabled;

  static const _plain = InputDecoration(
    isDense: true,
    contentPadding: EdgeInsets.symmetric(vertical: 6),
    border: InputBorder.none,
  );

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
          style: const TextStyle(color: OnWhite.ink, fontSize: 26, fontWeight: FontWeight.w600),
          decoration: const InputDecoration(
            isDense: true,
            contentPadding: EdgeInsets.symmetric(vertical: 4),
            border: InputBorder.none,
          ),
        ),
        const SizedBox(height: 14),
        PearlCard(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 6),
          radius: 12,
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
                decoration: _plain.copyWith(hintText: 'What it is, in one line'),
              ),
            ],
          ),
        ),
        if (spec.gaps.isNotEmpty || spec.questions.isNotEmpty) ...[
          const SizedBox(height: 12),
          _StillOpen(gaps: spec.gaps, questions: spec.questions, answers: answers, enabled: enabled),
        ],
        for (final o in spec.overrides) ...[
          const SizedBox(height: 12),
          PearlCard(
            key: NewIdeaScreen.overlapKey(o.ruleId),
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
            radius: 12,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const _Label('Overlaps with'),
                const SizedBox(height: 4),
                Text('Rule ${o.ruleId} · ${o.principle}', style: const TextStyle(color: OnWhite.ink, fontSize: 15)),
                if (o.why.isNotEmpty) Text(o.why, style: const TextStyle(color: OnWhite.muted, fontSize: 15)),
              ],
            ),
          ),
        ],
        const SizedBox(height: 16),
        const _Label('Summary'),
        const SizedBox(height: 6),
        TextField(
          key: NewIdeaScreen.summaryKey,
          controller: summary,
          enabled: enabled,
          minLines: 3,
          maxLines: null,
          keyboardType: TextInputType.multiline,
          style: const TextStyle(color: OnWhite.ink, fontSize: 16.5, height: 1.45),
          decoration: _plain,
        ),
      ],
    );
  }
}

/// What is still open: the spec's gaps and its questions, each with an answer field,
/// flagged amber as the phone's, never blocking.
class _StillOpen extends StatelessWidget {
  const _StillOpen({required this.gaps, required this.questions, required this.answers, required this.enabled});

  final List<String> gaps;
  final List<String> questions;
  final List<TextEditingController> answers;
  final bool enabled;

  static const fill = Color(0xFFFDF1DC);
  static const edge = Color(0xFFF0C46A);
  static const ink = Color(0xFF9A5B00);

  @override
  Widget build(BuildContext context) {
    return Container(
      key: NewIdeaScreen.stillOpenKey,
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: BoxDecoration(
        color: fill,
        border: Border.all(color: edge),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Padding(
            padding: EdgeInsets.only(top: 2),
            child: Icon(Icons.error_outline, size: 22, color: ink),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  'Still open',
                  style: TextStyle(color: ink, fontWeight: FontWeight.w600),
                ),
                for (final g in gaps)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text('• $g', style: const TextStyle(color: ink, fontSize: 15)),
                  ),
                for (var i = 0; i < questions.length; i++) ...[
                  const SizedBox(height: 8),
                  Text(
                    questions[i],
                    style: const TextStyle(color: ink, fontSize: 15, fontWeight: FontWeight.w600),
                  ),
                  TextField(
                    key: NewIdeaScreen.answerKey(i),
                    controller: answers[i],
                    enabled: enabled,
                    minLines: 1,
                    maxLines: 4,
                    style: const TextStyle(color: OnWhite.ink, fontSize: 15),
                    decoration: const InputDecoration(
                      isDense: true,
                      hintText: 'Your answer',
                      contentPadding: EdgeInsets.symmetric(vertical: 6),
                    ),
                  ),
                ],
                const SizedBox(height: 6),
                const Text(
                  'Answer what you can, or send it as it is: the answers go with the spec.',
                  style: TextStyle(color: ink, fontSize: 12.5),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
