// M23 S3 (docs/milestones/M23.criteria.md, ADR-026): the desktop's first screen, in the
// document style of M22. "To do": every outstanding item, one click to its page (the
// shell's [OutstandingFeed], so the bell and this list agree). "Recent apps": the 5 latest
// by `updated_at`, each opening the app. "Usage": `GET /metrics` in words; an unknown cost
// is said as such, never $0. A "New idea" button. Apps and metrics are read again each
// time the feed is.
// M26 D1: Usage as a two-column table (label and its (i) left, the values in one aligned
// column right) and "Recent runs" under it: the 8 latest, newest first, each opening its
// run, with its app or idea, its status in words and its time.
// M27 C1, C2 (docs/milestones/M27.criteria.md, ADR-028): the rows of Recent apps and Recent
// runs as cards of one height each, in their state's colour (appColor, runColor).
// M27 N2: every date as shortDate (dd.MM.yy HH:mm): the runs' and the To do items'.
// M34 D1–D5 (docs/milestones/M34.criteria.md): no page title and no "New idea" button (the
// rail has it); To do, Recent apps and Recent runs show 3 each and a "Show all" that opens
// their tab; Recent apps and Recent runs side by side with a divider; the usage chart above
// the Usage table and the live board under it; an optional full-width band above the
// columns (the production line).
// M35 S1, S2, U2 (docs/milestones/M35.criteria.md): the metrics leave the Usage table for a
// sidebar of indicators on frosted glass (dashboard_sidebar.dart), right of the two columns
// under the band, or one wrapping row under the band below [sidebarBreakpoint]. Usage keeps
// its heading and chart.
// M36 G1, G2 (docs/milestones/M36.criteria.md): the band on glass like the sidebar; the
// sidebar in the top-right corner, level with the band, the band and columns left of it.
// M37 D1–D5 (docs/milestones/M37.criteria.md): Recent apps and Recent runs as tinted glass
// in their state's colour; the To do buttons as [GlassButton]s; the To do and Usage columns
// equally tall (M49: [DashboardGrid]); the running processes in a full-width white card under
// the columns, read from the same `/board` poll as Live ([BoardPoll]). (M42: S1's cloud,
// Refresh and bell left the sidebar's top for the title bar.)
// M40 R1 (docs/milestones/M40.criteria.md): the running processes leave their card: their
// items ([RunningItems]) fill the space the equal-height columns leave under Live in the
// Usage column.
// M43 F3–F5 (docs/milestones/M43.criteria.md): the running items leave Live for the navy under
// the To do card, each its own glass tile; the right card's heading level with "To do"; each
// To do item on its own pearl card.
// M49 R1–R7 (docs/milestones/M49.criteria.md): with two columns the running items are pills
// in rows at the bottom, a quarter of the To do card wide, four under each card and one under
// the sidebar; the cards and the sidebar run down to the bottom margin ([DashboardGrid]).
// Wide enough, a third card, "Running", holds them instead. One column as in M48.
import 'dart:math' as math;

import 'package:flutter/foundation.dart' show listEquals;
import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'app_thumb.dart';
import 'app_view.dart';
import 'board_view.dart';
import 'dashboard_sidebar.dart';
import 'dates.dart';
import 'apps_screen.dart';
import 'document_page.dart';
import 'help.dart';
import 'notifications.dart';
import 'outstanding_actions.dart';
import 'ribbon.dart';
import 'routes.dart';
import 'run_view.dart';
import 'production_line.dart';
import 'status_colors.dart';
import 'title_bar.dart';
import 'usage_chart.dart';
import 'view_level.dart';
import 'words.dart';

/// How many apps "Recent apps" shows (M34 D2).
const recentAppsShown = 3;

/// How many runs "Recent runs" shows (M34 D2).
const recentRunsShown = 3;

/// How many items "To do" shows at least (M34 D2); M51 T1: more when they fit.
const todoShown = 3;

/// M49 R8: the most padding inside a Dashboard card (the other pages keep 48).
const double cardPaddingMax = 40;

/// The verb on an item's button.
String outstandingVerb(String kind) => switch (kind) {
  'spec' => 'Answer',
  'result' => 'Approve',
  'resume' => 'Resume',
  'request' => 'Start',
  'rule' => 'Decide',
  'pitch' => 'Look',
  'setup' => 'Finish',
  'mark_done' => 'Approve',
  _ => 'Open',
};

/// "1,234,567".
String groupDigits(int n) {
  final s = n.abs().toString();
  final out = StringBuffer(n < 0 ? '-' : '');
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) out.write(',');
    out.write(s[i]);
  }
  return out.toString();
}

