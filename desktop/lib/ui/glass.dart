// M36 G1 (docs/milestones/M36.criteria.md): one glass look for the Dashboard's sidebar, the
// production line band and the side rail, taken from the M35 sidebar (M35 S1): a
// translucent white tint, a 1 px light edge and a soft shadow outside it, with faint glows
// of the indicators' colours behind the glass (M47: no backdrop blur). Whatever
// sits on it takes a dark theme with light text ([GlassPanel.themeOf]); the muted shade
// still reads at 4.5:1 or more on the lightest spot of the glass over the navy page.
import 'dart:math' as math;
import 'dart:typed_data' show Float32List;
import 'dart:ui' show PointMode;

import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
// M44: the Dashboard's bevel, shared with every milky sheet. board_view.dart is being edited
// elsewhere; SheetBevel moves here once that work has merged.
import 'board_view.dart' show SheetBevel;
import 'document_page.dart';

/// The colours of what sits on the glass: light text and the indicators' arcs.
abstract final class GlassColors {
  static const delivered = Color(0xFF4CC38A);
  static const local = Color(0xFF38C6E0);
  static const text = Colors.white;

  /// Notes, labels of what is not selected, icons. M36: brighter than M35's 0xB3, so it
  /// keeps 4.5:1 over the glows too.
  static const muted = Color(0xDEFFFFFF);
  static const faint = Color(0x80FFFFFF);
  static const track = Color(0x24FFFFFF);
  static const hairline = Color(0x1FFFFFFF);

  /// The tint, lighter at the top-left, and the edge.
  static const tintTop = Color(0x2EFFFFFF);
  static const tintBottom = Color(0x14FFFFFF);
  static const edge = Color(0x59FFFFFF);
}

/// A shadow drawn only outside a rounded rectangle, so it does not darken the glass above
/// it (as CSS draws a box's outer shadow).
class OuterShadowPainter extends CustomPainter {
  const OuterShadowPainter({required this.shadow, required this.borderRadius});

  final BoxShadow shadow;
  final BorderRadius borderRadius;

  @override
  void paint(Canvas canvas, Size size) {
    final box = borderRadius.toRRect(Offset.zero & size);
    final outside = Path.combine(
      PathOperation.difference,
      Path()..addRect((Offset.zero & size).inflate(shadow.blurRadius * 3 + shadow.offset.distance)),
      Path()..addRRect(box),
    );
    canvas
      ..save()
      ..clipPath(outside)
      ..drawRRect(box.shift(shadow.offset).inflate(shadow.spreadRadius), shadow.toPaint())
      ..restore();
  }

  @override
  bool shouldRepaint(OuterShadowPainter old) => old.shadow != shadow || old.borderRadius != borderRadius;
}

/// Three soft glows of the indicators' colours behind the glass. Sized
/// by the panel's shorter side, so a wide band and a tall rail get spots, not a wash.
/// M47 C (Jan): drawn already soft, as the old backdrop blur showed them: a quarter wider,
/// with a smooth fall-off and no hard centre or rim, at no cost per frame.
class GlowPainter extends CustomPainter {
  const GlowPainter();

  /// How much wider than the old glows.
  static const double spread = 1.25;

  /// The fall-off: the colour's share at each stop from the centre to the rim.
  static const stops = [0.0, 0.15, 0.35, 0.55, 0.75, 0.9, 1.0];
  static const shares = [0.8, 0.76, 0.6, 0.4, 0.2, 0.07, 0.0];

  @override
  void paint(Canvas canvas, Size size) {
    void glow(Offset at, double r, Color c) {
      final wide = r * spread;
      canvas.drawCircle(
        at,
        wide,
        Paint()
          ..shader = RadialGradient(
            colors: [for (final f in shares) c.withValues(alpha: c.a * f)],
            stops: stops,
          ).createShader(Rect.fromCircle(center: at, radius: wide)),
      );
    }

    final r = math.max(math.min(size.width, size.height), 160.0);
    glow(
      Offset(size.width * 0.15, math.min(size.height * 0.12, 120)),
      r * 0.8,
      GlassColors.local.withValues(alpha: 0.22),
    );
    glow(Offset(size.width * 0.9, size.height * 0.55), r * 0.9, GlassColors.delivered.withValues(alpha: 0.14));
    glow(Offset(size.width * 0.2, size.height * 0.95), r * 0.7, const Color(0x2E8A5CC7));
  }

