// The Run view (D4): the live diagram, the run's status and its stage log, and the way
// into the two approval screens. Layout follows Spike B's `LiveRunView`
// (spikes/b_flutter/lib/live_run_view.dart): status line, diagram, log newest first.
// D16 (ADR-009): a progress bar "Criteria: 7 of 11" while build or checks runs. A guard
// stop's reason (`loop: ...`, `stall: ...`) shows in the status line as a cap stop's does.
// M14 D1 (ADR-018 section 1.1): decisions and exceptions only. The diagram, the full stage
// log and the run id moved to the Details screen (the `details` button); the list here,
// "What happened", holds approvals, layout picks, guard stops, stops, finishes, resumes
// and keyword-only notes. The title is the run's request or idea (data, plain text).
// M27 V1 (ADR-028 section 5) put a small copy of the flow diagram on the run page; M29 A3
// (Jan, 12 December) took it out again: the Stages view beside the document has the chart.
// M29 A2: the status is a chip in the run's pastel pair (runColor), as on its card.
// M27 N3/N4 (ADR-028 section 6): one page in two panes, in the easy view too. Left, the
// document column (at most 560 px): status, What happened, then "Details" with
// two buttons, Stages and Trace. Right, the chosen view (run_details.dart), filling the
// rest and scrolling inside itself. Narrower than 1200 px: one column, the view under the
// document at a fixed height. The Details button and its screen are retired.
// M41 V1 (docs/milestones/M41.criteria.md): the left column is glass (GlassPanel) on the
// navy page, no white sheet; "What happened" is the run's metro line (run_timeline.dart):
// each stage's start, the approvals, the stops and the finish, newest first.
// M60 B3: a stopped or interrupted run's pane has a card with Fix & restart and Delete
// (unblock.dart).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/icon_models.dart';
import '../engine/models.dart';
import '../engine/run_progress.dart';
import 'app_icon.dart';
import 'document_page.dart';
import 'glass.dart';
import 'mark_done.dart';
import 'help.dart';
import 'approve_result.dart';
import 'ribbon.dart';
import 'try_on_device.dart';
import 'approve_spec.dart';
import 'dashboard_screen.dart' show pearlRow, runTitle;
import 'app_name.dart';
import 'run_details.dart';
import 'run_timeline.dart';
import 'segmented_pill.dart';
import 'unblock.dart';
import 'words.dart';
import 'routes.dart';

/// The approval page [view] waits at (the spec or the result), or null when it waits for
/// neither. The run view's "Answer" and an outstanding item (M23) both open it.
Widget? approvalScreen(EngineClient client, RunView view) {
  final runId = view.summary.runId;
  if (view.specPending case final spec?) {
    return ApproveSpecScreen(client: client, runId: runId, spec: spec, appId: view.summary.appId);
  }
  if (view.resultPending case final result?) {
    return ApproveResultScreen(
      client: client,
      runId: runId,
      result: result,
      // M18 task 2 (ADR-021 section 1): a phone app can be tried on a device here.
      tryOnDevice: result.isPhone ? TryOnDevice(runId: runId, isPhone: true, client: client) : null,
      // M18 task 4 (ADR-021 section 4): a phone app's icon, its model and cost; M27 R1:
      // in the left pane above the screenshot.
      iconEditor: result.isPhone ? AppIcon(client: client, runId: runId, info: IconInfo.of(view.pending)) : null,
      // M25 R1: "Approve the result: <app>".
      appTitle: resultTitle(view.summary),
      appId: view.summary.appId,
    );
  }
  return null;
}

/// The name on the result approval's title (M25 R1): the phone idea's title, else the
/// request or the idea's first line, cut at 80 characters; null when the run has none.
String? resultTitle(RunSummary s) {
  final named = s.source.isPhone ? s.source.title?.trim() ?? '' : '';
  final line = [
    named,
    s.request ?? '',
    s.idea ?? '',
  ].map((t) => t.trim().split('\n').first.trim()).firstWhere((t) => t.isNotEmpty, orElse: () => '');
  if (line.isEmpty) return null;
  return line.length > 80 ? '${line.substring(0, 79)}…' : line;
}