/// "14 min", "1 h 05 min".
String minutesWords(double minutes) {
  final m = minutes.round();
  if (m < 60) return '$m min';
  return '${m ~/ 60} h ${(m % 60).toString().padLeft(2, '0')} min';
}

/// A run's status in words for "Recent runs": a stopped run says why (M24 B3).
String runStatusWords(RunSummary r) {
  final words = r.status == 'stopped' ? stopWords(r.stopReason) : statusWords(r.status);
  return words.isEmpty ? words : words[0].toUpperCase() + words.substring(1);
}

/// What "Recent runs" calls a run: its app's title, else the phone idea's title, else the
/// idea or the request, else the run's id.
String runTitle(RunSummary r, List<AppSummary> apps) {
  for (final a in apps) {
    if (a.appId == r.appId && a.title.trim().isNotEmpty) return a.title;
  }
  for (final text in [if (r.source.isPhone) r.source.title, r.idea, r.request]) {
    if (text != null && text.trim().isNotEmpty) return text.trim();
  }
  return r.runId;
}

/// M27 C2: a recent app's or run's row as a card in its state's colour, a gap below.
/// Jan (11 December): padding inside the card, and more room between cards.
/// M48 A1: shared with a run's view (its action).
/// M38 M3: the card is frosted pearl, dark text; the state is the dot of [_statusLine].
Widget pearlRow(Widget tile) => Padding(
  padding: const EdgeInsets.only(bottom: 12),
  child: PearlCard(
    padding: const EdgeInsets.fromLTRB(14, 6, 10, 6),
    child: Builder(
      builder: (context) {
        final body = DocumentStyle.of(context).body;
        // Its own Material, so the tile's hover and splash draw on the pearl.
        return Material(
          type: MaterialType.transparency,
          child: ListTileTheme.merge(
            // M64: dark mode's light text from the sheets' palette.
            titleTextStyle: body.copyWith(color: PearlCard.textOf(context), fontWeight: FontWeight.w600),
            subtitleTextStyle: body.copyWith(color: PearlCard.mutedOf(context), fontSize: 14),
            iconColor: PearlCard.mutedOf(context),
            child: tile,
          ),
        );
      },
    ),
  ),
);

class DashboardScreen extends StatefulWidget {
  const DashboardScreen({
    super.key,
    required this.client,
    required this.feed,
    this.onNewIdea,
    this.onLoaded,
    this.onOpenModelSettings,
    this.onOpenSetup,
    this.onShowInbox,
    this.onShowApps,
    this.onShowRuns,
    this.band,
    this.onOpenProduction,
  });

  final EngineClient client;
  final OutstandingFeed feed;

  /// Unused since M34 D1 (the page has no "New idea" button); kept for the shell's call.
  final VoidCallback? onNewIdea;

  /// M34 D2: "Show all" under To do, Recent apps and Recent runs: the shell opens the
  /// Inbox, Apps and Runs tab. Null: the button is shown but does nothing.
  final VoidCallback? onShowInbox;
  final VoidCallback? onShowApps;
  final VoidCallback? onShowRuns;

  /// M34 D2: shown full width above the page's two columns. Null: the production line
  /// (D6) of the apps and runs read here.
  final Widget? band;

  /// M34 D6: a tap on the production line away from a marker opens the Production tab.
  final VoidCallback? onOpenProduction;

  /// Called after every load of the app list that succeeds (the shell's start-up decision).
  final ValueChanged<List<AppSummary>>? onLoaded;

  /// The setup checklist's link to the model server settings.
  final VoidCallback? onOpenModelSettings;

  /// M63 T1: Finish the setup opens Settings with the checklist in its pane; null: the
  /// checklist's own page.
  final VoidCallback? onOpenSetup;

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  List<AppSummary>? _apps;
  Metrics? _metrics;

  /// The latest runs, newest first; null with [_runsRead]: the engine did not answer.
  List<RunSummary>? _runs;
  bool _runsRead = false;
  bool _metricsRead = false;
  String? _error;
  String? _message;
  bool _opening = false;
  int _load = 0;

  /// M37 D4: one `/board` poll for Live and the running processes.
  late BoardPoll _board;

  /// M51 T1: how many to-dos the To do card shows: as many as fit above Recent apps, at
  /// least [todoShown]. Set from [DashboardGrid]'s room after a layout ([_fitTodo]).
  int _todoFit = todoShown;

  /// The card's room for which [_todoFit] + 1 rows did not fit: not tried again there.
  ({double room, int count})? _todoOver;
  bool _fitting = false;
  ({double slack, double room})? _todoRoom;

  /// One key per to-do row shown, to measure the rows.
  final List<GlobalKey> _todoRows = [];

  @override
  void initState() {
    super.initState();
    _board = BoardPoll(client: widget.client);
    widget.feed.addListener(_reload);
    _reload();
  }

