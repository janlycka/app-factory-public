// The result approval screen (D6): checks, remaining review findings with their rule ids,
// the builder's assumptions and the cost; Accept, or Correct with a correction and a reason.
// D11: findings grouped as Taste and House (the rule's `group`), code-found ones marked,
// and the count of findings dropped for citing no approved rule.
// D13 (ADR-006): the rules this run did not apply because the approved spec overrides them.
// D16 (ADR-009): the run's criteria, each passed, failed (with the detail) or not run.
// M8 W6 (ADR-014 section 4): checks run for information only (`wireframe-order`), each on
// its own line under the gating checks, marked "for information"; they never change
// "Checks: all passed".
// M9 L5 (ADR-015 section 5): "Built on: …" with the precedents plan found, demo ones
// marked; nothing when there are none.
// M11 D2 (ADR-017 section 7): an outside build shows "Built by OpenCode", what App Factory
// removed or stopped after it in plain words, and "What App Factory could not see" from
// `outside.unseen`; nothing of this for a native build.
// M14 D3 (ADR-018 section 1.1): only failing check lines stay on the screen; the passing
// ones, the information-only lines and the dropped-findings line are in a closed "Details"
// section, with a button to the run's Details screen.
// M16 D2 (ADR-019 section 12): the latest checks' screenshot from the screenshot route,
// a web page's as it is, a phone app's tall in a phone frame captioned "First screen on
// the Android emulator"; check lines carry their seconds when sent; a phone app shows
// "Criteria tests written by App Factory before the build" (with "restored N times" when
// N > 0); the checks' `feedback` lines are in the closed Details section.
// M25 R1–R3 (docs/milestones/M25.criteria.md): a document in M22's style. Wide: the
// screenshot's sheet left, the document sheet in the middle (the only part that scrolls
// with the page), the action sheet right; narrower: one column in that order.
// M27 R1: the icon editor (a phone app's icon, Redraw, the image model) moved from the
// ribbon into the left sheet, above the screenshot; that sheet shows for the icon editor
// even when there is no screenshot.
// M29 A4 (Jan, 12 December): a click on the screenshot (pointer cursor) opens it in a
// DocumentDialog as large as the window allows, aspect kept, at most twice its own size;
// Close, Esc or a click outside closes it.
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import 'app_name.dart';
import 'approval_window.dart';
import 'glass.dart';
import '../engine/models.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'help.dart';
import 'markdown_view.dart';
import 'ribbon.dart';
import 'run_view.dart';
import 'view_level.dart';
import 'words.dart';
import 'routes.dart';

/// Correct needs both a correction and a reason (the engine refuses it otherwise).
/// The dropped-findings line (hard rule 8: a finding that cites no approved rule is dropped).
String droppedWords(int n) => switch (n) {
      0 => 'No findings were dropped for citing no approved rule.',
      1 => '1 finding was dropped: it cited no approved rule.',
      _ => '$n findings were dropped: they cited no approved rule.',
    };

/// M25: the three areas of the result approval.
const shotSheetKey = Key('result-shot-sheet');
const documentKey = Key('result-document');
const actionsKey = Key('result-actions');

bool canCorrect(String correction, String reason) =>
    correction.trim().isNotEmpty && reason.trim().isNotEmpty;

class ApproveResultScreen extends StatefulWidget {
  const ApproveResultScreen({
    super.key,
    required this.client,
    required this.runId,
    required this.result,
    this.tryOnDevice,
    this.iconEditor,
    this.appTitle,
    this.appId,
  });

  final EngineClient client;
  final String runId;
  final ResultPending result;
  final Widget? tryOnDevice;
  /// M27 R1: the icon editor, at the top of the left sheet; null: none.
  final Widget? iconEditor;

  /// The app's name, for the document's title "Approve the result: `<app>`" (M25 R1).
  final String? appTitle;

  /// The run's app, for the ribbon's breadcrumb (M29).
  final String? appId;

  @override
  State<ApproveResultScreen> createState() => _ApproveResultScreenState();
}

