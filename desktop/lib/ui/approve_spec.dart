// The spec approval screen (D5): the spec as shaped from the idea, up to three questions
// with answer fields, an editable spec text, and Approve / Reject.
// D13 (ADR-006): the rules the spec proposes to override, each with a checkbox checked by
// default; Approve always sends `overrides` with the checked ids.
// D16 (ADR-009): "How the build is checked", the same pattern for the spec's criteria:
// one checkbox per criterion, the dropped ones in grey with their reason; Approve always
// sends `criteria` with the kept ids.
// M7 D1 (ADR-013 section 2): in a follow-up, the criteria listed in `carried_ids` are their
// own group, "Kept from earlier runs", above the new ones; each can be unchecked the same way.
// M8 W6 (ADR-014 sections 3 and 6): the rough layouts side by side, drawn from their boxes;
// an adjusted one marked; a tap picks one and Approve sends its name (none picked, none
// sent); while `adjusts_left > 0`, Adjust sends the picked layout and a one-line
// instruction as `decision: "adjust"`.
// M8 review: an adjusted layout that comes first is picked on opening, so Approve sends it
// without another tap; a note by the Adjust field says spec changes are not kept on Adjust
// (the engine refuses them), and Adjust sends only `{decision, layout, adjust}`.
// M11 D1 (ADR-017 section 2.2): "Builder" just above Approve lists the payload's builders,
// the engine's default picked; one the engine cannot use is disabled ("not found on this
// computer"); an outside builder shows the payload's warning text under the choice, and
// Approve then sends `builder` and `builder_warning_shown: true` (neither for native).
// M16 D1 (ADR-019 section 12): "Build as" above "Builder": the shaped target picked, the
// other greyed with "To build this as <label>, start a new idea and say so"; a phone app
// shows the engine's warning as sent, or its missing items with Approve off; on a phone
// app the built-in builder is greyed with the engine's `why` and the first available
// outside builder is picked (none found: Approve off, with the reason). Approve sends
// `target` only to an engine that offered targets.
// Review F3: a phone spec blocked by a computer that was not ready (or no outside builder)
// shows "Check again": the engine asks again (`POST /runs/{id}/recheck`) and the screen
// takes the fresh targets and builders, keeping the spec text, answers and checkboxes as
// edited. Review F7: on a phone spec the first available outside builder is picked, before
// the engine's default (ADR-019 section 12).
// M22: laid out as a document (document_page.dart): the spec's name as the title, one body
// size, one heading style; up to and including Spec in the first sheet, Layouts and after
// in the second, one sheet when the window is narrow.
// M22 (two pages, Jan): page 1 "The app" (the spec, the questions, Next); page 2 "The
// build" (layouts, rules, criteria, target, builder, Approve). Next sends nothing; only
// Approve on page 2 approves (rule 1).
// M22 O7, O8 (ADR-025): with an overview, page 1 shows the happy path and a TL;DR under
// its first line and the big chart in its second sheet, with a note that the chart is
// drawn from the spec as shaped.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import 'app_name.dart';
import 'approval_window.dart';
import 'glass.dart';
import '../engine/models.dart';
import 'document_page.dart';
import 'help.dart';
import 'ribbon.dart';
import 'spec_overview.dart';
import 'wireframe_painter.dart';
import 'words.dart';

/// O8: under the TL;DR; the chart is not redrawn when the spec text is edited.
const overviewNote = 'Drawn from the spec as shaped: edits to the spec text are not in it.';

/// O7: how to read the big chart.
const overviewHowToRead = 'Each box is a screen, something you do, something stored or something '
    'outside the app; arrows show what leads to what.';

// M53 B2: the approve-spec answer and its defaults, shared with New idea's Send, so both
// send the same answer for the same choices.

/// The builders that may build [spec]: available ones; for a phone app, outside ones only.
List<String> usableBuilders(SpecPending spec) => [
      for (final b in spec.builders)
        if (b.available && (!isPhoneSpec(spec) || b.outside)) b.name,
    ];

