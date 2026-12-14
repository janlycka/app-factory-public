// The app at a glance (ADR-025, M22 task 2): the spec's overview flow drawn top-down.
// Shapes, lines and arrow heads are painted; labels are plain Text widgets laid over the
// painting, so they are shown as text and never interpreted. The model sends no
// coordinates: the layout is computed here (rows by longest path, as in
// diagram_painter.dart's layered layout, but top-down).
import 'dart:math' as math;
import 'dart:ui' show PathMetric;

import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';

/// Where each node sits: its row and its place in the row, plus the edges that close a
/// cycle (drawn as loops round the right side). An edge that skips rows gets a narrow
/// slot in each row it crosses (a waypoint, ordered with the row's boxes), so it passes
/// between boxes, never through one.
class OverviewLayout {
  OverviewLayout._(
    this.overview,
    this.row,
    this.column,
    this.backEdges,
    this._order,
    this._itemRow,
    this._chains,
  );

  static const double boxW = 160;
  static const double boxH = 64;
  static const double gapX = 36;
  static const double gapY = 58;
  static const double pad = 16;

  /// The width of a waypoint slot in a row.
  static const double slotW = 12;

  /// Room right of the boxes for the first loop, each further loop, and its label.
  static const double loopGap = 24;
  static const double loopStep = 14;
  static const double pillMaxW = 120;

  final SpecOverview overview;
  final Map<String, int> row;

  /// A node's place in its row, counting waypoint slots.
  final Map<String, int> column;

  /// Indices into `overview.edges` of the edges that close a cycle (self-loops too).
  final Set<int> backEdges;

  /// Each row's items, left to right: item `i < nodes.length` is node `i`, the rest are
  /// waypoint slots.
  final List<List<int>> _order;
  final List<int> _itemRow;

  /// A forward edge's waypoint slots, top to bottom (empty when it spans one row).
  final Map<int, List<int>> _chains;

  late final Map<String, int> _item = {
    for (var i = 0; i < overview.nodes.length; i++) overview.nodes[i].id: i,
  };

  double _w(int item) => item < overview.nodes.length ? boxW : slotW;
  double _rowW(List<int> items) =>
      items.fold(0.0, (s, i) => s + _w(i)) + math.max(0, items.length - 1) * gapX;

  late final double _innerW = _order.fold(0.0, (m, r) => math.max(m, _rowW(r)));

  late final Map<int, double> _left = () {
    final m = <int, double>{};
    for (final items in _order) {
      var x = pad + (_innerW - _rowW(items)) / 2;
      for (final i in items) {
        m[i] = x;
        x += _w(i) + gapX;
      }
    }
    return m;
  }();

  double get _loopRoom =>
      backEdges.isEmpty ? 0 : loopGap + (backEdges.length - 1) * loopStep + 4 + pillMaxW;

  /// Room above the first row and below the last for loops' horizontal runs.
  double get _loopEdge => backEdges.isEmpty ? 0 : 6.0 * backEdges.length + 6;

  double _rowTop(int r) => pad + _loopEdge + r * (boxH + gapY);

  Rect _itemRect(int item) => Rect.fromLTWH(_left[item]!, _rowTop(_itemRow[item]), _w(item), boxH);

  Rect rectOf(String id) => _itemRect(_item[id]!);

  Size get size => Size(
    pad * 2 + _innerW + _loopRoom,
    pad * 2 + _loopEdge * 2 + _order.length * boxH + (_order.length - 1) * gapY,
  );

  /// The x of a loop's vertical run: right of every box and slot in the rows it spans.
  double loopX(int edgeIndex) {
    final e = overview.edges[edgeIndex];
    final lo = math.min(row[e.from]!, row[e.to]!), hi = math.max(row[e.from]!, row[e.to]!);
    var right = 0.0;
    for (var r = lo; r <= hi; r++) {
      for (final i in _order[r]) {
        right = math.max(right, _itemRect(i).right);
      }
    }
    return right + loopGap + _loopRank(edgeIndex) * loopStep;
  }

