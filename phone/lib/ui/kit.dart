// M50 K1: the phone's shared look, after the desktop's glass (ideas from
// desktop/lib/ui/glass.dart: GlassPanel, GlowPainter, PearlCard, GlassButton).
// No backdrop blur anywhere (M47): glass is a tint, an edge and soft glows,
// painted once, never animated.
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

/// The page colour, the button fill and the launcher icon's background.
const navy = Color(0xFF14213D);

/// Text on navy and on glass.
abstract final class OnNavy {
  static const text = Color(0xFFFFFFFF);
  static const muted = Color(0xDEFFFFFF);
  static const faint = Color(0x8CFFFFFF);
}

/// Text on white cards and pearl rows.
abstract final class OnWhite {
  static const ink = Color(0xFF18202F);
  static const muted = Color(0xFF555E70);
  static const faint = Color(0xFF8A92A3);
}

/// A page on navy: a [Scaffold] whose background is navy whatever the theme.
class NavyPage extends StatelessWidget {
  const NavyPage({
    super.key,
    required this.child,
    this.appBar,
    this.floatingActionButton,
  });

  final Widget child;
  final PreferredSizeWidget? appBar;
  final Widget? floatingActionButton;

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: navy,
    appBar: appBar,
    floatingActionButton: floatingActionButton,
    body: child,
  );
}

/// The top bar on navy, in the foreground above the glass card: the back
/// arrow (when the page can go back), the title and the page's icons, as
/// on New idea (M50 I1, S1: the title in the foreground).
AppBar navyBar({
  Key? key,
  required String title,
  List<Widget> actions = const [],
  PreferredSizeWidget? bottom,
}) => AppBar(
  key: key,
  backgroundColor: navy,
  foregroundColor: OnNavy.text,
  surfaceTintColor: Colors.transparent,
  elevation: 0,
  scrolledUnderElevation: 0,
  title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
  actions: actions,
  bottom: bottom,
);

/// Soft blue (top left) and violet (bottom right) glows, clipped by the
/// card. Static: never repaints.
class _GlowPainter extends CustomPainter {
  const _GlowPainter();

  static const blue = Color(0x594A78D8);
  static const violet = Color(0x4D8A5CC7);
  static const stops = [0.0, 0.35, 0.7, 1.0];
  static const shares = [1.0, 0.6, 0.2, 0.0];

  @override
  void paint(Canvas canvas, Size size) {
    void glow(Offset at, double r, Color c) => canvas.drawCircle(
      at,
      r,
      Paint()
        ..shader = RadialGradient(
          colors: [for (final f in shares) c.withValues(alpha: c.a * f)],
          stops: stops,
        ).createShader(Rect.fromCircle(center: at, radius: r)),
    );
    final r = math.max(math.min(size.width, size.height), 160.0);
    glow(Offset(size.width * 0.1, size.height * 0.1), r * 0.9, blue);
    glow(Offset(size.width * 0.9, size.height * 0.9), r * 0.9, violet);
  }

  @override
  bool shouldRepaint(_GlowPainter old) => false;
}

/// Glass on navy: a translucent blue tint, a 1 px light edge, a blue and
/// a violet soft glow and a soft drop shadow. No blur.
class GlassCard extends StatelessWidget {
  const GlassCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.radius = 16,
    this.shadow = true,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;

  /// The soft drop shadow ([dropShadow]); M55 F2: the list's New Idea
  /// button is the glass without it.
  final bool shadow;

  static const tint = [Color(0x3D6E8BD0), Color(0x1F3A4E8A)];
  static const edge = Color(0x4DFFFFFF);
  static const dropShadow = BoxShadow(
    color: Color(0x59000000),
    blurRadius: 24,
    offset: Offset(0, 8),
  );