/// M48 V1: an opened run's glass pane, 2/3 of the glass column's width before M48 (the
/// 560 px document column less its left margin) in a window [width] wide.
double runPaneWidth(double width) => (_RunViewScreenState.documentColumn - DocumentStyle.pageMargin(width)) * 2 / 3;

class RunViewScreen extends StatefulWidget {
  const RunViewScreen({super.key, required this.client, required this.runId});

  final EngineClient client;
  final String runId;

  @override
  State<RunViewScreen> createState() => _RunViewScreenState();
}

class _RunViewScreenState extends State<RunViewScreen> with AppNameLoader {
  EngineGraph? _graph;
  RunView? _view;
  RunProgress _progress = const RunProgress();

  /// M62: the same progress for the stage log's dialog, which outlives a rebuild.
  final _live = ValueNotifier(const RunProgress());
  StreamSubscription<EngineEvent>? _sub;
  String? _error;
  bool _reloading = false;

  static const _reloadOn = {'waiting_for_approval', 'approval_given', 'run_stopped', 'run_finished', 'run_resumed'};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final graph = await widget.client.graph();
      final view = await widget.client.run(widget.runId);
      if (!mounted) return;
      setState(() {
        _graph = graph;
        _view = view;
        _progress = RunProgress.fromView(view);
        _live.value = _progress;
        _error = null;
      });
      unawaited(loadAppName(widget.client, view.summary.appId));
      _sub = widget.client
          .events(runId: widget.runId)
          .listen(
            _onEvent,
            onError: (Object err) {
              if (mounted) setState(() => _error = '$err');
            },
          );
    } on Object catch (err) {
      if (mounted) setState(() => _error = '$err');
    }
  }

  void _onEvent(EngineEvent e) {
    if (e.runId != widget.runId) return;
    setState(() => _progress = _progress.apply(e));
    _live.value = _progress;
    // An install approval (ADR-021 section 1) changes nothing the view shows.
    if (_reloadOn.contains(e.type) && e.data['kind'] != 'install') _reloadView();
  }

  Future<void> _reloadView() async {
    if (_reloading) return;
    _reloading = true;
    try {
      final view = await widget.client.run(widget.runId);
      if (mounted) setState(() => _view = view);
    } on Object catch (err) {
      if (mounted) setState(() => _error = '$err');
    } finally {
      _reloading = false;
    }
  }

  Future<void> _openApproval() async {
    final view = _view;
    if (view == null) return;
    final screen = approvalScreen(widget.client, view);
    if (screen == null) return;
    await Navigator.of(context).push(instantRoute<void>((_) => screen));
    await _reloadView();
  }

  /// M60 B3: asks, then restarts the run at its stopped stage.
  Future<void> _restart(String stage) async {
    final view = _view;
    if (view == null) return;
    try {
      if (await restartRun(context, widget.client, view.summary, stage, stageRows: view.stages.length)) {
        await _reloadView();
      }
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _error = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  /// M60 B3: asks, naming the run, then deletes it and goes back (or shows it deleted).
  Future<void> _delete() async {
    final view = _view;
    if (view == null) return;
    try {
      if (!await deleteRun(context, widget.client, view.summary, appTitle: appName)) return;
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _error = e.message);
      return;
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
      return;
    }
    if (!mounted) return;
    final nav = Navigator.of(context);
    if (nav.canPop()) {
      nav.pop();
    } else {
      await _reloadView();
    }
  }

  /// M60 B3: where a stopped or interrupted run stopped, what restart does, and the two
  /// actions, as a pearl card (the To do look).
  Widget _unblockCard(BuildContext context, RunView view, EngineGraph graph) {
    final s = view.summary;
    final stage = stageWords(s.currentStage, graph);
    final body = DocumentStyle.of(context).body;
    return Padding(
      key: const Key('run-unblock'),
      padding: const EdgeInsets.only(top: 12),
      child: PearlCard(
        padding: const EdgeInsets.fromLTRB(16, 12, 12, 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Icon(Icons.block, size: 20, color: PearlCard.muted),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                s.status == 'interrupted' ? 'Interrupted at $stage' : 'Stopped at $stage',
                key: const Key('run-unblock-title'),
                style: body.copyWith(color: PearlCard.text, fontWeight: FontWeight.w600),
              ),
            ),
          ]),
          const SizedBox(height: 6),
          Text(restartWords(s, stage),
              key: const Key('run-unblock-words'), style: body.copyWith(color: PearlCard.muted, fontSize: 14)),
          const SizedBox(height: 8),
          SizedBox(
            width: double.infinity,
            child: Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
            TextButton(
              key: const Key('run-delete'),
              onPressed: _delete,
              style: TextButton.styleFrom(foregroundColor: deleteRed),
              child: const Text('Delete'),
            ),
            GlassButton(key: const Key('run-restart'), onPressed: () => _restart(stage), child: const Text('Fix & restart')),
          ]),
          ),
        ]),
      ),
    );
  }

  RunPaneView _showing = RunPaneView.stages;

  /// N3: two panes from this width; one column below it.
  static const double twoPanes = 1200;

  /// N3: the document column's width at most, and the view's height in one column.
  static const double documentColumn = 560;
  static const double narrowViewHeight = 640;

  /// M41 V1: the room inside the glass column.
  static const double glassPadding = 24;

  @override
  void dispose() {
    _sub?.cancel();
    _live.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final graph = _graph, view = _view;
    return FactoryScaffold(
      // The request or idea is data: plain text, one line.
      title: appName == null ? _title(view) : _page(view),
      titleKey: const Key('run-title'),
      crumb: appName,
      onRefresh: _reloadView,
      // M48 V2: the back arrow and "title > run" sit at the top of the glass pane.
      ownHeader: true,
      body: graph == null || view == null
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                // Still loading or failed: the way back stays at the top left.
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, headerTop, headerSide, 0),
                  child: _header(context, view),
                ),
                Expanded(
                  child: Center(
                    child: _error != null ? Text(_error!, key: const Key('error')) : const CircularProgressIndicator(),
                  ),
                ),
              ],
            )
          : _document(context, LayoutBuilder(builder: (context, c) => _panes(context, c.maxWidth, graph, view))),
    );
  }

  /// M48 V2: the back arrow (on a pushed page) and "app > run", as the ribbon drew them.
  /// M54 T1 (Jan): back arrow, a thin divider, the app's name on the first line and
  /// "› " + the run's name on the second, both in full: they wrap, never "…".
  Widget _header(BuildContext context, RunView? view) {
    final pushed = ModalRoute.of(context)?.impliesAppBarDismissal ?? false;
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    final app = appName?.trim() ?? '';
    // M59 (Jan: "this is tautology … Speedometer should only appear once, as the title"): the
    // second line names the run by its id when its own name is only the app's name again (or
    // it has none); a run with its own words (a fix, a feature) keeps them.
    final own = view == null ? '' : runTitle(view.summary, const []).trim();
    final title = app.isEmpty ? _title(view) : app;
    // M62 (Jan): the run's id always sits under the title, in the pane; the run's own words
    // (a fix, a feature) follow only when they say more than the title (not the same, not
    // the idea's text it was cut from).
    final t = title.toLowerCase(), o = own.toLowerCase();
    // A long title that the own words start with is the idea's text cut short.
    final ownLine =
        view == null ||
            own.isEmpty ||
            own == view.summary.runId ||
            o == t ||
            t.startsWith(o) ||
            (t.length >= 40 && o.startsWith(t))
        ? null
        : own;
    final id = view == null ? 'Run' : 'Run ${view.summary.runId}';
    final runStyle = text.titleMedium?.copyWith(color: muted);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        ConstrainedBox(
          key: const Key('run-header'),
          constraints: const BoxConstraints(minHeight: headerHeight),
          child: Row(
            children: [
              if (pushed) ...[
                const BackButton(key: Key('ribbon-back')),
                const SizedBox(width: 4),
                Container(key: const Key('run-header-sep'), width: 1, height: 40, color: GlassColors.edge),
                const SizedBox(width: 12),
              ],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: app.isEmpty
                      ? [
                          Text(title, key: const Key('run-title'), style: text.titleLarge),
                          SelectableText(id, key: const Key('run-id'), style: runStyle),
                        ]
                      : [
                          Text(app, key: const Key('ribbon-crumb'), style: text.titleLarge),
                          Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('› ', key: const Key('ribbon-crumb-sep'), style: runStyle),
                              Expanded(
                                child: Text(ownLine ?? id, key: const Key('run-title'), style: runStyle),
                              ),
                            ],
                          ),
                          if (ownLine != null) SelectableText(id, key: const Key('run-id'), style: runStyle),
                        ],
                ),
              ),
            ],
          ),
        ),
        const Divider(key: Key('run-header-rule'), height: 24, thickness: 1, color: GlassColors.edge),
      ],
    );
  }

  /// N3: the document column and the view, side by side or one under the other.
  /// M48 V1, V3: side by side they are one window (GlassWindow), its top at the title
  /// bar's bottom; the side and bottom margins stay.
  Widget _panes(BuildContext context, double width, EngineGraph graph, RunView view) {
    final margin = DocumentStyle.pageMargin(width);
    final details = RunDetailsPane(
      client: widget.client,
      runId: widget.runId,
      graph: graph,
      view: view,
      progress: _progress,
      showing: _showing,
    );
    // M41 V1: the column is glass on the navy page; its stations run as a metro line.
    // M48 V2: the header first, at the glass's top left (the back arrow brings its own
    // room); what follows keeps the glass's 24 px inset.
    Widget column() => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _header(context, view),
        Padding(
          padding: const EdgeInsets.only(left: glassPadding - 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _body(context, graph, view)),
        ),
      ],
    );
    if (width >= twoPanes) {
      return Padding(
        padding: EdgeInsets.fromLTRB(margin, 0, margin, margin),
        child: GlassWindow(
          paneWidth: runPaneWidth(width),
          paneKey: const Key('run-document'),
          sheetKey: const Key('run-view-pane'),
          pane: SingleChildScrollView(
            key: const Key('run-document-scroll'),
            primary: false,
            padding: const EdgeInsets.fromLTRB(12, 12, glassPadding, glassPadding),
            child: column(),
          ),
          sheet: details,
        ),
      );
    }
    // Narrow: the glass over the sheet, as before; the glass's top at the bar's bottom.
    return SingleChildScrollView(
      key: const Key('run-document-scroll'),
      primary: false,
      padding: EdgeInsets.fromLTRB(margin, 0, margin, margin),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.topLeft,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: DocumentStyle.textSheet),
              child: GlassPanel(
                key: const Key('run-document'),
                padding: const EdgeInsets.fromLTRB(12, 12, glassPadding, glassPadding),
                child: column(),
              ),
            ),
          ),
          const SizedBox(height: DocumentStyle.gap),
          SizedBox(
            height: narrowViewHeight,
            child: MilkyPanel(key: const Key('run-view-pane'), child: details),
          ),
        ],
      ),
    );
  }

  /// N3: "Details" and its two views. M54 S1: a segmented pill on the glass, the one
  /// showing filled white; each keeps its (i).
  Widget _viewButtons() => Align(
    alignment: Alignment.centerLeft,
    child: SegmentedPill<RunPaneView>(
      key: const Key('details-switch'),
      onGlass: true,
      selected: _showing,
      onSelected: (v) => setState(() => _showing = v),
      segments: const [
        PillSegment(RunPaneView.stages, 'Stages', key: Key('show-stages'), help: HelpTopic.detailsStages),
        PillSegment(RunPaneView.trace, 'Trace', key: Key('show-trace'), help: HelpTopic.detailsTrace),
      ],
    ),
  );

  /// M25 R4: the run view takes the document page's background, body text and heading
  /// style; its layout (a status line, the list filling the height) stays as it was.
  static Widget _document(BuildContext context, Widget child) {
    final style = DocumentStyle.of(context);
    return ColoredBox(
      color: style.page,
      child: DefaultTextStyle.merge(
        style: style.body,
        child: ListTileTheme.merge(titleTextStyle: style.body, leadingAndTrailingTextStyle: style.note, child: child),
      ),
    );
  }

  /// M29: after the app's name, a follow-up's request ("Speedometer > add a due date"),
  /// else "Run" (a new app's idea is long, and the app's name already says it).
  static String _page(RunView? view) {
    final s = view?.summary;
    final request = s == null || s.kind == 'new' ? '' : (s.request ?? '').trim().split('\n').first.trim();
    return request.isEmpty ? 'Run' : request;
  }

  static String _title(RunView? view) {
    final s = view?.summary;
    final what = s?.request ?? s?.idea;
    return what == null || what.trim().isEmpty ? 'Run' : what;
  }

  Widget _criteriaBar(CriteriaProgress p) => Padding(
    key: const Key('criteria-progress'),
    padding: const EdgeInsets.only(top: 8),
    child: Row(
      children: [
        // M48 V1: the narrower pane; the label wraps rather than overflow.
        Flexible(child: Text('Criteria: ${p.passed} of ${p.total}', key: const Key('criteria-progress-label'))),
        const SizedBox(width: 4),
        const HelpTip(HelpTopic.runCriteriaProgress),
        const SizedBox(width: 8),
        Expanded(
          child: LinearProgressIndicator(
            // Never null: a null value would spin instead of showing "none yet".
            value: p.total > 0 ? (p.passed / p.total).clamp(0.0, 1.0) : 0,
          ),
        ),
      ],
    ),
  );

  /// N3: the document column's sections, top to bottom.
  List<Widget> _body(BuildContext context, EngineGraph graph, RunView view) {
    final colors = Theme.of(context).colorScheme;
    final now = _progress.current;
    final happened = RunTimeline.stations(_progress.log);
    // M48 S1 (Jan): the status as calm rows, a muted label and its value, not one line.
    final facts = [
      if (now != null) ('status-now', 'Now', stageWords(now, graph)),
      ('status-cost', 'Cost', view.summary.cost.label),
      if (view.summary.stopReason != null)
        ('status-stopped', 'Reason', stopWhy(view.summary.stopReason, failures: retryFailures(view.stages))),
    ];
    final muted = TextStyle(color: colors.onSurfaceVariant);
    final waiting = view.waitingFor;
    return [
      // M29 A2: the status as a chip in its run's pastel pair (the same as its card).
      // M48 A2 (Jan): the state as a section heading, as Details, with points under it.
      DocumentHeading(
        statusChipWords(view.summary.status),
        key: const Key('run-status-chip'),
        help: HelpTopic.runStatus,
      ),
      Column(
        key: const Key('status'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (key, label, value) in facts)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(width: 16, child: Text('•', style: muted)),
                  SizedBox(width: 64, child: Text(label, style: muted)),
                  Expanded(child: Text(value, key: Key(key))),
                ],
              ),
            ),
        ],
      ),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            _error!,
            key: const Key('error'),
            style: TextStyle(color: colors.error),
          ),
        ),
      // M48 A3 (Jan): the action as a pearl card with a dark button, as a To do item.
      if (waiting != null)
        Padding(
          key: const Key('run-action'),
          padding: const EdgeInsets.only(top: 12),
          child: pearlRow(
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.how_to_reg),
              title: Text(waiting == 'spec' ? 'Answer the spec' : 'Answer the result'),
              subtitle: const Text('The run waits for you'),
              onTap: _openApproval,
              trailing: GlassButton(key: const Key('answer'), onPressed: _openApproval, child: const Text('Answer')),
            ),
          ),
        ),
      // M56 D1 (ADR-033): the question "Mark the idea done in the ideas repo" and its result.
      if (view.summary.status == 'delivered')
        MarkDoneLine(client: widget.client, runId: widget.runId, detail: appName ?? ''),
      if (canUnblock(view.summary.status)) _unblockCard(context, view, graph),
      if (_progress.showsCriteria) _criteriaBar(_progress.criteria!),
      // M48 V4 (Jan): Details (Stages, Trace) above What happened.
      const DocumentHeading('Details', help: HelpTopic.runDetails),
      // M62 (Jan): the stage log under the Stages / Trace switch, on the glass.
      _viewButtons(),
      Row(
        children: [
          TextButton(
            key: const Key('stage-log'),
            onPressed: () => showStageLog(context, _live, graph),
            child: const Text('Stage log'),
          ),
          const HelpTip(HelpTopic.detailsStageLog),
        ],
      ),
      const DocumentHeading('What happened (newest first)', help: HelpTopic.runWhatHappened),
      // M41 V1: the run's stations (stage starts, approvals, stops) as a metro line.
      if (happened.isEmpty)
        const Text('Nothing to decide or note yet.', key: Key('nothing-happened'))
      else
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: RunTimeline(
            key: const Key('what-happened'),
            log: _progress.log,
            graph: graph,
            running: !_progress.over,
          ),
        ),
    ];
  }
}
