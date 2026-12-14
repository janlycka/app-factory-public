// M26 P2, P3, P5, D2, D3 (docs/milestones/M26.criteria.md, ADR-027 section 3): the search
// bar of Apps, the Rulebook and the Inbox, and the fixed-width cards in as many columns as
// fit. A card keeps its width whatever the number of cards: one card is as wide as among
// twenty, so the page looks the same.
// M27 C1, C2 (docs/milestones/M27.criteria.md, ADR-028 sections 3 and 4): one height per
// list too ([CardGrid.itemHeight], from [linesHeight]); a card's state colour as a stripe
// and a tint ([StatusCard]), a tile's as a dot ([StatusDot]); a legend of the colours a
// page uses under its search bar ([StatusLegend]).
import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/search_models.dart';
import 'app_theme.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'status_colors.dart';

/// A search bar with a clear button. [onChanged] gets the trimmed text 300 ms after the
/// last keystroke; the clear button empties the field and reports '' at once.
class SearchField extends StatefulWidget {
  const SearchField({
    super.key,
    required this.onChanged,
    this.hint = 'Search',
    this.delay = const Duration(milliseconds: 300),
  });

  final ValueChanged<String> onChanged;
  final String hint;
  final Duration delay;

  @override
  State<SearchField> createState() => _SearchFieldState();
}

class _SearchFieldState extends State<SearchField> {
  final _text = TextEditingController();
  Timer? _timer;

  void _changed(String value) {
    setState(() {}); // the clear button follows the text
    _timer?.cancel();
    _timer = Timer(widget.delay, () => widget.onChanged(value.trim()));
  }

  void _clear() {
    _timer?.cancel();
    _text.clear();
    setState(() {});
    widget.onChanged('');
  }

  @override
  void dispose() {
    _timer?.cancel();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return TextField(
      key: const Key('search'),
      controller: _text,
      onChanged: _changed,
      decoration: InputDecoration(
        isDense: true,
        hintText: widget.hint,
        prefixIcon: const Icon(Icons.search),
        border: const OutlineInputBorder(borderRadius: BorderRadius.all(Radius.circular(24))),
        suffixIcon: _text.text.isEmpty
            ? null
            : IconButton(
                key: const Key('search-clear'),
                tooltip: 'Clear the search',
                onPressed: _clear,
                icon: const Icon(Icons.close),
              ),
      ),
    );
  }
}

/// The search bar with its (i) on its right, [leading] (a button) left of it on the same
/// line (M27 A1), and under it, when there is one, the engine's "keywords only" or a
/// sentence about a failed search, then the [legend] of the colours on the page (M27 C2).
class SearchBarRow extends StatelessWidget {
  const SearchBarRow({
    super.key,
    required this.onChanged,
    required this.hint,
    this.mode,
    this.note,
    this.leading,
    this.under,
    this.legend,
    this.legendGrey,
    this.trailing,
    this.trailingWidth = 0,
  });

  final ValueChanged<String> onChanged;
  final String hint;

  /// The engine's search mode of the last answer.
  final String? mode;
  final String? note;

  /// A widget left of the search bar, on its line; the search bar is centred against it.
  final Widget? leading;

  /// A widget just under the search bar, left-aligned with it (Apps: the list/grid
  /// toggle).
  final Widget? under;

  /// The state colours of the cards shown; null: no legend.
  final Iterable<StatusColor>? legend;

  /// The legend's word for grey ([StatusLegend.greyWord]).
  final String? legendGrey;

  /// M29 (Jan, 12 December): a block at the line's right end, at least [trailingWidth] wide and
  /// exactly as tall as the line (M33: the search bar and what is [under] it, or the
  /// [leading] button when that is taller; Apps: the trust table). Shown only when the line
  /// has room for it; the caller places it elsewhere otherwise.
  final Widget? trailing;
  final double trailingWidth;