  @override
  void didUpdateWidget(DashboardScreen old) {
    super.didUpdateWidget(old);
    if (old.feed != widget.feed) {
      old.feed.removeListener(_reload);
      widget.feed.addListener(_reload);
    }
    if (old.client != widget.client) {
      _board.dispose();
      _board = BoardPoll(client: widget.client);
    }
  }

  @override
  void dispose() {
    widget.feed.removeListener(_reload);
    _board.dispose();
    super.dispose();
  }

  Future<void> _reload() async {
    final load = ++_load;
    try {
      final apps = [...await widget.client.apps()]..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
      Metrics? metrics;
      try {
        metrics = await widget.client.metrics();
      } on Object {
        metrics = null; // the usage section says it is not available
      }
      List<RunSummary>? runs;
      try {
        runs = [...await widget.client.runs()]..sort((a, b) => b.createdAt.compareTo(a.createdAt));
      } on Object {
        runs = null; // "Recent runs" says it could not read them
      }
      if (!mounted || load != _load) return;
      setState(() {
        _apps = apps;
        _metrics = metrics;
        _metricsRead = true;
        _runs = runs;
        _runsRead = true;
        _error = null;
      });
      widget.onLoaded?.call(apps);
    } on Object catch (e) {
      if (mounted && load == _load) setState(() => _error = e is EngineRefused ? e.message : '$e');
    }
  }

  Future<void> _openItem(Outstanding item) async {
    setState(() {
      _opening = true;
      _message = null;
    });
    final message = await openOutstanding(
      context,
      widget.client,
      item,
      onOpenModelSettings: widget.onOpenModelSettings,
      onOpenSetup: widget.onOpenSetup,
    );
    if (!mounted) return;
    setState(() {
      _opening = false;
      _message = message;
    });
    await widget.feed.refresh();
  }

  Future<void> _openApp(String appId) async {
    setState(() => _message = null);
    await pushInstant<void>(context, (_) => AppViewScreen(client: widget.client, appId: appId));
    await widget.feed.refresh();
  }

  Future<void> _openRun(String runId) async {
    setState(() => _message = null);
    await pushInstant<void>(context, (_) => RunViewScreen(client: widget.client, runId: runId));
    await widget.feed.refresh();
  }