  @override
  bool shouldRepaint(GlowPainter old) => false;
}

/// M48 R2: the sides of a [GlassPanel] that draw its light edge.
enum GlassEdge { all, right }

/// Frosted, opaque glass: a translucent white tint, a 1 px light
/// edge and a soft shadow outside it. Fills a tight height; with a loose one it is as
/// tall as [child].
class GlassPanel extends StatelessWidget {
  const GlassPanel({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.borderRadius = const BorderRadius.all(Radius.circular(radius)),
    this.tint,
    this.glows = true,
    this.outerShadow = shadow,
    this.edge = GlassEdge.all,
    this.fill,
    this.edgeColor,
  });

  /// M48 R2: which sides draw the 1 px light edge; [GlassEdge.right] needs square corners.
  final GlassEdge edge;

  /// M61 I1: a solid fill in place of the tint's gradient (the Dashboard's ink band);
  /// null: the glass's tint.
  final Color? fill;

  /// M61 I1: the edge's colour; null: the glass's edge (mixed with [tint]).
  final Color? edgeColor;

  /// M37: the shadow outside the glass; [shadow] by default. A small card on a light sheet
  /// takes a softer one.
  final BoxShadow outerShadow;

  final Widget child;
  final EdgeInsetsGeometry padding;
  final BorderRadius borderRadius;

  /// M37: a slight, noticeable tinge of a state's colour (a card's green, blue, red…) mixed
  /// into the glass and its edge. Null: the plain glass.
  final Color? tint;

  /// The coloured glows behind the glass. Off for small cards set many to a page (a card
  /// on a glass column already has the column's glows behind it).
  final bool glows;

  /// The glass's two tint stops with [tint] mixed in (a fifth of the way).
  static List<Color> tintStops(Color? tint) => [
    if (tint == null) GlassColors.tintTop else Color.alphaBlend(tint.withValues(alpha: 0.2), GlassColors.tintTop),
    if (tint == null) GlassColors.tintBottom else Color.alphaBlend(tint.withValues(alpha: 0.2), GlassColors.tintBottom),
  ];

  static const double radius = 16;
  static const shadow = BoxShadow(color: Color(0x59000000), blurRadius: 28, offset: Offset(0, 10));