  int _loopRank(int edgeIndex) => (backEdges.toList()..sort()).indexOf(edgeIndex);

  /// The corners of a loop's path: down out of the source's bottom right, right in the
  /// gap below its row, up beside every box in between, left in the gap above the
  /// target's row, down into the target's top right. So a loop never crosses a box.
  List<Offset> loopPoints(int edgeIndex) {
    final e = overview.edges[edgeIndex];
    final a = rectOf(e.from), b = rectOf(e.to);
    final k = _loopRank(edgeIndex);
    final x = loopX(edgeIndex);
    final start = Offset(a.right - 22 - k * 6, a.bottom);
    final end = Offset(b.right - 22 - k * 6, b.top);
    final below = a.bottom + 10 + k * 6, above = b.top - 10 - k * 6;
    return [
      start,
      Offset(start.dx, below),
      Offset(x, below),
      Offset(x, above),
      Offset(end.dx, above),
      end,
    ];
  }

  /// The points an edge's line passes through. A forward edge: out of the source's
  /// bottom, down through each waypoint slot, into the target's top; several edges at one
  /// box are spread along its side, ordered by where they go. A back edge: [loopPoints].
  List<Offset> edgePoints(int edgeIndex) {
    if (backEdges.contains(edgeIndex)) return loopPoints(edgeIndex);
    final e = overview.edges[edgeIndex];
    final pts = <Offset>[rectOf(e.from).bottomCenter + Offset(_spread(edgeIndex, out: true), 0)];
    for (final s in _chains[edgeIndex]!) {
      final r = _itemRect(s);
      pts
        ..add(r.topCenter)
        ..add(r.bottomCenter);
    }
    pts.add(rectOf(e.to).topCenter + Offset(_spread(edgeIndex, out: false), 0));
    return pts;
  }

  /// The x where an edge's line leaves (or arrives), as the next (previous) point sees it.
  double _nextX(int i, {required bool out}) {
    final e = overview.edges[i];
    final chain = _chains[i]!;
    if (chain.isEmpty) return rectOf(out ? e.to : e.from).center.dx;
    return _itemRect(out ? chain.first : chain.last).center.dx;
  }

  double _spread(int edgeIndex, {required bool out}) {
    final e = overview.edges[edgeIndex];
    final id = out ? e.from : e.to;
    final same =
        [
          for (var i = 0; i < overview.edges.length; i++)
            if (!backEdges.contains(i) &&
                (out ? overview.edges[i].from : overview.edges[i].to) == id)
              i,
        ]..sort((p, q) {
          final c = _nextX(p, out: out).compareTo(_nextX(q, out: out));
          return c != 0 ? c : p.compareTo(q);
        });
    if (same.length < 2) return 0;
    final step = math.min(18.0, (boxW - 48) / (same.length - 1));
    return (same.indexOf(edgeIndex) - (same.length - 1) / 2) * step;
  }
}

