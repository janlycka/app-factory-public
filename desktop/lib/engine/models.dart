// Typed models of the engine's local API JSON (engine/src/app_factory/types.py and the
// approval payloads in nodes.py; ADR-002 sections 2, 4, 5, 10).
import 'dashboard_models.dart';

export 'board_models.dart';
export 'dashboard_models.dart';
import 'details_models.dart';

DateTime _time(Object? v) => DateTime.parse(v as String);
DateTime? _timeOrNull(Object? v) => v == null ? null : DateTime.parse(v as String);
double? _numOrNull(Object? v) => v == null ? null : (v as num).toDouble();
List<String> _strings(Object? v) =>
    [for (final s in (v as List<dynamic>? ?? const [])) '$s'];
String? _strOrNull(Object? v) => v == null ? null : '$v';
Map<String, dynamic> _map(Object? v) =>
    v == null ? const {} : (v as Map).cast<String, dynamic>();

/// A cost as the engine books it: the known part, plus how many calls had no reported
/// cost. An unknown cost is never shown as 0 (hard rule 7).
class Cost {
  const Cost(this.knownUsd, this.unknownCalls);

  /// The known part; null means the whole cost is unknown.
  final double? knownUsd;
  final int unknownCalls;

  bool get isUnknown => knownUsd == null || (unknownCalls > 0 && knownUsd == 0);

  /// "unknown", "$0.12 + unknown", or "$0.12".
  String get label {
    if (isUnknown) return 'unknown';
    final known = knownUsd!;
    final digits = known > 0 && known < 0.01 ? 4 : 2;
    final text = '\$${known.toStringAsFixed(digits)}';
    return unknownCalls > 0 ? '$text + unknown' : text;
  }

  @override
  bool operator ==(Object other) =>
      other is Cost && other.knownUsd == knownUsd && other.unknownCalls == unknownCalls;

  @override
  int get hashCode => Object.hash(knownUsd, unknownCalls);
}

class EngineInfo {
  const EngineInfo({required this.mode, required this.version, this.server, this.local = false});

  /// `server` and `local` came with ADR-004 (10.10); an older engine sends neither.
  factory EngineInfo.fromJson(Map<String, dynamic> j) => EngineInfo(
        mode: j['mode'] as String,
        version: j['version'] as String,
        server: j['server'] as String?,
        local: j['local'] == true,
      );

  /// "scripted" or "live".
  final String mode;
  final String version;

  /// "scripted", "openrouter", "custom", "anthropic" or "openai" (ADR-008); null from an
  /// older engine. A newer engine may send a kind this app does not know.
  final String? server;

  /// A custom server on this computer or the local network.
  final bool local;

  bool get isScripted => mode == 'scripted';

  /// The banner's words, or null when there is nothing to say (a live older engine).
  String? get bannerText {
    if (isScripted) return 'Scripted — no model, no cost';
    return switch (server) {
      'openrouter' => 'Live — OpenRouter',
      'custom' => local ? 'Live — local server' : 'Live — custom server',
      'anthropic' => 'Live — Anthropic',
      'openai' => 'Live — OpenAI',
      null => null,
      _ => 'Live — other server',
    };
  }
}

/// `GET /settings/models` (ADR-004 section 5 and 10.10). Never holds a key: only whether
/// the key the server would use is set.
class ModelSettings {
  const ModelSettings({
    required this.mode,
    required this.server,
    required this.baseUrl,
    required this.builderModel,
    required this.lightModel,
    required this.local,
    required this.keyPresent,
    required this.source,
    this.localSetBy,
  });

  factory ModelSettings.fromJson(Map<String, dynamic> j) => ModelSettings(
        mode: j['mode'] as String,
        server: j['server'] as String,
        baseUrl: j['base_url'] as String,
        builderModel: j['builder_model'] as String,
        lightModel: j['light_model'] as String,
        local: j['local'] == true,
        keyPresent: j['key_present'] == true,
        source: (j['source'] as String?) ?? 'env',
        localSetBy: j['local_set_by'] is String ? j['local_set_by'] as String : null,
      );

  /// "scripted" or "live" (read-only: the engine's start decides it).
  final String mode;

  /// "openrouter", "custom", "anthropic" or "openai" (ADR-008); a newer engine may send
  /// another kind, which the screen keeps as it is.
  final String server;
  final String baseUrl;
  final String builderModel;
  final String lightModel;
  final bool local;
  final bool keyPresent;

  /// `FACTORY_MODEL_LOCAL` when that flag, not the address, made the server local (M24 C1).
  final String? localSetBy;

  /// "settings" (the desktop's file) or "env" (environment, `.env`, defaults).
  final String source;

  bool get fromSettingsFile => source == 'settings';
}

/// `POST /settings/models/test`: one tiny call; [error] is the error's class name.
class ConnectionTest {
  const ConnectionTest({required this.ok, this.modelId, this.durationMs, this.error});

  factory ConnectionTest.fromJson(Map<String, dynamic> j) => ConnectionTest(
        ok: j['ok'] == true,
        modelId: j['model_id'] as String?,
        durationMs: (j['duration_ms'] as num?)?.toInt(),
        error: j['error'] as String?,
      );

  final bool ok;
  final String? modelId;
  final int? durationMs;
  final String? error;
}

/// `GET /setup`: the checks the engine knows about, in display order.
class SetupStatus {
  const SetupStatus({required this.items, required this.complete});

  factory SetupStatus.fromJson(Map<String, dynamic> json) => SetupStatus(
        items: [
          for (final item in json['items'] as List<dynamic>)
            SetupItem.fromJson(_map(item)),
        ],
        complete: json['complete'] as bool,
      );

  final List<SetupItem> items;
  final bool complete;
}

class SetupItem {
  const SetupItem({
    required this.id,
    required this.ok,
    required this.optional,
    required this.label,
    this.todo,
    this.where,
    this.note,
  });

  factory SetupItem.fromJson(Map<String, dynamic> json) => SetupItem(
        id: json['id'] as String,
        ok: json['ok'] as bool?,
        optional: json['optional'] as bool,
        label: json['label'] as String,
        todo: json['todo'] as String?,
        where: json['where'] as String?,
        note: json['note'] as String?,
      );

  final String id;
  final bool? ok;
  final bool optional;
  final String label;
  final String? todo;
  final String? where;

