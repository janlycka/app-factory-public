// The Apps screen (M7 D1, ADR-013 section 3). M23 S5: a "New idea" button at the top opens
// the one New idea page (it replaced the idea field here). One card per app, newest first,
// with title, state, number of runs, "N waiting" and the last run's cost; a card opens the
// app page; M23 S6: the app's outstanding items as buttons, one click each. An
// `app_changed` event or a run event reloads the list. The trust number per kind of app
// (ADR-018 section 4.5), shown only; hidden when the engine has no such route.
//
// M26 Task 3 (docs/milestones/M26.criteria.md, ADR-027 section 3): the phone ideas' status
// and Check now in the ribbon (P1); a search bar above the apps (P2); a list/grid toggle in
// the ribbon, kept in desktop.json (P3): the list as ~560 px cards in columns, each action
// button with its own (i) on the line of the ">", the grid as 96 px icons with the name
// under them; the trust section as a foldable floating card at the top right (P4); cards
// keep their width whatever their number (P5).
//
// M27 C1, C2, A1, A2 (docs/milestones/M27.criteria.md, ADR-028): list cards of one height,
// each in its state's colour (appColor: a stripe and a tint; a dot on a grid tile), the
// legend of the colours under the search bar; the search bar right of "New idea"; the trust
// card as a table, one column per kind of app. Jan, later: "New idea" twice as tall, the
// list/grid toggle out of the ribbon to just under the search bar.
//
// M33 (Jan, 12 December): no "New idea" button; the trust box as tall as the search bar
// and the toggle's line.
// M31 (Jan, 12 December; docs/milestones/M31.criteria.md): the legend right of the
// list/grid toggle; no "Shown only…" line; the trust table in a rounded box as tall as
// "New idea", at the line's right end, only as wide as the table, its rows filling it.
//
// M37 P1 (Jan, 13 December; docs/milestones/M37.criteria.md): no "Ideas from the phone"
// line and no Check now (the engine still polls; the phone's new ideas still show here
// with Start; the ideas repository's status is in Settings' setup checklist). The white
// card is gone: a glass column on the left, the control panel, holds the search with its
// (i), the list/grid switch, the legend (one colour per line) and the trust table (each
// kind over its value, the column's full width); the apps fill the rest, each card tinted
// glass in its state's colour. A narrow window puts the panel above the apps.
//
// M52 A1, A2 (Jan, 13 December; docs/milestones/M52.criteria.md): Runs' window (M48): the
// glass pane (search, legend, trust) and the white sheet are one window right under the
// title bar; in the sheet, the apps as the Dashboard's "Recent apps" cards, as many per row
// as fit. The cards' action buttons are gone (the card says how many things wait; the
// app's page and To-dos hold them). Jan: the list/grid switch stays, in the glass pane: the
// list one card per row across the sheet, the grid as many per row as fit.
//
// M57 V1-V4 (Jan, 14 December; docs/milestones/M57.criteria.md): the switch is the house
// pill with List, Grid and Table. List: one card per row, the icon as before. Grid: an
// iPhone-like home screen, 96 px squircle icons with the title under each, no card (M26's
// tile, without its glass card). Table: the apps as a sortable table (SortableTable).
import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/details_models.dart';
import '../engine/engine_client.dart';
import '../engine/models.dart';
import '../engine/search_models.dart';
import 'app_thumb.dart';
import 'app_view.dart' show AppViewScreen, targetWords;
import 'card_grid.dart';
import 'dates.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'phone_ideas.dart';
import 'ribbon.dart';
import 'view_level.dart';
import 'dashboard_screen.dart' show pearlRow;
import 'routes.dart';
import 'segmented_pill.dart';
import 'sortable_table.dart';
import 'status_colors.dart';

/// An app's state in plain words.
String appStateWords(String state) => switch (state) {
      'building' => 'building',
      'delivered' => 'delivered',
      'stopped' => 'stopped',
      _ => state,
    };

/// "1 run", "3 runs".
String runsWords(int n) => n == 1 ? '1 run' : '$n runs';

/// A kind of app (the build target) in plain words; null: runs from before M14.
String kindWords(String? kind) => switch (kind) {
      null => 'Kind not recorded (earlier runs)',
      'web-small' => 'Small web apps',
      'flutter-android' => 'Android apps (Flutter)',
      _ => kind,
    };

