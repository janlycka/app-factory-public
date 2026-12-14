// M34 D6 (docs/milestones/M34.criteria.md; Jan, 12 December: "a single production line
// spanning from left to right in the dashboard with markers for each app where it currently
// is in the process"): the engine's eleven stations on one belt, each app whose latest run
// is building as a round marker at its run's stage, a cluster with a count where two or
// more share a station, the delivered tray after Deliver and a red tray under the station
// where runs stopped. The stations with a running marker glow; the belt's rollers move
// while something runs. Neither animates under `MediaQuery.disableAnimations`, and the
// controller goes with the widget (the Dashboard left: no more frames).
//
// D7 uses the same stations and markers for its one line per app (production_screen.dart):
// [StationHeader], [AppMarker] and [AppLine] are shared.
//
// M36 G1 (docs/milestones/M36.criteria.md): the band is on the shared glass ([GlassPanel])
// instead of a white sheet. On glass (a dark theme) the idle stations are plates a shade
// lighter than the glass with light icons, and the belt is drawn in translucent white;
// on a light sheet (the Production tab's header) they keep their M34 colours.
//
// M43 F2 (docs/milestones/M43.criteria.md): narrower than the line's width the stations no
// longer scroll (the delivered tray was cut at the glass's edge): the whole floor is scaled
// down to the band's width, and below [_ProductionLineState._labelsWidth] without the
// station names (each station's name in its tooltip then).
import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'app_theme.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'routes.dart';
import 'run_view.dart';
import 'status_colors.dart';
import 'unblock.dart';
import 'words.dart';

/// One station of the line: the engine's stage name, its short name, its icon.
class Station {
  const Station(this.stage, this.label, this.icon);

  final String stage;
  final String label;
  final IconData icon;
}

/// The engine's stages in order (engine/src/app_factory/graph.py `STAGE_IDS`).
const productionStations = <Station>[
  Station('intake', 'Intake', Icons.move_to_inbox_outlined),
  Station('shape', 'Shape', Icons.architecture),
  Station('layouts', 'Layouts', Icons.dashboard_customize_outlined),
  Station('plan', 'Plan', Icons.checklist),
  Station('criteria_tests', 'Tests', Icons.science_outlined),
  Station('build', 'Build', Icons.construction),
  Station('checks', 'Checks', Icons.fact_check_outlined),
  Station('icon', 'Icon', Icons.palette_outlined),
  Station('review', 'Review', Icons.rate_review_outlined),
  Station('learn', 'Learn', Icons.school_outlined),
  Station('deliver', 'Deliver', Icons.local_shipping_outlined),
];

/// The station a run's `current_stage` sits at. An approval waits at the station before
/// it (the spec after Layouts, the result after Review); an unknown or missing stage at
/// the first.
int stationIndex(String? stage) {
  final name = switch (stage) {
    'approve_spec' => 'layouts',
    'approve_result' => 'review',
    'tests' => 'criteria_tests',
    _ => stage,
  };
  final i = productionStations.indexWhere((s) => s.stage == name);
  return i < 0 ? 0 : i;
}

/// Each app's latest run (by `created_at`); runs without an app are left out.
Map<String, RunSummary> latestRunByApp(Iterable<RunSummary> runs) {
  final latest = <String, RunSummary>{};
  for (final r in runs) {
    final app = r.appId;
    if (app == null) continue;
    final had = latest[app];
    if (had == null || r.createdAt.isAfter(had.createdAt)) latest[app] = r;
  }
  return latest;
}

/// A run still on the line: running, or held (waiting for an answer, or interrupted).
bool isOnLine(RunSummary run) => run.status == 'running' || run.status == 'waiting' || run.status == 'interrupted';

/// The runs on the line: each listed app's latest run while it is on the line ([isOnLine]).
/// M49: the line and the sidebar's Waiting tile both count from this, so they agree.
List<({AppSummary app, RunSummary run})> runsOnLine(Iterable<AppSummary> apps, Iterable<RunSummary> runs) {
  final latest = latestRunByApp(runs);
  return [
    for (final a in apps)
      if (latest[a.appId] case final run? when isOnLine(run)) (app: a, run: run),
  ];
}