  @override
  Widget build(BuildContext context) {
    final small = Theme.of(context).textTheme.bodySmall;
    final legend = this.legend;
    final leading = this.leading;
    final bar = Row(
      children: [
        Flexible(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: SearchField(onChanged: onChanged, hint: hint),
          ),
        ),
        const SizedBox(width: 4),
        const HelpTip(HelpTopic.search),
      ],
    );
    // What goes under the bar besides [under] (search mode, note, legend).
    final rest = <Widget>[
      if (keywordsOnly(mode))
        Padding(
          padding: const EdgeInsets.only(top: 4, left: 16),
          child: Text('Keywords only: no embedding model is set up.', key: const Key('search-mode'), style: small),
        ),
      if (note case final note?)
        Padding(
          padding: const EdgeInsets.only(top: 4, left: 16),
          child: Text(note, key: const Key('search-note'), style: small),
        ),
      if (legend != null && legend.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 8, left: 16),
          child: StatusLegend(colors: legend, greyWord: legendGrey),
        ),
    ];
    final under = this.under;
    final trailing = this.trailing;
    if (leading == null && trailing == null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          bar,
          if (under != null) Padding(padding: const EdgeInsets.only(top: 8), child: under),
          ...rest,
        ],
      );
    }
    // M27 A1: the button and the search bar on one line; what goes under the bar starts
    // where the bar starts. Jan (11 December): the button spans from the top of the bar to
    // the bottom of what sits under it (Apps: the list/grid toggle). Without room for both
    // (a narrow window beside the trust card), the bar goes under the button.
    return LayoutBuilder(
      builder: (context, box) {
        if (box.maxWidth < minLineWidth) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (leading != null) ...[leading, const SizedBox(height: 12)],
              bar,
              if (under != null) Padding(padding: const EdgeInsets.only(top: 8), child: under),
              ...rest,
            ],
          );
        }
        final side = trailing != null && roomForTrailing(box.maxWidth, trailingWidth);
        // The block takes what the button and a full search bar leave, at least its width.
        final sideWidth = math.max(trailingWidth, box.maxWidth - 16 - fullLineWidth);
        // M33: without a [leading] button the search block starts the line.
        final first = leading == null ? 0 : 1;
        return Table(
          columnWidths: {
            if (leading != null) 0: const IntrinsicColumnWidth(),
            first: const FlexColumnWidth(),
            if (side) first + 1: FixedColumnWidth(sideWidth + 16),
          },
          children: [
            TableRow(
              children: [
                if (leading != null)
                  TableCell(
                    verticalAlignment: TableCellVerticalAlignment.fill,
                    child: Padding(padding: const EdgeInsets.only(right: 16), child: leading),
                  ),
                Column(
                  key: const Key('search-block'),
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    bar,
                    if (under != null) Padding(padding: const EdgeInsets.only(top: 8), child: under),
                  ],
                ),
                if (side)
                  TableCell(
                    verticalAlignment: TableCellVerticalAlignment.fill,
                    child: Padding(padding: const EdgeInsets.only(left: 16), child: trailing),
                  ),
              ],
            ),
            if (rest.isNotEmpty)
              TableRow(
                children: [
                  if (leading != null) const SizedBox.shrink(),
                  Column(crossAxisAlignment: CrossAxisAlignment.start, children: rest),
                  if (side) const SizedBox.shrink(),
                ],
              ),
          ],
        );
      },
    );
  }

  /// Narrower than this, a [leading] button and the search bar do not share a line.
  static const minLineWidth = 560.0;

  /// The button and the search bar at its widest, with its (i): what the line keeps for
  /// them before a [trailing] block grows past its [trailingWidth].
  static const fullLineWidth = 680.0;

  /// Whether a line [width] wide holds the button, the search bar and a [trailing] block.
  static bool roomForTrailing(double width, double trailing) => width - trailing - 16 >= minLineWidth;
}

/// The height of [lines] lines of [style] (merged into the ambient text style), as a
/// [Text] lays them out here: what a card reserves for a slot of at most [lines] lines.
double linesHeight(BuildContext context, TextStyle? style, int lines) {
  if (lines <= 0) return 0;
  final painter = TextPainter(
    text: TextSpan(text: List.filled(lines, 'Ag').join('\n'), style: DefaultTextStyle.of(context).style.merge(style)),
    textDirection: TextDirection.ltr,
    textScaler: MediaQuery.textScalerOf(context),
  )..layout();
  final height = painter.height;
  painter.dispose();
  return height.ceilToDouble();
}

/// The height a row of buttons takes on a card, whatever the platform's tap target.
const cardButtonRow = 48.0;

/// The width of a card's state stripe (M27 C2: 4 to 6 px).
const statusStripeWidth = 5.0;

/// A card in its state's colour (M27 C2): the soft [StatusColor.tint] as its background,
/// the [StatusColor.stripe] along its left edge. [onTap] makes the whole card a button.
class StatusCard extends StatelessWidget {
  const StatusCard({super.key, required this.color, required this.child, this.onTap});