  /// A line shown under the row whatever its state (the flutter row: phone installs
  /// still need the arm64 setup). Absent from engines before the M20 close-out.
  final String? note;
}

class RunSummary {
  const RunSummary({
    required this.runId,
    required this.createdAt,
    required this.updatedAt,
    required this.status,
    this.stopReason,
    this.currentStage,
    required this.cost,
    this.source = const RunSource.typed(),
    this.appId,
    this.kind = 'new',
    this.request,
    this.idea,
    this.precedents = const [],
  });

  factory RunSummary.fromJson(Map<String, dynamic> j) => RunSummary(
        runId: j['run_id'] as String,
        createdAt: _time(j['created_at']),
        updatedAt: _time(j['updated_at']),
        status: j['status'] as String,
        stopReason: j['stop_reason'] as String?,
        currentStage: j['current_stage'] as String?,
        cost: Cost(_numOrNull(j['cost_known_usd']) ?? 0,
            (j['unknown_calls'] as int?) ?? 0),
        source: RunSource.fromJson(j['source']),
        appId: _strOrNull(j['app_id']),
        kind: _strOrNull(j['kind']) ?? 'new',
        request: _strOrNull(j['request']),
        idea: _strOrNull(j['idea']),
        precedents: Precedent.listFromJson(j['precedents']),
      );

  final String runId;
  final DateTime createdAt;
  final DateTime updatedAt;

  /// running | waiting | stopped | delivered | interrupted
  final String status;
  final String? stopReason;
  final String? currentStage;
  final Cost cost;

  /// Where the idea came from (ADR-007); typed when the engine does not say.
  final RunSource source;

  /// The app this run belongs to (ADR-013); null from an engine before it.
  final String? appId;

  /// "new", "feature" or "fix" (ADR-013); "new" when the engine does not say.
  final String kind;

  /// A follow-up's request and the run's idea, when the engine sends them (ADR-013 does
  /// not promise either in `RunSummary`; the app page shows them if present).
  final String? request;
  final String? idea;

  /// The library entries plan found for this run (ADR-015 section 5, `GET /apps/{id}`);
  /// empty from an older engine.
  final List<Precedent> precedents;
}

/// A precedent (ADR-015 section 5): a library entry plan found for a run. Only its id,
/// title and source reach the desktop, never its text.
class Precedent {
  const Precedent({required this.id, required this.title, this.source});

  /// Tolerant: anything that is not a list gives none; an item that is not a mapping or
  /// has no title as text is skipped; a source that is not text is dropped.
  static List<Precedent> listFromJson(Object? v) => [
        for (final m in _maps(v))
          if (m['title'] is String && (m['title'] as String).trim().isNotEmpty)
            Precedent(
              id: _strOrNull(m['id']) ?? '',
              title: m['title'] as String,
              source: m['source'] is String ? m['source'] as String : null,
            ),
      ];

  final String id;
  final String title;

  /// "own" or "demo"; another value is shown as it is; null when the engine sent none.
  final String? source;

  bool get isDemo => source == 'demo';
}

/// The sentinel run id of `app_changed` events (ADR-013 section 5).
const appsRunId = 'apps';

/// An app's state (ADR-013 section 1): derived by the engine, never stored.
/// building | delivered | stopped
const appDelivered = 'delivered';

/// One row of `GET /apps` (ADR-013 section 5).
class AppSummary {
  const AppSummary({
    required this.appId,
    required this.title,
    required this.state,
    required this.runs,
    required this.waiting,
    required this.lastCost,
    required this.updatedAt,
    this.outstanding = const [],
    this.iconRun,
    this.createdAt,
    this.lastRunAt,
    this.target,
  });

  factory AppSummary.fromJson(Map<String, dynamic> j) => AppSummary(
        appId: '${j['app_id']}',
        title: '${j['title'] ?? ''}',
        state: '${j['state'] ?? ''}',
        runs: (j['runs'] as num?)?.toInt() ?? 0,
        waiting: (j['waiting'] as num?)?.toInt() ?? 0,
        // No cost yet (no run reported one): 0 known, unless calls had no cost.
        lastCost: Cost(_numOrNull(j['last_cost_usd']) ?? 0, (j['unknown_calls'] as num?)?.toInt() ?? 0),
        updatedAt: _time(j['updated_at']),
        outstanding: Outstanding.listFrom(j['outstanding']),
        iconRun: _iconRun(j['icon_run']),
        createdAt: DateTime.tryParse('${j['created_at'] ?? ''}'),
        lastRunAt: DateTime.tryParse('${j['last_run_at'] ?? ''}'),
        target: j['target'] is String ? j['target'] as String : null,
      );

  final String appId;

  /// From the idea or the spec: shown as plain text only.
  final String title;

  /// building | delivered | stopped
  final String state;
  final int runs;

  /// Requests queued for this app (from the phone).
  final int waiting;

  /// The last run's cost.
  final Cost lastCost;
  final DateTime updatedAt;

  /// The app's own outstanding items (M23); empty from an older engine.
  final List<Outstanding> outstanding;

  /// A run of the app with a drawn icon (M23); null when none.
  final String? iconRun;

  /// M57 V4 (the Apps table): when the app was made, when its latest run started, and the
  /// latest recorded build target; null from an older engine (or no run, no target).
  final DateTime? createdAt;
  final DateTime? lastRunAt;
  final String? target;
}

/// A run id, or null when the field is missing or not text.
String? _iconRun(Object? v) => v is String && v.isNotEmpty ? v : null;

/// Runs newest first by `created_at`; a malformed run is left out.
List<RunSummary> _runsNewestFirst(Object? v) {
  final runs = <RunSummary>[];
  for (final r in v is List ? v : const []) {
    try {
      runs.add(RunSummary.fromJson((r as Map).cast<String, dynamic>()));
    } on Object {
      // Malformed: left out.
    }
  }
  return runs..sort((a, b) => b.createdAt.compareTo(a.createdAt));
}

/// A request waiting on its app (ADR-013 section 4): from the phone, started by Start.
class WaitingRequest {
  const WaitingRequest({
    required this.requestId,
    required this.kind,
    required this.title,
    this.reportedOn,
  });

  factory WaitingRequest.fromJson(Map<String, dynamic> j) => WaitingRequest(
        requestId: '${j['request_id']}',
        kind: '${j['kind'] ?? ''}',
        title: '${j['title'] ?? ''}',
        reportedOn: _strOrNull(j['reported_on']),
      );