  /// The theme on the glass: the navy page's dark theme with light text, built from the
  /// app's own theme around [context].
  static ThemeData themeOf(BuildContext context) {
    final dark = AppTheme.onNavy(OnPage.sheetTheme(context));
    return dark.copyWith(
      colorScheme: dark.colorScheme.copyWith(
        onSurface: GlassColors.text,
        onSurfaceVariant: GlassColors.muted,
        outline: GlassColors.muted,
        primary: GlassColors.text,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final edgeColor =
        this.edgeColor ??
        (tint == null ? GlassColors.edge : Color.alphaBlend(tint!.withValues(alpha: 0.45), GlassColors.edge));
    return CustomPaint(
      painter: OuterShadowPainter(shadow: outerShadow, borderRadius: borderRadius),
      child: ClipRRect(
        borderRadius: borderRadius,
        child: Stack(
          fit: StackFit.passthrough,
          children: [
            if (glows) const Positioned.fill(child: CustomPaint(painter: GlowPainter())),
            // M47 S1: no backdrop blur (it hung the Intel GPU while carousels animated
            // under it); over the flat navy it showed next to nothing.
            DecoratedBox(
              decoration: BoxDecoration(
                borderRadius: borderRadius,
                border: switch (edge) {
                  GlassEdge.all => Border.all(color: edgeColor),
                  // M48 R2: the rail's edge only toward the page.
                  GlassEdge.right => Border(right: BorderSide(color: edgeColor)),
                },
                color: fill,
                gradient: fill != null
                    ? null
                    : LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: tintStops(tint)),
              ),
              child: Theme(
                data: themeOf(context),
                child: DefaultTextStyle.merge(
                  style: const TextStyle(color: GlassColors.text),
                  child: IconTheme.merge(
                    data: const IconThemeData(color: GlassColors.muted),
                    // M47 S3: what moves on the glass repaints only itself.
                    child: Padding(
                      padding: padding,
                      child: RepaintBoundary(child: child),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// M37 D2 (docs/milestones/M37.criteria.md): a button of the glass's look for the light
/// sheets (the Dashboard's To do): a translucent navy pane, lighter at its top-left, a
/// 1 px light edge, radius 12, no shadow (M47 G3), and light text. Hover lightens it;
/// a press darkens it; without [onPressed] it is faded and does nothing.
class GlassButton extends StatefulWidget {
  const GlassButton({super.key, required this.onPressed, required this.child});

  final VoidCallback? onPressed;
  final Widget child;

  static const double radius = 12;

  /// The pane: the navy page's colour. M47 G3 (Jan): solid, dark on the light card (was
  /// 85 % and 16 % lighter at the top-left, a slate grey there).
  static const fill = Color(0xFF14213D);

  /// How much lighter the top-left is than [fill] at rest.
  static const sheen = 0.05;

  /// The light edge.
  static const edge = Color(0xB3FFFFFF);

  /// The label.
  static const text = Colors.white;

  @override
  State<GlassButton> createState() => _GlassButtonState();
}

class _GlassButtonState extends State<GlassButton> {
  bool _hover = false;
  bool _down = false;

  @override
  Widget build(BuildContext context) {
    final enabled = widget.onPressed != null;
    final lift = !enabled ? 0.0 : (_down ? -0.08 : (_hover ? 0.1 : 0.0));
    final top = Color.lerp(GlassButton.fill, Colors.white, GlassButton.sheen + lift)!;
    final bottom = lift < 0
        ? Color.lerp(GlassButton.fill, Colors.black, -lift)!
        : Color.lerp(GlassButton.fill, Colors.white, lift)!;
    const radius = BorderRadius.all(Radius.circular(GlassButton.radius));
    return Semantics(
      button: true,
      enabled: enabled,
      child: MouseRegion(
        cursor: enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
        onEnter: (_) => setState(() => _hover = true),
        onExit: (_) => setState(() => _hover = _down = false),
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: enabled ? (_) => setState(() => _down = true) : null,
          onTapCancel: enabled ? () => setState(() => _down = false) : null,
          onTapUp: enabled ? (_) => setState(() => _down = false) : null,
          onTap: widget.onPressed,
          child: Opacity(
            opacity: enabled ? 1 : 0.45,
            // M47 G3 (Jan): no shadow; the button looks painted on the card.
            child: DecoratedBox(
              decoration: BoxDecoration(
                borderRadius: radius,
                border: Border.all(color: GlassButton.edge),
                gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [top, bottom]),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 9),
                child: DefaultTextStyle.merge(
                  style: const TextStyle(
                    color: GlassButton.text,
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 0.2,
                    height: 1.2,
                  ),
                  child: IconTheme.merge(
                    data: const IconThemeData(color: GlassButton.text, size: 18),
                    child: widget.child,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// M38 M1 (docs/milestones/M38.criteria.md): the Dashboard's white cards as milky white
/// glass: about 95 % opaque white over the navy page (a little lighter at the top-left), a
/// very subtle texture ([MilkyTexturePainter]: a soft
/// diagonal sheen and fine grain), a 1 px light edge as the sidebar's glass has, and a soft
/// shadow outside it. What sits on it keeps the light theme: it is still paper, only milkier.
class MilkyGlass extends StatelessWidget {
  const MilkyGlass({super.key, required this.child, this.borderRadius = all, this.shadowed = true});

  final Widget child;

  /// M48 W1: the corners; a window's sheet rounds only its right ones.
  final BorderRadius borderRadius;

  /// M48 W1: the shadow outside; off when a [GlassWindow] draws one round the whole.
  final bool shadowed;

  static const all = BorderRadius.all(Radius.circular(radius));

  /// The sheets' radius (DocumentStyle.radius).
  static const double radius = DocumentStyle.radius;

  /// The milk: white at 97 % at the top-left, a cool white at 95 % at the bottom-right.
  static const fill = [Color(0xF7FFFFFF), Color(0xF3FCFDFF)];

  /// The 1 px light edge, all round, outside the bevel.
  static const edge = Color(0xFFFFFFFF);
  static const double edgeWidth = 1;

  /// About the sheets' own elevation-2 shadow, a little deeper.
  static const shadow = BoxShadow(color: Color(0x4D050B18), blurRadius: 12, offset: Offset(0, 4));

  @override
  Widget build(BuildContext context) {
    final r = borderRadius;
    // The texture in its own layer: content that repaints (a scrolling list, a hover) does
    // not repaint the grain.
    final milk = CustomPaint(
      // M64: the milk, or dark mode's ink, from the sheets' palette.
      painter: MilkyTexturePainter(borderRadius: r, palette: SheetPalette.of(context)),
      child: RepaintBoundary(child: child),
    );
    final clipped = ClipRRect(borderRadius: r, child: milk);
    if (!shadowed) return clipped;
    return CustomPaint(
      painter: OuterShadowPainter(shadow: shadow, borderRadius: r),
      child: clipped,
    );
  }
}

/// M44 W1, W2 (docs/milestones/M44.criteria.md): the shared light sheet as the Dashboard's
/// milky glass: [MilkyGlass] with the M37 D8 bevel inside its light edge, and the app's
/// light theme (dark text) for what lies on it, wherever it is placed (also under the navy
/// page's dark theme). A see-through Material on it takes the ink of rows and buttons.
/// [PageSheet], [DocumentSheet], an opened run's view and the Production sheet draw as it.
class MilkyPanel extends StatelessWidget {
  const MilkyPanel({super.key, required this.child, this.borderRadius = MilkyGlass.all, this.shadowed = true});

  final Widget child;

  /// M48 W1: as [MilkyGlass.borderRadius] and [MilkyGlass.shadowed].
  final BorderRadius borderRadius;
  final bool shadowed;

  @override
  Widget build(BuildContext context) {
    final theme = OnPage.sheetTheme(context);
    return SheetBevel(
      inset: MilkyGlass.edgeWidth,
      corners: borderRadius,
      child: MilkyGlass(
        borderRadius: borderRadius,
        shadowed: shadowed,
        child: Theme(
          data: theme,
          child: Material(type: MaterialType.transparency, child: child),
        ),
      ),
    );
  }
}

/// The milk of [MilkyGlass] with its texture: the fill, a soft sheen running diagonally
/// across it, a fine grain (a fixed scatter of single dots, a few % dark or light) and the
/// 1 px light edge. Every mark is faint: it reads as material, not as a pattern.
class MilkyTexturePainter extends CustomPainter {
  const MilkyTexturePainter({this.borderRadius = MilkyGlass.all, this.palette = SheetPalette.light});

  /// M48 W1: the light edge's corners.
  final BorderRadius borderRadius;

  /// M64: the colours; [SheetPalette.light] is the milk below.
  final SheetPalette palette;

  /// The sheen's brightest line: white at 35 % (over 95 % white, a breath of light).
  static const sheen = Color(0x59FFFFFF);

  /// The grain: navy dots at 4 %, white ones at 60 % (lighter than the milk).
  static const grain = Color(0x0A14213D);
  static const grainLight = Color(0x99FFFFFF);

  /// The grain's tile, [tile] px square, with dots at fixed random places.
  static const double tile = 96;
  static final (Float32List, Float32List) _dots = () {
    final rng = math.Random(38);
    List<double> dots(int n) => [
      for (var i = 0; i < n; i++) ...[rng.nextDouble() * tile, rng.nextDouble() * tile],
    ];
    return (Float32List.fromList(dots(260)), Float32List.fromList(dots(200)));
  }();

  @override
  void paint(Canvas canvas, Size size) {
    final box = Offset.zero & size;
    canvas.drawRect(
      box,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: palette.milkFill,
        ).createShader(box),
    );
    // The sheen: a soft band from the top edge's right half down to the left edge.
    final sheen = palette.sheen;
    canvas.drawRect(
      box,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          stops: const [0.0, 0.22, 0.34, 0.5, 0.62, 1.0],
          colors: [
            sheen.withValues(alpha: 0),
            sheen.withValues(alpha: 0),
            sheen,
            sheen.withValues(alpha: 0.12),
            sheen.withValues(alpha: 0),
            sheen.withValues(alpha: 0),
          ],
        ).createShader(box),
    );
    final (dark, light) = _dots;
    final darkPaint = Paint()
      ..color = palette.grain
      ..strokeWidth = 1;
    final lightPaint = Paint()
      ..color = palette.grainLight
      ..strokeWidth = 1;
    canvas
      ..save()
      ..clipRect(box);
    for (var y = 0.0; y < size.height; y += tile) {
      for (var x = 0.0; x < size.width; x += tile) {
        canvas
          ..save()
          ..translate(x, y)
          ..drawRawPoints(PointMode.points, dark, darkPaint)
          ..drawRawPoints(PointMode.points, light, lightPaint)
          ..restore();
      }
    }
    canvas.restore();
    // The light edge, all round.
    canvas.drawRRect(
      borderRadius.toRRect(box.deflate(MilkyGlass.edgeWidth / 2)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = MilkyGlass.edgeWidth
        ..color = palette.milkEdge,
    );
  }

  @override
  bool shouldRepaint(MilkyTexturePainter old) => old.borderRadius != borderRadius || old.palette != palette;
}

/// M38 M3 (docs/milestones/M38.criteria.md, Jan's pick of ten proposals, "Frosted pearl,
/// status dot"): a small card on the milky white cards (Recent apps, Recent runs, the running
/// processes, the Live accounts): light pearly glass, white at the top-left to a cool pearl,
/// a faint iridescent sheen across it, a 1 px light edge with a hairline and a soft shadow
/// outside. No colour tinge: a state shows as a [StateDot]. What sits on it takes the light
/// theme with [text] and [muted].
class PearlCard extends StatelessWidget {
  const PearlCard({super.key, required this.child, this.padding = const EdgeInsets.all(16), this.radius = 14});

  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;

  /// The pearl: white, a cool pearl, a little deeper at the bottom-right.
  static const fill = [Color(0xFFFFFFFF), Color(0xFFF1F3F8), Color(0xFFE8EBF2)];

  /// The light edge, and the hairline and soft shadow outside it.
  static const edge = Color(0xFFFFFFFF);
  static const hairline = BoxShadow(color: Color(0x1A14213D), spreadRadius: 1);
  // M47 G2 (Jan): a small shadow, 3 px, not the old 14 px one 5 px down.
  static const shadow = BoxShadow(color: Color(0x2414213D), blurRadius: 3, offset: Offset(0, 1));

  /// The sheen: a breath of lilac and aqua across the middle.
  static const sheen = [Color(0x00FFFFFF), Color(0x14C7B8FF), Color(0x149FE3F0), Color(0x00FFFFFF)];

  /// Text and the muted line, icons and chevrons on the pearl.
  static const text = Color(0xFF18202F);
  static const muted = Color(0xFF555E70);

  /// A state's or vendor's colour deepened so its dot reads on the pearl (3:1 or more on its
  /// deepest stop, WCAG's figure for a graphic); a grey stays grey.
  static Color dotColor(Color c) {
    var hsl = HSLColor.fromColor(c);
    if (hsl.saturation >= 0.25) hsl = hsl.withSaturation(math.max(hsl.saturation, 0.6));
    hsl = hsl.withLightness(math.min(hsl.lightness, 0.5));
    double ratio(Color a, Color b) {
      final (x, y) = (a.computeLuminance(), b.computeLuminance());
      return (math.max(x, y) + 0.05) / (math.min(x, y) + 0.05);
    }

    while (ratio(hsl.toColor(), fill.last) < 3.2 && hsl.lightness > 0.05) {
      hsl = hsl.withLightness(hsl.lightness - 0.02);
    }
    return hsl.toColor();
  }

  /// The theme on the pearl: the app's light one with [text] and [muted].
  static ThemeData themeOf(BuildContext context) {
    final light = OnPage.sheetTheme(context);
    final p = SheetPalette.of(light);
    return light.copyWith(
      colorScheme: light.colorScheme.copyWith(onSurface: p.pearlText, onSurfaceVariant: p.pearlMuted, outline: p.pearlMuted),
      listTileTheme: light.listTileTheme.copyWith(iconColor: p.pearlMuted, textColor: p.pearlText),
    );
  }

  /// M64: the pearl's text and muted colours around [context] (dark mode: light ones).
  static Color textOf(BuildContext context) => SheetPalette.of(context).pearlText;
  static Color mutedOf(BuildContext context) => SheetPalette.of(context).pearlMuted;

  @override
  Widget build(BuildContext context) {
    final r = BorderRadius.circular(radius);
    // M64: the pearl, or dark mode's a step over the ink, from the sheets' palette.
    final p = SheetPalette.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: r,
        boxShadow: [
          BoxShadow(color: p.pearlHairline, spreadRadius: hairline.spreadRadius),
          BoxShadow(color: p.pearlShadow, blurRadius: shadow.blurRadius, offset: shadow.offset),
        ],
      ),
      child: ClipRRect(
        borderRadius: r,
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: r,
            border: Border.all(color: p.pearlEdge),
            gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: p.pearlFill),
          ),
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: p.pearlSheen,
                stops: const [0.2, 0.45, 0.6, 0.85],
              ),
            ),
            child: Theme(
              data: themeOf(context),
              child: DefaultTextStyle.merge(
                style: TextStyle(color: p.pearlText),
                child: IconTheme.merge(
                  data: IconThemeData(color: p.pearlMuted),
                  child: Padding(padding: padding, child: child),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// M38 M3: a state's small dot on a [PearlCard], in [PearlCard.dotColor] of [color].
class StateDot extends StatelessWidget {
  const StateDot(this.color, {super.key, this.size = 8});

  /// The colour drawn (already deepened).
  final Color color;
  final double size;

  /// A dot for a state's or vendor's own colour.
  factory StateDot.of(Color stateColor, {Key? key, double size = 8}) =>
      StateDot(PearlCard.dotColor(stateColor), key: key, size: size);

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(color: color, shape: BoxShape.circle),
  );
}

/// M48 W1, V1 (docs/milestones/M48.criteria.md, Jan): one window of a glass pane and a
/// white sheet, as Runs and an opened run show them. One rounded rectangle with one shadow
/// outside it: the glass pane fills its left [paneWidth] (its left corners rounded), the
/// milky sheet the rest (its right corners rounded), 0 px between them, the inner corners
/// square. No backdrop blur (M47).
class GlassWindow extends StatelessWidget {
  const GlassWindow({
    super.key,
    required this.paneWidth,
    required this.pane,
    required this.sheet,
    this.paneKey,
    this.sheetKey,
    this.panePadding = EdgeInsets.zero,
  });

  final double paneWidth;
  final Widget pane;
  final Widget sheet;
  final Key? paneKey;
  final Key? sheetKey;
  final EdgeInsetsGeometry panePadding;

  /// The window's outer corners: the white cards' radius.
  static const double radius = DocumentStyle.radius;
  static const outer = BorderRadius.all(Radius.circular(radius));
  static const paneCorners = BorderRadius.horizontal(left: Radius.circular(radius));
  static const sheetCorners = BorderRadius.horizontal(right: Radius.circular(radius));

  /// The one shadow, outside the whole window: the white sheets' own.
  static const shadow = MilkyGlass.shadow;

  /// No shadow on either half: the window draws one round both.
  static const none = BoxShadow(color: Color(0x00000000));

  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      key: const Key('glass-window'),
      painter: const OuterShadowPainter(shadow: shadow, borderRadius: outer),
      child: ClipRRect(
        borderRadius: outer,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: paneWidth,
              child: GlassPanel(
                key: paneKey,
                padding: panePadding,
                borderRadius: paneCorners,
                outerShadow: none,
                child: pane,
              ),
            ),
            Expanded(
              child: MilkyPanel(key: sheetKey, borderRadius: sheetCorners, shadowed: false, child: sheet),
            ),
          ],
        ),
      ),
    );
  }
}