  final StatusColor color;
  final Widget child;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tap = onTap;
    final body = Padding(
      padding: const EdgeInsets.only(left: statusStripeWidth),
      child: child,
    );
    // M64: in dark mode a deep tint of the state's colour over the pearl's ink.
    final palette = SheetPalette.of(context);
    return Card(
      margin: EdgeInsets.zero,
      color: palette.ink ? Color.alphaBlend(color.stripe.withValues(alpha: 0.16), palette.pearlFill.first) : color.tint,
      surfaceTintColor: Colors.transparent,
      clipBehavior: Clip.antiAlias,
      child: Stack(
        fit: StackFit.passthrough,
        children: [
          tap == null ? body : InkWell(onTap: tap, child: body),
          Positioned(
            left: 0,
            top: 0,
            bottom: 0,
            width: statusStripeWidth,
            child: ColoredBox(key: const Key('status-stripe'), color: color.stripe),
          ),
        ],
      ),
    );
  }
}

/// M37 P1: a list card's or grid tile's corner radius on the glass.
const glassCardRadius = BorderRadius.all(Radius.circular(14));

/// M37 P1 (Apps), M41 L2 (Runs): a card or tile on tinted glass: [GlassPanel] with a
/// tinge of the state's colour, no glows of its own; [onTap] opens what it shows.
/// [onLight]: the card lies on a light sheet (Runs' white container), so the navy page is
/// drawn under its glass and it looks as it does on Apps' navy page.
class GlassCard extends StatelessWidget {
  const GlassCard({super.key, required this.color, required this.child, required this.onTap, this.onLight = false});

  final StatusColor color;
  final Widget child;
  final VoidCallback onTap;
  final bool onLight;

  /// The soft shadow of a card on a light sheet (the sheet is not dark enough for the
  /// glass's own deep one).
  static const lightShadow = BoxShadow(color: Color(0x4014213D), blurRadius: 10, offset: Offset(0, 3));

  @override
  Widget build(BuildContext context) {
    final glass = GlassPanel(
      tint: color.stripe,
      glows: false,
      padding: EdgeInsets.zero,
      borderRadius: glassCardRadius,
      outerShadow: onLight ? lightShadow : GlassPanel.shadow,
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(onTap: onTap, borderRadius: glassCardRadius, child: child),
      ),
    );
    if (!onLight) return glass;
    return DecoratedBox(
      key: const Key('glass-card-navy'),
      decoration: const BoxDecoration(color: AppTheme.navy, borderRadius: glassCardRadius),
      child: glass,
    );
  }
}

/// M27 C1, M41 L2: a list card's height (Apps' list mode, Runs): the icon or the title
/// and two lines, whichever is taller, or a row of buttons.
double glassListCardHeight(BuildContext context) {
  final theme = Theme.of(context);
  final text = linesHeight(context, theme.textTheme.titleMedium, 1) + linesHeight(context, theme.textTheme.bodyMedium, 2);
  return 24 + [48.0, text, cardButtonRow].reduce((a, b) => a > b ? a : b);
}

/// M26 P3, M37 P1, M41 L2: the layout of a list card (Apps' list mode, Runs): the [icon],
/// the [title] on one line over its [lines] (built on the glass's theme), [actions] at
/// the card's right end, the chevron last.
class GlassListCardBody extends StatelessWidget {
  const GlassListCardBody({super.key, required this.icon, required this.title, required this.lines, this.actions});

  final Widget icon;

  /// Plain text (titles come from ideas and specs), one line.
  final String title;
  final List<Widget> Function(BuildContext context) lines;
  final Widget? actions;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final actions = this.actions;
    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
      child: Row(
        children: [
          // A column of its own: the placeholder's (i) explains the thumb itself, not
          // what follows it on the line (M26 U3).
          Column(mainAxisSize: MainAxisSize.min, children: [icon]),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: theme.textTheme.titleMedium),
                ...lines(context),
              ],
            ),
          ),
          // M37 P1: the buttons at the card's right end, by the ">", however wide the card.
          if (actions != null) Expanded(child: actions),
          const SizedBox(width: 4),
          const Icon(Icons.chevron_right),
        ],
      ),
    );
  }
}