  /// The engine's integer id, kept as text for the URL.
  final String requestId;

  /// feature | fix
  final String kind;

  /// From a voice transcript: shown as plain text only.
  final String title;
  final String? reportedOn;
}

/// `GET /apps/{id}` (ADR-013 section 5).
class AppView {
  const AppView({
    required this.appId,
    required this.title,
    required this.state,
    this.head,
    this.deliveredRun,
    this.target,
    this.runs = const [],
    this.waiting = const [],
    this.outstanding = const [],
    this.iconRun,
    this.overview,
    this.pitch,
    this.run,
  });

  factory AppView.fromJson(Map<String, dynamic> j) => AppView(
        appId: '${j['app_id']}',
        title: '${j['title'] ?? ''}',
        state: '${j['state'] ?? ''}',
        head: _strOrNull(j['head']),
        deliveredRun: _strOrNull(j['delivered_run']),
        target: _strOrNull(j['target']),
        runs: _runsNewestFirst(j['runs']),
        waiting: [for (final w in _maps(j['waiting'])) WaitingRequest.fromJson(w)],
        outstanding: Outstanding.listFrom(j['outstanding']),
        iconRun: _iconRun(j['icon_run']),
        overview: SpecOverview.tryParse(j['overview']),
        pitch: PitchStatus.tryParse(j['pitch']),
        run: AppRun.tryParse(j['run']),
      );

  final String appId;
  final String title;
  final String state;

  /// The commit of the latest delivered run; null before the first delivery.
  final String? head;

  /// The run that delivered [head] and its recorded target.
  final String? deliveredRun;
  final String? target;
  /// Newest first by `created_at` (M23).
  final List<RunSummary> runs;
  final List<WaitingRequest> waiting;

  /// The app's own outstanding items (M23).
  final List<Outstanding> outstanding;

  /// A run of the app with a drawn icon; null when none.
  final String? iconRun;

  /// The overview of the app's latest spec that has one (ADR-025); null when none.
  final SpecOverview? overview;

  /// The app's pitch (ADR-026); null from an older engine or a malformed field.
  final PitchStatus? pitch;

  /// How the delivered app runs here (M23); null when it cannot (not delivered, no
  /// `index.html`) or from an older engine.
  final AppRun? run;

  bool get isDelivered => state == appDelivered;
}

/// A run's `source`: `{"kind": "phone", "idea_id", "title"}` or `{"kind": "typed"}`.
/// Missing (an engine before ADR-007) means typed.
class RunSource {
  const RunSource.typed()
      : kind = 'typed',
        ideaId = null,
        title = null;
  const RunSource.phone(String this.ideaId, String this.title) : kind = 'phone';

  factory RunSource.fromJson(Object? v) {
    if (v is! Map || v['kind'] != 'phone') return const RunSource.typed();
    return RunSource.phone('${v['idea_id'] ?? ''}', '${v['title'] ?? ''}');
  }

  final String kind;
  final String? ideaId;
  final String? title;

  bool get isPhone => kind == 'phone';
}

/// `GET /ideas` and `POST /ideas/poll` (ADR-007 section 4).
class IdeasStatus {
  const IdeasStatus({
    required this.enabled,
    required this.autostart,
    this.source,
    this.lastPollAt,
    this.lastError,
    this.ideas = const [],
  });

  factory IdeasStatus.fromJson(Map<String, dynamic> j) => IdeasStatus(
        enabled: j['enabled'] == true,
        autostart: j['autostart'] == true,
        source: _strOrNull(j['source']),
        lastPollAt: _timeOrNull(j['last_poll_at']),
        lastError: _strOrNull(j['last_error']),
        ideas: [
          for (final i in (j['ideas'] as List<dynamic>? ?? const [])) PhoneIdea.fromJson(_map(i)),
        ],
      );

  final bool enabled;
  final bool autostart;
  final String? source;
  final DateTime? lastPollAt;

  /// A status code and a short reason; never the token or a response body.
  final String? lastError;
  final List<PhoneIdea> ideas;

  /// Pulled ideas that have no run yet: the ones the screen offers to start.
  List<PhoneIdea> get newIdeas =>
      [for (final i in ideas) if (i.state == 'pulled' && i.runId == null) i];
}

class PhoneIdea {
  const PhoneIdea({
    required this.ideaId,
    required this.title,
    required this.state,
    this.runId,
    this.skippedReason,
    this.receivedAt,
  });

  factory PhoneIdea.fromJson(Map<String, dynamic> j) => PhoneIdea(
        ideaId: '${j['idea_id']}',
        title: '${j['title'] ?? ''}',
        state: '${j['state']}',
        runId: _strOrNull(j['run_id']),
        skippedReason: _strOrNull(j['skipped_reason']),
        receivedAt: _timeOrNull(j['received_at']),
      );

  final String ideaId;

  /// From a voice transcript: shown as plain text only.
  final String title;

  /// pulled | started | skipped
  final String state;
  final String? runId;
  final String? skippedReason;
  final DateTime? receivedAt;
}

class StageRow {
  const StageRow({
    required this.stage,
    required this.round,
    required this.attempt,
    required this.startedAt,
    this.endedAt,
    this.outcome,
    this.error,
    this.durationMs,
    required this.cost,
    this.summary,
  });

  factory StageRow.fromJson(Map<String, dynamic> j) => StageRow(
        stage: j['stage'] as String,
        round: j['round'] as int,
        attempt: j['attempt'] as int,
        startedAt: _time(j['started_at']),
        endedAt: _timeOrNull(j['ended_at']),
        outcome: j['outcome'] as String?,
        error: j['error'] as String?,
        durationMs: j['duration_ms'] as int?,
        cost: Cost(_numOrNull(j['cost_usd']), (j['unknown_calls'] as int?) ?? 0),
        summary: j['summary'] is String ? j['summary'] as String : null,
      );

  final String stage;
  final int round;
  final int attempt;
  final DateTime startedAt;
  final DateTime? endedAt;

  /// ok | failed | killed | capped; null while running.
  final String? outcome;
  final String? error;
  final int? durationMs;
  final Cost cost;

  /// What a build step did, in plain words (M29 D1); null on other stages and from an
  /// older engine. Data (rule 6): shown as plain text only.
  final String? summary;
}