/// The layout of `o`, without painting.
///
/// - Back edges: a depth-first search in node order, starting from the nodes nothing
///   points to, then any left; an edge to a node on the search's stack closes a cycle.
/// - Rows: a node's longest path over the other edges. Then a node nothing points to,
///   other than the first node, moves down to one row above its highest child, so it
///   sits next to what it leads into.
/// - An edge that skips rows gets a waypoint slot in each row between.
/// - Order in a row: by the mean x of the parents (sweeping down), then of the children
///   (sweeping up), then of the parents again; ties keep node order.
OverviewLayout overviewRows(SpecOverview o) {
  final ids = [for (final n in o.nodes) n.id];
  final index = {for (var i = 0; i < ids.length; i++) ids[i]: i};
  final out = {for (final id in ids) id: <int>[]};
  for (var i = 0; i < o.edges.length; i++) {
    out[o.edges[i].from]!.add(i);
  }

  final back = <int>{};
  final state = <String, int>{}; // 1 on the stack, 2 done
  void visit(String id) {
    state[id] = 1;
    for (final i in out[id]!) {
      final to = o.edges[i].to;
      final s = state[to];
      if (s == 1) {
        back.add(i);
      } else if (s == null) {
        visit(to);
      }
    }
    state[id] = 2;
  }

  final hasIncoming = {
    for (final e in o.edges)
      if (e.from != e.to) e.to,
  };
  for (final id in [...ids.where((id) => !hasIncoming.contains(id)), ...ids]) {
    if (!state.containsKey(id)) visit(id);
  }
  final forward = [
    for (var i = 0; i < o.edges.length; i++)
      if (!back.contains(i)) i,
  ];

  // Longest path over the forward edges (a DAG once the back edges are out).
  final row = <String, int>{};
  int rowOf(String id) => row[id] ??= [
    for (final i in forward)
      if (o.edges[i].to == id) rowOf(o.edges[i].from) + 1,
  ].fold(0, math.max);
  for (final id in ids) {
    rowOf(id);
  }
  // Sources other than the first node: one row above their highest child.
  for (final id in ids.skip(1)) {
    if (forward.any((i) => o.edges[i].to == id)) continue;
    final children = [
      for (final i in forward)
        if (o.edges[i].from == id) row[o.edges[i].to]!,
    ];
    if (children.isNotEmpty) row[id] = children.reduce(math.min) - 1;
  }

  // Items: the nodes, then a waypoint slot per row crossed by a long edge.
  final itemRow = [for (final id in ids) row[id]!];
  final preds = [for (final _ in ids) <int>[]];
  final succs = [for (final _ in ids) <int>[]];
  final chains = <int, List<int>>{};
  for (final i in forward) {
    final e = o.edges[i];
    final chain = <int>[];
    var prev = index[e.from]!;
    for (var r = row[e.from]! + 1; r < row[e.to]!; r++) {
      final s = itemRow.length;
      itemRow.add(r);
      preds.add([prev]);
      succs.add([]);
      succs[prev].add(s);
      chain.add(s);
      prev = s;
    }
    final to = index[e.to]!;
    succs[prev].add(to);
    preds[to].add(prev);
    chains[i] = chain;
  }

  final rows = itemRow.fold(0, math.max) + 1;
  final order = [
    for (var r = 0; r < rows; r++)
      [
        for (var i = 0; i < itemRow.length; i++)
          if (itemRow[i] == r) i,
      ],
  ];
  double width(int item) => item < ids.length ? OverviewLayout.boxW : OverviewLayout.slotW;
  final rel = <int, double>{}; // an item's centre x, relative to its row's centre
  void place(List<int> items) {
    final total =
        items.fold(0.0, (s, i) => s + width(i)) +
        math.max(0, items.length - 1) * OverviewLayout.gapX;
    var x = -total / 2;
    for (final i in items) {
      rel[i] = x + width(i) / 2;
      x += width(i) + OverviewLayout.gapX;
    }
  }

  void sweep(Iterable<int> rowIndices, List<List<int>> neighbours) {
    for (final r in rowIndices) {
      final items = order[r];
      final key = {
        for (final i in items)
          i: neighbours[i].isEmpty
              ? rel[i]!
              : neighbours[i].map((n) => rel[n]!).reduce((a, b) => a + b) / neighbours[i].length,
      };
      final before = {for (var k = 0; k < items.length; k++) items[k]: k};
      items.sort((a, b) {
        final c = key[a]!.compareTo(key[b]!);
        return c != 0 ? c : before[a]!.compareTo(before[b]!);
      });
      place(items);
    }
  }

  order.forEach(place);
  sweep([for (var r = 1; r < rows; r++) r], preds);
  sweep([for (var r = rows - 2; r >= 0; r--) r], succs);
  sweep([for (var r = 1; r < rows; r++) r], preds);

  final column = <String, int>{
    for (final items in order)
      for (var c = 0; c < items.length; c++)
        if (items[c] < ids.length) ids[items[c]]: c,
  };
  return OverviewLayout._(o, row, column, back, order, itemRow, chains);
}