/// M49 L2: the held runs on the line (not building): waiting for an answer from you, or
/// interrupted.
({int forYou, int interrupted}) heldCounts(Iterable<AppSummary> apps, Iterable<RunSummary> runs) {
  final held = [for (final s in runsOnLine(apps, runs)) s.run.status];
  return (forYou: held.where((s) => s == 'waiting').length, interrupted: held.where((s) => s == 'interrupted').length);
}

/// The station a finished or building run is shown at: a delivered run at Deliver.
int runStation(RunSummary run) =>
    run.status == 'delivered' ? productionStations.length - 1 : stationIndex(run.currentStage);

/// The deep red of a stopped tray and a stopped mark (white text on it reads).
const stoppedRed = Color(0xFFD42A1C);

/// The deep green of the delivered tray's count and the delivered mark.
const deliveredGreen = Color(0xFF0E9A45);

/// The amber of a working station's glow and icon.
const _workAmber = Color(0xFFD99A00);

/// The blue of a pause mark (the attention colour, a shade deeper so the white bars read).
const _pauseBlue = Color(0xFF1F6FE0);

/// The held station's icon colour (a deeper attention blue).
const _heldBlue = Color(0xFF1756C4);

/// M37 L1: the line's highlight colours, saturated (Jan).
const productionHighlights = [stoppedRed, deliveredGreen, _workAmber, _pauseBlue, _heldBlue];

/// The size of a marker (D6: 28–36 px).
const markerSize = 32.0;

/// On glass ([GlassPanel]'s dark theme): an idle station's plate, solid so the belt does
/// not show through it, a shade lighter than the glass; its edge and icon.
final _glassPlate = Color.alphaBlend(const Color(0x47FFFFFF), AppTheme.navy);
const _glassPlateEdge = Color(0x73FFFFFF);

/// Whether [context] is on the glass (its dark theme) rather than a light sheet.
bool _onGlass(BuildContext context) => Theme.of(context).brightness == Brightness.dark;

/// M61 (Jan, sketch B): the Dashboard's band in ink: a near-black panel, stations drawn as
/// line drawings, a dark belt.
abstract final class InkColors {
  static const band = Color(0xFF070B16);
  static const edge = Color(0x1FFFFFFF);
  static const ring = Color(0xFFE1E6F0);
  static const track = Color(0xFF181E2E);
  static const roller = Color(0xFF222A3E);
}

/// Marks the widgets under it as drawn on the ink band (M61).
class _OnInk extends InheritedWidget {
  const _OnInk({required super.child});

  static bool of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<_OnInk>() != null;

  @override
  bool updateShouldNotify(_OnInk old) => false;
}

/// An app's mark on the line: its icon, round; no icon yet, a dot in its [appColor]. A
/// [badge] in its lower right corner: a pause (waiting), a red cross (stopped) or a green
/// tick (delivered).
class AppMarker extends StatefulWidget {
  const AppMarker({super.key, required this.client, required this.app, this.badge = MarkerBadge.none});

  final EngineClient client;
  final AppSummary app;
  final MarkerBadge badge;

  @override
  State<AppMarker> createState() => _AppMarkerState();
}

enum MarkerBadge { none, pause, stopped, delivered }

class _AppMarkerState extends State<AppMarker> {
  Future<Uint8List?>? _bytes;

  @override
  void initState() {
    super.initState();
    _read();
  }

  @override
  void didUpdateWidget(AppMarker old) {
    super.didUpdateWidget(old);
    if (old.app.iconRun != widget.app.iconRun || old.client != widget.client) _read();
  }

  void _read() {
    final run = widget.app.iconRun;
    // A failed read shows the dot, like no icon.
    _bytes = run == null ? null : widget.client.icon(run).catchError((Object _) => null);
  }