  Widget _todo(ThemeData theme) {
    final items = widget.feed.items;
    return Column(
      key: const Key('todo'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (items == null && widget.feed.error == null) const LinearProgressIndicator(),
        if (items != null && items.isEmpty)
          const Text(
            'Nothing to do. When a run needs you (a spec to answer, a result to '
            'approve), it shows here and on the bell.',
          ),
        // M43 F5: each on its own pearl card, as Recent apps and Recent runs.
        for (final (n, i) in (items ?? const <Outstanding>[]).take(_todoFit).indexed)
          _todoRow(
            n,
            ListTile(
            leading: Icon(outstandingIcon(i.kind)),
            title: Text(i.title),
            subtitle: i.detail.isEmpty && i.since == null
                ? null
                : Text(
                    [
                      if (i.detail.isNotEmpty) i.detail,
                      if (i.since case final since?) shortDate(since),
                    ].join('   ·   '),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
            onTap: _opening ? null : () => _openItem(i),
            // M37 D2: a glass button.
            trailing: GlassButton(
              key: Key('todo-${i.id}'),
              onPressed: _opening ? null : () => _openItem(i),
              child: Text(outstandingVerb(i.kind)),
            ),
            ),
          ),
        if (widget.feed.error case final e?)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text('Could not read the list: $e', style: TextStyle(color: theme.colorScheme.error)),
          ),
        if (_message case final m?)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              m,
              key: const Key('todo-message'),
              style: TextStyle(color: theme.colorScheme.error),
            ),
          ),
        _showAll('show-all-todo', items?.length, _todoFit, widget.onShowInbox, 'items'),
      ],
    );
  }

  /// M34 D2: the end of a list of three: how many there are, and "Show all".
  Widget _showAll(String key, int? total, int shown, VoidCallback? onPressed, String what) {
    final style = DocumentStyle.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: Row(
        children: [
          if (total != null && total > shown)
            Expanded(child: Text('$shown of $total $what', style: style.note.copyWith(fontSize: 13)))
          else
            const Spacer(),
          TextButton.icon(
            key: Key(key),
            onPressed: onPressed,
            iconAlignment: IconAlignment.end,
            icon: const Icon(Icons.arrow_forward, size: 18),
            label: const Text('Show all'),
          ),
        ],
      ),
    );
  }

  static Widget _row(Widget tile) => pearlRow(tile);

  /// M51 T1: the [n]th to-do's row, keyed so [_fitTodo] can measure it.
  Widget _todoRow(int n, Widget tile) {
    while (_todoRows.length <= n) {
      _todoRows.add(GlobalKey(debugLabel: 'todo-row-${_todoRows.length}'));
    }
    return KeyedSubtree(key: _todoRows[n], child: _row(tile));
  }

  /// M51 T1: the To do card has [slack] px more than its content (less when negative) in a
  /// card [room] px tall: after this frame, show as many to-dos as fit whole, at least
  /// [todoShown], at most all of them. Rows are as tall as the tallest shown.
  void _fitTodo(double slack, double room) {
    // The last layout of the frame counts.
    _todoRoom = (slack: slack, room: room);
    if (_fitting) return;
    _fitting = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _fitting = false;
      if (!mounted) return;
      final (:slack, :room) = _todoRoom!;
      final total = widget.feed.items?.length ?? 0;
      final shown = math.min(_todoFit, total);
      final heights = [
        for (final k in _todoRows.take(shown))
          if (k.currentContext?.findRenderObject() case final RenderBox box when box.hasSize) box.size.height,
      ];
      var fit = _todoFit;
      if (heights.length == shown && shown > 0) {
        if (slack < -0.5) {
          // Too many: drop rows from the end until the rest fits.
          var over = -slack;
          var n = shown;
          while (n > todoShown && over > 0.5) {
            over -= heights[--n];
          }
          _todoOver = (room: room, count: shown);
          fit = n;
        } else {
          final pitch = heights.fold(0.0, math.max);
          final more = pitch <= 0 ? 0 : ((slack + 0.5) / pitch).floor();
          fit = shown + more;
          if (_todoOver case final o? when (o.room - room).abs() < 0.5 && fit >= o.count) fit = o.count - 1;
        }
      }
      fit = math.max(todoShown, math.min(fit, math.max(total, todoShown)));
      if (fit != _todoFit) setState(() => _todoFit = fit);
    });
  }

  /// M38 M3: a row's status line: the state's dot, then the words.
  static Widget _statusLine(StatusColor color, String words) => Row(
    children: [
      StateDot.of(color.stripe),
      const SizedBox(width: 7),
      Expanded(child: Text(words, maxLines: 1, overflow: TextOverflow.ellipsis)),
    ],
  );

  Widget _recent(ThemeData theme) {
    final apps = _apps;
    return Column(
      key: const Key('recent-apps'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const DocumentHeading('Recent apps', help: HelpTopic.dashboardRecentApps),
        if (apps == null && _error == null) const LinearProgressIndicator(),
        if (apps != null && apps.isEmpty) const Text('No apps yet. Start one from "New idea" in the side bar.'),
        // M27: one line each for the title and its state, so every row is as tall (M34: as
        // tall as a Recent runs row beside it).
        for (final a in (apps ?? const <AppSummary>[]).take(recentAppsShown))
          _row(
            ListTile(
              key: Key('recent-${a.appId}'),
              leading: AppThumb(client: widget.client, iconRun: a.iconRun),
              title: Text(a.title, maxLines: 1, overflow: TextOverflow.ellipsis),
              subtitle: _statusLine(
                appColor(state: a.state, outstanding: a.outstanding.length),
                [
                  appStateWords(a.state),
                  runsWords(a.runs),
                  if (a.outstanding.isNotEmpty)
                    a.outstanding.length == 1 ? '1 thing to do' : '${a.outstanding.length} things to do',
                ].join('   ·   '),
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _openApp(a.appId),
            ),
          ),
        if (_error case final e?)
          Text(
            e,
            key: const Key('error'),
            style: TextStyle(color: theme.colorScheme.error),
          ),
        _showAll('show-all-apps', apps?.length, recentAppsShown, widget.onShowApps, 'apps'),
      ],
    );
  }

  /// M35 U2: Usage keeps its heading and chart; its metrics are in the sidebar.
  Widget _usage() {
    final m = _metrics;
    return Column(
      key: const Key('usage'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // The section draws its heading itself (with the switch when there are runs).
        _usageChart(m),
        if (!_metricsRead && _error == null) const LinearProgressIndicator(),
        if (_metricsRead && m == null) const Text('Usage is not available from this engine.'),
        const SizedBox(height: ProcessesNote.sectionEnd),
      ],
    );
  }

  /// M39 T3: the heading with its Per run / Per week switch and the four trend tiles, the
  /// mode kept in desktop.json.
  Widget _usageChart(Metrics? m) {
    final preferences = ViewLevel.preferencesOf(context);
    return UsageSection(
      trend: m?.trend,
      trendWeeks: m?.trendWeeks,
      initialMode: preferences?.readUsageMode() ?? UsageMode.perRun,
      onModeChanged: preferences?.writeUsageMode,
    );
  }

  /// M35 S1, S2: the metrics as indicators, beside the columns or in a row under the band.
  Widget _sidebar({required bool horizontal}) => DashboardSidebar(
    key: const Key('dashboard-sidebar'),
    metrics: _metrics,
    read: _metricsRead || _error != null,
    horizontal: horizontal,
    // M49 L2, L4: counted from the same runs as the line.
    waiting: heldCounts(_apps ?? const [], _runs ?? const []),
  );

  Widget _recentRuns(ThemeData theme) {
    final runs = _runs;
    final apps = _apps ?? const <AppSummary>[];
    return Column(
      key: const Key('recent-runs'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const DocumentHeading('Recent runs', help: HelpTopic.dashboardRecentRuns),
        if (!_runsRead && _error == null) const LinearProgressIndicator(),
        if (_runsRead && runs == null) const Text('Could not read the runs. Press Refresh to try again.'),
        if (runs != null && runs.isEmpty)
          const Text('No runs yet. A run starts when you send an idea from "New idea".'),
        // M27, M34: two-line tiles (a title, one line of status), as tall as Recent apps' rows.
        for (final r in (runs ?? const <RunSummary>[]).take(recentRunsShown))
          _row(
            ListTile(
              key: Key('recent-run-${r.runId}'),
              // M34: the run's app's icon, so a row is as tall as a Recent apps row beside it.
              leading: AppThumb(client: widget.client, iconRun: _iconRun(r, apps)),
              title: Text(runTitle(r, apps), maxLines: 1, overflow: TextOverflow.ellipsis),
              subtitle: _statusLine(runColor(r.status), '${runStatusWords(r)}   ·   ${shortDate(r.createdAt)}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _openRun(r.runId),
            ),
          ),
        _showAll('show-all-runs', runs?.length, recentRunsShown, widget.onShowRuns, 'runs'),
      ],
    );
  }

  /// The icon run of [r]'s app; null without an app or an icon.
  static String? _iconRun(RunSummary r, List<AppSummary> apps) {
    for (final a in apps) {
      if (a.appId == r.appId) return a.iconRun;
    }
    return null;
  }

  /// M34 D3: Recent apps and Recent runs side by side, the same top, 32 px apart with a
  /// thin line between them.
  Widget _recentPair(ThemeData theme) => IntrinsicHeight(
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(child: _recent(theme)),
        const SizedBox(width: 16),
        Padding(
          padding: const EdgeInsets.only(top: DocumentHeading.above),
          child: SizedBox(
            key: const Key('recent-divider'),
            width: 1,
            child: ColoredBox(color: theme.colorScheme.outlineVariant),
          ),
        ),
        const SizedBox(width: 16),
        Expanded(child: _recentRuns(theme)),
      ],
    ),
  );

  /// M34 D2: [band] full width above the columns, scrolling with them. The widths follow
  /// [DocumentPage]'s own layout, so the band lines up with both sheets' outer edges.
  /// M35 S1, S2: below [sidebarBreakpoint] the sidebar is a row between the band and the
  /// columns. M36 G2: from [sidebarBreakpoint] wide it sits in the top-right corner, its top
  /// level with the band's, its right edge at the page margin; the band and the columns
  /// take the width left of it. The band is on glass (G1).
  /// M49 R1–R6 (docs/milestones/M49.criteria.md): with two columns, [DashboardGrid] places
  /// the band, the cards, the sidebar and the running pills, the cards and the sidebar down
  /// to the bottom margin; wide enough for three cards, the pills go into a third, "Running".
  /// In one column (R7) the page is as in M48: one sheet, the items under it.
  Widget _page(Widget band, List<Widget> left, List<Widget> right) => LayoutBuilder(
    builder: (context, c) {
      final width = c.maxWidth;
      final outer = DocumentPage.outerMargin(width);
      final beside = width >= sidebarBreakpoint;
      // Beside the sidebar, the band and the page have the width left of it and its margin.
      final pageWidth = beside ? width - sidebarWidth - outer : width;
      final pageOuter = DocumentPage.outerMargin(pageWidth);
      final inner = DocumentPage.innerMargin(pageWidth);
      // M49 R8 (Jan): the cards' padding set once by eye on his 1920 x 1200 screen, so three
      // to-dos and three recent apps and runs fit above a row of pills.
      final cardPadding = math.min(inner, cardPaddingMax);
      final viewport = c.maxHeight.isFinite ? c.maxHeight : 0.0;
      final side = _sidebar(horizontal: !beside);
      // M46 T1, T2 (Jan): the band right under the title bar, no margin above it.
      Widget bandRow(double bandWidth) => Center(child: SizedBox(width: bandWidth, child: band));
      // M35 S1: narrower than [sidebarBreakpoint], the sidebar a row under the band.
      Widget top(double bandWidth) => beside
          ? bandRow(bandWidth)
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                bandRow(bandWidth),
                Padding(
                  padding: EdgeInsets.only(top: pageOuter),
                  child: Center(child: SizedBox(width: bandWidth, child: side)),
                ),
              ],
            );
      final Widget content;
      if (!DocumentPage.twoColumns(pageWidth)) {
        // R7: one column, as in M48.
        // M51 T1: one column has no card to fill; back to [todoShown].
        if (_todoFit != todoShown) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && _todoFit != todoShown) setState(() => _todoFit = todoShown);
          });
        }
        final bandWidth = math.min(DocumentPage.maxSheet, pageWidth - 2 * pageOuter);
        final page = Padding(
          padding: EdgeInsets.all(pageOuter),
          child: Center(
            child: SizedBox(
              width: bandWidth,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  MilkySheet(
                    sheetKey: const Key('dashboard-single'),
                    padding: inner,
                    children: [...left, ...right, ProcessesNote(poll: _board)],
                  ),
                  const SizedBox(height: DocumentPage.gap),
                  SizedBox(
                    key: const Key('dashboard-below-left'),
                    width: bandWidth,
                    child: RunningItems(poll: _board),
                  ),
                ],
              ),
            ),
          ),
        );
        content = beside
            ? SideBySide(
                main: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [bandRow(bandWidth), page]),
                side: side,
                sideWidth: sidebarWidth,
                margin: outer,
                // M46 T1 (Jan): the sidebar's top at the bar's bottom, and as much navy
                // under it as the bar above it.
                inset: 0,
                bottomInset: FactoryTitleBar.height,
                minHeight: viewport,
              )
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [top(bandWidth), page]);
      } else {
        final third = beside && DashboardGrid.threeCards(pageWidth);
        final count = third ? 3 : 2;
        final room = pageWidth - 2 * pageOuter - (count - 1) * DocumentPage.gap;
        final List<double> widths;
        if (third) {
          final w = math.min(DocumentPage.maxSheet, room / 3);
          widths = [w, w, w];
        } else {
          final l = math.min(DocumentPage.maxSheet, room / 2);
          widths = [l, math.min(DocumentPage.maxSheet, room - l)];
        }
        final sheetsWidth = widths.fold(0.0, (a, w) => a + w) + (count - 1) * DocumentPage.gap;
        final xs = <double>[];
        var x = (pageWidth - sheetsWidth) / 2;
        for (final w in widths) {
          xs.add(x);
          x += w + DocumentPage.gap;
        }
        // R1: each pill's slot a quarter of the To do card, four under each card, one under
        // the sidebar; in the third card (R6) they stand one under another instead.
        final slot = (widths[0] - 3 * RunningItems.gap) / 4;
        final slots = <(double, double, int)>[
          if (!third)
            for (final (c, cx) in xs.indexed)
              for (var i = 0; i < 4; i++) (cx + i * (slot + RunningItems.gap), slot, c),
          if (!third && beside) (pageWidth, sidebarWidth, count),
        ];
        // Built once here, so a new read of the board rebuilds only the grid and its pills.
        final topRow = top(sheetsWidth);
        final cards = [
          MilkySheet(sheetKey: const Key('dashboard-left'), padding: cardPadding, children: left),
          // M51 P1: with nothing running, "Processes" under Usage (the third card says it there).
          MilkySheet(
            sheetKey: const Key('dashboard-right'),
            padding: cardPadding,
            children: [...right, if (!third) ProcessesNote(poll: _board)],
          ),
          if (third)
            MilkySheet(
              sheetKey: const Key('dashboard-running'),
              padding: cardPadding,
              children: [
                const DocumentHeading('Running', help: HelpTopic.dashboardRunning),
                RunningStack(poll: _board),
              ],
            ),
        ];
        content = ListenableBuilder(
          listenable: _board,
          builder: (context, _) => DashboardGrid(
            top: topRow,
            cards: cards,
            side: beside ? side : null,
            pills: third ? const [] : RunningItems.pills(_board),
            cardXs: xs,
            cardWidths: widths,
            sideX: pageWidth,
            sideWidth: sidebarWidth,
            topWidth: pageWidth,
            topGap: pageOuter,
            slots: slots,
            pillHeight: RunningItems.pillHeight(slot),
            pillGap: pageOuter,
            rowGap: RunningItems.gap,
            viewport: viewport,
            // M46 T1 (Jan): as much navy under everything as the title bar above it.
            bottomMargin: FactoryTitleBar.height,
            onFirstRoom: _fitTodo,
          ),
        );
      }
      // M34 T1: the band sits on the navy page, as the sheets do.
      return OnPage(
        child: SingleChildScrollView(key: const Key('dashboard-scroll'), primary: false, child: content),
      );
    },
  );

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return FactoryScaffold(
      title: 'Dashboard',
      onRefresh: () {
        setState(() => _message = null);
        widget.feed.refresh();
      },
      body: ListenableBuilder(
        listenable: widget.feed,
        builder: (context, _) => _page(
          widget.band ??
              ProductionLine(
                client: widget.client,
                apps: _apps ?? const [],
                runs: _runs ?? const [],
                onOpenRun: _openRun,
                onOpenProduction: widget.onOpenProduction,
                onRunsChanged: _reload,
              ),
          [
            const DocumentHeading('To do', help: HelpTopic.dashboardTodo),
            _todo(theme),
            _recentPair(theme),
          ],
          [
            // M43 F4: its heading level with "To do".
            OpensWithHeading(child: _usage()),
            LiveBoard(client: widget.client, poll: _board),
          ],
        ),
      ),
    );
  }
}

