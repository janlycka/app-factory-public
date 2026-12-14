// M54 (Jan, design 5): status dots on one rail, loops arcing above, the reject branch
// hanging below; the boxes are gone.
// Draws the engine's graph (flow edges only) as boxes and arrows. Adapted from Spike B's
// `GraphPainter` (spikes/b_flutter/lib/graph_painter.dart): boxes, arrow heads, the fix
// loop as a curve, current stage filled; here with a layered layout and each finished
// stage's duration, cost and outcome.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import '../engine/run_progress.dart';
import 'production_line.dart' show Station, productionStations;
import 'words.dart';

/// Where each node sits: a column (its layer) and a row inside it.
/// M54 C1 (Jan, design 5): each stage is a 36 px dot on one rail; the columns share the
/// sheet's width ([DiagramLayout.of]'s `width`), never narrower than [minPitch], so the
/// thirteen stages fit at 1854 px without a sideways scroll.
class DiagramLayout {
  DiagramLayout._(this.column, this.row, this.backEdges, this.pitch);

  /// A stage's dot.
  static const double dot = 36;

  /// A column at its narrowest: "Approve result" (12 px, w600) stays whole under its dot.
  static const double minPitch = 96;

  /// A column at its widest, on a very wide sheet.
  static const double maxPitch = 160;

  /// Room above the rail for the loops (adjust, fix round) and their labels.
  static const double top = 64;
  static const double left = 16;

  /// From one row's dot to the next: the side row (Stopped) hangs below the labels.
  static const double rowGap = 130;

  /// Under a dot: the stage's name and its time pill.
  static const double labels = 48;

  final Map<String, int> column;
  final Map<String, int> row;

  /// One column's width.
  final double pitch;

  /// Flow edges that point back in node order (the fix round), drawn as loops.
  final Set<GraphEdge> backEdges;

  /// Deterministic, from the graph's node order: an edge whose target comes before its
  /// source is a back edge; a node's column is its longest forward path from the first
  /// node; an end node reached only by a source's second or later branch goes to row 1.
  /// [width] is the sheet's: the columns share it between [minPitch] and [maxPitch].
  factory DiagramLayout.of(EngineGraph graph, {double? width}) {
    final index = {for (var i = 0; i < graph.nodes.length; i++) graph.nodes[i].id: i};
    final edges = graph.flowEdges.where((e) => index.containsKey(e.source) && index.containsKey(e.target)).toList();
    final back = {
      for (final e in edges)
        if (index[e.target]! <= index[e.source]!) e,
    };
    final forward = edges.where((e) => !back.contains(e)).toList();

    final column = <String, int>{};
    for (final n in graph.nodes) {
      var c = 0;
      for (final e in forward) {
        if (e.target == n.id) c = math.max(c, (column[e.source] ?? 0) + 1);
      }
      column[n.id] = c;
    }

    final firstOut = <String, GraphEdge>{};
    for (final e in forward) {
      firstOut.putIfAbsent(e.source, () => e);
    }
    final row = <String, int>{};
    final used = <int, Set<int>>{};
    for (final n in graph.nodes) {
      final incoming = forward.where((e) => e.target == n.id).toList();
      // M54 C1: only an end (Stopped) leaves the rail; Learn, the result's second branch,
      // stays on it in its own column.
      final side = n.kind == 'end' && incoming.isNotEmpty && incoming.every((e) => firstOut[e.source] != e);
      var r = side ? 1 : 0;
      final taken = used.putIfAbsent(column[n.id]!, () => {});
      while (taken.contains(r)) {
        r++;
      }
      taken.add(r);
      row[n.id] = r;
    }
    final cols = column.values.fold(0, math.max) + 1;
    final pitch = width == null ? minPitch : ((width - left * 2) / cols).clamp(minPitch, maxPitch).toDouble();
    return DiagramLayout._(column, row, back, pitch);
  }

  /// How far right of its dot's centre a side-row node's lifeline is drawn (M18 close-out
  /// item 7), so it never lies on another line.
  static const double sideLineOffset = 12;

  /// Whether `id` sits in a side row (row 1 or more) of its column.
  bool isSide(String id) => (row[id] ?? 0) >= 1;

  /// The x of a node's lifeline in the sequence diagram: its dot's centre, and for a
  /// side-row node `sideLineOffset` to the right of it (drawn dashed).
  double lifelineX(String id) => rectOf(id).center.dx + (isSide(id) ? sideLineOffset : 0);

