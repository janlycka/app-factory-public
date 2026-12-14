// M63 S1 (docs/milestones/M63.criteria.md): the Settings search, as the phone's deep search.
// Every setting one level below the drawers is a [SettingEntry]: its crumb, name,
// description, words that mean the same, its current value, and a card with its real,
// working control. Matching ([searchSettings]) ignores case, knows a small table of
// synonyms and forgives one wrong, missing or extra letter in words of five letters or more.
// The matching and the result cards are copied from the phone: phone/lib/ui/settings_search.dart
// (M50 S3, S4); the entries are the desktop's own (settings_screen.dart builds them).
import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
import 'document_page.dart';
import 'glass.dart';

/// One setting, one level below its drawer.
class SettingEntry {
  const SettingEntry({
    required this.id,
    required this.category,
    required this.name,
    required this.description,
    required this.value,
    required this.build,
    this.synonyms = const [],
    this.titled = false,
  });

  final String id;

  /// The drawer's title, as on the drawer.
  final String category;
  final String name;
  final String description;

  /// More words it is found by.
  final List<String> synonyms;

  /// The current value, in words. A key or token is never in it: only whether one is set.
  final String value;

  /// The card's control: the real one, which saves.
  final WidgetBuilder build;

  /// The control shows its own name (a section with its heading): the card does not repeat it.
  final bool titled;

  String get crumb => '$category › $name';

  /// Everything the search looks at.
  String get text => [category, name, description, ...synonyms, value].join(' ');
}

/// Words that mean the same (S1: "key"/"token", "llm"/"model", "server"/"local").
const synonymGroups = [
  {'key', 'token'},
  {'llm', 'gpt', 'model'},
  {'server', 'local', 'ollama'},
  {'address', 'url', 'endpoint'},
  {'notification', 'alert'},
];

// ----- Matching (copied from phone/lib/ui/settings_search.dart) -----

final _word = RegExp(r'[\p{L}\p{N}]+', unicode: true);

/// The words of [text], lower case.
List<String> searchWords(String text) => [for (final m in _word.allMatches(text)) m[0]!.toLowerCase()];

/// Whether [a] and [b] differ by at most one inserted, deleted or changed letter
/// (Levenshtein distance ≤ 1).
bool withinOneEdit(String a, String b) {
  if (a == b) return true;
  if ((a.length - b.length).abs() > 1) return false;
  final (s, l) = a.length <= b.length ? (a, b) : (b, a);
  var i = 0;
  while (i < s.length && s[i] == l[i]) {
    i++;
  }
  // Same length: one change; else one letter more in the longer.
  return s.length == l.length ? s.substring(i + 1) == l.substring(i + 1) : s.substring(i) == l.substring(i + 1);
}

/// [query] (one word) found in [word]: [word] starts with it, or, for a query of five
/// letters or more, one edit away.
bool wordMatches(String query, String word) =>
    word.startsWith(query) || (query.length >= 5 && withinOneEdit(query, word));

/// [word] and every word that means the same.
Set<String> searchTerms(String word) => {
  word,
  for (final group in synonymGroups)
    if (group.any((m) => wordMatches(word, m))) ...group,
};

/// The query's words, each with its synonyms.
List<Set<String>> queryTerms(String query) => [for (final w in searchWords(query)) searchTerms(w)];

/// Every query word matches some word of [text].
bool textMatches(String text, String query) {
  final terms = queryTerms(query);
  if (terms.isEmpty) return false;
  final words = searchWords(text);
  return terms.every((t) => t.any((term) => words.any((w) => wordMatches(term, w))));
}

/// The settings [query] finds, in [entries]' order.
List<SettingEntry> searchSettings(String query, List<SettingEntry> entries) => [
  for (final e in entries)
    if (textMatches(e.text, query)) e,
];