class _ApproveResultScreenState extends State<ApproveResultScreen> with AppNameLoader {
  final _correction = TextEditingController();
  final _reason = TextEditingController();
  String? _message;
  bool _sending = false;

  /// M16 D2: the latest checks' screenshot, asked once; any failure is no image.
  late final Future<Uint8List?>? _shot = widget.result.hasScreenshot
      ? widget.client
          .screenshot(widget.runId, widget.result.checksRound!)
          .then<Uint8List?>((b) => b, onError: (Object _) => null)
      : null;

  @override
  void initState() {
    super.initState();
    _correction.addListener(_changed);
    _reason.addListener(_changed);
    loadAppName(widget.client, widget.appId);
  }

  void _changed() => setState(() {});

  Future<void> _send(Map<String, dynamic> answer) async {
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      await widget.client.answer(widget.runId, 'result', answer);
      if (mounted) Navigator.of(context).pop(true);
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  void dispose() {
    _correction.dispose();
    _reason.dispose();
    super.dispose();
  }

  /// A section heading, with its (i) when [help] is given (M23 H3); M25: the document's.
  Widget _heading(String s, [HelpTopic? help]) => DocumentHeading(s, help: help);

  Widget _finding(Finding f, TextStyle bodyStyle) => ListTile(
        dense: true,
        title: Text(f.what, style: bodyStyle),
        subtitle: Text('rule ${f.ruleId}: ${f.reason}', style: bodyStyle),
        trailing: f.foundByCode ? const Chip(label: Text('found by code')) : null,
      );

  /// Grouped by Taste and House when the engine sends groups; a plain list from an
  /// engine before M3 (no group at all).
  List<Widget> _findings(List<Finding> findings, TextStyle bodyStyle) {
    if (findings.every((f) => f.group == null)) {
      return [for (final f in findings) _finding(f, bodyStyle)];
    }
    final out = <Widget>[];
    for (final (title, keep) in [
      ('Taste', (Finding f) => f.group == 'taste'),
      ('House', (Finding f) => f.group == 'house'),
      ('Other', (Finding f) => f.group != 'taste' && f.group != 'house'),
    ]) {
      final some = findings.where(keep).toList();
      if (some.isEmpty) continue;
      out.add(Padding(
        padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
        child: Text('$title (${some.length})', style: DocumentStyle.of(context).subheading),
      ));
      out.addAll(some.map((f) => _finding(f, bodyStyle)));
    }
    return out;
  }

  /// A criterion's row; with its check's time when the engine sent one (review F10).
  String _criterionLine(Criterion c, CheckItem? item) {
    if (item == null) return '– ${c.says}: not run';
    final time = item.seconds == null ? '' : ' (${secondsWords(item.seconds!)})';
    if (item.passed) return '✓ ${c.says}$time';
    return '✗ ${c.says}${item.detail.isEmpty ? '' : ': ${item.detail}'}$time';
  }

  /// An information-only check: ✓ when it passed, its detail when not.
  static String infoLine(CheckItem i) => i.passed
      ? '✓ ${i.name} (for information)'
      : '– ${i.name} (for information)${i.detail.isEmpty ? '' : ': ${i.detail}'}';

  /// M11 D2 (ADR-017 section 7): who built it, what it left that was removed or stopped,
  /// and the engine's fixed list of what it could not see. Not called for a native build.
  List<Widget> _outside(OutsideBuild o) => [
        Padding(
          padding: const EdgeInsets.only(top: DocumentStyle.section),
          child: Text('Built by ${builderLabel(o.builder)}'
              '${o.version.isEmpty ? '' : ' (${o.version})'}', key: const Key('built-by')),
        ),
        for (final (i, line) in outsideFactsWords(o).indexed)
          Text(line, key: Key('outside-fact-$i')),
        ExpansionTile(
          title: Row(children: [
            Flexible(
              child: Text('What App Factory could not see (${o.unseen.length})',
                  style: DocumentStyle.of(context).heading),
            ),
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.resultUnseen),
          ]),
          tilePadding: EdgeInsets.zero,
          expandedCrossAxisAlignment: CrossAxisAlignment.start,
          expandedAlignment: Alignment.centerLeft,
          children: [
            for (final (i, line) in o.unseen.indexed) Text('• $line', key: Key('unseen-$i')),
          ],
        ),
      ];

