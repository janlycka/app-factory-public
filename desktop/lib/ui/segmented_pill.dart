// M54 S1 (Jan, design 5): a switcher as a segmented pill in the house style: one track,
// the chosen part filled. On the glass: a faint white track, the chosen part white with
// navy text. On a white sheet: a light grey track, the chosen part navy with white text.
// Each part may keep its (i), coloured as its text.
import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
import 'glass.dart';
import 'help.dart';

/// One part of a [SegmentedPill]: its value, its words, its key (on the part you click)
/// and its (i).
class PillSegment<T> {
  const PillSegment(this.value, this.label, {required this.key, this.help});

  final T value;
  final String label;
  final Key key;
  final HelpTopic? help;
}

class SegmentedPill<T> extends StatelessWidget {
  const SegmentedPill({
    super.key,
    required this.segments,
    required this.selected,
    required this.onSelected,
    this.onGlass = false,
    this.dense = false,
  });

  /// M57 V1: narrower parts (14 px each side, not 20), for three parts in a narrow pane.
  final bool dense;

  final List<PillSegment<T>> segments;
  final T selected;
  final ValueChanged<T> onSelected;

  /// On the glass pane (white part, navy text) rather than a white sheet (navy part,
  /// white text).
  final bool onGlass;

  /// The track's colour on a white sheet.
  static const sheetTrack = Color(0xFFE6E9F0);

  Color get trackColor => onGlass ? GlassColors.track : sheetTrack;
  Color get chosenFill => onGlass ? Colors.white : AppTheme.navy;
  Color get chosenText => onGlass ? AppTheme.navy : Colors.white;
  Color get otherText => onGlass ? Colors.white : AppTheme.navy;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return DecoratedBox(
      key: const Key('pill-track'),
      decoration: ShapeDecoration(color: trackColor, shape: const StadiumBorder()),
      child: Padding(
        padding: const EdgeInsets.all(3),
        child: Row(mainAxisSize: MainAxisSize.min, children: [for (final s in segments) _part(context, theme, s)]),
      ),
    );
  }

  Widget _part(BuildContext context, ThemeData theme, PillSegment<T> s) {
    final chosen = s.value == selected;
    final fg = chosen ? chosenText : otherText;
    return Theme(
      // The (i) takes the part's text colour, a little fainter.
      data: theme.copyWith(colorScheme: theme.colorScheme.copyWith(outline: fg.withValues(alpha: 0.7))),
      child: Material(
        key: ValueKey('pill-part-${s.label}'),
        color: chosen ? chosenFill : Colors.transparent,
        shape: const StadiumBorder(),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          key: s.key,
          onTap: () => onSelected(s.value),
          child: Padding(
            padding: EdgeInsets.fromLTRB(dense ? 14 : 20, 6, s.help == null ? (dense ? 14 : 20) : 10, 6),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  s.label,
                  style: theme.textTheme.labelLarge?.copyWith(color: fg, fontWeight: FontWeight.w600),
                ),
                if (s.help case final help?) ...[const SizedBox(width: 4), HelpTip(help, size: 14, dense: true)],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