class RunView {
  const RunView({
    required this.summary,
    required this.stages,
    this.waitingFor,
    this.pending,
    this.progress,
  });

  factory RunView.fromJson(Map<String, dynamic> j) => RunView(
        summary: RunSummary.fromJson(_map(j['summary'])),
        stages: [
          for (final s in (j['stages'] as List<dynamic>? ?? const []))
            StageRow.fromJson(_map(s)),
        ],
        waitingFor: j['waiting_for'] as String?,
        pending: j['pending'] == null ? null : _map(j['pending']),
        progress: CriteriaProgress.tryParse(j['progress']),
      );

  final RunSummary summary;
  final List<StageRow> stages;

  /// "spec", "result" or null.
  final String? waitingFor;
  final Map<String, dynamic>? pending;

  /// How many criteria pass (ADR-009); null before the first probe and in old runs.
  final CriteriaProgress? progress;

  SpecPending? get specPending =>
      waitingFor == 'spec' && pending != null ? SpecPending.fromJson(pending!) : null;

  ResultPending? get resultPending =>
      waitingFor == 'result' && pending != null ? ResultPending.fromJson(pending!) : null;
}

/// A rule the spec overrides (ADR-006): proposed in `spec.overrides`, applied in a
/// result's `overridden`. The principle is the rule's own, copied by the engine.
class Override {
  const Override({required this.ruleId, required this.principle, required this.why});

  factory Override.fromJson(Map<String, dynamic> j) => Override(
        ruleId: '${j['rule_id']}',
        principle: '${j['principle'] ?? ''}',
        why: '${j['why'] ?? ''}',
      );

  final String ruleId;
  final String principle;
  final String why;
}

/// A missing list (an engine before ADR-006) means none.
List<Override> _overrides(Object? v) => [
      for (final o in (v is List ? v : const <dynamic>[])) Override.fromJson(_map(o)),
    ];

List<Map<String, dynamic>> _maps(Object? v) => [
      for (final x in (v is List ? v : const <dynamic>[]))
        if (x is Map) x.cast<String, dynamic>(),
    ];

/// A check the build must pass (ADR-009): what it says, the steps to take on the page,
/// and what must then be true. Steps and expectations stay as the engine sends them;
/// `words.dart` turns them into plain text.
class Criterion {
  const Criterion({
    required this.id,
    required this.says,
    this.steps = const [],
    this.expect = const [],
  });

  factory Criterion.fromJson(Map<String, dynamic> j) => Criterion(
        id: '${j['id'] ?? ''}',
        says: '${j['says'] ?? ''}',
        steps: _maps(j['steps']),
        expect: _maps(j['expect']),
      );

  final String id;
  final String says;
  final List<Map<String, dynamic>> steps;
  final List<Map<String, dynamic>> expect;
}

/// A proposed criterion the engine refused, with its reason (ADR-009).
class DroppedCriterion {
  const DroppedCriterion({required this.says, required this.reason});

  factory DroppedCriterion.fromJson(Map<String, dynamic> j) =>
      DroppedCriterion(says: '${j['says'] ?? ''}', reason: '${j['reason'] ?? ''}');

  final String says;
  final String reason;
}

/// A missing list (an engine before ADR-009) means none.
List<Criterion> _criteria(Object? v) => [for (final m in _maps(v)) Criterion.fromJson(m)];

/// How many criteria pass (ADR-009): from `RunView.progress` and `build_progress` events.
class CriteriaProgress {
  const CriteriaProgress({required this.passed, required this.total, this.round = 0, this.step = 0});

  /// Null when [v] is not a map with whole-number `passed` and `total`.
  static CriteriaProgress? tryParse(Object? v) {
    if (v is! Map) return null;
    final passed = v['passed'], total = v['total'];
    if (passed is! int || total is! int) return null;
    final round = v['round'], step = v['step'];
    return CriteriaProgress(
      passed: passed,
      total: total,
      round: round is int ? round : 0,
      step: step is int ? step : 0,
    );
  }

  final int passed;
  final int total;
  final int round;
  final int step;
}

/// The spec approval's payload: `{"kind": "spec", "spec": ..., "questions": [...]}`.
class SpecPending {
  const SpecPending({
    required this.title,
    required this.said,
    required this.implied,
    required this.gaps,
    required this.text,
    required this.questions,
    this.overrides = const [],
    this.criteria = const [],
    this.criteriaDropped = const [],
    this.criteriaFixed = false,
    this.carriedIds = const [],
    this.layouts = const [],
    this.adjustsLeft = 0,
    this.builders = const [],
    this.builderDefault = 'native',
    this.target,
    this.targets = const [],
    this.overview,
  });

  factory SpecPending.fromJson(Map<String, dynamic> j) {
    final spec = _map(j['spec']);
    return SpecPending(
      title: (spec['title'] as String?) ?? '',
      said: _strings(spec['said']),
      implied: _strings(spec['implied']),
      gaps: _strings(spec['gaps']),
      text: (spec['text'] as String?) ?? '',
      questions: _strings(j['questions'] ?? spec['questions']).take(3).toList(),
      overrides: _overrides(spec['overrides']),
      criteria: _criteria(spec['criteria']),
      criteriaDropped: [
        for (final m in _maps(spec['criteria_dropped'])) DroppedCriterion.fromJson(m),
      ],
      criteriaFixed: spec['criteria_fixed'] == true,
      carriedIds: _strings(spec['carried_ids']),
      layouts: [for (final m in _maps(j['layouts'] ?? spec['layouts'])) WireLayout.fromJson(m)],
      adjustsLeft: _intOr(j['adjusts_left'] ?? spec['adjusts_left'], 0),
      builders: [for (final m in _maps(j['builders'])) BuilderOption.fromJson(m)],
      builderDefault: (j['builder_default'] as String?) ?? 'native',
      target: _strOrNull(j['target']),
      targets: [for (final m in _maps(j['targets'])) TargetOption.fromJson(m)],
      overview: SpecOverview.tryParse(spec['overview']),
    );
  }

  final String title;
  final List<String> said;
  final List<String> implied;
  final List<String> gaps;
  final String text;

  /// At most three.
  final List<String> questions;

  /// Rules the spec proposes to override (ADR-006); empty from an older engine.
  final List<Override> overrides;

  /// The criteria the build is checked against (ADR-009); empty from an older engine.
  final List<Criterion> criteria;