/// M49 R1–R6 (docs/milestones/M49.criteria.md): the Dashboard with two or three columns,
/// measured as one: [top] (the band, and the sidebar's row when it is not beside) over the
/// [cards] side by side, [side] (the sidebar) at the top right, and the running [pills] in
/// rows of [slots] at the bottom: slot i of a row is (x, width, column), the column being
/// a card's index or, for the sidebar, the number of cards.
///
/// The bottom of the page is the [viewport]'s foot less [bottomMargin]. With no pill every
/// card and the sidebar reach it (R1). With any pill every card (M51 P2) and a sidebar with
/// a pill in the first row end one gap above that row, the row's foot at the bottom; a
/// sidebar without one reaches the bottom (R2–R4). From a second row on (R5) the first row stays where it was and the page grows
/// by each row, so it scrolls. A column whose content is taller pushes the row down; the
/// page then grows instead of anything being clipped.
class DashboardGrid extends MultiChildRenderObjectWidget {
  DashboardGrid({
    super.key,
    required Widget top,
    required List<Widget> cards,
    required Widget? side,
    required List<Widget> pills,
    required this.cardXs,
    required this.cardWidths,
    required this.sideX,
    required this.sideWidth,
    required this.topWidth,
    required this.topGap,
    required this.slots,
    required this.pillHeight,
    required this.pillGap,
    required this.rowGap,
    required this.viewport,
    required this.bottomMargin,
    this.onFirstRoom,
  }) : cardCount = cards.length,
       hasSide = side != null,
       super(children: [top, ...cards, ?side, ...pills]);

