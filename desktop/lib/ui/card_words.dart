// The words of a rule's card (ADR-018 section 2.3): where the rule came from, and in how
// many apps it was applied or overridden since. Kept apart from `words.dart` (section 8).
// The app title and the correction are data: shown as plain text, never interpreted.
import '../engine/details_models.dart';

/// "1 app", "3 apps".
String appsWords(int n) => n == 1 ? '1 app' : '$n apps';

/// The card's source line: "From your correction on Shopping list: "Put the add button
/// next to the field"", "Demo rule, written for App Factory", "Written by hand".
String cardSourceWords(RuleCard card) {
  final s = card.source;
  switch (s.from) {
    case 'demo':
      return 'Demo rule, written for App Factory';
    case 'hand':
      return 'Written by hand';
    case 'run':
      final title = s.appTitle;
      final correction = s.correction;
      final head = title == null
          ? 'From your correction (app not recorded)'
          : 'From your correction on $title';
      return correction == null || correction.isEmpty ? head : '$head: "$correction"';
    default:
      return 'From ${s.from}';
  }
}

/// The card's counts line: "Applied in 3 apps · overridden in 1 · 5 earlier apps not
/// recorded"; "Applied in: not recorded yet" while no run has its rules recorded.
String cardCountWords(RuleCard card) {
  if (card.since == null && card.appliedApps == 0 && card.overriddenApps == 0) {
    return 'Applied in: not recorded yet';
  }
  final parts = [
    'Applied in ${appsWords(card.appliedApps)}',
    'overridden in ${card.overriddenApps}',
    if (card.notRecordedApps > 0)
      card.notRecordedApps == 1
          ? '1 earlier app not recorded'
          : '${card.notRecordedApps} earlier apps not recorded',
  ];
  return parts.join(' · ');
}