  /// Proposed criteria the engine refused, each with its reason.
  final List<DroppedCriterion> criteriaDropped;

  /// Fixed when the run was created rather than proposed; shown the same way.
  final bool criteriaFixed;

  /// The ids in [criteria] kept from the app's earlier runs (ADR-013 section 2); empty
  /// for a new idea and from an older engine.
  final List<String> carriedIds;

  /// Two or three rough layouts to pick from (ADR-014 section 3); empty when the engine
  /// made none, skipped them, or is older.
  final List<WireLayout> layouts;

  /// How many more adjusts the engine takes; 0 from an older engine.
  final int adjustsLeft;

  /// Who may build this run (ADR-017 section 2.2): the built-in builder and the outside
  /// builders, each available or not; empty from an older engine (no choice shown).
  final List<BuilderOption> builders;

  /// The builder picked when the screen opens; `native` from an older engine.
  final String builderDefault;

  /// What the spec was shaped for (ADR-019 section 2.1): `web-small` or
  /// `flutter-android`; null from an older engine.
  final String? target;

  /// Both targets, each available or not; empty from an older engine (no "Build as"
  /// section, and Approve sends no `target`).
  final List<TargetOption> targets;

  /// The shaped target's entry in [targets], or null.
  TargetOption? get shapedTarget => targets.where((t) => t.name == target).firstOrNull;

  /// The app at a glance (ADR-025): a summary and a small flow, drawn from the spec as
  /// shaped. Null when the engine made none, the reply broke the contract, or the engine
  /// is older.
  final SpecOverview? overview;
}

/// What a node in the overview's flow stands for (M22 contract).
enum OverviewKind { screen, action, data, outside }

class OverviewNode {
  const OverviewNode({required this.id, required this.label, required this.kind});
  final String id;
  final String label;
  final OverviewKind kind;
}

class OverviewEdge {
  const OverviewEdge({required this.from, required this.to, this.label = ''});
  final String from;
  final String to;

  /// Empty when the edge has none.
  final String label;
}

/// The spec's overview (ADR-025): `{"summary": ..., "flow": {"nodes": [...], "edges":
/// [...]}}`. Labels are data: shown as text, never interpreted.
class SpecOverview {
  const SpecOverview({
    required this.summary,
    required this.nodes,
    required this.edges,
    this.happyPath = const [],
  });

  /// Loose re-checks of the engine's limits; the engine checks them strictly.
  static const maxNodes = 12;
  static const maxEdges = 16;
  static const maxHappyPath = 7;

  final String summary;
  final List<OverviewNode> nodes;
  final List<OverviewEdge> edges;

  /// The main thing a user does: ids of [nodes] in order, no repeats. Empty when the
  /// payload has none.
  final List<String> happyPath;

  /// The overview in `v`, or null when it is missing, null or malformed in any way (a
  /// wrong type, an unknown kind, a duplicate id, an edge to an unknown node, too many
  /// nodes or edges, a happy path naming an unknown node, repeating one or too long).
  /// Never throws.
  static SpecOverview? tryParse(Object? v) {
    try {
      return _parse(v);
    } catch (_) {
      return null;
    }
  }

  static SpecOverview? _parse(Object? v) {
    if (v is! Map) return null;
    final summary = v['summary'];
    final flow = v['flow'];
    if (summary is! String || flow is! Map) return null;
    final rawNodes = flow['nodes'];
    final rawEdges = flow['edges'] ?? const [];
    if (rawNodes is! List || rawEdges is! List) return null;
    if (rawNodes.isEmpty || rawNodes.length > maxNodes || rawEdges.length > maxEdges) {
      return null;
    }
    final nodes = <OverviewNode>[];
    final ids = <String>{};
    for (final n in rawNodes) {
      if (n is! Map) return null;
      final id = n['id'], label = n['label'], kind = n['kind'];
      if (id is! String || id.isEmpty || label is! String || kind is! String) return null;
      final k = OverviewKind.values.where((e) => e.name == kind).firstOrNull;
      if (k == null || !ids.add(id)) return null;
      nodes.add(OverviewNode(id: id, label: label, kind: k));
    }
    final edges = <OverviewEdge>[];
    for (final e in rawEdges) {
      if (e is! Map) return null;
      final from = e['from'], to = e['to'], label = e['label'] ?? '';
      if (from is! String || to is! String || label is! String) return null;
      if (!ids.contains(from) || !ids.contains(to)) return null;
      edges.add(OverviewEdge(from: from, to: to, label: label));
    }
    final rawPath = v['happy_path'] ?? const [];
    if (rawPath is! List || rawPath.length > maxHappyPath) return null;
    final path = <String>[];
    for (final id in rawPath) {
      if (id is! String || !ids.contains(id) || path.contains(id)) return null;
      path.add(id);
    }
    return SpecOverview(summary: summary, nodes: nodes, edges: edges, happyPath: path);
  }
}

/// The phone target's name (ADR-019).
const flutterTarget = 'flutter-android';

/// One build target offered at the spec approval (ADR-019 section 2.1).
class TargetOption {
  const TargetOption({
    required this.name,
    required this.label,
    required this.available,
    this.missing = const [],
    this.warning,
  });

  factory TargetOption.fromJson(Map<String, dynamic> j) => TargetOption(
        name: '${j['name'] ?? ''}',
        label: '${j['label'] ?? j['name'] ?? ''}',
        available: j['available'] == true,
        missing: _strings(j['missing']),
        warning: _strOrNull(j['warning']),
      );

  final String name;
  final String label;

  /// False when something this target needs is missing on this computer.
  final bool available;

  /// What is missing, in the engine's fixed words, in order.
  final List<String> missing;

  /// The engine's warning text, shown as sent; null for the web target.
  final String? warning;
}

/// One builder offered at the spec approval (ADR-017 section 2.2).
class BuilderOption {
  const BuilderOption({
    required this.name,
    required this.label,
    required this.available,
    this.warning,
    this.why,
  });

  factory BuilderOption.fromJson(Map<String, dynamic> j) => BuilderOption(
        name: '${j['name'] ?? ''}',
        label: '${j['label'] ?? j['name'] ?? ''}',
        available: j['available'] == true,
        warning: j['warning'] as String?,
        why: _strOrNull(j['why']),
      );

  final String name;
  final String label;

