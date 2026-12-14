// Typed models of M14's routes (ADR-018): the run's trace (section 1.3), a rule's card
// (2.2), the model per stage (3.4) and the trust number (4.3). Every text field is data:
// shown as plain text, never interpreted.
import 'models.dart';

int? _intOrNull(Object? v) => v == null ? null : (v as num).toInt();
int _int(Object? v) => v == null ? 0 : (v as num).toInt();
double? _numOrNull(Object? v) => v == null ? null : (v as num).toDouble();
String? _strOrNull(Object? v) => v == null ? null : '$v';
Map<String, dynamic> _map(Object? v) => v == null ? const {} : (v as Map).cast<String, dynamic>();

/// One model call or tool call of a run's trace.
class TraceItem {
  const TraceItem({
    required this.kind,
    required this.start,
    required this.stage,
    this.round,
    this.attempt,
    required this.what,
    this.model,
    this.server,
    this.inputTokens,
    this.outputTokens,
    this.durationMs,
    this.costUsd,
    required this.costStatus,
    required this.outcome,
    this.error,
  });

  factory TraceItem.fromJson(Map<String, dynamic> j) => TraceItem(
    kind: '${j['kind'] ?? ''}',
    start: DateTime.parse(j['start'] as String),
    stage: _strOrNull(j['stage']),
    round: _intOrNull(j['round']),
    attempt: _intOrNull(j['attempt']),
    what: '${j['what'] ?? ''}',
    model: _strOrNull(j['model']),
    server: _strOrNull(j['server']),
    inputTokens: _intOrNull(j['input_tokens']),
    outputTokens: _intOrNull(j['output_tokens']),
    durationMs: _intOrNull(j['duration_ms']),
    costUsd: _numOrNull(j['cost_usd']),
    costStatus: '${j['cost_status'] ?? 'unknown'}',
    outcome: '${j['outcome'] ?? ''}',
    error: _strOrNull(j['error']),
  );

  /// "model" or "tool".
  final String kind;
  final DateTime start;
  final String? stage;
  final int? round;
  final int? attempt;

  /// The role ("builder:r0") or the tool's name ("write_file"); never an argument.
  final String what;
  final String? model;

  /// The model server's name; "outside" for an outside builder's totals (M11).
  final String? server;
  final int? inputTokens;
  final int? outputTokens;
  final int? durationMs;

  /// Null when the cost is unknown (hard rule 7) and for tool calls.
  final double? costUsd;

  /// reported | estimate | unknown | scripted | local | none (tool calls).
  final String costStatus;

  /// ok | deadline | error (model calls); the tool's outcome for tool calls.
  final String outcome;

  /// The stored error class name, or null.
  final String? error;

  bool get isTool => kind == 'tool';
  bool get isOutside => server == 'outside';
}

/// The trace's `totals`.
class TraceTotals {
  const TraceTotals({
    required this.modelCalls,
    required this.toolCalls,
    required this.inputTokens,
    required this.outputTokens,
    required this.tokensMissing,
    required this.cost,
  });

  factory TraceTotals.fromJson(Map<String, dynamic> j) {
    final cost = _map(j['cost']);
    return TraceTotals(
      modelCalls: _int(j['model_calls']),
      toolCalls: _int(j['tool_calls']),
      inputTokens: _int(j['input_tokens']),
      outputTokens: _int(j['output_tokens']),
      tokensMissing: _int(j['tokens_missing']),
      // `known_usd` null: nothing known at all; never read as 0 (hard rule 7).
      cost: Cost(_numOrNull(cost['known_usd']), _int(cost['unknown_calls'])),
    );
  }

  final int modelCalls;
  final int toolCalls;
  final int inputTokens;
  final int outputTokens;

  /// Model calls whose tokens were not reported.
  final int tokensMissing;
  final Cost cost;
}

/// `GET /runs/{id}/trace`.
class RunTrace {
  const RunTrace({
    required this.runId,
    required this.items,
    required this.totals,
    this.truncated = 0,
  });

  factory RunTrace.fromJson(Map<String, dynamic> j) => RunTrace(
    runId: '${j['run_id'] ?? ''}',
    items: [
      for (final i in (j['items'] as List<dynamic>? ?? const [])) TraceItem.fromJson(_map(i)),
    ],
    totals: TraceTotals.fromJson(_map(j['totals'])),
    truncated: _int(j['truncated']),
  );

  final String runId;