/// One kind's value in the trust table (M27 A2), in short words: the number and both
/// signals, or "not enough runs" with each count against the [minRuns] it needs.
String trustValueWords(TrustKind k, int minRuns) {
  final number = k.number;
  if (number != null) {
    return '${number.toStringAsFixed(2)}: first layout ${k.layoutFirst} of ${k.layoutPicked}, '
        'accepted as is ${k.acceptedWithout} of ${k.acceptedAnswered}';
  }
  String count(int n, String one, String many) {
    if (n >= minRuns) return '$n ${n == 1 ? one : many}';
    return '$n of $minRuns $many';
  }

  return 'not enough runs: ${count(k.layoutPicked, 'layout pick', 'layout picks')}, '
      '${count(k.acceptedAnswered, 'answer', 'answers')}';
}

const trustHeading = 'Trust, per kind of app';

/// "Trust, per kind of app" (ADR-018 section 4.5). Shown only: no switch, nothing that
/// changes an approval. M29 (Jan, 12 December): a plain table, no card: the title with its
/// (i), then one row per kind of app, the kind on the left (the heading), its value on the
/// right. M31 (Jan, 12 December): no footnote any more.
class TrustSection extends StatelessWidget {
  const TrustSection({super.key, required this.trust, this.fill = false, this.stacked = false});

  final TrustView trust;

  /// M37 P1: for a narrow column (the control panel): the table takes the full width,
  /// each kind of app on its own line with its value under it.
  final bool stacked;

  /// M31: the section fills the height it is given (the header's rounded box): the rows
  /// share what the title leaves, each at least as tall as its text; it scrolls when the
  /// texts need more.
  final bool fill;

  @override
  Widget build(BuildContext context) {
    // M37 P1: in a narrow column the heading keeps one line, cut short before the (i).
    if (stacked) return LayoutBuilder(builder: (context, box) => _withTip(context, box.maxWidth - _tipRoom));
    return _withTip(context, double.infinity);
  }

  /// Room kept right of a [stacked] heading for its (i).
  static const _tipRoom = 28.0;

  Widget _withTip(BuildContext context, double headingWidth) {
    final style = DocumentStyle.of(context);
    // M23 H3: the (i) sits after the heading but outside the section, which holds no
    // button (ADR-018 section 4.5): laid over it, where the heading's text ends.
    final heading = TextPainter(
      // As the Text below lays it out: the ambient style merged with the heading's.
      text: TextSpan(text: trustHeading, style: DefaultTextStyle.of(context).style.merge(style.minorHeading.copyWith(height: 1.3))),
      textDirection: Directionality.of(context),
      textScaler: MediaQuery.textScalerOf(context),
      maxLines: 1,
      ellipsis: stacked ? '…' : null,
    )..layout(maxWidth: math.max(0, headingWidth));
    final tip = Positioned(
      left: heading.width + 4,
      top: 0,
      height: heading.height,
      child: const Center(child: HelpTip(HelpTopic.trust)),
    );
    heading.dispose();
    return Stack(clipBehavior: Clip.none, children: [_section(style), tip]);
  }

  static Widget _cell(Widget child) =>
      Padding(padding: const EdgeInsets.fromLTRB(0, 1, 12, 1), child: child);