  /// False when the engine did not find its program, or cannot use it for this spec.
  final bool available;

  /// The engine's warning text, shown as sent; null for the built-in builder.
  final String? warning;

  /// Why the engine cannot use it for this spec (the built-in builder on a phone app,
  /// ADR-019 section 2.1); null otherwise.
  final String? why;

  /// An outside builder (OpenCode, Claude Code): anything but the built-in one.
  bool get outside => name != 'native';
}

int _intOr(Object? v, int fallback) => v is num ? v.toInt() : fallback;

/// One box of a wireframe (ADR-014 section 1): a role, a label and its place on a
/// 12-column grid (`col` 1–12, `span` columns, `row` and `rows` from the top).
class WireBox {
  const WireBox({
    required this.id,
    required this.role,
    required this.label,
    required this.col,
    required this.span,
    required this.row,
    this.rows = 1,
  });

  factory WireBox.fromJson(Map<String, dynamic> j) => WireBox(
        id: '${j['id'] ?? ''}',
        role: '${j['role'] ?? ''}',
        label: '${j['label'] ?? ''}',
        col: _intOr(j['col'], 1).clamp(1, 12),
        span: _intOr(j['span'], 1).clamp(1, 12),
        row: _intOr(j['row'], 1).clamp(1, 40),
        rows: _intOr(j['rows'], 1).clamp(1, 10),
      );

  final String id;
  final String role;
  final String label;
  final int col;
  final int span;
  final int row;
  final int rows;
}

/// A rough layout offered with the spec (ADR-014 sections 1 and 3).
class WireLayout {
  const WireLayout({
    required this.name,
    required this.why,
    required this.boxes,
    this.svg = '',
    this.adjusted = false,
    this.originRank = 1,
  });

  factory WireLayout.fromJson(Map<String, dynamic> j) => WireLayout(
        name: '${j['name'] ?? ''}',
        why: '${j['why'] ?? ''}',
        boxes: [for (final m in _maps(j['boxes'])) WireBox.fromJson(m)],
        svg: '${j['svg'] ?? ''}',
        adjusted: j['adjusted'] == true,
        originRank: _intOr(j['origin_rank'], 1),
      );

  final String name;
  final String why;
  final List<WireBox> boxes;

  /// The engine's own drawing; the desktop draws from [boxes] instead.
  final String svg;

  /// Made by an adjust, not offered first.
  final bool adjusted;

  /// The rank (1–3) of the layout it was first offered as.
  final int originRank;
}

class CheckItem {
  const CheckItem(this.name, this.passed, this.detail, {this.seconds});

  factory CheckItem.fromJson(Map<String, dynamic> j) => CheckItem(
        '${j['name']}',
        j['passed'] == true,
        '${j['detail'] ?? ''}',
        seconds: j['seconds'] is num ? (j['seconds'] as num).toDouble() : null,
      );

  final String name;
  final bool passed;
  final String detail;

  /// How long the item took (a phone app's checks, ADR-019 section 7.1); null when the
  /// engine did not say.
  final double? seconds;
}

/// The fixed checks of a phone app (`check_names.FLUTTER_CHECK_NAMES`, ADR-019 section
/// 7.1).
const flutterCheckNames = {
  'pub-get',
  'flutter-analyze',
  'flutter-test',
  'flutter-build-debug',
  'emulator-run',
};

/// How many protected-file restores a `protected_restored` value stands for: a number,
/// one per list entry, or 1 for `true` (as the engine's `nodes._restores` reads it).
int _restores(Object? v) => switch (v) {
      bool b => b ? 1 : 0,
      int n => n < 0 ? 0 : n,
      List<dynamic> l => l.length,
      _ => 0,
    };

class Finding {
  const Finding({
    required this.ruleId,
    required this.what,
    required this.reason,
    this.scope,
    this.group,
    this.source,
  });

  /// Tolerant: an engine from before M3 sends no `scope`, `group` or `source`.
  factory Finding.fromJson(Map<String, dynamic> j) => Finding(
        ruleId: '${j['rule_id']}',
        what: '${j['what'] ?? ''}',
        reason: '${j['reason'] ?? ''}',
        scope: _strOrNull(j['scope']),
        group: _strOrNull(j['group']),
        source: _strOrNull(j['source']),
      );

  final String ruleId;
  final String what;
  final String reason;
  final String? scope;

  /// "taste", "house" or null (an older engine, or a rule without a scope).
  final String? group;

  /// "model" or "code"; null from an older engine.
  final String? source;

  bool get foundByCode => source == 'code';
}

/// The result approval's payload: build, checks, findings, assumptions and cost.
class ResultPending {
  const ResultPending({
    required this.buildSummary,
    required this.checksPassed,
    required this.checks,
    required this.findings,
    required this.assumptions,
    required this.cost,
    this.dropped,
    this.overridden = const [],
    this.criteria = const [],
    this.info = const [],
    this.precedents = const [],
    this.outside,
    this.target,
    this.checksRound,
    this.screenshot,
    this.feedback = const [],
    this.testsRestored = 0,
  });

  factory ResultPending.fromJson(Map<String, dynamic> j) {
    final checks = j['checks'] == null ? null : _map(j['checks']);
    final cost = _map(j['cost']);
    final build = _map(j['build']);
    final round = checks?['round'];
    // The engine's run-wide count when it sends one; else the latest build's restores
    // plus one for latest checks that restored (as `nodes.protected_changes` counts).
    final changes = j['protected_changes'];
    final restored = changes is int
        ? changes
        : _restores(build['protected_restored']) +
            (_restores(checks?['protected_restored']) > 0 ? 1 : 0);
    return ResultPending(
      target: _strOrNull(j['target']),
      checksRound: round is int ? round : null,
      screenshot: _strOrNull(checks?['screenshot']),
      feedback: _strings(checks?['feedback']),
      testsRestored: restored,
      outside: build['outside'] is Map ? OutsideBuild.fromJson(_map(build['outside'])) : null,
      buildSummary: (build['summary'] as String?) ?? '',
      checksPassed: checks?['passed'] as bool?,
      checks: [
        for (final i in (checks?['items'] as List<dynamic>? ?? const []))
          CheckItem.fromJson(_map(i)),
      ],
      findings: [
        for (final f in (j['findings'] as List<dynamic>? ?? const []))
          Finding.fromJson(_map(f)),
      ],
      assumptions: _strings(j['assumptions']),
      cost: Cost(_numOrNull(cost['known_usd']), (cost['unknown_calls'] as int?) ?? 0),
      dropped: j['dropped'] is int ? j['dropped'] as int : null,
      overridden: _overrides(j['overridden']),
      criteria: _criteria(j['criteria']),
      info: [
        for (final i in _maps(checks?['info']))
          CheckItem('${i['name']}', i['passed'] == true, '${i['detail'] ?? ''}'),
      ],
      precedents: Precedent.listFromJson(j['precedents']),
    );
  }