  Widget _dot() {
    final color = appColor(state: widget.app.state, outstanding: widget.app.outstanding.length);
    return Container(
      key: Key('marker-dot-${widget.app.appId}'),
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: color.stripe,
        gradient: RadialGradient(
          center: const Alignment(-0.35, -0.4),
          radius: 0.9,
          colors: [Color.lerp(color.stripe, Colors.white, 0.45)!, color.stripe],
        ),
      ),
    );
  }

  Widget _badge() {
    final id = widget.app.appId;
    final (key, color, icon) = switch (widget.badge) {
      MarkerBadge.pause => ('marker-pause-$id', _pauseBlue, Icons.pause),
      MarkerBadge.stopped => ('stopped-mark-$id', stoppedRed, Icons.close),
      MarkerBadge.delivered => ('delivered-mark-$id', deliveredGreen, Icons.check),
      MarkerBadge.none => ('', Colors.transparent, Icons.circle),
    };
    return Positioned(
      right: -4,
      bottom: -4,
      child: Container(
        key: Key(key),
        width: 16,
        height: 16,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: color,
          border: Border.all(color: Colors.white, width: 1.5),
        ),
        child: Icon(icon, size: 10, color: Colors.white),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bytes = _bytes;
    final face = bytes == null
        ? _dot()
        : FutureBuilder<Uint8List?>(
            future: bytes,
            builder: (context, snap) {
              final data = snap.data;
              if (data == null) return _dot();
              return Image.memory(data, fit: BoxFit.cover, gaplessPlayback: true);
            },
          );
    return SizedBox(
      key: Key('marker-${widget.app.appId}'),
      width: markerSize,
      height: markerSize,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Positioned.fill(
            child: DecoratedBox(
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: Colors.white,
                border: Border.all(color: Colors.white, width: 2),
                boxShadow: [
                  BoxShadow(color: Colors.black.withValues(alpha: 0.22), blurRadius: 6, offset: const Offset(0, 2)),
                ],
              ),
              child: Padding(
                padding: const EdgeInsets.all(2),
                child: ClipOval(child: face),
              ),
            ),
          ),
          if (widget.badge != MarkerBadge.none) _badge(),
        ],
      ),
    );
  }
}

/// How a station looks: idle, working (a running marker: amber, glowing) or held (only
/// held markers: the attention blue, steady).
enum _Load { idle, working, held }

/// A station: a round plate with its icon, its short name under it.
class _StationNode extends StatelessWidget {
  const _StationNode({required this.station, this.load = _Load.idle, this.glow, this.size = 40, this.label = true});

  final Station station;
  final _Load load;

  /// The name under the plate; without it, the name is the plate's tooltip.
  final bool label;

  /// The glow's phase (0–1) for a working station; null: none.
  final double? glow;
  final double size;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final (fill, edge, ink) = switch (load) {
      _Load.working => (StatusColor.building.tint, StatusColor.building.stripe, _workAmber),
      _Load.held => (StatusColor.attention.tint, StatusColor.attention.stripe, _heldBlue),
      _Load.idle =>
        _OnInk.of(context)
            ? (InkColors.band, InkColors.ring, GlassColors.text)
            : _onGlass(context)
            ? (_glassPlate, _glassPlateEdge, GlassColors.muted)
            : (colors.surfaceContainerLowest, colors.outlineVariant, colors.onSurfaceVariant),
    };
    final g = glow;
    final plate = Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: fill,
        border: Border.all(color: edge, width: load == _Load.idle && !_OnInk.of(context) ? 1.5 : 2),
        boxShadow: [
          if (g != null)
            BoxShadow(
              color: StatusColor.building.stripe.withValues(alpha: 0.35 + 0.4 * g),
              blurRadius: 8 + 14 * g,
              spreadRadius: 1 + 4 * g,
            ),
          BoxShadow(color: Colors.black.withValues(alpha: 0.08), blurRadius: 2, offset: const Offset(0, 1)),
        ],
      ),
      child: Icon(station.icon, size: size * 0.5, color: ink),
    );
    final shown = g == null ? plate : KeyedSubtree(key: Key('glow-${station.stage}'), child: plate);
    if (!label) {
      return Column(
        key: Key('station-${station.stage}'),
        mainAxisSize: MainAxisSize.min,
        children: [Tooltip(message: station.label, child: shown)],
      );
    }
    return Column(
      key: Key('station-${station.stage}'),
      mainAxisSize: MainAxisSize.min,
      children: [
        shown,
        const SizedBox(height: 6),
        Text(
          station.label,
          maxLines: 1,
          overflow: TextOverflow.fade,
          softWrap: false,
          style: Theme.of(context).textTheme.labelMedium?.copyWith(
            color: load == _Load.idle ? colors.onSurfaceVariant : colors.onSurface,
            fontWeight: load == _Load.idle ? FontWeight.w500 : FontWeight.w700,
            letterSpacing: 0.2,
          ),
        ),
      ],
    );
  }
}