  Widget _section(DocumentStyle style) {
    // The body's size, a little tighter in line height, so a title and three kinds fit in
    // the height of "New idea".
    final body = style.body.copyWith(height: 1.3);
    final bold = body.copyWith(fontWeight: FontWeight.w700);
    Widget table(double rowHeight) => Table(
          key: const Key('trust-table'),
          // M31: in the box, the table is only as wide as its texts.
          columnWidths: {0: const IntrinsicColumnWidth(), 1: fill ? const IntrinsicColumnWidth() : const FlexColumnWidth()},
          defaultVerticalAlignment: TableCellVerticalAlignment.top,
          border: TableBorder(horizontalInside: BorderSide(color: style.colors.outlineVariant)),
          children: [
            for (final (i, k) in trust.kinds.indexed)
              TableRow(children: [
                _row(rowHeight, Text(kindWords(k.kind), key: Key('trust-kind-$i'), style: bold)),
                _row(rowHeight, Text(trustValueWords(k, trust.minRuns), key: Key('trust-value-$i'), style: body)),
              ]),
          ],
        );
    final heading = Text(trustHeading, style: style.minorHeading.copyWith(height: 1.3));
    if (stacked) return _stacked(style, body, bold);
    if (fill && trust.kinds.isNotEmpty) {
      return Column(
        key: const Key('trust'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          heading,
          Flexible(
            child: LayoutBuilder(
              builder: (context, box) => SingleChildScrollView(
                child: table(box.maxHeight.isFinite ? box.maxHeight / trust.kinds.length : 0),
              ),
            ),
          ),
        ],
      );
    }
    return Column(
      key: const Key('trust'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        heading,
        if (trust.kinds.isEmpty) Text('No answered runs yet.', style: body),
        if (trust.kinds.isNotEmpty) table(0),
      ],
    );
  }

  /// M37 P1: the heading, then one row per kind, its value under it, full width.
  Widget _stacked(DocumentStyle style, TextStyle body, TextStyle bold) => Column(
        key: const Key('trust'),
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: Padding(
              padding: const EdgeInsets.only(right: _tipRoom),
              child: Text(trustHeading,
                  maxLines: 1, overflow: TextOverflow.ellipsis, style: style.minorHeading.copyWith(height: 1.3)),
            ),
          ),
          if (trust.kinds.isEmpty) Text('No answered runs yet.', style: body),
          if (trust.kinds.isNotEmpty) ...[
            const SizedBox(height: 4),
            Table(
              key: const Key('trust-table'),
              columnWidths: const {0: FlexColumnWidth()},
              border: TableBorder(horizontalInside: BorderSide(color: style.colors.outlineVariant)),
              children: [
                for (final (i, k) in trust.kinds.indexed)
                  TableRow(children: [
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(kindWords(k.kind), key: Key('trust-kind-$i'), style: bold),
                          const SizedBox(height: 2),
                          Text(trustValueWords(k, trust.minRuns),
                              key: Key('trust-value-$i'), style: body.copyWith(color: style.colors.onSurfaceVariant)),
                        ],
                      ),
                    ),
                  ]),
              ],
            ),
          ],
        ],
      );

  /// A cell at least [height] tall, its text centred in it (M31: the rows fill the box).
  static Widget _row(double height, Widget child) => ConstrainedBox(
        constraints: BoxConstraints(minHeight: height),
        child: Align(alignment: Alignment.centerLeft, child: _cell(child)),
      );
}

/// M52 A2: an app card's least width in the white sheet; the cards share the row's width.
const appCardWidth = 400.0;

/// The trust table's least width on the header's line (M29); it takes more when the line
/// has it.
const trustTableWidth = 560.0;

/// M37 P1: the control panel's width beside the apps (M48: Runs' glass pane, M52: Apps' and
/// the Rulebook's).
const controlPanelWidth = 360.0;

/// M52: the glass pane's width in a window [width] wide (the page beside the rail): the full
/// [controlPanelWidth] where the sheet keeps room for a card, narrower down to 240 px on a
/// narrow window, so the cards and the table still fit (M29: no rail page overflows).
double paneWidthFor(double width) => (width - 320).clamp(240.0, controlPanelWidth);

/// M52 A2: the room inside the white sheet round the cards.
const appsMargin = 24.0;

/// M52 A2: an app as the Dashboard's "Recent apps" row (dashboard_screen.dart, `_recent`):
/// the pearl card ([pearlRow]) holding a ListTile with the app's icon, its title, the
/// state's dot and words with the runs and the things to do, and the chevron.
class AppCard extends StatelessWidget {
  const AppCard({super.key, required this.client, required this.app, required this.onTap});

