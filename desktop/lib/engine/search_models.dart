// M26 Q1–Q3, P2, D2, D3 (docs/milestones/M26.criteria.md, ADR-027 section 2): what the
// engine's search answers. `GET /search/apps?q=` and `GET /search/rules?q=&status=` give the
// matching ids, best first, and the mode they were found in (keywords and embeddings, or
// keywords only when no embedding model is set up).

// One SearchResult, the client's (engine_client.dart).
import 'engine_client.dart' show SearchResult;
export 'engine_client.dart' show SearchResult;

/// Asks the engine for the apps matching [q]; null: this engine has no search route.
typedef AppSearch = Future<SearchResult?> Function(String q);

/// Asks the engine for the rules matching [q] (of [status] when given); null: no route.
typedef RuleSearch = Future<SearchResult?> Function(String q, {String? status});

/// True when the engine said it searched by keywords only (no embedding model).
bool keywordsOnly(String? mode) => mode != null && mode.toLowerCase().startsWith('keyword');

/// The fallback when the engine has no search route: the items whose [text] holds every
/// word of [q], case ignored, in the order given.
List<String> localMatches<T>(String q, Iterable<T> items, String Function(T) id, String Function(T) text) {
  final words = q.toLowerCase().split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
  return [
    for (final item in items)
      if (words.every(text(item).toLowerCase().contains)) id(item),
  ];
}

/// The sentence shown under the search bar when the engine's search failed.
String searchFailedWords(Object error, String fallback) =>
    'The engine could not search ($error); showing $fallback.';