/// [text] with the words [query] matched marked.
List<InlineSpan> highlightSpans(String text, String query, TextStyle mark) {
  final terms = [for (final t in queryTerms(query)) ...t];
  final spans = <InlineSpan>[];
  var at = 0;
  for (final m in _word.allMatches(text)) {
    final w = m[0]!.toLowerCase();
    var len = 0;
    for (final term in terms) {
      if (w.startsWith(term)) {
        if (term.length > len) len = term.length;
      } else if (term.length >= 5 && withinOneEdit(term, w)) {
        len = w.length;
      }
    }
    if (len == 0) continue;
    if (m.start > at) spans.add(TextSpan(text: text.substring(at, m.start)));
    spans.add(TextSpan(text: text.substring(m.start, m.start + len), style: mark));
    at = m.start + len;
  }
  if (at < text.length) spans.add(TextSpan(text: text.substring(at)));
  return spans;
}

// ----- The results -----

/// The settings [query] finds, each as its own full-width card under its crumb, with
/// "n settings for "q"" above; or that none matches.
class SettingsSearchResults extends StatelessWidget {
  const SettingsSearchResults({super.key, required this.query, required this.entries});

  final String query;
  final List<SettingEntry> entries;

  static const countKey = Key('settings-search-count');
  static Key resultKey(String id) => Key('setting-$id');
  static Key crumbKey(String id) => Key('setting-crumb-$id');
  static Key nameKey(String id) => Key('setting-name-$id');

  static const markStyle = TextStyle(backgroundColor: Color(0xFFFCE38A));

  /// The quiet tile under the results and behind a drawer's icon; M64: a step over the ink.
  static Color tileOf(BuildContext context) =>
      SheetPalette.of(context).ink ? const Color(0xFF1E293D) : const Color(0xFFE6EAF2);

  /// M64: the mark in the sheets' palette (dark mode: a deep amber under light text).
  static TextStyle markOf(BuildContext context) {
    final p = SheetPalette.of(context);
    return TextStyle(backgroundColor: p.mark, color: p.pearlText);
  }

  @override
  Widget build(BuildContext context) {
    final q = query.trim();
    final found = searchSettings(q, entries);
    final muted = DocumentStyle.of(context).body.copyWith(color: PearlCard.mutedOf(context), fontSize: 15);
    if (found.isEmpty) {
      return Padding(
        padding: const EdgeInsets.all(8),
        child: Text('No setting matches "$q"', key: countKey, style: muted),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 0, 4, 12),
          child: Text(
            '${found.length} ${found.length == 1 ? 'setting' : 'settings'} for "$q"',
            key: countKey,
            style: muted,
          ),
        ),
        for (final e in found) _ResultCard(e, q, key: resultKey(e.id)),
        const _AlsoSearches(),
      ],
    );
  }
}

class _ResultCard extends StatelessWidget {
  const _ResultCard(this.entry, this.query, {super.key});

  final SettingEntry entry;
  final String query;

  @override
  Widget build(BuildContext context) {
    final body = DocumentStyle.of(context).body;
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 0, 4, 6),
            child: Text(
              entry.crumb,
              key: SettingsSearchResults.crumbKey(entry.id),
              style: body.copyWith(
                color: PearlCard.mutedOf(context),
                fontSize: 13,
                fontWeight: FontWeight.w600,
                letterSpacing: 0.4,
              ),
            ),
          ),
          PearlCard(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 16),
            child: Material(
              type: MaterialType.transparency,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (!entry.titled) ...[
                    Text.rich(
                      key: SettingsSearchResults.nameKey(entry.id),
                      TextSpan(children: highlightSpans(entry.name, query, SettingsSearchResults.markOf(context))),
                      style: body.copyWith(color: PearlCard.textOf(context), fontWeight: FontWeight.w600),
                    ),
                    const SizedBox(height: 8),
                  ],
                  entry.build(context),
                  const SizedBox(height: 8),
                  Text(entry.description, style: body.copyWith(color: PearlCard.mutedOf(context), fontSize: 13.5)),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _AlsoSearches extends StatelessWidget {
  const _AlsoSearches();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(color: SettingsSearchResults.tileOf(context), borderRadius: BorderRadius.circular(12)),
    child: Text(
      'Also searches values and words that mean the same: "key", "token", "llm", "model", '
      '"server", "local", "url"; small typos too ("opnrouter").',
      style: DocumentStyle.of(context).body.copyWith(color: PearlCard.mutedOf(context), fontSize: 13.5),
    ),
  );
}