  final String buildSummary;

  /// Null when no checks ran.
  final bool? checksPassed;
  final List<CheckItem> checks;
  final List<Finding> findings;
  final List<String> assumptions;
  final Cost cost;

  /// How many findings the latest review round dropped for citing no approved rule
  /// (ADR-003 section 5); null from an engine before M3.
  final int? dropped;

  /// Rules this run did not apply because the approved spec overrides them (ADR-006);
  /// empty from an older engine.
  final List<Override> overridden;

  /// The run's criteria (ADR-009); empty from an older engine.
  final List<Criterion> criteria;

  /// Checks run for information only (ADR-014 section 4, `wireframe-order`): never part
  /// of [checksPassed]; empty from an older engine.
  final List<CheckItem> info;

  /// The library entries this run was built on (ADR-015 section 5); empty from an older
  /// engine.
  final List<Precedent> precedents;

  /// What an outside builder did and what the engine could not see (ADR-017 section 7);
  /// null for a build by the built-in builder.
  final OutsideBuild? outside;

  /// The run's target when the engine sends it with the result; null otherwise (see
  /// [isPhone]).
  final String? target;

  /// The round of the latest checks (`checks.round`), the screenshot route's `round`;
  /// null when no checks ran or the engine did not say.
  final int? checksRound;

  /// The latest checks' screenshot (a path in the data folder); null when there is none.
  final String? screenshot;

  /// The checks' lines for the builder (a phone app's analyzer and test lines, ADR-019
  /// section 7.1): shown only behind the Details door.
  final List<String> feedback;

  /// How many times App Factory put back the criteria tests (ADR-019 section 9.3).
  final int testsRestored;

  /// A phone app's run (ADR-019): the engine says `flutter-android`, or, from an engine
  /// that sends no target with the result, the checks are the phone app's fixed checks.
  bool get isPhone =>
      target == flutterTarget ||
      (target == null && checks.any((c) => flutterCheckNames.contains(c.name)));

  /// The screenshot route can be asked: the checks named a screenshot and their round.
  bool get hasScreenshot => screenshot != null && checksRound != null;

  /// The check item for criterion [id] (`criterion:<id>`), or null when it did not run.
  CheckItem? checkOf(String id) {
    for (final c in checks) {
      if (c.name == 'criterion:$id') return c;
    }
    return null;
  }
}

/// One event record = one SSE event (ADR-002 section 5).
class EngineEvent {
  const EngineEvent({
    required this.seq,
    required this.runId,
    required this.at,
    required this.type,
    this.stage,
    this.data = const {},
  });

  factory EngineEvent.fromJson(Map<String, dynamic> j) => EngineEvent(
        seq: j['seq'] as int,
        runId: j['run_id'] as String,
        at: _time(j['at']),
        type: j['type'] as String,
        stage: j['stage'] as String?,
        data: _map(j['data']),
      );

  final int seq;
  final String runId;
  final DateTime at;
  final String type;
  final String? stage;
  final Map<String, dynamic> data;
}

class GraphNode {
  const GraphNode(this.id, this.label, this.kind);

  factory GraphNode.fromJson(Map<String, dynamic> j) =>
      GraphNode(j['id'] as String, j['label'] as String, j['kind'] as String);

  final String id;
  final String label;

  /// stage | approval | end
  final String kind;
}

class GraphEdge {
  const GraphEdge(this.source, this.target, {this.label, this.kind = 'flow'});

  factory GraphEdge.fromJson(Map<String, dynamic> j) => GraphEdge(
        j['source'] as String,
        j['target'] as String,
        label: j['label'] as String?,
        kind: (j['kind'] as String?) ?? 'flow',
      );

  final String source;
  final String target;
  final String? label;

  /// flow | retry | stop
  final String kind;
}

/// The engine's own description of its graph (`GET /graph`).
class EngineGraph {
  const EngineGraph(this.nodes, this.edges);

  factory EngineGraph.fromJson(Map<String, dynamic> j) => EngineGraph(
        [for (final n in j['nodes'] as List<dynamic>) GraphNode.fromJson(_map(n))],
        [for (final e in j['edges'] as List<dynamic>) GraphEdge.fromJson(_map(e))],
      );

  final List<GraphNode> nodes;
  final List<GraphEdge> edges;

  /// The edges the diagram draws: retry and stop edges are left out (ADR-002 section 2).
  List<GraphEdge> get flowEdges => [for (final e in edges) if (e.kind == 'flow') e];

  String labelOf(String id) {
    for (final n in nodes) {
      if (n.id == id) return n.label;
    }
    return id.replaceAll('_', ' ');
  }
}

/// Where a rule came from: `{"from", "date", "kind", "run_id"?}` (ADR-003 section 2).
class RuleSource {
  const RuleSource({required this.from, required this.date, this.kind, this.runId});

  factory RuleSource.fromJson(Map<String, dynamic> j) => RuleSource(
        from: '${j['from'] ?? ''}',
        date: '${j['date'] ?? ''}',
        kind: _strOrNull(j['kind']),
        runId: _strOrNull(j['run_id']),
      );

  /// "demo", "run `<id>`" or "hand".
  final String from;

  /// ISO date text, `YYYY-MM-DD` (ADR-003 section 13.2).
  final String date;

  /// "recorded" or "inferred".
  final String? kind;
  final String? runId;
}

/// One of a proposed rule's nearest rules: `{"id", "principle", "status"}`.
class RuleRef {
  const RuleRef({required this.id, required this.principle, required this.status});

  factory RuleRef.fromJson(Map<String, dynamic> j) => RuleRef(
        id: '${j['id']}',
        principle: '${j['principle'] ?? ''}',
        status: '${j['status'] ?? ''}',
      );

  final String id;
  final String principle;
  final String status;
}

