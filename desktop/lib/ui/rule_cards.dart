// M37 B1 (docs/milestones/M37.criteria.md): a Rulebook card is tinted glass in its rule's
// colour ([GlassPanel] with `tint:` the colour's stripe, no glows: a card sits many to a
// page on the navy). It shows three lines only: the principle cut to one line as its title,
// the rule's id under it, and under that scope, group and status on one line. Everything
// else is in the rule's dialog.
import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import 'card_grid.dart' show linesHeight;
import 'glass.dart';
import 'status_colors.dart';
import 'words.dart';

/// A rule card's padding.
const _pad = EdgeInsets.fromLTRB(16, 12, 16, 12);

/// The card's corners: smaller than a column's, as the Dashboard's glass buttons (M37 D2).
const ruleCardRadius = BorderRadius.all(Radius.circular(12));

/// The tint of a rule's glass: the stripe of its state's pastel pair (ruleColor).
Color ruleTint(String status) => ruleColor(status).stripe;

/// The words of a card's third line: scope, group and status.
String ruleMetaWords(Rule r) =>
    '${r.scope ?? 'no scope yet'}   ·   ${groupWords(r.group)}   ·   ${r.status}';

/// B1: a card's height: its title line, the id and the meta line.
double ruleGlassCardHeight(BuildContext context) {
  final t = Theme.of(context).textTheme;
  return _pad.vertical +
      linesHeight(context, t.titleMedium, 1) +
      4 +
      linesHeight(context, t.bodySmall, 1) +
      2 +
      linesHeight(context, t.bodyMedium, 1);
}

/// One rule as tinted glass; a tap opens it.
class RuleGlassCard extends StatelessWidget {
  const RuleGlassCard({super.key, required this.rule, required this.onTap});

  final Rule rule;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final r = rule;
    return GlassPanel(
      tint: ruleTint(r.status),
      glows: false,
      padding: EdgeInsets.zero,
      borderRadius: ruleCardRadius,
      child: Builder(builder: (context) {
        final t = Theme.of(context).textTheme;
        final muted = t.bodySmall?.copyWith(color: GlassColors.muted);
        return Material(
          type: MaterialType.transparency,
          child: InkWell(
            key: Key('rule-${r.id}'),
            borderRadius: ruleCardRadius,
            onTap: onTap,
            hoverColor: const Color(0x14FFFFFF),
            splashColor: const Color(0x1FFFFFFF),
            child: Padding(
              padding: _pad,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(r.principle,
                      key: Key('rulecard-title-${r.id}'),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: t.titleMedium?.copyWith(color: GlassColors.text, fontWeight: FontWeight.w600)),
                  const SizedBox(height: 4),
                  Text(r.id,
                      key: Key('rulecard-id-${r.id}'), maxLines: 1, overflow: TextOverflow.ellipsis, style: muted),
                  const SizedBox(height: 2),
                  Text(ruleMetaWords(r),
                      key: Key('rulecard-meta-${r.id}'),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: t.bodyMedium?.copyWith(color: GlassColors.muted)),
                ],
              ),
            ),
          ),
        );
      }),
    );
  }
}