/// A kind's colours and its words in the legend.
class _KindStyle {
  const _KindStyle(this.fill, this.stroke, this.text, this.legend);
  final Color fill;
  final Color stroke;
  final Color text;
  final String legend;
}

_KindStyle _style(OverviewKind k, ColorScheme c) => switch (k) {
  OverviewKind.screen => _KindStyle(
    c.primaryContainer,
    c.primary,
    c.onPrimaryContainer,
    'A screen',
  ),
  // Jan, 14 Dec: the theme's tertiary (pink, derived from navy) replaced by a calm teal.
  OverviewKind.action => _KindStyle(
    c.brightness == Brightness.dark ? const Color(0xFF12332F) : const Color(0xFFDDEFEC),
    c.brightness == Brightness.dark ? const Color(0xFF5FB3A8) : const Color(0xFF2F7D74),
    c.brightness == Brightness.dark ? const Color(0xFFD6F0EC) : const Color(0xFF0F3B36),
    'Something you do',
  ),
  OverviewKind.data => _KindStyle(
    c.secondaryContainer,
    c.secondary,
    c.onSecondaryContainer,
    'Something stored',
  ),
  OverviewKind.outside => _KindStyle(
    c.surfaceContainerHighest,
    c.outline,
    c.onSurfaceVariant,
    'Outside the app',
  ),
};

/// The big chart: the overview's flow top-down at natural size with its legend, centred
/// in the width it is given (up to a 1000 px sheet), scrolling sideways when wider.
class SpecOverviewChart extends StatefulWidget {
  const SpecOverviewChart(this.overview, {super.key});

  final SpecOverview overview;

  @override
  State<SpecOverviewChart> createState() => _SpecOverviewChartState();
}

class _SpecOverviewChartState extends State<SpecOverviewChart> {
  final _horizontal = ScrollController();

  @override
  void dispose() {
    _horizontal.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final layout = overviewRows(widget.overview);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        LayoutBuilder(
          builder: (context, constraints) => Scrollbar(
            controller: _horizontal,
            child: SingleChildScrollView(
              key: const Key('overview-chart'),
              controller: _horizontal,
              scrollDirection: Axis.horizontal,
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  minWidth: constraints.hasBoundedWidth ? constraints.maxWidth : 0,
                ),
                child: Center(child: _OverviewCanvas(layout)),
              ),
            ),
          ),
        ),
        const SizedBox(height: 12),
        _Legend(widget.overview),
      ],
    );
  }
}

/// The happy path as one row, left to right: the path's nodes in order, in their kinds'
/// shapes and colours, arrows between them, and the flow's edge label above an arrow
/// where the flow has that edge. Boxes shrink to fit the width (up to 7 in 760 px);
/// labels wrap to 2 lines. Nothing when the path has fewer than 2 nodes.
class HappyPathStrip extends StatelessWidget {
  const HappyPathStrip(this.overview, {super.key, this.onTap});

  final SpecOverview overview;
  final VoidCallback? onTap;

  static const double maxBoxW = 150;
  static const double boxH = 60;
  static const double gap = 40;
  static const double labelBand = 22;
  static const double height = labelBand + boxH + 4;