  @override
  Widget build(BuildContext context) {
    final shape = BorderRadius.circular(radius);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: shape,
        boxShadow: shadow ? const [dropShadow] : null,
      ),
      child: ClipRRect(
        borderRadius: shape,
        child: DecoratedBox(
          decoration: BoxDecoration(color: navy, borderRadius: shape),
          child: CustomPaint(
            painter: const _GlowPainter(),
            child: DecoratedBox(
              decoration: BoxDecoration(
                borderRadius: shape,
                border: Border.all(color: edge),
                gradient: const LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: tint,
                ),
              ),
              child: Padding(padding: padding, child: child),
            ),
          ),
        ),
      ),
    );
  }
}

/// M55 C2: a delivered app's icon (PNG bytes), a rounded square.
class AppIconTile extends StatelessWidget {
  const AppIconTile({super.key, required this.png, this.size = 44});

  final Uint8List png;
  final double size;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(size * 0.22),
    child: Image.memory(
      png,
      width: size,
      height: size,
      fit: BoxFit.cover,
      gaplessPlayback: true,
      // A file that is not a picture: nothing, the row as without an icon.
      errorBuilder: (_, _, _) => SizedBox.square(dimension: size),
    ),
  );
}

/// Pearl white on navy: a vertical white gradient and a soft shadow.
class WhiteCard extends StatelessWidget {
  const WhiteCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.radius = 16,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;

  static const fill = [Color(0xFFF7F8FB), Color(0xFFECEFF5)];
  static const shadow = BoxShadow(
    color: Color(0x4D050B18),
    blurRadius: 16,
    offset: Offset(0, 6),
  );

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(radius),
      boxShadow: const [shadow],
      gradient: const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: fill,
      ),
    ),
    child: Padding(padding: padding, child: child),
  );
}

/// A row on a white card: white, a 1 px white edge, radius 12, a 1 px soft
/// shadow and a ripple when tapped.
class PearlRow extends StatelessWidget {
  const PearlRow({
    super.key,
    required this.child,
    this.onTap,
    this.padding = const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
  });

  final Widget child;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry padding;

  static const radius = 12.0;
  static const fill = [Color(0xFFFFFFFF), Color(0xFFF3F5F9)];
  static const edge = Color(0xFFFFFFFF);
  static const shadow = BoxShadow(
    color: Color(0x2414213D),
    blurRadius: 3,
    offset: Offset(0, 1),
  );

  @override
  Widget build(BuildContext context) {
    final shape = BorderRadius.circular(radius);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: shape,
        border: Border.all(color: edge),
        boxShadow: const [shadow],
        gradient: const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: fill,
        ),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: shape,
          onTap: onTap,
          child: Padding(padding: padding, child: child),
        ),
      ),
    );
  }
}

/// A navy button with white text: compact (32 px) by default; [wide] makes
/// it full width and [height] tall (46–52 px for a page's main action).
class NavyButton extends StatelessWidget {
  const NavyButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.wide = false,
    this.height,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool wide;

  /// Null: 32 px, or 48 px when [wide].
  final double? height;

  @override
  Widget build(BuildContext context) {
    final h = height ?? (wide ? 48.0 : 32.0);
    final style = FilledButton.styleFrom(
      backgroundColor: navy,
      foregroundColor: Colors.white,
      disabledBackgroundColor: navy.withValues(alpha: 0.35),
      disabledForegroundColor: Colors.white70,
      minimumSize: Size(wide ? double.infinity : 0, h),
      fixedSize: wide ? Size.fromHeight(h) : null,
      padding: EdgeInsets.symmetric(horizontal: wide ? 20 : 14),
      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      // From the theme's label style, so the label keeps the app's font.
      textStyle: (Theme.of(context).textTheme.labelLarge ?? const TextStyle())
          .copyWith(fontWeight: FontWeight.w600, fontSize: wide ? 16 : 13.5),
    );
    final text = Text(label);
    return icon == null
        ? FilledButton(onPressed: onPressed, style: style, child: text)
        : FilledButton.icon(
            onPressed: onPressed,
            style: style,
            icon: Icon(icon, size: wide ? 20 : 16),
            label: text,
          );
  }
}