  /// R6: room for three cards at least as wide as the two at 1920 px (each at
  /// [DocumentPage.maxSheet]) in a main area [pageWidth] wide.
  static bool threeCards(double pageWidth) =>
      pageWidth >= 3 * DocumentPage.maxSheet + 2 * DocumentPage.gap + 2 * DocumentPage.outerMargin(pageWidth);

  final int cardCount;
  final bool hasSide;
  final List<double> cardXs;
  final List<double> cardWidths;
  final double sideX;
  final double sideWidth;
  final double topWidth;
  final double topGap;
  final List<(double, double, int)> slots;
  final double pillHeight;
  /// Between the cards and the first row of pills.
  final double pillGap;
  /// Between pills, across and down.
  final double rowGap;
  final double viewport;
  final double bottomMargin;

  /// M51 T1: after each layout, the first card's room to the height it is meant to have
  /// (down to the bottom margin, or one gap above its row of pills) less its content's own
  /// height, and that height. Negative: its content is too tall.
  final void Function(double slack, double room)? onFirstRoom;

  @override
  RenderDashboardGrid createRenderObject(BuildContext context) => RenderDashboardGrid()..set(this);

  @override
  void updateRenderObject(BuildContext context, RenderDashboardGrid renderObject) => renderObject.set(this);
}

