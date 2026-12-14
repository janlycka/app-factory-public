// M34 D7 (docs/milestones/M34.criteria.md): the Production tab. One line per app on the
// stations of the Dashboard's production line (production_line.dart), one marker each:
// the app's icon and title on the left, its latest run's state and time on the right.
// Apps whose latest run is building or waiting come first, newest first; then the others,
// newest first, their lines greyed, the marker where the run ended (delivered at the end,
// stopped with a red mark at its station). A line opens its app. It reloads on an
// `app_changed` or run event, as Apps does (apps_screen.dart).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'app_thumb.dart';
import 'app_view.dart';
import 'dates.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'production_line.dart';
import 'ribbon.dart';
import 'routes.dart';
import 'status_colors.dart';
import 'words.dart';

/// The width of a line's app column (icon and title) and of its state column.
const productionAppColumn = 240.0;
const productionStateColumn = 190.0;

/// One app with its latest run (null: none yet).
typedef ProductionRow = ({AppSummary app, RunSummary? run});

/// The Production tab's order: on the line first, then the others; each newest first (the
/// latest run's start, else the app's last change).
List<ProductionRow> productionRows(List<AppSummary> apps, List<RunSummary> runs) {
  final latest = latestRunByApp(runs);
  final rows = <ProductionRow>[for (final a in apps) (app: a, run: latest[a.appId])];
  DateTime when(ProductionRow r) => r.run?.createdAt ?? r.app.updatedAt;
  bool active(ProductionRow r) => r.run != null && isOnLine(r.run!);
  rows.sort((a, b) {
    if (active(a) != active(b)) return active(a) ? -1 : 1;
    return when(b).compareTo(when(a));
  });
  return rows;
}

class ProductionScreen extends StatefulWidget {
  const ProductionScreen({super.key, required this.client});

  final EngineClient client;

  @override
  State<ProductionScreen> createState() => _ProductionScreenState();
}

class _ProductionScreenState extends State<ProductionScreen> {
  List<ProductionRow>? _rows;
  String? _error;
  StreamSubscription<EngineEvent>? _sub;
  Timer? _debounce;
  int _load = 0;

  /// As Apps (apps_screen.dart): an app or a run changed.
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
  void dispose() {
    _debounce?.cancel();
    _sub?.cancel();
    super.dispose();
  }

  /// Each load has a number; an older one that answers late is dropped.
  Future<void> _reload() async {
    final load = ++_load;
    try {
      final apps = await widget.client.apps();
      final runs = await widget.client.runs();
      if (!mounted || load != _load) return;
      setState(() {
        _rows = productionRows(apps, runs);
        _error = null;
      });
    } on Object catch (err) {
      if (mounted && load == _load) setState(() => _error = err is EngineRefused ? err.message : '$err');
    }
  }

  Future<void> _open(String appId) async {
    await pushInstant<void>(context, (_) => AppViewScreen(client: widget.client, appId: appId));
    await _reload();
  }

  Widget _line(BuildContext context, ProductionRow row, bool first) {
    final style = DocumentStyle.of(context);
    final run = row.run;
    final active = run != null && isOnLine(run);
    final color = run == null ? StatusColor.idle : runColor(run.status);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!first) Divider(height: 1, color: style.edge.withValues(alpha: 0.6)),
        InkWell(
          key: Key('production-row-${row.app.appId}'),
          onTap: () => _open(row.app.appId),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Row(
              children: [
                SizedBox(
                  width: productionAppColumn,
                  child: Row(
                    children: [
                      Container(
                        width: 4,
                        height: 32,
                        decoration: BoxDecoration(
                          color: color.stripe,
                          borderRadius: BorderRadius.circular(2),
                        ),
                      ),
                      const SizedBox(width: 12),
                      AppThumb(client: widget.client, iconRun: row.app.iconRun, size: 36),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          row.app.title,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: style.body.copyWith(
                            fontWeight: FontWeight.w600,
                            color: active ? style.colors.onSurface : style.colors.onSurfaceVariant,
                          ),
                        ),
                      ),
                      const SizedBox(width: 12),
                    ],
                  ),
                ),
                Expanded(child: AppLine(client: widget.client, app: row.app, run: run)),
                SizedBox(
                  width: productionStateColumn,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Text(
                        run == null ? 'No run yet' : statusChipWords(run.status),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: style.body.copyWith(fontWeight: FontWeight.w600),
                      ),
                      if (run != null)
                        Text(shortDate(run.createdAt), maxLines: 1, style: style.note.copyWith(fontSize: 13)),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    final rows = _rows;
    final onLine = rows?.where((r) => r.run != null && isOnLine(r.run!)).length ?? 0;
    return FactoryScaffold(
      title: 'Production',
      help: HelpTopic.productionLine,
      onRefresh: _reload,
      body: ColoredBox(
        color: style.page,
        child: LayoutBuilder(builder: (context, box) {
          final outer = DocumentStyle.pageMargin(box.maxWidth);
          final sheetWidth = box.maxWidth - 2 * outer;
          // The lines need room for eleven stations between the two side columns.
          const least = productionAppColumn + productionStateColumn + 11 * 56 + 48;
          // M34 T1: the document sheet's look (radius 12, the bevel, a light shadow).
          // M39 (Jan): the sheet is white, so all on it takes the light theme's dark text,
          // not the navy page's light text.
          final sheet = Theme(
            data: OnPage.sheetTheme(context),
            child: Builder(builder: (context) {
              final style = DocumentStyle.of(context);
              // M44 W1: the Dashboard's milky glass.
              return MilkyPanel(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(24, 20, 24, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      SizedBox(
                        width: productionAppColumn,
                        child: Text(
                          rows == null
                              ? ''
                              : onLine == 0
                                  ? 'Nothing on the line'
                                  : onLine == 1
                                      ? '1 app on the line'
                                      : '$onLine apps on the line',
                          style: style.note,
                        ),
                      ),
                      const Expanded(child: StationHeader()),
                      const SizedBox(width: productionStateColumn),
                    ],
                  ),
                  const SizedBox(height: 12),
                  if (rows == null && _error == null) const LinearProgressIndicator(),
                  if (rows != null && rows.isEmpty)
                    const Padding(padding: EdgeInsets.all(16), child: Text('No apps yet.')),
                  for (final (i, r) in (rows ?? const <ProductionRow>[]).indexed) _line(context, r, i == 0),
                  if (_error case final e?)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(e, key: const Key('error'), style: TextStyle(color: style.colors.error)),
                    ),
                ],
              ),
            ),
          );
            }),
          );
          return SingleChildScrollView(
            primary: false,
            // M52 U1 (Jan): the sheet right under the title bar, as Runs.
            padding: EdgeInsets.fromLTRB(outer, 0, outer, outer),
            child: sheetWidth >= least
                ? sheet
                : SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    primary: false,
                    child: SizedBox(width: least, child: sheet),
                  ),
          );
        }),
      ),
    );
  }
}