/// C's segmented switcher: a pill track with the chosen part filled. On
/// glass the track is an outline and the chosen pill light with navy text;
/// on white the track is light grey and the chosen pill navy with white text.
/// Each segment has the key `Key('switch-<label>')`.
class Switcher<T> extends StatelessWidget {
  const Switcher({
    super.key,
    required this.segments,
    required this.selected,
    required this.onChanged,
    this.onGlass = true,
    this.height = 30,
  });

  final List<(T value, String label)> segments;
  final T selected;
  final ValueChanged<T>? onChanged;
  final bool onGlass;
  final double height;

  static Key keyFor(String label) => Key('switch-$label');

  /// The chosen pill's fill on glass and on white.
  static const pillOnGlass = Color(0xFFF2F5FB);
  static const pillOnWhite = navy;
  static const trackOnWhite = Color(0xFFE3E7EF);
  static const outline = Color(0x66FFFFFF);

  @override
  Widget build(BuildContext context) {
    final radius = BorderRadius.circular(height / 2);
    return Container(
      height: height,
      padding: const EdgeInsets.all(2),
      decoration: BoxDecoration(
        borderRadius: radius,
        color: onGlass ? null : trackOnWhite,
        border: onGlass ? Border.all(color: outline) : null,
      ),
      child: Row(
        children: [
          for (final (value, label) in segments)
            Expanded(
              child: _Segment(
                key: keyFor(label),
                label: label,
                chosen: value == selected,
                onGlass: onGlass,
                height: height - 4,
                onTap: onChanged == null ? null : () => onChanged!(value),
              ),
            ),
        ],
      ),
    );
  }
}

class _Segment extends StatelessWidget {
  const _Segment({
    super.key,
    required this.label,
    required this.chosen,
    required this.onGlass,
    required this.height,
    required this.onTap,
  });

