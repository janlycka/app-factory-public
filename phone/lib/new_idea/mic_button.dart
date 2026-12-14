// Source: Idea to Repo, lib/new_idea/mic_button.dart (commit f6dc56b). Changed for App Factory.
// The round mic button: hold to talk, or tap to start and
// tap again to stop. Red while listening; a ring while the speech model
// downloads (filling) or the last words are transcribed (spinning).
// M50: RoundButton gave way to the kit's GlassCircleButton; ComposerMic is
// the new idea page's silver mic.
import 'package:material_ui/material_ui.dart';

import '../ui/kit.dart';

enum MicState { idle, listening, finishing }

class MicButton extends StatelessWidget {
  const MicButton({
    super.key,
    required this.size,
    required this.state,
    required this.enabled,
    required this.greyed,
    required this.pressed,
    required this.tooltip,
    required this.onDown,
    required this.onUp,
    this.download,
  });

  final double size;
  final MicState state;
  final bool enabled;

  /// Not usable yet (no speech model): still pressable, it offers the
  /// download.
  final bool greyed;

  /// Held down right now.
  final bool pressed;
  final String tooltip;
  final void Function(PointerDownEvent) onDown;
  final void Function(PointerEvent) onUp;

  /// The model download's progress, 0–1, while it runs.
  final double? download;

  static const ringKey = Key('mic-ring');

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final listening = state == MicState.listening;
    final dim = !enabled || (greyed && state == MicState.idle);
    return Tooltip(
      message: tooltip,
      // Long-pressing is push-to-talk, so the tooltip must not pop up.
      triggerMode: TooltipTriggerMode.manual,
      child: Semantics(
        button: true,
        enabled: enabled,
        label: tooltip,
        child: Listener(
          onPointerDown: enabled ? onDown : null,
          onPointerUp: onUp,
          onPointerCancel: onUp,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            width: size,
            height: size,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: dim
                  ? colors.onSurface.withValues(alpha: 0.12)
                  : listening
                  ? colors.error
                  : colors.primaryContainer,
              boxShadow: [
                if (pressed)
                  BoxShadow(
                    color: colors.error.withValues(alpha: 0.4),
                    blurRadius: 24,
                    spreadRadius: 6,
                  ),
              ],
            ),
            child: Stack(
              alignment: Alignment.center,
              children: [
                Icon(
                  listening && !pressed ? Icons.stop : Icons.mic,
                  size: size * 0.45,
                  color: dim
                      ? colors.onSurface.withValues(alpha: 0.7)
                      : listening
                      ? colors.onError
                      : colors.onPrimaryContainer,
                ),
                if ((state == MicState.idle && download != null) ||
                    state == MicState.finishing)
                  SizedBox.square(
                    dimension: size - 12,
                    child: CircularProgressIndicator(
                      key: ringKey,
                      value: state == MicState.idle ? download : null,
                      strokeWidth: 4,
                      color: colors.primary,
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

/// M50 N2: the new idea composer's mic, the kit's [SilverMic] driven like
/// [MicButton]: hold to talk, or tap to start and tap again to stop. Red with
/// its rings while listening; dimmed without the speech model (still
/// pressable: it offers the download); a ring while the model downloads
/// (filling) or the last words are written down (spinning).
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
                        key: MicButton.ringKey,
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