/// The belt: a rounded track through the stations' centres, rollers across it (moving
/// with [phase]), a dashed run-out to the delivered tray.
class _BeltPainter extends CustomPainter {
  _BeltPainter({
    required this.columns,
    required this.stations,
    required this.y,
    required this.phase,
    required this.track,
    required this.edge,
    required this.roller,
  });

  final int columns;
  final int stations;
  final double y;
  final double phase;
  final Color track;
  final Color edge;
  final Color roller;

  @override
  void paint(Canvas canvas, Size size) {
    final col = size.width / columns;
    final x0 = col / 2;
    final x1 = col * (stations - 0.5);
    const h = 12.0;
    final belt = RRect.fromLTRBR(x0, y - h / 2, x1, y + h / 2, const Radius.circular(h / 2));
    canvas.drawRRect(belt, Paint()..color = track);
    canvas.save();
    canvas.clipRRect(belt);
    final rollers = Paint()
      ..color = roller
      ..strokeWidth = 1.5;
    const step = 12.0;
    for (var x = x0 - step + (phase * step); x < x1 + step; x += step) {
      canvas.drawLine(Offset(x, y - h / 2), Offset(x + 4, y + h / 2), rollers);
    }
    canvas.restore();
    canvas.drawRRect(
      belt,
      Paint()
        ..color = edge
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1,
    );
    if (columns > stations) {
      // The run-out to the tray: dashes.
      final dash = Paint()
        ..color = edge
        ..strokeWidth = 2
        ..strokeCap = StrokeCap.round;
      final end = col * (stations + 0.5) - 32;
      for (var x = x1 + 6; x < end; x += 9) {
        canvas.drawLine(Offset(x, y), Offset(math.min(x + 4, end), y), dash);
      }
    }
  }

  @override
  bool shouldRepaint(_BeltPainter old) =>
      old.phase != phase || old.track != track || old.edge != edge || old.y != y || old.columns != columns;
}

/// The stations in a row of equal columns, as the band and the Production tab's header
/// draw them.
class StationHeader extends StatelessWidget {
  const StationHeader({super.key, this.size = 32});

  final double size;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      for (final s in productionStations)
        Expanded(
          child: Center(
            child: _StationNode(station: s, size: size),
          ),
        ),
    ],
  );
}

/// The Dashboard's band (D6). [onOpenRun] opens a run (the Dashboard's own, which refreshes
/// its lists after); null: the run page is pushed here. [onOpenProduction]: a tap on the
/// band away from a marker.
class ProductionLine extends StatefulWidget {
  const ProductionLine({
    super.key,
    required this.client,
    required this.apps,
    required this.runs,
    this.onOpenRun,
    this.onOpenProduction,
    this.onRunsChanged,
  });

  final EngineClient client;
  final List<AppSummary> apps;
  final List<RunSummary> runs;
  final ValueChanged<String>? onOpenRun;
  final VoidCallback? onOpenProduction;

  /// M60 B4: told when a run was deleted from the red badge's list, to read the runs again.
  final VoidCallback? onRunsChanged;

  @override
  State<ProductionLine> createState() => _ProductionLineState();
}

/// An app on the line, at [station].
typedef _Spot = ({AppSummary app, RunSummary run, int station});

class _ProductionLineState extends State<ProductionLine> with SingleTickerProviderStateMixin {
  late final AnimationController _glow = AnimationController(vsync: this, duration: const Duration(milliseconds: 1800));

  bool _working = false;
  bool _still = false;

  /// M60 B4: runs deleted here, left out at once, before the runs are read again.
  final Set<String> _gone = {};