  final String label;
  final bool chosen;
  final bool onGlass;
  final double height;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final fill = chosen
        ? (onGlass ? Switcher.pillOnGlass : Switcher.pillOnWhite)
        : null;
    final color = chosen
        ? (onGlass ? navy : Colors.white)
        : (onGlass ? OnNavy.text : OnWhite.muted);
    final radius = BorderRadius.circular(height / 2);
    return Semantics(
      button: true,
      selected: chosen,
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: radius,
          onTap: onTap,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            alignment: Alignment.center,
            decoration: BoxDecoration(color: fill, borderRadius: radius),
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: color,
                fontSize: 14,
                fontWeight: chosen ? FontWeight.w600 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The big mic: a brushed-silver rim, a face 93 % of the radius with the
/// gradient turned (a very slight bevel), a soft highlight and the mic icon.
/// While [listening]: a red face, a white icon and two thin red rings at
/// r + 12 and r + 24. The widget is `2 * outerRing(radius)` square either
/// way, so the centre never moves.
class SilverMic extends StatelessWidget {
  const SilverMic({
    super.key,
    required this.listening,
    required this.onPressed,
    this.radius = 48,
    this.onPointerDown,
    this.onPointerUp,
  });

  final bool listening;
  final VoidCallback? onPressed;
  final double radius;

  /// For hold-to-talk: the raw press and release, besides [onPressed].
  final void Function(PointerDownEvent)? onPointerDown;
  final void Function(PointerEvent)? onPointerUp;

  /// The outer ring's radius: the space the mic takes around its centre.
  static double outerRing(double r) => r + 24;

  static const rim = [Color(0xFFF4F6F9), Color(0xFFB9C0CB), Color(0xFF8E96A3)];
  static const face = [Color(0xFFC9CFD8), Color(0xFFE6E9EE), Color(0xFFF7F8FA)];
  static const redFace = [Color(0xFFEC544A), Color(0xFFBA2424)];
  static const ring = Color(0xFFE5483F);
  static const iconColor = Color(0xFF2E3A4F);

  /// Keys for tests: the face and the rings.
  static const faceKey = Key('silver-mic-face');
  static const ringsKey = Key('silver-mic-rings');

  @override
  Widget build(BuildContext context) {
    final outer = outerRing(radius);
    final label = listening ? 'Stop' : 'Dictate';
    return Tooltip(
      message: label,
      child: Semantics(
        button: true,
        label: label,
        child: SizedBox.square(
          dimension: outer * 2,
          child: Stack(
            alignment: Alignment.center,
            children: [
              if (listening)
                const Positioned.fill(
                  key: ringsKey,
                  child: CustomPaint(painter: _RingsPainter()),
                ),
              Listener(
                onPointerDown: onPointerDown,
                onPointerUp: onPointerUp,
                onPointerCancel: onPointerUp,
                child: GestureDetector(onTap: onPressed, child: _face()),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _face() => Container(
    width: radius * 2,
    height: radius * 2,
    decoration: const BoxDecoration(
      shape: BoxShape.circle,
      gradient: LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: rim,
      ),
      boxShadow: [
        BoxShadow(
          color: Color(0x66000000),
          blurRadius: 14,
          offset: Offset(0, 5),
        ),
      ],
    ),
    alignment: Alignment.center,
    child: Container(
      key: faceKey,
      width: radius * 2 * 0.93,
      height: radius * 2 * 0.93,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: listening ? redFace : face,
        ),
      ),
      child: Stack(
        alignment: Alignment.center,
        children: [
          // The soft highlight, upper half.
          Align(
            alignment: const Alignment(0, -0.55),
            child: Container(
              width: radius * 1.1,
              height: radius * 0.5,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(radius),
                gradient: const LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [Color(0x40FFFFFF), Color(0x00FFFFFF)],
                ),
              ),
            ),
          ),
          Icon(
            Icons.mic,
            size: radius * 0.9,
            color: listening ? Colors.white : iconColor,
          ),
        ],
      ),
    ),
  );
}

class _RingsPainter extends CustomPainter {
  const _RingsPainter();

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final outer = size.shortestSide / 2;
    final r = outer - 24;
    for (final (rr, a) in [(r + 12, 0.45), (r + 24, 0.22)]) {
      canvas.drawCircle(
        c,
        rr - 1,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.5
          ..color = SilverMic.ring.withValues(alpha: a),
      );
    }
  }

  @override
  bool shouldRepaint(_RingsPainter old) => false;
}

/// The small glass circle (Shape, Send) with an optional caption below.
class GlassCircleButton extends StatelessWidget {
  const GlassCircleButton({
    super.key,
    required this.icon,
    required this.onPressed,
    this.label,
    this.radius = 24,
    this.tooltip,
  });

  final IconData icon;
  final String? label;
  final VoidCallback? onPressed;
  final double radius;

  /// Null: the [label].
  final String? tooltip;

  static const fill = [Color(0x33FFFFFF), Color(0x14FFFFFF)];
  static const edge = Color(0x59FFFFFF);

  @override
  Widget build(BuildContext context) {
    final enabled = onPressed != null;
    final circle = Material(
      type: MaterialType.transparency,
      shape: const CircleBorder(),
      clipBehavior: Clip.antiAlias,
      child: Ink(
        width: radius * 2,
        height: radius * 2,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: edge),
          gradient: const LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: fill,
          ),
        ),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onPressed,
          child: Icon(
            icon,
            size: radius * 0.95,
            color: enabled ? OnNavy.text : OnNavy.faint,
          ),
        ),
      ),
    );
    final tip = tooltip ?? label;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (tip == null) circle else Tooltip(message: tip, child: circle),
        if (label != null) ...[
          const SizedBox(height: 6),
          Text(
            label!,
            style: TextStyle(
              color: enabled ? OnNavy.muted : OnNavy.faint,
              fontSize: 13,
            ),
          ),
        ],
      ],
    );
  }
}