  /// A gating check's line: "✓ loads" or "✗ console: 2 errors"; with its time when the
  /// engine sent one ("✓ flutter-build-debug (21.4 s)", ADR-019 section 7.1).
  static String checkLine(CheckItem c) =>
      '${c.passed ? '✓' : '✗'} ${c.name}${c.detail.isEmpty ? '' : ': ${c.detail}'}'
      '${c.seconds == null ? '' : ' (${secondsWords(c.seconds!)})'}';

  /// M16 D2 (ADR-019 section 12): the screenshot as it is for a web page; for a phone app
  /// tall in a phone-shaped frame with its caption. Nothing while it loads, when there is
  /// none, or when it cannot be fetched or drawn.
  ///
  /// Review F8: the frame and the caption are drawn only once the decoder has produced
  /// a frame (`frameBuilder`); bytes with a PNG signature that do not decode end in
  /// `errorBuilder`, which hides the whole section, not just the picture in it.
  ///
  /// M25 R1/R2: drawn in its own sheet ([shotSheetKey]); [narrow]: centred, at most
  /// [DocumentStyle.shotSheet] wide, with the gap to the document below it.
  ///
  /// M27 R1: with an icon editor the sheet is always there, the editor on top and the
  /// screenshot (once drawn) under it; without one, the sheet comes with the screenshot.
  Widget _screenshot(ResultPending r, {required bool narrow}) {
    final shot = _shot;
    final editor = widget.iconEditor;
    if (shot == null) {
      return editor == null ? const SizedBox.shrink() : _shotSheet(null, narrow: narrow);
    }
    Widget none() => editor == null ? const SizedBox.shrink() : _shotSheet(null, narrow: narrow);
    return FutureBuilder<Uint8List?>(
      future: shot,
      builder: (context, snap) {
        final bytes = snap.data;
        if (bytes == null) return none();
        return Image.memory(
          bytes,
          key: const Key('result-screenshot'),
          fit: BoxFit.contain,
          gaplessPlayback: true,
          frameBuilder: (context, image, frame, sync) {
            if (frame == null && !sync) return none();
            final openable = _openable(bytes, image);
            return _shotSheet(r.isPhone ? _phoneFrame(openable) : _webFrame(openable), narrow: narrow);
          },
          errorBuilder: (_, _, _) => none(),
        );
      },
    );
  }

  /// M29 A4: the screenshot itself, clickable (pointer cursor) to open it large.
  Widget _openable(Uint8List bytes, Widget image) => MouseRegion(
        cursor: SystemMouseCursors.click,
        child: GestureDetector(
          key: const Key('result-screenshot-open'),
          behavior: HitTestBehavior.opaque,
          onTap: () => _openLarge(bytes),
          child: image,
        ),
      );

  /// M29 A4: reads the screenshot's size (decoded already for the page, so from the image
  /// cache) and shows it in a [ScreenshotDialog].
  void _openLarge(Uint8List bytes) {
    final stream = MemoryImage(bytes).resolve(ImageConfiguration.empty);
    late final ImageStreamListener listener;
    listener = ImageStreamListener((info, _) {
      stream.removeListener(listener);
      final size = Size(info.image.width.toDouble(), info.image.height.toDouble());
      info.dispose();
      if (!mounted) return;
      showDialog<void>(
        context: context,
        builder: (_) => ScreenshotDialog(bytes: bytes, pixels: size),
      );
    }, onError: (_, _) => stream.removeListener(listener));
    stream.addListener(listener);
  }

