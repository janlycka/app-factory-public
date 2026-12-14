// Source: Idea to Repo via App Factory's phone app (M50 K1, in the m50-phone worktree, not
// yet merged): phone/lib/ui/kit.dart (Switcher, SilverMic, GlassCircleButton) and
// phone/lib/new_idea/mic_button.dart (MicState, ComposerMic). M53 P1, M1: ported to the
// desktop's New idea pane, unchanged but for the colours below (the phone's navy and its
// text shades). No backdrop blur (M47).
import 'package:material_ui/material_ui.dart';

/// The page colour, the button fill (phone/lib/ui/kit.dart's `navy`).
const navy = Color(0xFF14213D);

/// Text on navy and on glass.
abstract final class OnNavy {
  static const text = Color(0xFFFFFFFF);
  static const muted = Color(0xDEFFFFFF);
  static const faint = Color(0x8CFFFFFF);
}

/// Text on white.
abstract final class OnWhite {
  static const ink = Color(0xFF18202F);
  static const muted = Color(0xFF555E70);
  static const faint = Color(0xFF8A92A3);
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

// From phone/lib/new_idea/mic_button.dart.

enum MicState { idle, listening, finishing }

class ComposerMic extends StatelessWidget {
  const ComposerMic({
    super.key,
    required this.state,
    required this.enabled,
    required this.greyed,
    required this.tooltip,
    required this.onDown,
    required this.onUp,
    this.radius = 48,
    this.download,
  });

  final MicState state;
  final bool enabled;
  final bool greyed;
  final String tooltip;
  final void Function(PointerDownEvent) onDown;
  final void Function(PointerEvent) onUp;
  final double radius;

  /// The model download's progress, 0-1, while it runs.
  final double? download;

  static const ringKey = Key('mic-ring');

  @override
  Widget build(BuildContext context) {
    final dim = !enabled || (greyed && state == MicState.idle);
    final ring =
        (state == MicState.idle && download != null) ||
        state == MicState.finishing;
    return Tooltip(
      message: tooltip,
      // Long-pressing is push-to-talk, so the tooltip must not pop up.
      triggerMode: TooltipTriggerMode.manual,
      child: Semantics(
        button: true,
        enabled: enabled,
        label: tooltip,
        excludeSemantics: true,
        // The kit mic's own tooltip ("Dictate") would pop up on a hold.
        child: TooltipVisibility(
          visible: false,
          child: Opacity(
            opacity: dim ? 0.55 : 1,
            child: Stack(
              alignment: Alignment.center,
              children: [
                SilverMic(
                  listening: state == MicState.listening,
                  radius: radius,
                  onPressed: null,
                  onPointerDown: enabled ? onDown : null,
                  onPointerUp: onUp,
                ),
                if (ring)
                  IgnorePointer(
                    child: SizedBox.square(
                      dimension: radius * 2 + 10,
                      child: CircularProgressIndicator(
                        key: ComposerMic.ringKey,
                        value: state == MicState.idle ? download : null,
                        strokeWidth: 4,
                        color: const Color(0xFFDCE3EE),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