class _GridParentData extends ContainerBoxParentData<RenderBox> {}

class RenderDashboardGrid extends RenderBox
    with
        ContainerRenderObjectMixin<RenderBox, _GridParentData>,
        RenderBoxContainerDefaultsMixin<RenderBox, _GridParentData> {
  DashboardGrid? _spec;

  void set(DashboardGrid spec) {
    final old = _spec;
    _spec = spec;
    if (old == null ||
        old.cardCount != spec.cardCount ||
        old.hasSide != spec.hasSide ||
        !listEquals(old.cardXs, spec.cardXs) ||
        !listEquals(old.cardWidths, spec.cardWidths) ||
        old.sideX != spec.sideX ||
        old.sideWidth != spec.sideWidth ||
        old.topWidth != spec.topWidth ||
        old.topGap != spec.topGap ||
        !listEquals(old.slots, spec.slots) ||
        old.pillHeight != spec.pillHeight ||
        old.pillGap != spec.pillGap ||
        old.rowGap != spec.rowGap ||
        old.viewport != spec.viewport ||
        old.bottomMargin != spec.bottomMargin) {
      markNeedsLayout();
    }
  }

  @override
  void setupParentData(RenderBox child) {
    if (child.parentData is! _GridParentData) child.parentData = _GridParentData();
  }

  @override
  void performLayout() {
    final g = _spec!;
    final children = getChildrenAsList();
    final top = children.first;
    final cards = children.sublist(1, 1 + g.cardCount);
    final side = g.hasSide ? children[1 + g.cardCount] : null;
    final pills = children.sublist(1 + g.cardCount + (g.hasSide ? 1 : 0));

    top.layout(BoxConstraints.tightFor(width: g.topWidth), parentUsesSize: true);
    (top.parentData! as _GridParentData).offset = Offset.zero;
    final cardTop = top.size.height + g.topGap;

    // Each column's own height first: the cards under the top, the sidebar from 0.
    final natural = <double>[
      for (final (i, card) in cards.indexed)
        (card..layout(BoxConstraints.tightFor(width: g.cardWidths[i]), parentUsesSize: true)).size.height + cardTop,
      if (side != null) (side..layout(BoxConstraints.tightFor(width: g.sideWidth), parentUsesSize: true)).size.height,
    ];
    final floor = g.viewport - g.bottomMargin;
    final bottoms = List<double>.filled(natural.length, 0);
    var end = floor;
    var target0 = floor;
    if (pills.isEmpty || g.slots.isEmpty) {
      // R1: everything down to the bottom margin, as tall as the tallest if it is more.
      end = natural.fold(floor, math.max);
      bottoms.fillRange(0, bottoms.length, end);
    } else {
      final perRow = g.slots.length;
      final rows = (pills.length + perRow - 1) ~/ perRow;
      final used = {for (var i = 0; i < math.min(pills.length, perRow); i++) g.slots[i].$3};
      // M51 P2 (Jan: "shrink to match the first column"): with any pill, every card ends
      // one gap above the first row, the To do card's pills or not; the sidebar as R4 says.
      bool shrinks(int c) => c < cards.length || used.contains(c);
      var rowTop = floor - g.pillHeight;
      for (var c = 0; c < natural.length; c++) {
        if (shrinks(c)) rowTop = math.max(rowTop, natural[c] + g.pillGap);
      }
      end = rowTop + rows * g.pillHeight + (rows - 1) * g.rowGap;
      target0 = floor - g.pillHeight - g.pillGap;
      for (var c = 0; c < natural.length; c++) {
        bottoms[c] = shrinks(c) ? rowTop - g.pillGap : math.max(natural[c], end);
      }
      for (final (i, pill) in pills.indexed) {
        final (x, w, _) = g.slots[i % perRow];
        pill.layout(BoxConstraints.tightFor(width: w, height: g.pillHeight));
        (pill.parentData! as _GridParentData).offset =
            Offset(x, rowTop + (i ~/ perRow) * (g.pillHeight + g.rowGap));
      }
    }
    for (final (i, card) in cards.indexed) {
      // At least that tall, not exactly: a tight height would make the sheet a relayout
      // boundary, and a sheet whose content grows later would not be measured again here.
      card.layout(
        BoxConstraints(minWidth: g.cardWidths[i], maxWidth: g.cardWidths[i], minHeight: bottoms[i] - cardTop),
        parentUsesSize: true,
      );
      (card.parentData! as _GridParentData).offset = Offset(g.cardXs[i], cardTop);
    }
    if (side != null) {
      // As in [RenderSideBySide]: the sidebar fills a tight height (its tiles share it).
      side.layout(BoxConstraints.tightFor(width: g.sideWidth, height: bottoms.last), parentUsesSize: true);
      (side.parentData! as _GridParentData).offset = Offset(g.sideX, 0);
    }
    if (cards.isNotEmpty) g.onFirstRoom?.call(target0 - natural.first, target0 - cardTop);
    final height = [end, ...bottoms, for (final c in cards) (c.parentData! as _GridParentData).offset.dy + c.size.height]
        .fold(0.0, math.max);
    size = constraints.constrain(Size(constraints.maxWidth, math.max(g.viewport, height + g.bottomMargin)));
  }

  @override
  void paint(PaintingContext context, Offset offset) => defaultPaint(context, offset);

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) =>
      defaultHitTestChildren(result, position: position);
}