  Widget _shotSheet(Widget? frame, {required bool narrow}) {
    final editor = widget.iconEditor;
    // M58 A1: it lies on the window's white sheet, which draws the paper.
    final sheet = DocumentSheet(
      key: shotSheetKey,
      onGlass: true,
      padding: 0,
      children: [
        if (editor != null)
          Align(alignment: Alignment.centerLeft, child: editor),
        if (editor != null && frame != null) const SizedBox(height: DocumentStyle.section),
        ?frame,
      ],
    );
    if (!narrow) return sheet;
    return Padding(
      padding: const EdgeInsets.only(bottom: DocumentStyle.gap),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: DocumentStyle.shotSheet),
          child: sheet,
        ),
      ),
    );
  }

  Widget _webFrame(Widget image) {
    final colors = Theme.of(context).colorScheme;
    return Align(
        alignment: Alignment.centerLeft,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640, maxHeight: 480),
          child: DecoratedBox(
            key: const Key('web-frame'),
            decoration: BoxDecoration(border: Border.all(color: colors.outlineVariant)),
            child: image,
          ),
        ),
    );
  }

  Widget _phoneFrame(Widget image) {
    final colors = Theme.of(context).colorScheme;
    return Center(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Container(
          key: const Key('phone-frame'),
          width: 240,
          height: 500,
          padding: const EdgeInsets.fromLTRB(10, 22, 10, 22),
          decoration: BoxDecoration(
            color: const Color(0xFF1B1B1D),
            borderRadius: BorderRadius.circular(32),
            border: Border.all(color: colors.outline, width: 1.5),
          ),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(18),
            child: ColoredBox(color: Colors.black, child: Center(child: image)),
          ),
        ),
        const SizedBox(height: DocumentStyle.paragraph),
        Text(phoneShotCaption, textAlign: TextAlign.center, style: DocumentStyle.of(context).note),
      ]),
    );
  }

  /// The closed "Details" section: passing checks, information-only checks, the dropped
  /// findings, and the way to the run's Details screen.
  Widget _details(ResultPending r, List<CheckItem> checks, ColorScheme colors) => ExpansionTile(
        key: const Key('result-details'),
        title: Row(children: [
          Text('Details', style: DocumentStyle.of(context).heading),
          const SizedBox(width: 4),
          const HelpTip(HelpTopic.resultDetails),
        ]),
        tilePadding: EdgeInsets.zero,
        childrenPadding: const EdgeInsets.only(bottom: 8),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        expandedAlignment: Alignment.centerLeft,
        children: [
          for (final c in checks)
            if (c.passed) Text(checkLine(c)),
          for (final i in r.info)
            Text(infoLine(i),
                key: Key('info-${i.name}'), style: TextStyle(color: colors.onSurfaceVariant)),
          if (r.dropped != null) Text(droppedWords(r.dropped!), key: const Key('dropped')),
          if (r.feedback.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text('What the checks told the builder', style: DocumentStyle.of(context).subheading),
            for (final (i, line) in r.feedback.indexed)
              Text(line, key: Key('feedback-$i'), style: DocumentStyle.of(context).code),
          ],
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('open-run-details'),
            onPressed: () => Navigator.of(context).push(instantRoute<void>((_) => RunViewScreen(client: widget.client, runId: widget.runId))),
            icon: const Icon(Icons.info_outline),
            label: const Text("Open the run's details"),
          ),
        ],
      );

  /// M25 R3: the report's headings, paragraphs, lists and code in the document's style.
  Widget _report(ResultPending r, DocumentStyle style) => MarkdownView(
        r.buildSummary,
        bodyStyle: style.body,
        stopAtLine: 'Assumptions:',
        openingParagraphPrefix: 'Build: ',
        headingStyles: [style.heading, style.subheading, style.minorHeading],
        codeStyle: style.code,
        paragraphSpacing: DocumentStyle.paragraph + 4,
        listItemSpacing: DocumentStyle.listItem,
        listIndent: DocumentStyle.listIndent,
        headingSpaceAbove: DocumentStyle.subheadingAbove,
      );

  /// The middle sheet: the title, the report, the checks and criteria, the findings, the
  /// overrides, the assumptions, what App Factory could not see, built on, Details.
  List<Widget> _document(ResultPending r, List<CheckItem> checks, DocumentStyle style, bool full) {
    final builtOn = builtOnWords(r.precedents);
    final app = widget.appTitle?.trim() ?? '';
    return [
      // Without the app's name, not the app bar's words a second time.
      DocumentTitle(app.isEmpty ? 'The result' : 'Approve the result: $app',
          key: const Key('result-title')),
      if (r.buildSummary.isNotEmpty)
        Padding(padding: const EdgeInsets.only(top: DocumentStyle.paragraph), child: _report(r, style)),
      _heading(r.checksPassed == null
          ? 'Checks: none ran'
          : r.checksPassed!
              ? 'Checks: all passed'
              : 'Checks: some failed', HelpTopic.resultChecks),
      for (final c in checks)
        if (!c.passed) Text(checkLine(c)),
      if (r.isPhone)
        Padding(
          padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
          child: Text(criteriaTestsWords(r.testsRestored), key: const Key('criteria-tests')),
        ),
      if (r.criteria.isNotEmpty) ...[
        _heading('Criteria: ${r.criteria.where((c) => r.checkOf(c.id)?.passed == true).length} '
            'of ${r.criteria.length} passed', HelpTopic.resultCriteria),
        for (final c in r.criteria) Text(_criterionLine(c, r.checkOf(c.id))),
      ],
      _heading('Review findings left (${r.findings.length})', HelpTopic.resultFindings),
      if (r.findings.isEmpty) const Text('None.'),
      ..._findings(r.findings, style.body),
      if (r.overridden.isNotEmpty) ...[
        _heading('Rules this run did not apply', HelpTopic.resultOverridden),
        for (final o in r.overridden)
          ListTile(
            dense: true,
            title: Text('${o.ruleId}: ${o.principle}', style: style.body),
            subtitle: Text(o.why, style: style.body),
          ),
      ],
      _heading("The builder's assumptions", HelpTopic.resultAssumptions),
      if (r.assumptions.isEmpty) const Text('None.'),
      for (final a in r.assumptions)
        Padding(
          padding: const EdgeInsets.only(bottom: DocumentStyle.listItem),
          child: Text('• $a'),
        ),
      if (r.outside != null) ..._outside(r.outside!),
      if (builtOn != null)
        Padding(
          padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
          child: Text(builtOn, key: const Key('built-on')),
        ),
      if (full) _details(r, checks, style.colors),
    ];
  }

  /// The right sheet: try it on a device, the cost, Accept, the Correct box, the message.
  List<Widget> _actions(ResultPending r, DocumentStyle style) {
    final correctOk = canCorrect(_correction.text, _reason.text);
    return [
      if (widget.tryOnDevice case final tryIt?) ...[tryIt, const SizedBox(height: DocumentStyle.paragraph)],
      _heading('Cost', HelpTopic.resultCost),
      Text('Cost so far: ${r.cost.label}', key: const Key('cost')),
      const SizedBox(height: DocumentStyle.section),
      Row(children: [
        FilledButton(
          key: const Key('accept'),
          onPressed: _sending ? null : () => _send({'decision': 'accept'}),
          child: const Text('Accept'),
        ),
        const SizedBox(width: 4),
        const HelpTip(HelpTopic.resultAccept),
      ]),
      _heading('Or correct it', HelpTopic.resultCorrect),
      TextField(
        key: const Key('correction'),
        controller: _correction,
        style: style.body,
        maxLines: null,
        decoration: const InputDecoration(labelText: 'What should change'),
      ),
      TextField(
        key: const Key('reason'),
        controller: _reason,
        style: style.body,
        maxLines: null,
        decoration: const InputDecoration(labelText: 'Why (needed: it becomes a proposed rule)'),
      ),
      const SizedBox(height: 12),
      if (_message != null)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text(_message!, key: const Key('message'), style: TextStyle(color: style.colors.error)),
        ),
      Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton(
          key: const Key('correct'),
          onPressed: _sending || !correctOk
              ? null
              : () => _send({
                    'decision': 'correct',
                    'correction': _correction.text.trim(),
                    'reason': _reason.text.trim(),
                  }),
          child: const Text('Correct'),
        ),
      ),
    ];
  }

  /// M58 A1 (Jan): one window: the glass pane on the left holds the actions (try it, the
  /// cost, Accept, the Correct box, the message); the white sheet holds the document, the
  /// screenshot's column (with the icon editor) right of it when both fit, else under it.
  Widget _window(ResultPending r, List<Widget> document, List<Widget> actions) {
    return ApprovalWindow(
      title: 'Approve the result',
      crumb: appName,
      paneKey: actionsKey,
      // M25 R1: the screenshot stays in view while the document scrolls.
      scrollTogether: false,
      pane: actions,
      columns: [
        (key: documentKey, maxWidth: DocumentStyle.textSheet, children: document),
        (
          key: const Key('result-shot-column'),
          maxWidth: DocumentStyle.shotSheet,
          children: [_screenshot(r, narrow: false)],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.result;
    final full = ViewLevel.of(context) == DesktopView.full;
    // Criterion checks show as criteria lines when the criteria are known.
    final checks = [
      for (final c in r.checks)
        if (r.criteria.isEmpty || !c.name.startsWith('criterion:')) c,
    ];
    final style = DocumentStyle.of(context);
    final document = _document(r, checks, style, full);
    return FactoryScaffold(
      title: 'Approve the result',
      crumb: appName,
      // M58 A1: the back arrow and the names at the top of the glass pane.
      ownHeader: true,
      backgroundColor: style.page,
      // The pane's controls take the glass's theme (light text on the glass).
      body: Builder(builder: (context) {
        return _window(r, document, _actions(r, DocumentStyle(GlassPanel.themeOf(context))));
      }),
    );
  }
}

/// M29 A4: the result's screenshot alone in a [DocumentDialog], as large as the window
/// allows with the aspect kept and at most [maxEnlarge] times its own size (a small
/// screenshot is not blown up). Plain image: nothing in it is read as text.
class ScreenshotDialog extends StatelessWidget {
  const ScreenshotDialog({super.key, required this.bytes, required this.pixels});

  final Uint8List bytes;

  /// The screenshot's own size in pixels.
  final Size pixels;

  static const double maxEnlarge = 2;

  /// Room the dialog's title row takes above the image (title, close button, gap).
  static const double _titleRoom = 48 + DocumentStyle.titleBelow;

  /// The image's drawn size in a window of [window]: the dialog's margins and padding
  /// taken off, the aspect kept, never more than [maxEnlarge] times [pixels].
  static Size drawnSize(Size pixels, Size window) {
    const pad = DocumentStyle.dialogPadding;
    final margin = DocumentStyle.pageMargin(window.width);
    final maxW = window.width - 2 * margin - 2 * pad;
    final maxH = window.height - 2 * margin - _titleRoom - 2 * pad;
    if (pixels.width <= 0 || pixels.height <= 0 || maxW <= 0 || maxH <= 0) return Size.zero;
    final scale = math.min(maxEnlarge, math.min(maxW / pixels.width, maxH / pixels.height));
    return Size(pixels.width * scale, pixels.height * scale);
  }

  @override
  Widget build(BuildContext context) {
    final drawn = drawnSize(pixels, MediaQuery.sizeOf(context));
    return DocumentDialog(
      title: 'Screenshot',
      closeKey: const Key('result-screenshot-close'),
      // As wide as the image and its padding, never narrower than the title row needs.
      width: math.max(320, drawn.width + 2 * DocumentStyle.dialogPadding),
      children: [
        Center(
          child: Image.memory(
            bytes,
            key: const Key('result-screenshot-large'),
            width: drawn.width,
            height: drawn.height,
            fit: BoxFit.contain,
            gaplessPlayback: true,
            filterQuality: FilterQuality.medium,
          ),
        ),
      ],
    );
  }
}