  final EngineClient client;
  final AppSummary app;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final a = app;
    final color = appColor(state: a.state, outstanding: a.outstanding.length);
    final n = a.outstanding.length;
    return pearlRow(
      ListTile(
        key: Key('app-tile-${a.appId}'),
        leading: AppThumb(client: client, iconRun: a.iconRun),
        // Titles come from ideas and specs: plain text, one line.
        title: Text(a.title, key: Key('app-title-${a.appId}'), maxLines: 1, overflow: TextOverflow.ellipsis),
        // The Dashboard's status line (`_statusLine`): the state's dot, then the words.
        subtitle: Row(
          children: [
            StateDot.of(color.stripe, key: Key('app-dot-${a.appId}')),
            const SizedBox(width: 7),
            Expanded(
              child: Text(
                [
                  appStateWords(a.state),
                  runsWords(a.runs),
                  if (n > 0) n == 1 ? '1 thing to do' : '$n things to do',
                ].join('   ·   '),
                key: Key('app-line-${a.appId}'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: onTap,
      ),
    );
  }
}

/// M57 V3: a home-screen tile's width and its icon's size.
const appTileWidth = 120.0;
const appTileIcon = 96.0;

/// M57 V3 (Jan: "actual squircles with titles, like on an iPhone"; M26 P3's grid): the
/// app's icon as a 96 px squircle, the title under it on at most two lines, no card; the
/// state as a small dot at the icon's lower left, a badge when something waits.
class AppTile extends StatelessWidget {
  const AppTile({super.key, required this.client, required this.app, required this.onTap});

  final EngineClient client;
  final AppSummary app;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final a = app;
    final color = appColor(state: a.state, outstanding: a.outstanding.length);
    final waiting = a.outstanding.length;
    return SizedBox(
      width: appTileWidth,
      child: InkWell(
        key: Key('app-tile-${a.appId}'),
        onTap: onTap,
        borderRadius: BorderRadius.circular(16),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Column(
            children: [
              Stack(
                clipBehavior: Clip.none,
                children: [
                  AppThumb(client: client, iconRun: a.iconRun, size: appTileIcon),
                  Positioned(left: -3, bottom: -3, child: StatusDot(color, key: Key('app-dot-${a.appId}'), size: 14)),
                  if (waiting > 0)
                    Positioned(
                      top: -5,
                      right: -5,
                      child: Badge.count(key: Key('app-badge-${a.appId}'), count: waiting),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              // Titles come from ideas and specs: plain text.
              // Two lines' room for every title, so the tiles are of one height.
              SizedBox(
                height: linesHeight(context, null, 2),
                child: Text(
                  a.title,
                  key: Key('app-title-${a.appId}'),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.center,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// M57 V4: the Apps table's columns, left to right.
enum AppColumn {
  app('App', 4, true),
  status('Status', 2, true),
  runs('Runs', 1, false),
  lastRun('Last run', 2, false),
  cost('Cost', 2, false),
  platform('Platform', 3, true),
  created('Created', 2, false);

  const AppColumn(this.heading, this.flex, this.ascendingFirst);

  final String heading;
  final int flex;

  /// The order a first click gives: words A to Z, numbers, dates and costs largest first.
  final bool ascendingFirst;
}

/// M57 V4: the kind of app in the table, short: "not recorded" when no run named one.
String platformWords(String? target) => target == null ? 'not recorded' : targetWords(target);

/// M57 V4: [apps] ordered by [by]; an unknown cost counts as larger than any known one
/// (it is booked at worst case); a missing date as the oldest; ties keep the newest first.
List<AppSummary> sortApps(List<AppSummary> apps, AppColumn by, {required bool ascending}) {
  int text(String a, String b) => a.toLowerCase().compareTo(b.toLowerCase());
  int date(DateTime? a, DateTime? b) => (a ?? DateTime(0)).compareTo(b ?? DateTime(0));
  int cost(Cost a, Cost b) {
    final ua = a.isUnknown || a.unknownCalls > 0, ub = b.isUnknown || b.unknownCalls > 0;
    if (ua != ub) return ua ? 1 : -1;
    return (a.knownUsd ?? 0).compareTo(b.knownUsd ?? 0);
  }

  int compare(AppSummary a, AppSummary b) => switch (by) {
    AppColumn.app => text(a.title, b.title),
    AppColumn.status => text(appStateWords(a.state), appStateWords(b.state)),
    AppColumn.runs => a.runs.compareTo(b.runs),
    AppColumn.lastRun => date(a.lastRunAt, b.lastRunAt),
    AppColumn.cost => cost(a.lastCost, b.lastCost),
    AppColumn.platform => text(platformWords(a.target), platformWords(b.target)),
    AppColumn.created => date(a.createdAt, b.createdAt),
  };
  return [...apps]..sort((a, b) {
    final c = compare(a, b);
    if (c != 0) return ascending ? c : -c;
    return b.updatedAt.compareTo(a.updatedAt);
  });
}

/// M57 V4: the apps as a table on the white sheet (sortable_table.dart, as Runs and the
/// Rulebook): App (icon and name), Status, Runs, Last run, Cost (the last run's), Platform,
/// Created; a heading orders by its column; a row opens the app.
class AppsTable extends StatelessWidget {
  const AppsTable({
    super.key,
    required this.client,
    required this.apps,
    required this.sortBy,
    required this.ascending,
    required this.onSort,
    required this.onOpen,
  });

  final EngineClient client;
  final List<AppSummary> apps;
  final AppColumn sortBy;
  final bool ascending;
  final ValueChanged<AppColumn> onSort;
  final ValueChanged<String> onOpen;

  @override
  Widget build(BuildContext context) {
    const plain = SortableTable.plain;
    String day(DateTime? t) => t == null ? '' : shortDate(t);
    List<Widget> cells(AppSummary a) => [
      Row(
        children: [
          AppThumb(client: client, iconRun: a.iconRun, size: 32),
          const SizedBox(width: 12),
          Flexible(child: plain(a.title, key: Key('apps-cell-title-${a.appId}'))),
          const SizedBox(width: 12),
        ],
      ),
      Row(
        children: [
          StateDot.of(appColor(state: a.state, outstanding: a.outstanding.length).stripe),
          const SizedBox(width: 8),
          Flexible(child: plain(appStateWords(a.state), key: Key('apps-cell-status-${a.appId}'))),
        ],
      ),
      plain('${a.runs}', key: Key('apps-cell-runs-${a.appId}')),
      plain(day(a.lastRunAt), key: Key('apps-cell-last-${a.appId}')),
      // An unknown cost reads "unknown", never 0 (Cost.label).
      plain(a.lastCost.label, key: Key('apps-cell-cost-${a.appId}')),
      plain(platformWords(a.target), key: Key('apps-cell-platform-${a.appId}')),
      plain(day(a.createdAt), key: Key('apps-cell-created-${a.appId}')),
    ];
    return SortableTable<AppSummary>(
      keyPrefix: 'apps',
      columns: [for (final c in AppColumn.values) (name: c.name, heading: c.heading, flex: c.flex)],
      sortBy: sortBy.index,
      ascending: ascending,
      onSort: (i) => onSort(AppColumn.values[i]),
      rows: apps,
      rowKey: (a) => Key('app-${a.appId}'),
      cells: cells,
      onOpen: (a) => onOpen(a.appId),
      emptyText: 'No app matches',
      minWidth: 900,
    );
  }
}

class AppsScreen extends StatefulWidget {
  const AppsScreen({
    super.key,
    required this.client,
    this.actions = const [],
    this.onLoaded,
    this.onOpenModelSettings,
    this.search,
    this.preferences,
  });

  final EngineClient client;

  /// Where the list/grid choice is kept; null: the app's own (from [ViewLevel]), if any.
  final ViewPreferences? preferences;

  /// The setup checklist's link to the model server settings (a `setup` item).
  final VoidCallback? onOpenModelSettings;

  /// Called after every load of the app list that succeeds (the shell's start-up
  /// decision, when the engine was not up at start).
  final ValueChanged<List<AppSummary>>? onLoaded;

  /// Extra ribbon buttons (the connection settings).
  final List<Widget> actions;

  /// The engine's app search (`GET /search/apps`); null, or an answer of null: the titles
  /// are searched here.
  final AppSearch? search;

  @override
  State<AppsScreen> createState() => _AppsScreenState();
}

class _AppsScreenState extends State<AppsScreen> {
  List<AppSummary>? _apps;
  TrustView? _trust;
  String? _error;
  late final _phone = PhoneIdeasController(client: widget.client, onChanged: _reload);

  StreamSubscription<EngineEvent>? _sub;
  Timer? _debounce;

  String _query = '';
  List<String>? _matches; // null: no search
  String? _searchMode;
  String? _searchNote;
  int _searchNumber = 0;

  ViewPreferences? _preferences;
  AppsLayout _layout = AppsLayout.list;

  static const _reloadOn = {
    'app_changed',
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

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final preferences = widget.preferences ?? ViewLevel.preferencesOf(context);
    if (preferences != _preferences) {
      _preferences = preferences;
      _layout = preferences?.readAppsLayout() ?? _layout;
    }
  }

  void _setLayout(AppsLayout layout) {
    setState(() => _layout = layout);
    _preferences?.writeAppsLayout(layout);
  }

  /// P3, M52 (Jan): the layout switch, kept in desktop.json, under the search. M57 V1:
  /// the house pill with List, Grid and Table.
  Widget _layoutToggle() => SegmentedPill<AppsLayout>(
    key: const Key('apps-layout'),
    onGlass: true,
    dense: true,
    selected: _layout,
    onSelected: _setLayout,
    segments: const [
      PillSegment(AppsLayout.list, 'List', key: Key('layout-list')),
      PillSegment(AppsLayout.grid, 'Grid', key: Key('layout-grid')),
      PillSegment(AppsLayout.table, 'Table', key: Key('layout-table')),
    ],
  );

  /// M57 V4: the table's order.
  AppColumn _sortBy = AppColumn.lastRun;
  bool _ascending = false;

  void _sort(AppColumn c) => setState(() {
    if (_sortBy == c) {
      _ascending = !_ascending;
    } else {
      _sortBy = c;
      _ascending = c.ascendingFirst;
    }
  });

  Future<void> _reload() async {
    unawaited(_reloadTrust());
    try {
      final apps = [...await widget.client.apps()]
        ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
      if (mounted) {
        setState(() {
          _apps = apps;
          _error = null;
        });
        widget.onLoaded?.call(apps);
      }
    } on Object catch (err) {
      if (mounted) setState(() => _error = '$err');
    }
  }

  void _reloadAll() {
    _phone.reload();
    _reload();
    if (_query.isNotEmpty) _search(_query);
  }

  /// Null (an engine without the route) or a failed read hides the section: the list's
  /// own error line already says when the engine cannot be reached.
  Future<void> _reloadTrust() async {
    TrustView? trust;
    try {
      trust = await widget.client.trust();
    } on Object {
      trust = null;
    }
    if (mounted) setState(() => _trust = trust);
  }

  List<String> _titleMatches(String q) =>
      localMatches(q, _apps ?? const <AppSummary>[], (a) => a.appId, (a) => a.title);

  /// P2: the engine's matches, best first; its titles when it has no search.
  Future<void> _search(String q) async {
    final number = ++_searchNumber;
    if (q.isEmpty) {
      setState(() {
        _query = '';
        _matches = null;
        _searchMode = null;
        _searchNote = null;
      });
      return;
    }
    List<String> ids;
    String? mode, note;
    try {
      final result = await widget.search?.call(q);
      ids = result?.ids ?? _titleMatches(q);
      mode = result?.mode;
    } on Object catch (e) {
      ids = _titleMatches(q);
      note = searchFailedWords(e is EngineRefused ? e.message : e, 'the apps whose title matches');
    }
    if (!mounted || number != _searchNumber) return;
    setState(() {
      _query = q;
      _matches = ids;
      _searchMode = mode;
      _searchNote = note;
    });
  }

  Future<void> _open(String appId) async {
    await Navigator.of(context).push(instantRoute<void>((_) => AppViewScreen(client: widget.client, appId: appId)));
    await _reload();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _sub?.cancel();
    _phone.dispose();
    super.dispose();
  }

  /// M37 P1, M52 A1: the glass pane: the search, the legend, the trust table (each kind
  /// over its value), a faint line between them.
  Widget _panel(List<AppSummary> shown) {
    final trust = _trust;
    final colors = {for (final a in shown) appColor(state: a.state, outstanding: a.outstanding.length).name};
    final parts = [
      Column(
        key: const Key('panel-search'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SearchBarRow(onChanged: _search, hint: 'Search the apps', mode: _searchMode, note: _searchNote),
          const SizedBox(height: 16),
          // M57 V1: a narrow pane shrinks the pill rather than overflow.
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [_layoutToggle(), const SizedBox(width: 4), const HelpTip(HelpTopic.appsLayout)],
            ),
          ),
        ],
      ),
      if (colors.isNotEmpty) VerticalLegend(used: colors),
      if (trust != null) TrustSection(trust: trust, stacked: true),
    ];
    return SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, part) in parts.indexed) ...[if (i > 0) const PanelRule(), part],
        ],
      ),
    );
  }

  /// M52 A2: the white sheet: the phone's new ideas, the list's error, then the cards (or
  /// why none).
  Widget _sheet(BuildContext context, List<AppSummary> shown) {
    final apps = _apps;
    final matches = _matches;
    final error = _error;
    final Widget content;
    if (apps == null && error == null) {
      content = const SliverFillRemaining(hasScrollBody: false, child: Center(child: CircularProgressIndicator()));
    } else if (apps != null && apps.isEmpty) {
      content = const SliverFillRemaining(
        hasScrollBody: false,
        child: Center(child: Text('No apps yet. Start one from "New idea" in the side bar.', key: Key('no-apps'))),
      );
    } else if (matches != null && shown.isEmpty) {
      content = const SliverFillRemaining(
        hasScrollBody: false,
        child: Center(child: Text('No app matches', key: Key('no-match'))),
      );
    } else if (_layout == AppsLayout.table) {
      // M57 V4: the table fills the rest of the sheet and scrolls inside itself.
      content = SliverFillRemaining(
        hasScrollBody: true,
        child: AppsTable(
          key: const Key('apps-table'),
          client: widget.client,
          apps: sortApps(shown, _sortBy, ascending: _ascending),
          sortBy: _sortBy,
          ascending: _ascending,
          onSort: _sort,
          onOpen: _open,
        ),
      );
    } else if (_layout == AppsLayout.grid) {
      // M57 V3: a home screen: the tiles in rows, as many as fit, no card round them.
      content = SliverToBoxAdapter(
        child: Wrap(
          key: const Key('apps-grid'),
          spacing: 24,
          runSpacing: 16,
          children: [
            for (final a in shown)
              AppTile(key: Key('app-${a.appId}'), client: widget.client, app: a, onTap: () => _open(a.appId)),
          ],
        ),
      );
    } else {
      content = SliverToBoxAdapter(
        child: CardGrid(
          key: const Key('apps-grid'),
          // List (M52, M57 V2): one card per row, the sheet's full width, the icon as the
          // 48 px squircle. The pearl rows keep their own 12 px below.
          itemWidth: double.infinity,
          stretch: true,
          gap: 16,
          runGap: 4,
          children: [
            for (final a in shown)
              AppCard(key: Key('app-${a.appId}'), client: widget.client, app: a, onTap: () => _open(a.appId)),
          ],
        ),
      );
    }
    return CustomScrollView(
      key: const Key('apps-scroll'),
      slivers: [
        SliverPadding(
          padding: const EdgeInsets.all(appsMargin),
          sliver: SliverMainAxisGroup(slivers: [
            SliverToBoxAdapter(child: PhoneIdeasNew(controller: _phone, indent: 0)),
            if (error != null)
              SliverToBoxAdapter(
                child: Padding(
                  padding: const EdgeInsets.only(bottom: 16),
                  child: Text(error, key: const Key('error'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ),
              ),
            content,
          ]),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final apps = _apps;
    final matches = _matches;
    final byId = {for (final a in apps ?? const <AppSummary>[]) a.appId: a};
    final shown = matches == null ? apps ?? const <AppSummary>[] : [for (final id in matches) ?byId[id]];
    return FactoryScaffold(
      title: 'Apps',
      help: HelpTopic.appsList,
      // M37 P1: no phone ideas' line and no Check now here any more.
      actions: widget.actions,
      onRefresh: _reloadAll,
      // M52 A1 (Jan, as M48 W1, W2): one window, the glass pane left and the white sheet
      // right, its top at the title bar's bottom; the side and bottom margins stay.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: LayoutBuilder(
          builder: (context, box) => GlassWindow(
            paneWidth: paneWidthFor(box.maxWidth),
            paneKey: const Key('control-panel'),
            sheetKey: const Key('page-sheet'),
            pane: _panel(shown),
            sheet: Builder(builder: (context) => _sheet(context, shown)),
          ),
        ),
      ),
    );
  }
}