  @override
  Widget build(BuildContext context) {
    final byId = {for (final n in overview.nodes) n.id: n};
    final path = [for (final id in overview.happyPath) ?byId[id]];
    if (path.length < 2) return const SizedBox.shrink();
    final colors = Theme.of(context).colorScheme;
    return LayoutBuilder(
      builder: (context, constraints) {
        final n = path.length;
        final maxW = constraints.hasBoundedWidth ? constraints.maxWidth : 760.0;
        final boxW = math.min(maxBoxW, (maxW - (n - 1) * gap) / n);
        final rowW = n * boxW + (n - 1) * gap;
        final x0 = (maxW - rowW) / 2;
        final rects = [
          for (var i = 0; i < n; i++) Rect.fromLTWH(x0 + i * (boxW + gap), labelBand, boxW, boxH),
        ];
        String label(int i) =>
            overview.edges
                .where((e) => e.from == path[i].id && e.to == path[i + 1].id && e.label.isNotEmpty)
                .map((e) => e.label)
                .firstOrNull ??
            '';
        final strip = SizedBox(
          width: maxW,
          height: height,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Positioned.fill(child: CustomPaint(painter: _StripPainter(path, rects, colors))),
              for (var i = 0; i < n; i++)
                Positioned.fromRect(
                  rect: rects[i],
                  child: SizedBox(
                    key: Key('happy-node-${path[i].id}'),
                    child: Padding(
                      padding: EdgeInsets.fromLTRB(
                        path[i].kind == OverviewKind.action ? 12 : 6,
                        path[i].kind == OverviewKind.data ? 10 : 3,
                        path[i].kind == OverviewKind.action ? 12 : 6,
                        3,
                      ),
                      child: Center(
                        child: Text(
                          path[i].label,
                          textAlign: TextAlign.center,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            height: 1.2,
                            fontWeight: FontWeight.w500,
                            color: _style(path[i].kind, colors).text,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              for (var i = 0; i < n - 1; i++)
                if (label(i).isNotEmpty)
                  Positioned(
                    // Centred over the arrow, no wider than the step to the next arrow.
                    left: rects[i].right + gap / 2 - (boxW + gap - 4) / 2,
                    width: boxW + gap - 4,
                    top: 0,
                    height: labelBand - 2,
                    child: Center(
                      child: Text(
                        label(i),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 11, color: colors.onSurfaceVariant),
                      ),
                    ),
                  ),
            ],
          ),
        );
        return Semantics(
          button: onTap != null,
          child: MouseRegion(
            cursor: onTap != null ? SystemMouseCursors.click : MouseCursor.defer,
            child: GestureDetector(
              key: const Key('happy-path'),
              behavior: HitTestBehavior.opaque,
              onTap: onTap,
              child: strip,
            ),
          ),
        );
      },
    );
  }
}

class _StripPainter extends CustomPainter {
  _StripPainter(this.path, this.rects, this.colors);
  final List<OverviewNode> path;
  final List<Rect> rects;
  final ColorScheme colors;

  @override
  void paint(Canvas canvas, Size size) {
    final line = Paint()
      ..color = colors.outline
      ..strokeWidth = 1.5
      ..style = PaintingStyle.stroke;
    for (var i = 0; i < rects.length - 1; i++) {
      final p1 = rects[i].centerRight + const Offset(3, 0);
      final p2 = rects[i + 1].centerLeft - const Offset(3, 0);
      canvas.drawLine(p1, p2, line);
      _OverviewPainter._arrowHead(canvas, p2, 0, line);
    }
    for (var i = 0; i < rects.length; i++) {
      paintShape(canvas, rects[i], path[i].kind, colors);
    }
  }

  @override
  bool shouldRepaint(_StripPainter old) => old.rects != rects || old.colors != colors;
}

/// The painted shapes and lines, with the labels as Text widgets on top.
class _OverviewCanvas extends StatelessWidget {
  const _OverviewCanvas(this.layout);
  final OverviewLayout layout;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final o = layout.overview;
    final geometry = _EdgeGeometry(layout);
    return SizedBox.fromSize(
      size: layout.size,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Positioned.fill(child: CustomPaint(painter: _OverviewPainter(layout, geometry, colors))),
          for (final n in o.nodes)
            Positioned.fromRect(
              rect: layout.rectOf(n.id),
              child: SizedBox(
                key: Key('overview-node-${n.id}'),
                child: Padding(
                  padding: EdgeInsets.fromLTRB(
                    n.kind == OverviewKind.action ? 18 : 8,
                    n.kind == OverviewKind.data ? 12 : 4,
                    n.kind == OverviewKind.action ? 18 : 8,
                    4,
                  ),
                  child: Center(
                    child: Text(
                      n.label,
                      textAlign: TextAlign.center,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 13,
                        height: 1.2,
                        fontWeight: FontWeight.w500,
                        color: _style(n.kind, colors).text,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          for (var i = 0; i < o.edges.length; i++)
            if (o.edges[i].label.isNotEmpty) _pill(i, geometry, colors),
        ],
      ),
    );
  }

  Widget _pill(int i, _EdgeGeometry g, ColorScheme colors) {
    final at = g.labelAt[i]!;
    const w = OverviewLayout.pillMaxW, h = 22.0;
    final loop = layout.backEdges.contains(i);
    return Positioned(
      left: loop ? at.dx + 4 : at.dx - w / 2,
      top: at.dy - h / 2,
      width: w,
      height: h,
      child: Align(
        alignment: loop ? Alignment.centerLeft : Alignment.center,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
          decoration: BoxDecoration(
            color: colors.surface,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: colors.outlineVariant),
          ),
          child: Text(
            layout.overview.edges[i].label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 11, color: colors.onSurfaceVariant),
          ),
        ),
      ),
    );
  }
}

/// Where each edge starts, ends and has its label: a forward edge's label in the gap
/// below its source, a loop's beside its vertical run.
class _EdgeGeometry {
  _EdgeGeometry(this.layout) {
    final o = layout.overview;
    for (var i = 0; i < o.edges.length; i++) {
      final pts = layout.edgePoints(i);
      points[i] = pts;
      start[i] = pts.first;
      end[i] = pts.last;
      labelAt[i] = layout.backEdges.contains(i)
          ? Offset(pts[2].dx, (pts[2].dy + pts[3].dy) / 2)
          : Offset.lerp(pts[0], pts[1], 0.5)!;
    }
  }

