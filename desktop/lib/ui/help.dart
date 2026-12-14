// M23 H2 (docs/milestones/M23.criteria.md): the (i) beside a heading or control. A click
// opens a card beside it with the topic's text from help_texts.dart; a second click, a
// click outside or Esc closes it; the card stays inside the window. The look follows Jan's
// story app (an outlined grey (i), filled in the primary colour while open); App Factory's
// own code.
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'help_texts.dart';

export 'help_texts.dart';

class HelpTip extends StatefulWidget {
  const HelpTip(this.topic, {super.key, this.title, this.about, this.size = 16, this.dense = false});

  final HelpTopic topic;

  /// The card's heading; the topic's own title when null.
  final String? title;

  /// M59 (Jan): what this one thing is doing now (a process's agent, project, branch, time and
  /// last output), shown above the topic's general text.
  final String? about;
  final double size;

  /// Almost no padding around the icon (18 px with the compact density for a 16 px
  /// icon, against 20): for a line of text the (i) must not make taller (a Settings
  /// heading, a note).
  final bool dense;

  @override
  State<HelpTip> createState() => _HelpTipState();
}

class _HelpTipState extends State<HelpTip> {
  final _portal = OverlayPortalController();
  final _group = Object();

  static const double cardWidth = 360;
  static const double margin = 8;

  void _toggle() => setState(() => _portal.isShowing ? _portal.hide() : _portal.show());

  void _close() {
    if (_portal.isShowing) setState(_portal.hide);
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final open = _portal.isShowing;
    return TapRegion(
      groupId: _group,
      child: OverlayPortal(
        controller: _portal,
        overlayChildBuilder: _card,
        child: IconButton(
          key: Key('help-${widget.topic.name}'),
          tooltip: 'What is this?',
          padding: EdgeInsets.zero,
          visualDensity: VisualDensity.compact,
          // As on the desktop: no 48 px tap target around the (i), on every platform.
          style: const ButtonStyle(tapTargetSize: MaterialTapTargetSize.shrinkWrap),
          constraints: BoxConstraints.tightFor(
            width: widget.size + (widget.dense ? 10 : 12),
            height: widget.size + (widget.dense ? 10 : 12),
          ),
          iconSize: widget.size,
          onPressed: _toggle,
          icon: Icon(open ? Icons.info : Icons.info_outline, color: open ? colors.primary : colors.outline),
        ),
      ),
    );
  }

  Widget _card(BuildContext overlayContext) {
    final box = context.findRenderObject() as RenderBox?;
    final overlay = Overlay.of(context).context.findRenderObject() as RenderBox?;
    if (box == null || overlay == null || !box.attached) return const SizedBox();
    final at = box.localToGlobal(Offset.zero, ancestor: overlay);
    final anchor = at & box.size;
    final text = helpText(widget.topic);
    final theme = Theme.of(context);
    // M59: placed once the card's height is known, so it stays inside the window.
    return CustomSingleChildLayout(
      delegate: HelpCardPlacement(anchor: anchor, width: cardWidth, margin: margin),
      child: Builder(
        builder: (_) => TapRegion(
          groupId: _group,
          onTapOutside: (_) => _close(),
          child: CallbackShortcuts(
            bindings: {const SingleActivator(LogicalKeyboardKey.escape): _close},
            child: Focus(
              autofocus: true,
              child: Material(
                key: const Key('help-card'),
                elevation: 8,
                borderRadius: BorderRadius.circular(12),
                color: theme.colorScheme.surfaceContainerHigh,
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(Icons.info_outline, size: 18, color: theme.colorScheme.primary),
                          const SizedBox(width: 8),
                          Expanded(child: Text(widget.title ?? text.title, style: theme.textTheme.titleSmall)),
                          IconButton(
                            key: const Key('help-close'),
                            tooltip: 'Close',
                            visualDensity: VisualDensity.compact,
                            iconSize: 16,
                            onPressed: _close,
                            icon: const Icon(Icons.close),
                          ),
                        ],
                      ),
                      if (widget.about case final about?) ...[
                        Padding(
                          key: const Key('help-about'),
                          padding: const EdgeInsets.only(right: 8, bottom: 8),
                          child: Text(about, style: theme.textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600)),
                        ),
                      ],
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: Text(text.body, style: theme.textTheme.bodyMedium),
                      ),
                      if (text.example case final example?) ...[
                        const SizedBox(height: 8),
                        Text('Example', style: theme.textTheme.labelSmall?.copyWith(color: theme.colorScheme.tertiary)),
                        Padding(
                          padding: const EdgeInsets.only(right: 8, top: 2),
                          child: Text(example, style: theme.textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic)),
                        ),
                      ],
                    ],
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

/// A heading with its (i) right after it.
class HeadingWithHelp extends StatelessWidget {
  const HeadingWithHelp({super.key, required this.heading, required this.topic});

  final Widget heading;
  final HelpTopic topic;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.end,
    children: [
      Flexible(child: heading),
      const SizedBox(width: 4),
      Padding(padding: const EdgeInsets.only(bottom: 6), child: HelpTip(topic)),
    ],
  );
}

/// M59 (Jan: "the (i)-popover on the process isn't shown as it lands outside of the view"):
/// places the help card once its size is known. Beside the (i), to its right when it fits,
/// else to its left, its top level with the (i) but moved up as far as the window's bottom
/// needs; when neither side fits, below the (i), or above it when below has no room. Always
/// inside the window, never over the (i).
class HelpCardPlacement extends SingleChildLayoutDelegate {
  const HelpCardPlacement({required this.anchor, required this.width, required this.margin});

  final Rect anchor;
  final double width;
  final double margin;
  static const double _gap = 4;

  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) {
    final w = width.clamp(0.0, (constraints.maxWidth - 2 * margin).clamp(0.0, double.infinity)).toDouble();
    var maxHeight = math.max(0.0, constraints.maxHeight - 2 * margin);
    final fitsRight = anchor.right + _gap + w <= constraints.maxWidth - margin;
    final fitsLeft = anchor.left - _gap - w >= margin;
    if (!fitsRight && !fitsLeft) {
      // The card scrolls in the available space above or below the trigger.
      final above = anchor.top - _gap - margin;
      final below = constraints.maxHeight - margin - anchor.bottom - _gap;
      maxHeight = math.max(above, below).clamp(0.0, maxHeight);
    }
    return BoxConstraints(
      minWidth: w,
      maxWidth: w,
      maxHeight: maxHeight,
    );
  }

  @override
  Offset getPositionForChild(Size size, Size childSize) {
    double clampTo(double v, double lo, double hi) => v.clamp(lo, hi < lo ? lo : hi).toDouble();
    final maxTop = size.height - margin - childSize.height;
    final toRight = anchor.right + _gap;
    final toLeft = anchor.left - _gap - childSize.width;
    if (toRight + childSize.width <= size.width - margin) {
      return Offset(toRight, clampTo(anchor.top, margin, maxTop));
    }
    if (toLeft >= margin) return Offset(toLeft, clampTo(anchor.top, margin, maxTop));
    final left = clampTo(anchor.center.dx - childSize.width / 2, margin, size.width - margin - childSize.width);
    final below = anchor.bottom + _gap;
    if (below + childSize.height <= size.height - margin) return Offset(left, below);
    return Offset(left, clampTo(anchor.top - _gap - childSize.height, margin, maxTop));
  }

  @override
  bool shouldRelayout(HelpCardPlacement old) => old.anchor != anchor || old.width != width || old.margin != margin;
}