  /// A node's dot. A side-row node (Stopped) hangs half a column left of its own column,
  /// between the stage it branches from and the next one.
  Rect rectOf(String id) {
    final r = row[id]!;
    final x = left + (column[id]! + (r >= 1 ? 0 : 0.5)) * pitch;
    return Rect.fromCenter(center: Offset(x, top + dot / 2 + r * rowGap), width: dot, height: dot);
  }

  /// Where a row-0 dot's name and time pill end.
  double get labelsBottom => top + dot + labels;

  Size get size {
    final cols = column.values.fold(0, math.max) + 1;
    final rows = row.values.fold(0, math.max) + 1;
    return Size(left * 2 + cols * pitch, top + dot + (rows - 1) * rowGap + labels + 8);
  }
}

/// The caption under a finished stage's name: duration, cost and outcome.
String stageCaption(StageResult r) => '${formatDuration(r.durationMs)} · ${r.cost.label}\n${outcomeWords(r.outcome)}';

/// M54 C1: a stage's icon on its dot: the production line's ([productionStations]); the
/// two approvals and the end their own.
IconData stageIcon(String id) => switch (id) {
  'approve_spec' => Icons.how_to_reg_outlined,
  'approve_result' => Icons.verified_outlined,
  'stopped' => Icons.close,
  _ =>
    productionStations
        .firstWhere((s) => s.stage == id, orElse: () => const Station('', '', Icons.circle_outlined))
        .icon,
};

/// M54 C1, C2: the dots' colours (design 5, status dots).
abstract final class DotColors {
  static const done = Color(0xFF22A45D);
  static const waiting = Color(0xFF3B7DDD);
  static const failed = Color(0xFFDC3B3B);
  static const skipped = Color(0xFFD5DAE3);
  static const doneTint = Color(0xFFE3F4EA);
  static const failedTint = Color(0xFFFBE3E3);
  static const text = Color(0xFF14213D);
}

class DiagramPainter extends CustomPainter {
  DiagramPainter({
    required this.graph,
    required this.current,
    required this.finished,
    required this.colors,
    DiagramLayout? layout,
    this.font = const TextStyle(),
  }) : layout = layout ?? DiagramLayout.of(graph);

  /// The app's text style (its font family), which the painter's own sizes go on.
  final TextStyle font;

  final EngineGraph graph;
  final String? current;
  final Map<String, StageResult> finished;
  final ColorScheme colors;
  final DiagramLayout layout;

  /// The edges drawn: flow edges only.
  List<GraphEdge> get edges => graph.flowEdges;

  bool _done(String id) => finished.containsKey(id);
  bool _failed(String id) => finished[id] != null && finished[id]!.outcome != 'ok';

  /// A dot's fill: blue running or waiting, red where it stopped, green done, grey else.
  /// The end (Stopped) is always red.
  Color dotColor(GraphNode node) {
    if (node.kind == 'end') return DotColors.failed;
    if (node.id == current) return DotColors.waiting;
    if (_failed(node.id)) return DotColors.failed;
    if (_done(node.id)) return DotColors.done;
    return DotColors.skipped;
  }

  /// The rail between two neighbouring row-0 dots: green when both are done.
  Color railColor(String a, String b) =>
      _done(a) && _done(b) && !_failed(a) && !_failed(b) ? DotColors.done : DotColors.skipped;