/// M11 D1 (ADR-017 section 2.2): the engine's default when it is offered and available.
/// M16 D1 (ADR-019 section 12): a phone app takes an outside builder only: the first
/// available one (review F7: before the engine's default), else none.
String firstBuilder(SpecPending spec) {
  final usable = usableBuilders(spec);
  if (isPhoneSpec(spec)) return usable.firstOrNull ?? '';
  if (usable.contains(spec.builderDefault)) return spec.builderDefault;
  return 'native';
}

bool isPhoneSpec(SpecPending spec) => spec.shapedTarget?.name == flutterTarget;

/// The offered builder called [builder], if any.
BuilderOption? pickedBuilder(SpecPending options, String builder) =>
    options.builders.where((b) => b.name == builder).firstOrNull;

/// An adjusted layout comes first after an adjust: it is the one the person asked for, so
/// it is picked on opening; otherwise none.
String? firstLayout(SpecPending spec) =>
    spec.layouts.isNotEmpty && spec.layouts.first.adjusted ? spec.layouts.first.name : null;

/// A phone app that cannot be approved: this computer is not ready, or no outside builder
/// was found. The engine would refuse it (422).
bool approveBlocked(SpecPending options, String builder) {
  final shaped = options.shapedTarget;
  if (shaped == null || shaped.name != flutterTarget) return false;
  return !shaped.available || pickedBuilder(options, builder)?.outside != true;
}

/// The approve-spec answer: [keepOverrides] and [keepCriteria] null keep every proposed
/// one. [options] holds the targets and builders as last asked of the engine. An outside
/// builder is named only with its warning on screen (the caller shows it).
Map<String, dynamic> specApproval(
  SpecPending spec, {
  SpecPending? options,
  String? editedText,
  Map<String, String> answers = const {},
  Set<String>? keepOverrides,
  Set<String>? keepCriteria,
  String? layout,
  required String builder,
}) {
  final offered = options ?? spec;
  final picked = pickedBuilder(offered, builder);
  return {
    'decision': 'approve',
    'answers': answers,
    'edited_text': editedText,
    'overrides': [
      for (final o in spec.overrides)
        if (keepOverrides?.contains(o.ruleId) ?? true) o.ruleId,
    ],
    'criteria': [
      for (final c in spec.criteria)
        if (keepCriteria?.contains(c.id) ?? true) c.id,
    ],
    'layout': ?layout,
    // M16 D1: the shaped target, only to an engine that offered targets.
    if (offered.shapedTarget != null) 'target': offered.target,
    // Only an outside builder is named, and only with its warning on screen.
    if (picked?.outside == true) ...{
      'builder': builder,
      'builder_warning_shown': true,
    },
  };
}

class ApproveSpecScreen extends StatefulWidget {
  const ApproveSpecScreen(
      {super.key, required this.client, required this.runId, required this.spec, this.appId});

  final EngineClient client;
  final String runId;
  final SpecPending spec;

  /// The run's app, for the ribbon's breadcrumb (M29); null: the spec's own title.
  final String? appId;

  @override
  State<ApproveSpecScreen> createState() => _ApproveSpecScreenState();
}

class _ApproveSpecScreenState extends State<ApproveSpecScreen> with AppNameLoader {
  late final TextEditingController _text = TextEditingController(text: widget.spec.text);
  late final List<TextEditingController> _answers = [
    for (final _ in widget.spec.questions) TextEditingController(),
  ];
  late final Set<String> _keep = {for (final o in widget.spec.overrides) o.ruleId};
  late final Set<String> _keepCriteria = {for (final c in widget.spec.criteria) c.id};
  final TextEditingController _adjust = TextEditingController();
  // An adjusted layout comes first after an adjust: it is the one the person asked for.
  late String? _picked = firstLayout(widget.spec);
  // The targets and builders as last asked of the engine: the payload's, then a
  // recheck's (review F3). Everything else on the screen comes from widget.spec.
  late SpecPending _options = widget.spec;
  // M11 D1 (ADR-017 section 2.2): the engine's default when it is offered and available.
  // M16 D1 (ADR-019 section 12): a phone app takes an outside builder only: the first
  // available one (review F7: before the engine's default), else none.
  late String _builder = _firstBuilder(widget.spec);
  String? _message;
  bool _sending = false;
  // M22 D9: page 1 "The app", page 2 "The build". Next and Back only switch pages: they
  // send nothing, and every edit lives in the controllers and sets above.
  bool _onBuildPage = false;
  // O7: around the big chart, so a tap on the happy path can scroll it into view.
  final GlobalKey _chartKey = GlobalKey();

