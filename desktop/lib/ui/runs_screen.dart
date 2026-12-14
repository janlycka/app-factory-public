// The Runs screen (D3): every run with its status, current stage and cost; "New run" from
// typed idea text; a row opens its Run view. Phone ideas also show here in the full view.
// M27 C1, C2 (docs/milestones/M27.criteria.md, ADR-028): the runs as cards of one size in
// as many columns as fit, each in its run's colour (runColor), the legend above them.
// M27 N1, N2: the search bar of Apps, filtering here (every word the start of a word of the
// run's title, idea, request, status words or id, as the engine's keyword search); each
// card with its date as shortDate (dd.MM.yy HH:mm).
// M41 L1, L2 (docs/milestones/M41.criteria.md): M37 N1's "Runs by time" chain is gone (it
// belonged to an opened run: run_timeline.dart). The glass column on the left holds what
// Apps' control panel holds for runs: the search with its (i), the colours, and the phone
// ideas' line with Check now. In the white container, each run is a card of Apps' list
// mode (GlassCard, GlassListCardBody): its app's icon, the title, the state, a line of
// detail, the chevron, in its state's tinted glass.
// M48 (docs/milestones/M48.criteria.md, Jan): the glass pane and the white sheet are one
// window (GlassWindow) right under the title bar; the runs are a table that orders by any
// column; "New run" is gone (a run starts from New idea).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'apps_screen.dart' show controlPanelWidth;
import 'app_thumb.dart';
import 'card_grid.dart' show PanelRule, SearchBarRow, VerticalLegend;
import 'dashboard_screen.dart' show runTitle;
import 'dates.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'phone_ideas.dart';
import 'ribbon.dart';
import 'run_view.dart';
import 'sortable_table.dart';
import 'status_colors.dart';
import 'words.dart';
import 'routes.dart';

/// The words a run is found by (N1): its title, idea, request, phone idea, status (code
/// and words), stop reason and id.
String runSearchText(RunSummary r) => [
      runTitle(r, const []),
      r.idea ?? '',
      r.request ?? '',
      if (r.source.isPhone) ...[r.source.ideaId ?? '', r.source.title ?? ''],
      r.status,
      statusWords(r.status),
      if (r.status == 'stopped') stopWords(r.stopReason),
      r.runId,
    ].join(' ');

final _wordSplit = RegExp(r'[^\p{L}\p{N}]+', unicode: true);

/// Whether every word of [query] starts a word of [text], ignoring case (N1: as the
/// engine's keyword search, word-prefix). An empty query matches everything.
bool prefixMatches(String query, String text) {
  final words = text.toLowerCase().split(_wordSplit).where((w) => w.isNotEmpty).toList();
  return query
      .toLowerCase()
      .split(_wordSplit)
      .where((q) => q.isNotEmpty)
      .every((q) => words.any((w) => w.startsWith(q)));
}

class RunsScreen extends StatefulWidget {
  const RunsScreen({super.key, required this.client});

  final EngineClient client;


  @override
  State<RunsScreen> createState() => _RunsScreenState();
}

class _RunsScreenState extends State<RunsScreen> {
  List<RunSummary>? _runs;

  /// L2: each app's icon run, for its runs' cards; empty when the apps cannot be read.
  Map<String, String> _icons = const {};
  String? _error;
  String _query = '';

  // M29 (Jan, 12 December), M41 L1: the phone ideas' line and Check now, in the glass column.
  late final _phone = PhoneIdeasController(client: widget.client, onChanged: _reload);
  StreamSubscription<EngineEvent>? _sub;
  Timer? _debounce;

  static const _reloadOn = {
    'idea_received',
    'run_started',
    'stage_started',
    'waiting_for_approval',
    'run_stopped',
    'run_finished',
  };

  @override
  void initState() {
    super.initState();
    _reload();
    _sub = widget.client.events().listen(
      (e) {
        if (!_reloadOn.contains(e.type)) return;
        _debounce?.cancel();
        _debounce = Timer(const Duration(milliseconds: 300), _reload);
      },
      onError: (Object err) {
        if (mounted) setState(() => _error = '$err');
      },
    );
  }

  Future<void> _reload() async {
    unawaited(_loadIcons());
    try {
      final runs = await widget.client.runs();
      if (mounted) {
        setState(() {
          _runs = runs;
          _error = null;
        });
      }
    } on Object catch (err) {
      if (mounted) setState(() => _error = '$err');
    }
  }