  List<RunSummary> get _runs => [for (final r in widget.runs) if (!_gone.contains(r.runId)) r];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _still = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    _sync();
  }

  @override
  void didUpdateWidget(ProductionLine old) {
    super.didUpdateWidget(old);
    _sync();
  }

  @override
  void dispose() {
    _glow.dispose();
    super.dispose();
  }

  /// Animates only while a run is working and animations are on.
  void _sync() {
    _working = _spots().any((s) => s.run.status == 'running');
    if (_working && !_still) {
      if (!_glow.isAnimating) unawaited(_glow.repeat());
    } else {
      _glow.stop();
    }
  }

  List<_Spot> _spots() {
    final spots = <_Spot>[
      for (final (:app, :run) in runsOnLine(widget.apps, _runs))
        (app: app, run: run, station: stationIndex(run.currentStage)),
    ];
    // Newest run first: a cluster shows the latest app's icon.
    return spots..sort((a, b) => b.run.createdAt.compareTo(a.run.createdAt));
  }

  void _open(String runId) {
    final open = widget.onOpenRun;
    if (open != null) {
      open(runId);
    } else {
      unawaited(pushInstant<void>(context, (_) => RunViewScreen(client: widget.client, runId: runId)));
    }
  }

  Future<void> _openCluster(BuildContext context, List<_Spot> spots) async {
    final box = context.findRenderObject()! as RenderBox;
    final overlay = Overlay.of(context).context.findRenderObject()! as RenderBox;
    final at = box.localToGlobal(Offset(0, box.size.height + 4), ancestor: overlay);
    final chosen = await showMenu<String>(
      context: context,
      position: RelativeRect.fromLTRB(at.dx, at.dy, overlay.size.width - at.dx, 0),
      items: [
        for (final s in spots)
          PopupMenuItem<String>(
            key: Key('cluster-item-${s.app.appId}'),
            value: s.run.runId,
            child: Row(
              children: [
                AppMarker(client: widget.client, app: s.app, badge: _badgeOf(s.run)),
                const SizedBox(width: 12),
                Flexible(child: Text(s.app.title, maxLines: 1, overflow: TextOverflow.ellipsis)),
              ],
            ),
          ),
      ],
    );
    if (chosen != null && mounted) _open(chosen);
  }

  static MarkerBadge _badgeOf(RunSummary run) => run.status == 'running' ? MarkerBadge.none : MarkerBadge.pause;

  static String _tip(_Spot s) =>
      '${s.app.title}: ${statusChipWords(s.run.status).toLowerCase()} at '
      '${productionStations[s.station].label}';

  Widget _markerAt(List<_Spot> here, String stage) {
    final first = here.first;
    final marker = AppMarker(client: widget.client, app: first.app, badge: _badgeOf(first.run));
    if (here.length == 1) {
      return Tooltip(
        message: _tip(first),
        child: MouseRegion(
          cursor: SystemMouseCursors.click,
          child: GestureDetector(onTap: () => _open(first.run.runId), child: marker),
        ),
      );
    }
    return Tooltip(
      message: here.map((s) => s.app.title).join(', '),
      child: MouseRegion(
        cursor: SystemMouseCursors.click,
        child: Builder(
          builder: (context) => GestureDetector(
            key: Key('cluster-$stage'),
            onTap: () => _openCluster(context, here),
            child: Badge(
              label: Text('${here.length}'),
              backgroundColor: const Color(0xFF1F2A44),
              textColor: Colors.white,
              offset: const Offset(6, -6),
              child: marker,
            ),
          ),
        ),
      ),
    );
  }

  /// M60 B2: the stopped runs at [station] (each listed app's latest run), newest first.
  List<BlockedRun> _blockedAt(int station) {
    final latest = latestRunByApp(_runs);
    final label = productionStations[station].label;
    return [
      for (final a in widget.apps)
        if (latest[a.appId] case final run? when run.status == 'stopped' && stationIndex(run.currentStage) == station)
          (run: run, app: a.title, stage: label),
    ]..sort((a, b) => b.run.createdAt.compareTo(a.run.createdAt));
  }

  /// M60 B2: the red badge, clicked: its runs with Fix & restart and Delete.
  Future<void> _openBlocked(int station) async {
    final runs = _blockedAt(station);
    if (runs.isEmpty) return;
    // The navigator's context: the band's glass theme (light text) stays out of the dialog.
    await showDialog<void>(
      context: Navigator.of(context).context,
      builder: (_) => BlockedRunsDialog(
        client: widget.client,
        title: 'Stopped at ${productionStations[station].label}',
        runs: runs,
        onOpenRun: _open,
        onDeleted: (id) {
          if (mounted) setState(() => _gone.add(id));
          widget.onRunsChanged?.call();
        },
      ),
    );
  }

  /// Heights of the band's rows.
  static const double _markerRow = 48;
  static const double _plate = 40;
  static const double _trayRow = 30;

  /// Below this the floor is laid out at this width and scaled down to fit (M43 F2).
  static const double _minWidth = 760;

  /// Below this band width the stations go without their names, laid out at [_bareWidth].
  static const double _labelsWidth = 600;
  static const double _bareWidth = 552;

  Widget _floor(BuildContext context, List<_Spot> spots, double phase, {bool labels = true}) {
    final colors = Theme.of(context).colorScheme;
    final latest = latestRunByApp(_runs);
    final known = {for (final a in widget.apps) a.appId};
    var delivered = 0;
    final stopped = List<int>.filled(productionStations.length, 0);
    for (final entry in latest.entries) {
      if (!known.contains(entry.key)) continue;
      final run = entry.value;
      if (run.status == 'delivered') delivered++;
      if (run.status == 'stopped') stopped[stationIndex(run.currentStage)]++;
    }
    final byStation = <int, List<_Spot>>{};
    for (final s in spots) {
      (byStation[s.station] ??= []).add(s);
    }
    final glow = _working ? (_still ? 0.6 : 0.5 - 0.5 * math.cos(phase * 2 * math.pi)) : null;
    final columns = productionStations.length + 1;
    final label = Theme.of(context).textTheme.labelMedium;

    Widget column(int i) {
      final station = productionStations[i];
      final here = byStation[i] ?? const <_Spot>[];
      final load = here.any((s) => s.run.status == 'running')
          ? _Load.working
          : here.isEmpty
          ? _Load.idle
          : _Load.held;
      return Column(
        children: [
          SizedBox(
            height: _markerRow,
            child: here.isEmpty
                ? null
                : Column(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      _markerAt(here, station.stage),
                      Container(width: 2, height: 8, color: colors.outline.withValues(alpha: 0.5)),
                    ],
                  ),
          ),
          _StationNode(
            station: station,
            load: load,
            glow: load == _Load.working ? glow : null,
            size: _plate,
            label: labels,
          ),
          const SizedBox(height: 8),
          SizedBox(
            height: _trayRow,
            child: stopped[i] == 0
                ? null
                : Center(
                    child: Tooltip(
                      message: stopped[i] == 1
                          ? '1 app stopped at ${station.label}: click to fix or delete'
                          : '${stopped[i]} apps stopped at ${station.label}: click to fix or delete',
                      child: MouseRegion(
                       cursor: SystemMouseCursors.click,
                       child: GestureDetector(
                       onTap: () => _openBlocked(i),
                       child: Container(
                        key: Key('stopped-tray-${station.stage}'),
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(
                          color: stoppedRed,
                          borderRadius: BorderRadius.circular(8),
                          boxShadow: [
                            BoxShadow(
                              color: stoppedRed.withValues(alpha: 0.3),
                              blurRadius: 4,
                              offset: const Offset(0, 1),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Icon(Icons.block, size: 12, color: Colors.white),
                            const SizedBox(width: 4),
                            Text(
                              '${stopped[i]}',
                              style: label?.copyWith(color: Colors.white, fontWeight: FontWeight.w700),
                            ),
                          ],
                        ),
                      ),
                      ),
                      ),
                    ),
                  ),
          ),
        ],
      );
    }

    final tray = Column(
      children: [
        const SizedBox(height: _markerRow - 6),
        Tooltip(
          message: delivered == 1 ? '1 app delivered' : '$delivered apps delivered',
          child: SizedBox(
            key: const Key('delivered-tray'),
            // M37 L1 (Jan): a green stamp with a jagged edge, the count inside it.
            width: _plate + 16,
            height: _plate + 16,
            child: CustomPaint(
              painter: const StampPainter(color: deliveredGreen),
              child: Center(
                child: Text(
                  '$delivered',
                  key: const Key('delivered-count'),
                  style: label?.copyWith(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 16, height: 1),
                ),
              ),
            ),
          ),
        ),
        if (labels) ...[
          const SizedBox(height: 4),
          Text(
            'Delivered',
            maxLines: 1,
            softWrap: false,
            overflow: TextOverflow.fade,
            style: label?.copyWith(color: colors.onSurfaceVariant),
          ),
        ],
      ],
    );

    return Stack(
      children: [
        Positioned.fill(
          child: CustomPaint(
            painter: _BeltPainter(
              columns: columns,
              stations: productionStations.length,
              y: _markerRow + _plate / 2,
              phase: _working && !_still ? phase : 0,
              track: _OnInk.of(context)
                  ? InkColors.track
                  : _onGlass(context)
                  ? const Color(0x1FFFFFFF)
                  : colors.surfaceContainerHigh,
              edge: _OnInk.of(context)
                  ? InkColors.edge
                  : _onGlass(context)
                  ? const Color(0x47FFFFFF)
                  : colors.outlineVariant,
              roller: _OnInk.of(context)
                  ? InkColors.roller
                  : _onGlass(context)
                  ? const Color(0x2EFFFFFF)
                  : colors.outline.withValues(alpha: 0.35),
            ),
          ),
        ),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (var i = 0; i < productionStations.length; i++) Expanded(child: column(i)),
            Expanded(child: tray),
          ],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final spots = _spots();
    final running = spots.where((s) => s.run.status == 'running').length;
    // M49 L1: only what is building; the held runs are the sidebar's Waiting tile.
    final summary = spots.isEmpty
        ? 'Nothing on the line'
        : running == 0
        ? 'Nothing building'
        : '$running building';
    return MouseRegion(
      cursor: widget.onOpenProduction == null ? MouseCursor.defer : SystemMouseCursors.click,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: widget.onOpenProduction,
        child: GlassPanel(
          key: const Key('production-line'),
          padding: const EdgeInsets.fromLTRB(24, 16, 24, 12),
          // M61 I1: ink, solid, no glows, a faint edge.
          fill: InkColors.band,
          edgeColor: InkColors.edge,
          glows: false,
          child: _OnInk(
            child: Builder(
              builder: (context) {
                // The glass's theme, not the one around the band.
                final style = DocumentStyle.of(context);
                // M46 P1, P2 (Jan): no name; the (i) and the summary float over the floor's
                // top corners, so the card is one line shorter.
                return Stack(
                  key: const Key('line-floor'),
                  children: [
                    LayoutBuilder(
                      builder: (context, box) {
                        final labels = box.maxWidth >= _labelsWidth;
                        final width = math.max(box.maxWidth, labels ? _minWidth : _bareWidth);
                        final floor = SizedBox(
                          width: width,
                          child: AnimatedBuilder(
                            animation: _glow,
                            builder: (context, _) => _floor(context, spots, _glow.value, labels: labels),
                          ),
                        );
                        // M43 F2: scaled down to the band, never past its edge.
                        return width > box.maxWidth ? FittedBox(fit: BoxFit.scaleDown, child: floor) : floor;
                      },
                    ),
                    const Positioned(top: 0, left: 0, child: HelpTip(HelpTopic.productionLine)),
                    Positioned(
                      top: 0,
                      right: 0,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 260),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          mainAxisAlignment: MainAxisAlignment.end,
                          children: [
                            if (_working)
                              Container(
                                width: 8,
                                height: 8,
                                margin: const EdgeInsets.only(right: 8),
                                decoration: const BoxDecoration(shape: BoxShape.circle, color: _workAmber),
                              ),
                            Flexible(
                              child: Text(
                                summary,
                                key: Key(spots.isEmpty ? 'line-empty' : 'line-summary'),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: style.note,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

/// One app's line on the Production tab (D7): the belt as a thin track through the
/// stations, filled up to the app's station, its one marker there. [active]: building or
/// waiting; otherwise the line is greyed.
class AppLine extends StatelessWidget {
  const AppLine({super.key, required this.client, required this.app, this.run});

  final EngineClient client;
  final AppSummary app;

  /// The app's latest run; null: no run yet (stations only).
  final RunSummary? run;

  @override
  Widget build(BuildContext context) {
    final run = this.run;
    final active = run != null && isOnLine(run);
    final at = run == null ? -1 : runStation(run);
    final color = run == null ? StatusColor.idle : runColor(run.status);
    final badge = switch (run?.status) {
      'stopped' => MarkerBadge.stopped,
      'delivered' => MarkerBadge.delivered,
      'waiting' || 'interrupted' => MarkerBadge.pause,
      _ => MarkerBadge.none,
    };
    final colors = Theme.of(context).colorScheme;
    return Opacity(
      key: Key('line-${app.appId}'),
      opacity: active ? 1 : 0.5,
      child: SizedBox(
        height: markerSize + 8,
        child: Stack(
          children: [
            Positioned.fill(
              child: CustomPaint(
                painter: _TrackPainter(
                  stations: productionStations.length,
                  at: at,
                  fill: color.stripe,
                  track: colors.outlineVariant,
                ),
              ),
            ),
            Row(
              children: [
                for (var i = 0; i < productionStations.length; i++)
                  Expanded(
                    child: Center(
                      child: i == at ? AppMarker(client: client, app: app, badge: badge) : null,
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _TrackPainter extends CustomPainter {
  _TrackPainter({required this.stations, required this.at, required this.fill, required this.track});

  final int stations;
  final int at;
  final Color fill;
  final Color track;

  @override
  void paint(Canvas canvas, Size size) {
    final col = size.width / stations;
    final y = size.height / 2;
    double x(int i) => col * (i + 0.5);
    final line = Paint()
      ..strokeWidth = 4
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(Offset(x(0), y), Offset(x(stations - 1), y), line..color = track);
    if (at > 0) canvas.drawLine(Offset(x(0), y), Offset(x(at), y), line..color = fill);
    for (var i = 0; i < stations; i++) {
      final done = i <= at;
      canvas.drawCircle(Offset(x(i), y), 5, Paint()..color = done ? fill : Colors.white);
      canvas.drawCircle(
        Offset(x(i), y),
        5,
        Paint()
          ..color = done ? fill : track
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.5,
      );
    }
  }

  @override
  bool shouldRepaint(_TrackPainter old) =>
      old.at != at || old.fill != fill || old.track != track || old.stations != stations;
}

/// M37 L1: a seal stamp's outline: a disc whose edge rises and falls in [points] soft
/// scallops (as Material's "verified" badge), filled with [color], with a light inner ring.
class StampPainter extends CustomPainter {
  const StampPainter({required this.color, this.points = 10});

  final Color color;
  final int points;

  /// The stamp's outline in [size].
  Path outline(Size size) {
    final c = size.center(Offset.zero);
    final outer = size.shortestSide / 2;
    final inner = outer * 0.88;
    final path = Path();
    const steps = 240;
    for (var i = 0; i <= steps; i++) {
      final a = -math.pi / 2 + 2 * math.pi * i / steps;
      // A rounded wave: cos^2 keeps the scallops soft, not spiky.
      final w = math.pow(math.cos(points * a / 2), 2).toDouble();
      final r = inner + (outer - inner) * w;
      final p = c + Offset(math.cos(a) * r, math.sin(a) * r);
      i == 0 ? path.moveTo(p.dx, p.dy) : path.lineTo(p.dx, p.dy);
    }
    return path..close();
  }

  @override
  void paint(Canvas canvas, Size size) {
    final path = outline(size);
    canvas.drawShadow(path, Colors.black, 2, false);
    canvas.drawPath(path, Paint()..color = color);
    canvas.drawCircle(
      size.center(Offset.zero),
      size.shortestSide / 2 * 0.66,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.2
        ..color = Colors.white.withValues(alpha: 0.55),
    );
  }

  @override
  bool shouldRepaint(StampPainter old) => old.color != color || old.points != points;
}