  /// Oldest first, at most 2000.
  final List<TraceItem> items;
  final TraceTotals totals;

  /// How many items were left out.
  final int truncated;
}

/// Where a rule came from, with the app it was learned on (ADR-018 section 2.2).
class CardSource {
  const CardSource({
    required this.from,
    this.runId,
    this.appId,
    this.appTitle,
    this.correction,
    this.date,
  });

  factory CardSource.fromJson(Map<String, dynamic> j) => CardSource(
    from: '${j['from'] ?? ''}',
    runId: _strOrNull(j['run_id']),
    appId: _strOrNull(j['app_id']),
    appTitle: _strOrNull(j['app_title']),
    correction: _strOrNull(j['correction']),
    date: _strOrNull(j['date']),
  );

  /// demo | hand | run
  final String from;
  final String? runId;

  /// Null when the record does not hold the run ("app not recorded").
  final String? appId;
  final String? appTitle;

  /// The person's correction, as they wrote it.
  final String? correction;
  final String? date;
}

/// A rule's card: its source and what it has done since.
class RuleCard {
  const RuleCard({
    required this.source,
    required this.appliedApps,
    required this.overriddenApps,
    required this.notRecordedApps,
    this.since,
  });

  factory RuleCard.fromJson(Map<String, dynamic> j) => RuleCard(
    source: CardSource.fromJson(_map(j['source'])),
    appliedApps: _int(j['applied_apps']),
    overriddenApps: _int(j['overridden_apps']),
    notRecordedApps: _int(j['not_recorded_apps']),
    since: j['since'] == null ? null : DateTime.parse(j['since'] as String),
  );

  final CardSource source;
  final int appliedApps;
  final int overriddenApps;

  /// Apps with a delivered run from before M14 (no rules recorded).
  final int notRecordedApps;

  /// The earliest run with its rules recorded; null when none.
  final DateTime? since;
}

/// The stages and tiers of ADR-018 section 3.
const stageNames = ['shape', 'build', 'review', 'learn'];
const tierNames = ['cheap', 'balanced', 'best'];

/// `GET /settings/stages` and the answer of `PUT /settings/stages`.
class StageModels {
  const StageModels({required this.stages, required this.models, required this.source});

  factory StageModels.fromJson(Map<String, dynamic> j) => StageModels(
    stages: {for (final e in _map(j['stages']).entries) e.key: '${e.value}'},
    models: {
      for (final e in _map(j['models']).entries)
        e.key: {
          // A tier without a model (null) is left out, never shown as "null".
          for (final m in _map(e.value).entries)
            if (m.value != null) m.key: '${m.value}',
        },
    },
    source: '${j['source'] ?? 'default'}',
  );

  /// Stage -> tier ("cheap", "balanced", "best").
  final Map<String, String> stages;

  /// Stage -> tier -> the model that tier means for it.
  final Map<String, Map<String, String>> models;

  /// "default" (no file) or "settings".
  final String source;
}

/// One kind of app's line of `GET /trust`.
class TrustKind {
  const TrustKind({
    this.kind,
    required this.layoutFirst,
    required this.layoutPicked,
    required this.acceptedWithout,
    required this.acceptedAnswered,
    this.number,
  });

  factory TrustKind.fromJson(Map<String, dynamic> j) {
    final layout = _map(j['layout']), accepted = _map(j['accepted']);
    return TrustKind(
      kind: _strOrNull(j['kind']),
      layoutFirst: _int(layout['first']),
      layoutPicked: _int(layout['picked']),
      acceptedWithout: _int(accepted['without']),
      acceptedAnswered: _int(accepted['answered']),
      number: _numOrNull(j['number']),
    );
  }

  /// The build target ("web-small", "flutter-android"); null for runs from before M14.
  final String? kind;
  final int layoutFirst;
  final int layoutPicked;
  final int acceptedWithout;
  final int acceptedAnswered;

  /// Null: not enough runs. Shown only; nothing reads it.
  final double? number;
}

/// `GET /trust`.
class TrustView {
  const TrustView({required this.minRuns, required this.kinds});

  factory TrustView.fromJson(Map<String, dynamic> j) => TrustView(
    minRuns: j['min_runs'] == null ? 5 : _int(j['min_runs']),
    kinds: [
      for (final k in (j['kinds'] as List<dynamic>? ?? const [])) TrustKind.fromJson(_map(k)),
    ],
  );

  final int minRuns;
  final List<TrustKind> kinds;
}
