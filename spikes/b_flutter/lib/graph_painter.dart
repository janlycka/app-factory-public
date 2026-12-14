// Spike B (throwaway): draws the stage graph as boxes and arrows.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'engine_event.dart';

class GraphPainter extends CustomPainter {
  GraphPainter({
    required this.graph,
    required this.current,
    required this.finished,
    required this.colors,
  });

  final GraphSpec graph;
  final String? current;
  final Set<String> finished;
  final ColorScheme colors;

  static const double boxH = 44;
  static const double gap = 28;

  /// One row, in the graph's node order; boxes share the width.
  Map<String, Rect> layout(Size size) {
    final n = graph.nodes.length;
    final w = (size.width - gap * (n + 1)) / n;
    final top = (size.height - boxH) / 2 - 12;
    return {
      for (var i = 0; i < n; i++)
        graph.nodes[i].id:
            Rect.fromLTWH(gap + i * (w + gap), top, math.max(w, 10), boxH),
    };
  }

  @override
  void paint(Canvas canvas, Size size) {
    final boxes = layout(size);
    final line = Paint()
      ..color = colors.outline
      ..strokeWidth = 1.5
      ..style = PaintingStyle.stroke;
    final fix = Paint()
      ..color = colors.error
      ..strokeWidth = 1.5
      ..style = PaintingStyle.stroke;

    for (final e in graph.edges) {
      final a = boxes[e.from], b = boxes[e.to];
      if (a == null || b == null) continue;
      if (b.left > a.right) {
        final p1 = a.centerRight, p2 = b.centerLeft;
        canvas.drawLine(p1, p2, line);
        _arrowHead(canvas, p2, 0, line);
      } else {
        // Back edge (the fix loop): a curve under the row.
        final p1 = a.bottomCenter, p2 = b.bottomCenter;
        final dip = boxH * 1.1;
        final path = Path()
          ..moveTo(p1.dx, p1.dy)
          ..cubicTo(p1.dx, p1.dy + dip, p2.dx, p2.dy + dip, p2.dx, p2.dy);
        canvas.drawPath(path, fix);
        _arrowHead(canvas, p2, -math.pi / 2, fix);
        _text(canvas, 'fix', Offset((p1.dx + p2.dx) / 2, p1.dy + dip * 0.8),
            colors.error, 11, center: true);
      }
    }

    for (final node in graph.nodes) {
      final r = boxes[node.id]!;
      final isCurrent = node.id == current;
      final isDone = finished.contains(node.id);
      final fill = Paint()
        ..color = isCurrent
            ? colors.primary
            : isDone
                ? colors.secondaryContainer
                : colors.surface;
      final rr = node.kind == 'approval'
          ? RRect.fromRectAndRadius(r, const Radius.circular(22))
          : RRect.fromRectAndRadius(r, const Radius.circular(6));
      canvas.drawRRect(rr, fill);
      canvas.drawRRect(
          rr,
          Paint()
            ..color = isCurrent ? colors.primary : colors.outline
            ..strokeWidth = isCurrent ? 3 : 1
            ..style = PaintingStyle.stroke);
      final label = isDone && !isCurrent ? '✓ ${node.label}' : node.label;
      _text(canvas, label, r.center,
          isCurrent ? colors.onPrimary : colors.onSurface, 12,
          center: true, maxWidth: r.width - 6);
    }
  }

  void _arrowHead(Canvas c, Offset tip, double angle, Paint p) {
    const len = 8.0;
    for (final s in [-1, 1]) {
      final a = angle + math.pi + s * 0.45;
      c.drawLine(tip, tip + Offset(math.cos(a), math.sin(a)) * len, p);
    }
  }

  void _text(Canvas c, String s, Offset at, Color color, double size,
      {bool center = false, double maxWidth = 200}) {
    final tp = TextPainter(
      text: TextSpan(text: s, style: TextStyle(color: color, fontSize: size)),
      textDirection: TextDirection.ltr,
      textAlign: TextAlign.center,
      maxLines: 2,
      ellipsis: '…',
    )..layout(maxWidth: math.max(maxWidth, 1));
    tp.paint(c, center ? at - Offset(tp.width / 2, tp.height / 2) : at);
    tp.dispose();
  }

  @override
  bool shouldRepaint(GraphPainter old) =>
      old.current != current ||
      old.finished != finished ||
      old.graph != graph ||
      old.colors != colors;
}