  final OverviewLayout layout;
  final points = <int, List<Offset>>{};
  final start = <int, Offset>{};
  final end = <int, Offset>{};
  final labelAt = <int, Offset>{};
}

class _OverviewPainter extends CustomPainter {
  _OverviewPainter(this.layout, this.g, this.colors);
  final OverviewLayout layout;
  final _EdgeGeometry g;
  final ColorScheme colors;

  @override
  void paint(Canvas canvas, Size size) {
    final o = layout.overview;
    final line = Paint()
      ..color = colors.outline
      ..strokeWidth = 1.5
      ..style = PaintingStyle.stroke;
    for (var i = 0; i < o.edges.length; i++) {
      final pts = g.points[i]!;
      final loop = layout.backEdges.contains(i);
      canvas.drawPath(_rounded(pts, loop ? 6 : 14), line);
      final p1 = pts[pts.length - 2], p2 = pts.last;
      _arrowHead(canvas, p2, math.atan2(p2.dy - p1.dy, p2.dx - p1.dx), line);
    }
    for (final n in o.nodes) {
      paintShape(canvas, layout.rectOf(n.id), n.kind, colors);
    }
  }

  /// A polyline through `pts` with its corners rounded by up to `r`.
  static Path _rounded(List<Offset> pts, double r) {
    final path = Path()..moveTo(pts.first.dx, pts.first.dy);
    for (var i = 1; i < pts.length - 1; i++) {
      final c = pts[i], prev = pts[i - 1], next = pts[i + 1];
      final r1 = math.min(r, (c - prev).distance / 2), r2 = math.min(r, (next - c).distance / 2);
      final inDir = c - prev, outDir = next - c;
      final p = inDir.distance == 0 ? c : c - inDir / inDir.distance * r1;
      final q = outDir.distance == 0 ? c : c + outDir / outDir.distance * r2;
      path
        ..lineTo(p.dx, p.dy)
        ..quadraticBezierTo(c.dx, c.dy, q.dx, q.dy);
    }
    path.lineTo(pts.last.dx, pts.last.dy);
    return path;
  }