  /// L2: the apps' icons; a failure leaves the placeholders.
  Future<void> _loadIcons() async {
    try {
      final apps = await widget.client.apps();
      if (mounted) setState(() => _icons = {for (final a in apps) a.appId: ?a.iconRun});
    } on Object catch (_) {
      // The cards show the placeholder icon.
    }
  }

  void _reloadAll() {
    _phone.reload();
    _reload();
  }

  Future<void> _open(String runId) async {
    await Navigator.of(context).push(instantRoute<void>((_) => RunViewScreen(client: widget.client, runId: runId)));
    await _reload();
  }

  /// L1: the glass pane, as Apps' control panel: the search with its (i), the colours,
  /// then the phone ideas' line with Check now. M48 W1: the window draws the glass.
  Widget _panel(List<RunSummary> shown) {
    final colors = {for (final r in shown) runColor(r.status).name};
    return SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SearchBarRow(onChanged: (q) => setState(() => _query = q), hint: 'Search the runs'),
          if (colors.isNotEmpty) ...[const PanelRule(), VerticalLegend(used: colors)],
          const PanelRule(),
          PhoneIdeasStatus(controller: _phone, stacked: true),
        ],
      ),
    );
  }

  @override
  void dispose() {
    _phone.dispose();
    _debounce?.cancel();
    _sub?.cancel();
    super.dispose();
  }

  /// T2: the column the table is ordered by, and whether ascending. At first: Started,
  /// newest first.
  RunColumn _sortBy = RunColumn.started;
  bool _ascending = false;

  /// T2: a heading's click orders by its column; a second click reverses the order. A new
  /// column starts with its natural order: words A to Z, dates and costs newest or
  /// largest first.
  void _sort(RunColumn c) => setState(() {
        if (_sortBy == c) {
          _ascending = !_ascending;
        } else {
          _sortBy = c;
          _ascending = c.ascendingFirst;
        }
      });

  @override
  Widget build(BuildContext context) {
    final runs = _runs;
    final shown = sortRuns(
      [for (final r in runs ?? const <RunSummary>[]) if (prefixMatches(_query, runSearchText(r))) r],
      _sortBy,
      ascending: _ascending,
    );
    return FactoryScaffold(
      title: 'Runs',
      help: HelpTopic.runsList,
      onRefresh: _reloadAll,
      // M48 W1, W2 (Jan): one window, the glass pane left and the white sheet right, its top
      // at the title bar's bottom; the side and bottom margins stay.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: GlassWindow(
          paneWidth: controlPanelWidth,
          paneKey: const Key('runs-panel'),
          sheetKey: const Key('page-sheet'),
          pane: _panel(shown),
          sheet: _sheet(context, runs, shown),
        ),
      ),
    );
  }

  /// The sheet beside the pane: the phone's new ideas, the error, the table.
  Widget _sheet(BuildContext context, List<RunSummary>? runs, List<RunSummary> shown) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_error != null)
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(_error!, key: const Key('error'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
        PhoneIdeasNew(controller: _phone, indent: 24),
        Expanded(
          child: runs == null
              ? (_error == null ? const Center(child: CircularProgressIndicator()) : const SizedBox())
              // M48 N1: the empty text points to New idea.
              : runs.isEmpty
                  ? const Center(child: Text('No runs yet. Start one from an idea in New idea.', key: Key('no-runs')))
                  : RunsTable(
                      key: const Key('runs-table'),
                      runs: shown,
                      sortBy: _sortBy,
                      ascending: _ascending,
                      onSort: _sort,
                      onOpen: _open,
                      icon: (r) => AppThumb(client: widget.client, iconRun: _icons[r.appId], size: 32),
                    ),
        ),
      ],
    );
  }
}

/// M48 T1: the table's columns, left to right.
enum RunColumn {
  run('Run', 4, true),
  state('State', 2, true),
  stage('Stage', 2, true),
  started('Started', 2, false),
  lastChange('Last change', 2, false),
  cost('Cost', 2, false);

  const RunColumn(this.heading, this.flex, this.ascendingFirst);

  final String heading;
  final int flex;

  /// T2: the order a first click gives: words A to Z, dates and costs newest or largest first.
  final bool ascendingFirst;
}