  @override
  void paint(Canvas canvas, Size size) {
    final placed = [
      for (final n in graph.nodes)
        if (layout.column.containsKey(n.id)) n,
    ];

    // The rail: one line along row 0, coloured piece by piece.
    final rail = [
      for (final n in placed)
        if (!layout.isSide(n.id)) n.id,
    ]..sort((a, b) => layout.column[a]!.compareTo(layout.column[b]!));
    for (var i = 1; i < rail.length; i++) {
      final a = layout.rectOf(rail[i - 1]), b = layout.rectOf(rail[i]);
      canvas.drawLine(
        a.centerRight,
        b.centerLeft,
        Paint()
          ..color = railColor(rail[i - 1], rail[i])
          ..strokeWidth = 4,
      );
    }

    final red = Paint()
      ..color = DotColors.failed
      ..strokeWidth = 1.5
      ..style = PaintingStyle.stroke;
    for (final e in edges) {
      if (!layout.column.containsKey(e.source) || !layout.column.containsKey(e.target)) continue;
      final a = layout.rectOf(e.source), b = layout.rectOf(e.target);
      if (layout.backEdges.contains(e)) {
        // C2: a loop (adjust, fix round) arcs above the rail, its label on top.
        final p1 = a.topCenter, p2 = b.topCenter;
        const rise = 52.0; // the curve's top 39 px above the dots
        final path = Path()
          ..moveTo(p1.dx, p1.dy)
          ..cubicTo(p1.dx, p1.dy - rise, p2.dx, p2.dy - rise, p2.dx, p2.dy);
        canvas.drawPath(path, red);
        _arrowHead(canvas, p2, math.pi / 2, red);
        if (e.label != null) {
          _text(canvas, e.label!, Offset((p1.dx + p2.dx) / 2, p1.dy - rise * 0.75 - 8), DotColors.failed, 11);
        }
        continue;
      }
      if (layout.isSide(e.target) && !layout.isSide(e.source)) {
        // C2: a branch (reject) hangs below its stage's labels to its dot.
        final from = Offset(a.center.dx, layout.labelsBottom);
        final to = b.topCenter;
        canvas.drawLine(from, to, red);
        if (e.label != null) {
          _text(canvas, e.label!, Offset.lerp(from, to, 0.5)! - const Offset(24, 4), DotColors.failed, 11);
        }
      }
      // Every other forward edge lies on the rail.
    }

    for (final node in placed) {
      final r = layout.rectOf(node.id);
      canvas.drawCircle(r.center, DiagramLayout.dot / 2, Paint()..color = dotColor(node));
      _icon(canvas, stageIcon(node.id), r.center);
      final done = finished[node.id];
      if (layout.isSide(node.id)) {
        // The end's name beside its dot, as in design 5.
        final tp = _painter(node.label, DotColors.failed, 13, bold: true, maxWidth: layout.pitch * 1.5);
        tp.paint(canvas, Offset(r.right + 8, r.center.dy - tp.height / 2));
        tp.dispose();
        continue;
      }
      // C2: the name under the dot, whole (it may wrap, never "…").
      final name = _painter(node.label, DotColors.text, 12, bold: true, maxWidth: layout.pitch - 4);
      final nameTop = r.bottom + 6;
      name.paint(canvas, Offset(r.center.dx - name.width / 2, nameTop));
      final pillTop = nameTop + name.height + 3;
      name.dispose();
      if (done != null) {
        // C2: its time in a small pill, green (red when it failed).
        final failed = done.outcome != 'ok';
        final t = _painter(
          formatDuration(done.durationMs),
          failed ? DotColors.failed : DotColors.done,
          10,
          maxWidth: layout.pitch - 4,
        );
        final pill = RRect.fromRectAndRadius(
          Rect.fromCenter(
            center: Offset(r.center.dx, pillTop + (t.height + 4) / 2),
            width: t.width + 12,
            height: t.height + 4,
          ),
          const Radius.circular(999),
        );
        canvas.drawRRect(pill, Paint()..color = failed ? DotColors.failedTint : DotColors.doneTint);
        t.paint(canvas, Offset(r.center.dx - t.width / 2, pillTop + 2));
        t.dispose();
      }
    }
  }

  void _icon(Canvas c, IconData icon, Offset center) {
    final tp = TextPainter(
      text: TextSpan(
        text: String.fromCharCode(icon.codePoint),
        style: TextStyle(
          fontFamily: icon.fontFamily,
          package: icon.fontPackage,
          fontSize: 20,
          color: Colors.white,
          height: 1,
        ),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    tp.paint(c, center - Offset(tp.width / 2, tp.height / 2));
    tp.dispose();
  }

  void _arrowHead(Canvas c, Offset tip, double angle, Paint p) {
    const len = 7.0;
    for (final s in [-1, 1]) {
      final a = angle + math.pi + s * 0.45;
      c.drawLine(tip, tip + Offset(math.cos(a), math.sin(a)) * len, p);
    }
  }

  TextPainter _painter(String s, Color color, double size, {bool bold = false, required double maxWidth}) =>
      TextPainter(
        text: TextSpan(
          text: s,
          style: font.copyWith(color: color, fontSize: size, fontWeight: bold ? FontWeight.w600 : FontWeight.w400),
        ),
        textDirection: TextDirection.ltr,
        textAlign: TextAlign.center,
      )..layout(maxWidth: maxWidth);

  void _text(Canvas c, String s, Offset center, Color color, double size) {
    final tp = _painter(s, color, size, maxWidth: 160);
    tp.paint(c, center - Offset(tp.width / 2, tp.height / 2));
    tp.dispose();
  }

  @override
  bool shouldRepaint(DiagramPainter old) =>
      old.current != current ||
      old.finished != finished ||
      old.graph != graph ||
      old.layout != layout ||
      old.font != font ||
      old.colors != colors;
}