/// One row of a rule's status history: `{"at", "status", "decision", "by", "reason"}`.
class RuleHistoryEntry {
  const RuleHistoryEntry({
    required this.at,
    required this.status,
    required this.decision,
    required this.by,
    required this.reason,
  });

  factory RuleHistoryEntry.fromJson(Map<String, dynamic> j) => RuleHistoryEntry(
        at: '${j['at'] ?? ''}',
        status: '${j['status'] ?? ''}',
        decision: '${j['decision'] ?? ''}',
        by: '${j['by'] ?? ''}',
        reason: '${j['reason'] ?? ''}',
      );

  /// ISO timestamp text.
  final String at;
  final String status;

  /// propose | approve | edit | reject | retire | seed
  final String decision;
  final String by;
  final String reason;
}

/// A rule as `GET /rules` and `GET /rules/{id}` send it (ADR-003 sections 2, 7, 13.11).
class Rule {
  const Rule({
    required this.id,
    required this.principle,
    required this.reason,
    this.example,
    this.counterExample,
    this.appliesWhen,
    this.scope,
    this.group,
    this.checkableFrom = 'diff',
    this.check,
    this.priorityNote,
    required this.status,
    required this.source,
    this.nearest = const [],
    this.history = const [],
    this.card,
  });

  factory Rule.fromJson(Map<String, dynamic> j) {
    final example = j['example'];
    return Rule(
      id: '${j['id']}',
      principle: '${j['principle'] ?? ''}',
      reason: '${j['reason'] ?? ''}',
      example: example is Map
          ? {for (final e in example.entries) '${e.key}': '${e.value ?? ''}'}
          : example == null
              ? null
              : '$example',
      counterExample: _strOrNull(j['counter_example']),
      appliesWhen: _strOrNull(j['applies_when']),
      scope: _strOrNull(j['scope']),
      group: _strOrNull(j['group']),
      checkableFrom: _strOrNull(j['checkable_from']) ?? 'diff',
      check: _strOrNull(j['check']),
      priorityNote: _strOrNull(j['priority_note']),
      status: '${j['status'] ?? ''}',
      source: RuleSource.fromJson(_map(j['source'])),
      nearest: [
        for (final n in (j['nearest'] as List<dynamic>? ?? const [])) RuleRef.fromJson(_map(n)),
      ],
      history: [
        for (final h in (j['history'] as List<dynamic>? ?? const []))
          RuleHistoryEntry.fromJson(_map(h)),
      ],
      card: j['card'] is Map ? RuleCard.fromJson(_map(j['card'])) : null,
    );
  }

  final String id;
  final String principle;

  /// The user's own words.
  final String reason;

  /// A `Map<String, String>`, a `String` or null.
  final Object? example;
  final String? counterExample;
  final String? appliesWhen;

  /// One of the eight scopes, or null while proposed.
  final String? scope;

  /// "taste", "house" or null.
  final String? group;

  /// diff | screenshot | both | neither
  final String checkableFrom;
  final String? check;
  final String? priorityNote;

  /// proposed | approved | retired
  final String status;
  final RuleSource source;

  /// Only for proposed rules and the detail route.
  final List<RuleRef> nearest;

  /// Only from `GET /rules/{id}`.
  final List<RuleHistoryEntry> history;

  /// Where it came from and what it has done since (ADR-018 section 2.2); null from an
  /// engine before M14.
  final RuleCard? card;

  /// The example as lines for the screen: a mapping as `key: value` lines (ADR-003
  /// section 13.11), a string as itself, nothing when there is none.
  List<String> get exampleLines {
    final e = example;
    if (e is Map) return [for (final x in e.entries) '${x.key}: ${x.value}'];
    if (e is String && e.isNotEmpty) return [e];
    return const [];
  }
}

/// The scopes of ADR-003 section 2, taste group first.
const tasteScopes = ['layout', 'wording', 'flows', 'defaults', 'visual-style', 'components'];
const houseScopes = ['stack', 'known-bugs'];
const allScopes = [...tasteScopes, ...houseScopes];
const checkableFromValues = ['diff', 'screenshot', 'both', 'neither'];
const ruleStatuses = ['proposed', 'approved', 'retired'];

/// The facts of an outside builder's build (`builds[-1].outside`, ADR-017 sections 6 and
/// 7): which builder, what the engine could not see, and what it removed or killed after
/// the builder's invocations (summed over them, a cut invocation's clean-up included).
class OutsideBuild {
  const OutsideBuild({
    required this.builder,
    required this.version,
    required this.invocations,
    required this.unseen,
    this.links = 0,
    this.linksOut = 0,
    this.hardLinks = 0,
    this.special = 0,
    this.agentFiles = const [],
    this.dotEntries = const [],
    this.unlisted = 0,
    this.oddFiles = 0,
    this.overLimits = false,
    this.escaped = 0,
  });

  factory OutsideBuild.fromJson(Map<String, dynamic> j) {
    final runs = [..._maps(j['invocations']), if (j['cut'] is Map) _map(j['cut'])];
    int sum(String key) => runs.fold(0, (n, r) => n + _intOr(_map(r['removed'])[key], 0));
    return OutsideBuild(
      builder: '${j['builder'] ?? ''}',
      version: '${j['version'] ?? ''}',
      invocations: _maps(j['invocations']).length,
      unseen: _strings(j['unseen']),
      links: sum('links'),
      linksOut: sum('links_out'),
      hardLinks: sum('hard_links'),
      special: sum('special'),
      agentFiles: [for (final r in runs) ..._strings(_map(r['removed'])['agent_files'])],
      dotEntries: [for (final r in runs) ..._strings(_map(r['removed'])['dot_entries'])],
      unlisted: sum('unlisted'),
      oddFiles: runs.fold(0, (n, r) => n + _intOr(r['odd_files'], 0)),
      overLimits: runs.any((r) => r['over_limits'] == true),
      escaped: runs.fold(0, (n, r) => n + _intOr(r['escaped'], 0)),
    );
  }

  /// `opencode` or `claude-code`.
  final String builder;
  final String version;
  final int invocations;

  /// Fixed lines from the engine: what it could not see.
  final List<String> unseen;
  final int links;
  final int linksOut;
  final int hardLinks;
  final int special;
  final List<String> agentFiles;
  final List<String> dotEntries;
  final int unlisted;
  final int oddFiles;
  final bool overLimits;
  final int escaped;
}