/// A small round dot in a state's colour: on a grid tile and in the legend (M27 C2).
class StatusDot extends StatelessWidget {
  const StatusDot(this.color, {super.key, this.size = 10});

  final StatusColor color;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      color: color.stripe,
      shape: BoxShape.circle,
      border: Border.all(color: Theme.of(context).colorScheme.surface, width: 1.5),
    ),
  );
}

/// One line naming the state colours in [colors], each once, in [StatusColor.legend]'s
/// order (a dot and its word), the (i) on its right. Nothing when [colors] is empty.
/// Narrower than its words, it takes more lines.
class StatusLegend extends StatelessWidget {
  const StatusLegend({super.key, required this.colors, this.greyWord});

  final Iterable<StatusColor> colors;

  /// The word for grey ([StatusColor.idle]) in this list: [StatusColor.retiredWord] for
  /// rules; null: the legend's own ("other", for apps and runs).
  final String? greyWord;

  @override
  Widget build(BuildContext context) {
    final used = {for (final c in colors) c.name};
    if (used.isEmpty) return const SizedBox.shrink();
    final style = Theme.of(context).textTheme.bodySmall;
    // A Wrap: on a narrow page the words go on to a second line instead of overflowing.
    return Wrap(
      key: const Key('legend'),
      spacing: 16,
      runSpacing: 4,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        for (final (c, words) in StatusColor.legend)
          if (used.contains(c.name))
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                StatusDot(c, key: Key('legend-dot-${c.name}')),
                const SizedBox(width: 6),
                Text(c == StatusColor.idle ? greyWord ?? words : words, key: Key('legend-${c.name}'), style: style),
              ],
            ),
        const HelpTip(HelpTopic.statusColors),
      ],
    );
  }
}

/// [children] as cards of [itemWidth] in as many columns as fit, left-aligned, [gap]
/// between them. Narrower than one card, a card takes the width there is. M27 C1: every
/// card [itemHeight] tall, when given (the tallest content the list's card can hold).
class CardGrid extends StatelessWidget {
  const CardGrid({
    super.key,
    required this.itemWidth,
    required this.children,
    this.itemHeight,
    this.gap = 16,
    this.runGap,
    this.stretch = false,
  });

  /// M37 P1 (Apps' list): the cards share the full width: as many columns of at least
  /// [itemWidth] as fit, each as wide as the row then allows. Off: every card [itemWidth].
  final bool stretch;

  final double itemWidth;
  final double? itemHeight;
  final List<Widget> children;
  final double gap;
  final double? runGap;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        var width = math.min(itemWidth, box.maxWidth);
        if (stretch && box.maxWidth.isFinite) {
          final columns = math.max(1, ((box.maxWidth + gap) / (itemWidth + gap)).floor());
          width = ((box.maxWidth - gap * (columns - 1)) / columns).floorToDouble();
        }
        return Wrap(
          spacing: gap,
          runSpacing: runGap ?? gap,
          children: [for (final c in children) SizedBox(width: width, height: itemHeight, child: c)],
        );
      },
    );
  }
}

/// M37 P1, M41 L1: a faint line between a glass control panel's parts.
class PanelRule extends StatelessWidget {
  const PanelRule({super.key});

  @override
  Widget build(BuildContext context) => const Padding(
    padding: EdgeInsets.symmetric(vertical: 20),
    child: Divider(height: 1, thickness: 1, color: GlassColors.hairline),
  );
}

/// M37 P1 (Apps), M41 L1 (Runs): the legend for a narrow column (a glass control panel): a heading with the (i), then one line per
/// colour on the page (a dot and its word), in [StatusColor.legend]'s order.
class VerticalLegend extends StatelessWidget {
  const VerticalLegend({super.key, required this.used});

  /// The names of the colours of the cards shown.
  final Set<String> used;

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    return Column(
      key: const Key('legend'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Colours', key: const Key('legend-heading'), style: style.minorHeading.copyWith(height: 1.3)),
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.statusColors),
          ],
        ),
        const SizedBox(height: 6),
        for (final (c, words) in StatusColor.legend)
          if (used.contains(c.name))
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Row(
                children: [
                  StatusDot(c, key: Key('legend-dot-${c.name}'), size: 12),
                  const SizedBox(width: 10),
                  Text(words, key: Key('legend-${c.name}'), style: style.body.copyWith(height: 1.3)),
                ],
              ),
            ),
      ],
    );
  }
}