/// T2: [runs] ordered by [by]. An unknown cost, whole or in part, counts as larger than any
/// known one (it is booked at worst case); ties keep the newest first.
List<RunSummary> sortRuns(List<RunSummary> runs, RunColumn by, {required bool ascending}) {
  int text(String a, String b) => a.toLowerCase().compareTo(b.toLowerCase());
  int cost(Cost a, Cost b) {
    final ua = a.isUnknown || a.unknownCalls > 0, ub = b.isUnknown || b.unknownCalls > 0;
    if (ua != ub) return ua ? 1 : -1;
    return (a.knownUsd ?? 0).compareTo(b.knownUsd ?? 0);
  }

  int compare(RunSummary a, RunSummary b) => switch (by) {
        RunColumn.run => text(runTitle(a, const []), runTitle(b, const [])),
        RunColumn.state => text(statusWords(a.status), statusWords(b.status)),
        RunColumn.stage => text(stageWords(a.currentStage), stageWords(b.currentStage)),
        RunColumn.started => a.createdAt.compareTo(b.createdAt),
        RunColumn.lastChange => a.updatedAt.compareTo(b.updatedAt),
        RunColumn.cost => cost(a.cost, b.cost),
      };
  final sorted = [...runs];
  sorted.sort((a, b) {
    final c = compare(a, b);
    if (c != 0) return ascending ? c : -c;
    return b.createdAt.compareTo(a.createdAt);
  });
  return sorted;
}

/// M48 T1-T3: the runs as a table on the white sheet: one row per run with the columns of
/// [RunColumn]; a heading orders by its column (an arrow shows the order); a row opens its run.
class RunsTable extends StatelessWidget {
  const RunsTable({
    super.key,
    required this.runs,
    required this.sortBy,
    required this.ascending,
    required this.onSort,
    required this.onOpen,
    required this.icon,
    this.rowKeyPrefix = 'run',
    this.note,
  });

  /// A row's key: `<rowKeyPrefix>-<run id>` (M57 P3: `app-run` on an app's page).
  final String rowKeyPrefix;

  /// M57 P3: a soft line after the title, one line with it (an app's page: "Built on: …",
  /// key `built-on-<run id>`); null or a null answer: none.
  final String? Function(RunSummary)? note;

  final List<RunSummary> runs;
  final RunColumn sortBy;
  final bool ascending;
  final ValueChanged<RunColumn> onSort;
  final ValueChanged<String> onOpen;
  final Widget Function(RunSummary) icon;

  static const double side = SortableTable.side;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final soft = theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant);
    const plain = SortableTable.plain;

    // M52: the table itself is shared with the Rulebook (sortable_table.dart).
    List<Widget> cells(RunSummary r) {
      final title = runTitle(r, const []);
      final color = runColor(r.status);
      return [
        Row(children: [
          icon(r),
          const SizedBox(width: 12),
          // One line, so every row is as tall: the phone idea after the title.
          Flexible(child: plain(title, key: Key('run-title-${r.runId}'))),
          if (r.source.isPhone)
            Flexible(
              child: plain('   ·   from phone: ${r.source.ideaId}  ·  ${r.source.title}',
                  key: Key('from-phone-${r.runId}'), style: soft),
            ),
          if (note?.call(r) case final n?) ...[
            plain('   ·   ', style: soft),
            Flexible(child: plain(n, key: Key('built-on-${r.runId}'), style: soft)),
          ],
          const SizedBox(width: 12),
        ]),
        Row(children: [
          StateDot.of(color.stripe, key: Key('run-dot-${r.runId}')),
          const SizedBox(width: 8),
          Flexible(child: plain(statusWords(r.status), key: Key('run-state-${r.runId}'))),
          const SizedBox(width: 12),
        ]),
        plain(stageWords(r.currentStage), key: Key('run-stage-${r.runId}')),
        plain(shortDate(r.createdAt), key: Key('run-date-${r.runId}')),
        plain(shortDate(r.updatedAt), key: Key('run-updated-${r.runId}')),
        // T1: an unknown cost reads "unknown", never 0 (Cost.label).
        plain(r.cost.label, key: Key('run-cost-${r.runId}')),
      ];
    }

    return SortableTable<RunSummary>(
      keyPrefix: 'runs',
      columns: [for (final c in RunColumn.values) (name: c.name, heading: c.heading, flex: c.flex)],
      sortBy: sortBy.index,
      ascending: ascending,
      onSort: (i) => onSort(RunColumn.values[i]),
      rows: runs,
      rowKey: (r) => Key('$rowKeyPrefix-${r.runId}'),
      cells: cells,
      onOpen: (r) => onOpen(r.runId),
      emptyText: 'No run matches.',
      minWidth: 900,
    );
  }
}
