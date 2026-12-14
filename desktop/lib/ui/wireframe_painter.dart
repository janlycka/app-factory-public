// Draws a rough layout (ADR-014 sections 1 and 6) from its boxes on a 12-column grid:
// grey boxes, the label in the middle, the role small in the corner. Drawn from the boxes,
// not from the engine's SVG, so no new package is needed.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';

class WireframePainter extends CustomPainter {
  WireframePainter({required this.layout, required this.colors, this.picked = false});

  /// Height of one grid row, in pixels.
  static const double rowHeight = 22;

  /// Space left around each box, in pixels.
  static const double gap = 2;

  final WireLayout layout;
  final ColorScheme colors;
  final bool picked;

  /// The number of grid rows the boxes use (at least 1).
  int get rowCount =>
      layout.boxes.fold(1, (n, b) => math.max(n, b.row + b.rows - 1));

  double heightFor(double width) => rowCount * rowHeight;

  /// Where box [b] sits when the layout is [width] pixels wide.
  Rect rectOf(WireBox b, double width) {
    final colW = width / 12;
    final span = math.min(b.span, 13 - b.col);
    return Rect.fromLTWH(
      (b.col - 1) * colW + gap,
      (b.row - 1) * rowHeight + gap,
      span * colW - 2 * gap,
      b.rows * rowHeight - 2 * gap,
    );
  }

  @override
  void paint(Canvas canvas, Size size) {
    final fill = Paint()..color = colors.surfaceContainerHighest;
    final edge = Paint()
      ..color = picked ? colors.primary : colors.outline
      ..strokeWidth = 1
      ..style = PaintingStyle.stroke;
    for (final b in layout.boxes) {
      final r = rectOf(b, size.width);
      final rr = RRect.fromRectAndRadius(r, const Radius.circular(3));
      canvas.drawRRect(rr, fill);
      canvas.drawRRect(rr, edge);
      _text(canvas, b.role, r.topLeft + const Offset(3, 1), r.width - 6, colors.outline, 8,
          center: false);
      _text(canvas, b.label, r.center, r.width - 6, colors.onSurface, 10);
    }
  }

  void _text(Canvas c, String s, Offset at, double maxWidth, Color color, double size,
      {bool center = true}) {
    if (maxWidth <= 4 || s.isEmpty) return;
    final tp = TextPainter(
      text: TextSpan(text: s, style: TextStyle(color: color, fontSize: size)),
      textDirection: TextDirection.ltr,
      textAlign: center ? TextAlign.center : TextAlign.left,
      maxLines: 1,
      ellipsis: '…',
    )..layout(maxWidth: maxWidth);
    tp.paint(c, center ? at - Offset(tp.width / 2, tp.height / 2) : at);
    tp.dispose();
  }

  @override
  bool shouldRepaint(WireframePainter old) =>
      old.layout != layout || old.colors != colors || old.picked != picked;
}