  static List<String> _usable(SpecPending spec) => usableBuilders(spec);

  static String _firstBuilder(SpecPending spec) => firstBuilder(spec);

  static bool _isPhone(SpecPending spec) => isPhoneSpec(spec);

  BuilderOption? get _pickedBuilder => pickedBuilder(_options, _builder);

  /// A phone app that cannot be approved here: this computer is not ready, or no outside
  /// builder was found. The engine would refuse it (422), so Approve is off.
  bool get _approveBlocked => approveBlocked(_options, _builder);

  /// Review F3: ask the engine again whether this computer is ready and which outside
  /// builders it finds; take the fresh targets and builders. The picked builder stays
  /// when it is still usable. Edits on the screen are kept: they live in the controllers
  /// and sets, which a recheck does not touch.
  Future<void> _recheck() async {
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      final fresh = (await widget.client.recheck(widget.runId)).specPending;
      if (!mounted) return;
      setState(() {
        if (fresh == null) {
          _message = recheckNotWaiting;
          return;
        }
        _options = fresh;
        if (!_usable(fresh).contains(_builder)) _builder = _firstBuilder(fresh);
      });
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  /// "Check again" under a blocked phone spec (review F3).
  List<Widget> _recheckButton() => [
        Text(recheckHint, style: TextStyle(color: _paneColors.onSurfaceVariant)),
        const SizedBox(height: 8),
        Row(children: [
          OutlinedButton.icon(
            key: const Key('recheck'),
            onPressed: _sending ? null : _recheck,
            icon: const Icon(Icons.refresh),
            label: const Text('Check again'),
          ),
          const SizedBox(width: 4),
          const HelpTip(HelpTopic.specRecheck),
        ]),
        const SizedBox(height: 16),
      ];

  @override
  void initState() {
    super.initState();
    _adjust.addListener(() => setState(() {}));
    loadAppName(widget.client, widget.appId);
  }

  Future<void> _send(Map<String, dynamic> answer) async {
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      await widget.client.answer(widget.runId, 'spec', answer);
      if (mounted) Navigator.of(context).pop(true);
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  void _approve() {
    _send(specApproval(
      widget.spec,
      options: _options,
      editedText: _text.text == widget.spec.text ? null : _text.text,
      answers: {
        for (var i = 0; i < widget.spec.questions.length; i++)
          if (_answers[i].text.trim().isNotEmpty) widget.spec.questions[i]: _answers[i].text.trim(),
      },
      keepOverrides: _keep,
      keepCriteria: _keepCriteria,
      layout: _picked,
      builder: _builder,
    ));
  }

  /// "Builder" (M11 D1): one chip per offered builder; one the engine cannot use is
  /// disabled with "not found on this computer". Picking an outside builder shows the
  /// engine's warning text as sent, right under the choice. Nothing from an older engine.
  List<Widget> _builders(SpecPending spec) {
    if (spec.builders.isEmpty) return const [];
    final colors = _paneColors;
    final warning = _pickedBuilder?.warning;
    return [
      const DocumentHeadingWithHelp('Builder', HelpTopic.specBuilder),
      const Text('Who builds this run.'),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final b in spec.builders)
          ChoiceChip(
            key: Key('builder-${b.name}'),
            // As on the desktop by default; set here so every platform lays out the same.
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            visualDensity: VisualDensity.compact,
            label: Text(b.available ? b.label : '${b.label}: ${b.why ?? builderNotFound}'),
            selected: b.name == _builder,
            onSelected: _sending || !b.available ? null : (_) => setState(() => _builder = b.name),
          ),
      ]),
      if (warning != null) _warningBox(const Key('builder-warning'), warning, colors),
      if (_isPhone(spec) && _pickedBuilder?.outside != true)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(noOutsideBuilder,
              key: const Key('target-no-builder'), style: TextStyle(color: colors.error)),
        ),
    ];
  }

  /// The engine's warning text as sent, in a box right under the choice it is about.
  Widget _warningBox(Key key, String text, ColorScheme colors) => Container(
        key: key,
        margin: const EdgeInsets.only(top: 6),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: colors.errorContainer,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(Icons.warning_amber, color: colors.onErrorContainer),
          const SizedBox(width: 8),
          Expanded(child: Text(text, style: TextStyle(color: colors.onErrorContainer))),
        ]),
      );

  /// "Build as" (M16 D1, ADR-019 section 12): the shaped target picked, the other greyed
  /// with how to get it (a new idea; there is no switch). A phone app shows the engine's
  /// warning as sent, or, when this computer is not ready, what is missing. Nothing from
  /// an older engine.
  List<Widget> _targets(SpecPending spec) {
    final shaped = spec.shapedTarget;
    if (shaped == null) return const [];
    final colors = _paneColors;
    final others = [for (final t in spec.targets) if (t.name != shaped.name) t];
    return [
      const DocumentHeadingWithHelp('Build as', HelpTopic.specBuildAs),
      const Text('What kind of app this spec was made for.'),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final t in spec.targets)
          ChoiceChip(
            key: Key('target-${t.name}'),
            label: Text(t.label),
            selected: t.name == shaped.name,
            // Fixed by the idea: the shaped one stays picked (not greyed), the other is
            // greyed; another kind is a new idea.
            onSelected: t.name == shaped.name && !_sending ? (_) {} : null,
          ),
      ]),
      for (final t in others)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(otherTargetWords(t),
              key: Key('target-other-${t.name}'), style: TextStyle(color: colors.onSurfaceVariant)),
        ),
      if (!shaped.available)
        Container(
          key: const Key('target-missing'),
          margin: const EdgeInsets.only(top: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(targetMissingHeading, style: TextStyle(color: colors.error)),
            for (final m in shaped.missing) Text('• $m', style: TextStyle(color: colors.error)),
          ]),
        ),
      if (shaped.warning != null) _warningBox(const Key('target-warning'), shaped.warning!, colors),
    ];
  }

  bool get _canAdjust => _picked != null && _adjust.text.trim().isNotEmpty;

  void _sendAdjust() =>
      _send({'decision': 'adjust', 'layout': _picked, 'adjust': _adjust.text.trim()});

  Widget _layoutCard(WireLayout l) {
    final colors = Theme.of(context).colorScheme;
    final picked = l.name == _picked;
    // Two cards side by side fit a sheet's text column from 552 px (M22).
    const width = 240.0;
    final painter = WireframePainter(layout: l, colors: colors, picked: picked);
    return SizedBox(
      width: width + 24,
      child: Card(
        key: Key('layout-${l.name}'),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(8),
          side: BorderSide(
            color: picked ? colors.primary : colors.outlineVariant,
            width: picked ? 3 : 1,
          ),
        ),
        child: InkWell(
          onTap: _sending ? null : () => setState(() => _picked = l.name),
          child: Padding(
            padding: const EdgeInsets.all(12),
            // A Card sets its own smaller text style; the page has one body size (M22 D1).
            child: DefaultTextStyle(
              style: DocumentStyle.of(context).body,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // A Wrap, not a Row: at body size the marks go under a long name.
                  Wrap(spacing: 12, children: [
                    Text(l.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                    if (l.adjusted) Text('Adjusted', style: TextStyle(color: colors.tertiary)),
                    if (picked)
                      Text('Picked', style: TextStyle(color: colors.primary, fontWeight: FontWeight.w600)),
                  ]),
                  const SizedBox(height: 8),
                  CustomPaint(
                    painter: painter,
                    size: Size(width, painter.heightFor(width)),
                  ),
                  const SizedBox(height: 8),
                  Text(l.why),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  List<Widget> _layouts(SpecPending spec) {
    if (spec.layouts.isEmpty) {
      return [
        const DocumentHeadingWithHelp('Layouts', HelpTopic.specLayouts),
        const Text('No layouts this time'),
      ];
    }
    final left = spec.adjustsLeft;
    return [
      const DocumentHeadingWithHelp('Layouts', HelpTopic.specLayouts),
      const Text('Rough layouts of the screen. Tap one to pick it; Approve sends the pick '
          'with the spec. Without a pick the build has no layout to follow.'),
      const SizedBox(height: 8),
      Wrap(
        spacing: 12,
        runSpacing: 12,
        children: [for (final l in spec.layouts) _layoutCard(l)],
      ),
      if (left > 0) ...[
        const SizedBox(height: 16),
        const Text('Adjust redraws the picked layout. Changes to the spec above are not kept; '
            'make them after.'),
        const SizedBox(height: 8),
        Row(children: [
          Expanded(
            child: TextField(
              key: const Key('adjust-text'),
              controller: _adjust,
              maxLength: 300,
              // No counter: it would be the one small line on the page (M22 D1).
              buildCounter: _noCounter,
              style: DocumentStyle.of(context).body,
              decoration: const InputDecoration(
                hintText: 'Adjust the picked layout',
                isDense: true,
                border: OutlineInputBorder(),
              ),
            ),
          ),
          const SizedBox(width: 12),
          OutlinedButton(
            key: const Key('adjust'),
            onPressed: _sending || !_canAdjust ? null : _sendAdjust,
            child: const Text('Adjust'),
          ),
          const SizedBox(width: 4),
          const HelpTip(HelpTopic.specAdjust),
        ]),
        const SizedBox(height: 4),
        Text(left == 1 ? '1 adjust left' : '$left adjusts left',
            style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant)),
      ],
    ];
  }

  void _reject() => _send({'decision': 'reject'});

  static Widget? _noCounter(BuildContext context,
          {required int currentLength, required bool isFocused, required int? maxLength}) =>
      null;

  Widget _criterionRow(Criterion c) => CheckboxListTile(
        key: Key('criterion-${c.id}'),
        controlAffinity: ListTileControlAffinity.leading,
        value: _keepCriteria.contains(c.id),
        onChanged: _sending
            ? null
            : (v) => setState(() => v == true ? _keepCriteria.add(c.id) : _keepCriteria.remove(c.id)),
        title: Text(c.says),
        subtitle: Text(criterionWords(c)),
      );

  /// The criteria rows: one list, or "Kept from earlier runs" above "New in this spec" when
  /// some were carried.
  List<Widget> _criteriaRows(SpecPending spec) {
    final carried = spec.carriedIds.toSet();
    final kept = [for (final c in spec.criteria) if (carried.contains(c.id)) c];
    if (kept.isEmpty) return [for (final c in spec.criteria) _criterionRow(c)];
    final fresh = [for (final c in spec.criteria) if (!carried.contains(c.id)) c];
    const style = TextStyle(fontWeight: FontWeight.w600);
    return [
      Padding(
        padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
        child: Text('Kept from earlier runs', style: style),
      ),
      for (final c in kept) _criterionRow(c),
      Padding(
        padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
        child: Text('New in this spec', style: style),
      ),
      if (fresh.isEmpty) const Text('(none)'),
      for (final c in fresh) _criterionRow(c),
    ];
  }

  @override
  void dispose() {
    _text.dispose();
    _adjust.dispose();
    for (final c in _answers) {
      c.dispose();
    }
    super.dispose();
  }

  Widget _list(String heading, HelpTopic help, List<String> items) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          DocumentHeadingWithHelp(heading, help),
          if (items.isEmpty) const Text('(nothing)'),
          for (final s in items)
            Padding(padding: const EdgeInsets.only(bottom: DocumentStyle.listItem), child: Text('• $s')),
        ],
      );

  /// O7 (ADR-025): under the first line of page 1, "The app at a glance" (the happy path,
  /// when it has two nodes or more), "TL;DR" with the summary and the O8 note. Nothing
  /// when the spec carries no overview.
  List<Widget> _overviewLeft() {
    final overview = widget.spec.overview;
    if (overview == null) return const [];
    return [
      if (overview.happyPath.length >= 2) ...[
        const DocumentHeadingWithHelp('The app at a glance', HelpTopic.specGlance),
        const SizedBox(height: 4),
        HappyPathStrip(overview, onTap: _showChart),
      ],
      const DocumentHeadingWithHelp('TL;DR', HelpTopic.specTldr),
      Text(overview.summary),
      const SizedBox(height: 8),
      Text(overviewNote, style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant)),
    ];
  }

  /// O7: "How it works", one line on how to read it and the big chart: page 1's second
  /// sheet (in one column, after the questions). Empty without an overview: one sheet.
  List<Widget> _overviewRight() {
    final overview = widget.spec.overview;
    if (overview == null) return const [];
    return [
      const DocumentHeadingWithHelp('How it works', HelpTopic.specChart),
      const Text(overviewHowToRead),
      const SizedBox(height: 16),
      KeyedSubtree(key: _chartKey, child: SpecOverviewChart(overview)),
    ];
  }

  /// A tap on the happy path brings the big chart into view (in two columns it is
  /// already beside it, and this does nothing).
  void _showChart() {
    final target = _chartKey.currentContext;
    if (target == null) return;
    Scrollable.ensureVisible(target, duration: const Duration(milliseconds: 300), alignment: 0.1);
  }

  Widget? _messageLine(ColorScheme colors) => _message == null
      ? null
      : Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text(_message!, key: const Key('message'), style: TextStyle(color: colors.error)),
        );

  Widget _rejectButton() => OutlinedButton(
        key: const Key('reject'),
        onPressed: _sending ? null : _reject,
        child: const Text('Reject'),
      );

  /// Page 1, "The app": is this the right app? M58 A1: the document in the sheet, Next and
  /// Reject on the glass pane.
  Widget _appPage(SpecPending spec, ThemeData theme) {
    final colors = theme.colorScheme;
    final body = DocumentStyle(theme).body;
    final note = TextStyle(color: colors.onSurfaceVariant);
    return ApprovalWindow(
      key: const ValueKey('spec-page-app'),
      title: _pageTitle,
      crumb: _crumb,
      singleKey: const Key('spec-sheet-single'),
      columns: [
        (
          key: const Key('spec-sheet-left'),
          maxWidth: DocumentStyle.textSheet,
          children: [
            DocumentTitle(spec.title),
            const Text('Nothing is built until you approve the spec.'),
            ..._overviewLeft(),
            _list('What your idea said', HelpTopic.specSaid, spec.said),
            _list('What it implies', HelpTopic.specImplied, spec.implied),
            _list('Gaps', HelpTopic.specGaps, spec.gaps),
            const DocumentHeadingWithHelp('Spec', HelpTopic.specText),
            // M22 D6: the spec reads as text in the document; a line shows only while editing.
            TextField(
              key: const Key('spec-text'),
              controller: _text,
              maxLines: null,
              style: body,
              decoration: InputDecoration(
                isDense: true,
                contentPadding: const EdgeInsets.only(bottom: 6),
                border: InputBorder.none,
                enabledBorder: InputBorder.none,
                focusedBorder: UnderlineInputBorder(borderSide: BorderSide(color: colors.primary)),
              ),
            ),
            const SizedBox(height: DocumentStyle.paragraph),
            Text('You may edit the spec before approving it.', style: note),
            if (spec.questions.isNotEmpty) const DocumentHeadingWithHelp('Questions', HelpTopic.specQuestions),
            for (var i = 0; i < spec.questions.length; i++) ...[
              Text(spec.questions[i]),
              const SizedBox(height: 4),
              TextField(
                key: Key('answer-$i'),
                controller: _answers[i],
                style: body,
                decoration: const InputDecoration(isDense: true, border: OutlineInputBorder()),
              ),
              const SizedBox(height: 12),
            ],
          ],
        ),
        (key: const Key('spec-sheet-right'), maxWidth: 1000, children: _overviewRight()),
      ],
      pane: [
        const PaneHeading('1 of 2: the app'),
        const Text('Is this the right app? Next shows how it is built; nothing is sent until Approve.'),
        const SizedBox(height: 20),
        ?_messageLine(GlassPanel.themeOf(context).colorScheme),
        _paneButton(FilledButton(
          key: const Key('next'),
          onPressed: _sending ? null : () => setState(() => _onBuildPage = true),
          child: const Text('Next: how it is built'),
        ), HelpTopic.specNext),
        const SizedBox(height: 12),
        _paneButton(_rejectButton(), HelpTopic.specReject),
      ],
    );
  }

  static const _pageTitle = 'Approve the spec';

  // M29: a new app's spec names it; the engine's app title once it has one.
  String get _crumb => appName ?? widget.spec.title;

  /// M58 A1: the colours on the glass pane (Build as, Builder and their warnings sit there).
  ColorScheme get _paneColors => GlassPanel.themeOf(context).colorScheme;

  /// M58 A1: a button on the pane, full width, its (i) to its right.
  Widget _paneButton(Widget button, HelpTopic help) => Row(children: [
        Expanded(child: button),
        const SizedBox(width: 4),
        HelpTip(help),
      ]);

  /// Page 2, "The build": how it is checked and built. M58 A1: Build as, Builder, their
  /// warnings, Check again, Approve, Reject and Back on the glass pane.
  Widget _buildPage(SpecPending spec, ThemeData theme) {
    final colors = theme.colorScheme;
    final note = TextStyle(color: colors.onSurfaceVariant);
    return ApprovalWindow(
      key: const ValueKey('spec-page-build'),
      title: _pageTitle,
      crumb: _crumb,
      singleKey: const Key('spec-sheet-single'),
      columns: [
        (
          key: const Key('spec-sheet-left'),
          maxWidth: DocumentStyle.textSheet,
          children: [
            DocumentTitle('How it is built: ${spec.title}'),
            ..._layouts(spec),
            if (spec.overrides.isNotEmpty) ...[
              const DocumentHeadingWithHelp('This spec overrides these rules', HelpTopic.specOverrides),
              const Text('Checked rules are not applied in this run. Uncheck a rule to keep it.'),
              for (final o in spec.overrides)
                CheckboxListTile(
                  key: Key('override-${o.ruleId}'),
                  controlAffinity: ListTileControlAffinity.leading,
                  value: _keep.contains(o.ruleId),
                  onChanged: _sending
                      ? null
                      : (v) => setState(() => v == true ? _keep.add(o.ruleId) : _keep.remove(o.ruleId)),
                  title: Text('${o.ruleId}: ${o.principle}'),
                  subtitle: Text(o.why),
                ),
            ],
            if (spec.criteria.isNotEmpty || spec.criteriaDropped.isNotEmpty) ...[
              const DocumentHeadingWithHelp('How the build is checked', HelpTopic.specCriteria),
              if (spec.criteria.isNotEmpty)
                const Text('The build is done when every checked criterion passes. '
                    'Uncheck one to leave it out.'),
              ..._criteriaRows(spec),
              if (spec.criteriaDropped.isNotEmpty) ...[
                const SizedBox(height: 8),
                Row(children: [
                  Flexible(child: Text('Left out: the engine cannot check these', style: note)),
                  const SizedBox(width: 4),
                  const HelpTip(HelpTopic.specLeftOut),
                ]),
                for (final (i, d) in spec.criteriaDropped.indexed)
                  Text(
                    '• ${d.says}${d.reason.isEmpty ? '' : ' (${d.reason})'}',
                    key: Key('criterion-dropped-$i'),
                    style: note,
                  ),
              ],
            ],
          ],
        ),
      ],
      pane: [
        const PaneHeading('2 of 2: the build'),
        ..._targets(_options),
        ..._builders(_options),
        const SizedBox(height: 24),
        if (_approveBlocked) ..._recheckButton(),
        ?_messageLine(GlassPanel.themeOf(context).colorScheme),
        _paneButton(FilledButton(
          key: const Key('approve'),
          onPressed: _sending || _approveBlocked ? null : _approve,
          child: const Text('Approve'),
        ), HelpTopic.specApprove),
        const SizedBox(height: 12),
        _paneButton(_rejectButton(), HelpTopic.specReject),
        const SizedBox(height: 12),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            key: const Key('back'),
            onPressed: _sending ? null : () => setState(() => _onBuildPage = false),
            icon: const Icon(Icons.arrow_back),
            label: const Text('Back'),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final spec = widget.spec;
    final theme = Theme.of(context);
    return FactoryScaffold(
      title: _pageTitle,
      crumb: _crumb,
      // M58 A1: the back arrow and the names at the top of the glass pane.
      ownHeader: true,
      backgroundColor: DocumentStyle(theme).page,
      body: _onBuildPage ? _buildPage(spec, theme) : _appPage(spec, theme),
    );
  }
}