  static void _arrowHead(Canvas c, Offset tip, double angle, Paint p) {
    const len = 9.0;
    final path = Path()..moveTo(tip.dx, tip.dy);
    for (final s in [-1, 1]) {
      final a = angle + math.pi + s * 0.42;
      final q = tip + Offset(math.cos(a), math.sin(a)) * len;
      path.lineTo(q.dx, q.dy);
    }
    path.close();
    c.drawPath(path, Paint()..color = p.color);
  }

  @override
  bool shouldRepaint(_OverviewPainter old) => old.layout != layout || old.colors != colors;
}

/// Draws a node of kind `k` filling `r`: screen a rounded box, action a pill, data a
/// cylinder-like box, outside a dashed box.
void paintShape(Canvas canvas, Rect r, OverviewKind k, ColorScheme colors) {
  final s = _style(k, colors);
  final fill = Paint()..color = s.fill;
  final stroke = Paint()
    ..color = s.stroke
    ..strokeWidth = 1.5
    ..style = PaintingStyle.stroke;
  switch (k) {
    case OverviewKind.screen:
      final rr = RRect.fromRectAndRadius(r, const Radius.circular(10));
      canvas.drawRRect(rr, fill);
      canvas.drawRRect(rr, stroke);
    case OverviewKind.action:
      final rr = RRect.fromRectAndRadius(r, Radius.circular(r.height / 2));
      canvas.drawRRect(rr, fill);
      canvas.drawRRect(rr, stroke);
    case OverviewKind.data:
      final eh = math.min(14.0, r.height / 3);
      final top = Rect.fromLTWH(r.left, r.top, r.width, eh);
      final bottom = Rect.fromLTWH(r.left, r.bottom - eh, r.width, eh);
      final body = Path()
        ..moveTo(r.left, r.top + eh / 2)
        ..lineTo(r.left, r.bottom - eh / 2)
        ..arcTo(bottom, math.pi, -math.pi, false)
        ..lineTo(r.right, r.top + eh / 2)
        ..arcTo(top, 0, -math.pi, false)
        ..close();
      canvas.drawPath(body, fill);
      canvas.drawPath(body, stroke);
      canvas.drawOval(top, stroke);
    case OverviewKind.outside:
      final rr = RRect.fromRectAndRadius(r, const Radius.circular(10));
      canvas.drawRRect(rr, fill);
      final dash = r.height < 30 ? 3.0 : 6.0;
      for (final PathMetric m in (Path()..addRRect(rr)).computeMetrics()) {
        for (var d = 0.0; d < m.length; d += dash * 2) {
          canvas.drawPath(m.extractPath(d, math.min(d + dash, m.length)), stroke);
        }
      }
  }
}

/// The kinds used, each with a small shape and its words.
class _Legend extends StatelessWidget {
  const _Legend(this.overview);
  final SpecOverview overview;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final used = {for (final n in overview.nodes) n.kind};
    return Wrap(
      spacing: 16,
      runSpacing: 6,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        for (final k in OverviewKind.values)
          if (used.contains(k))
            Row(
              key: Key('legend-${k.name}'),
              mainAxisSize: MainAxisSize.min,
              children: [
                CustomPaint(size: const Size(26, 16), painter: _Swatch(k, colors)),
                const SizedBox(width: 6),
                Text(_style(k, colors).legend, style: Theme.of(context).textTheme.bodySmall),
              ],
            ),
      ],
    );
  }
}

class _Swatch extends CustomPainter {
  _Swatch(this.kind, this.colors);
  final OverviewKind kind;
  final ColorScheme colors;

  @override
  void paint(Canvas canvas, Size size) =>
      paintShape(canvas, (Offset.zero & size).deflate(1), kind, colors);

  @override
  bool shouldRepaint(_Swatch old) => old.kind != kind || old.colors != colors;
}
