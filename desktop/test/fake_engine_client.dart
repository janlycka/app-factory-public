// A fake engine for widget tests: no network. Answers from fields; records calls; events
// come from a StreamController the test drives.
import 'dart:async';
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/icon_models.dart';
import 'package:app_factory_desktop/engine/mark_done_models.dart';
import 'package:app_factory_desktop/engine/models.dart';

/// The engine's graph as `GET /graph` serves it (engine/src/app_factory/graph.py),
/// including the retry and stop edges the diagram must leave out.
EngineGraph engineGraph() {
  const stages = ['intake', 'shape', 'plan', 'build', 'checks', 'review', 'learn', 'deliver'];
  return EngineGraph(const [
    GraphNode('intake', 'Intake', 'stage'),
    GraphNode('shape', 'Shape', 'stage'),
    GraphNode('approve_spec', 'Approve spec', 'approval'),
    GraphNode('plan', 'Plan', 'stage'),
    GraphNode('build', 'Build', 'stage'),
    GraphNode('checks', 'Checks', 'stage'),
    GraphNode('review', 'Review', 'stage'),
    GraphNode('approve_result', 'Approve result', 'approval'),
    GraphNode('learn', 'Learn', 'stage'),
    GraphNode('deliver', 'Deliver', 'stage'),
    GraphNode('stopped', 'Stopped', 'end'),
  ], [
    const GraphEdge('intake', 'shape'),
    const GraphEdge('shape', 'approve_spec'),
    const GraphEdge('approve_spec', 'plan', label: 'approve'),
    const GraphEdge('approve_spec', 'stopped', label: 'reject'),
    const GraphEdge('plan', 'build'),
    const GraphEdge('build', 'checks'),
    const GraphEdge('checks', 'review'),
    const GraphEdge('review', 'build', label: 'fix round'),
    const GraphEdge('review', 'approve_result'),
    const GraphEdge('approve_result', 'deliver', label: 'accept'),
    const GraphEdge('approve_result', 'learn', label: 'correct'),
    const GraphEdge('learn', 'deliver'),
    for (final s in stages) GraphEdge(s, s, label: 'retry', kind: 'retry'),
    for (final s in stages) GraphEdge(s, 'stopped', label: 'cap', kind: 'stop'),
  ]);
}

/// The engine's real graph today (engine/src/app_factory/graph.py `GRAPH_NODES` and
/// `GRAPH_EDGES`, M18): fourteen nodes with `layouts`, `criteria_tests` and `icon`, the
/// flow edges as `_FLOW` lists them, and every stage's retry and stop edge.
EngineGraph realGraph() {
  const stages = [
    'intake', 'shape', 'layouts', 'plan', 'criteria_tests', 'build', 'checks', 'icon',
    'review', 'learn', 'deliver',
  ];
  return EngineGraph(const [
    GraphNode('intake', 'Intake', 'stage'),
    GraphNode('shape', 'Shape', 'stage'),
    GraphNode('layouts', 'Layouts', 'stage'),
    GraphNode('approve_spec', 'Approve spec', 'approval'),
    GraphNode('plan', 'Plan', 'stage'),
    GraphNode('criteria_tests', 'Tests', 'stage'),
    GraphNode('build', 'Build', 'stage'),
    GraphNode('checks', 'Checks', 'stage'),
    GraphNode('icon', 'Icon', 'stage'),
    GraphNode('review', 'Review', 'stage'),
    GraphNode('approve_result', 'Approve result', 'approval'),
    GraphNode('learn', 'Learn', 'stage'),
    GraphNode('deliver', 'Deliver', 'stage'),
    GraphNode('stopped', 'Stopped', 'end'),
  ], [
    const GraphEdge('intake', 'shape'),
    const GraphEdge('shape', 'layouts'),
    const GraphEdge('layouts', 'approve_spec'),
    const GraphEdge('approve_spec', 'plan', label: 'approve'),
    const GraphEdge('approve_spec', 'layouts', label: 'adjust'),
    const GraphEdge('approve_spec', 'stopped', label: 'reject'),
    const GraphEdge('plan', 'criteria_tests', label: 'phone app'),
    const GraphEdge('plan', 'build'),
    const GraphEdge('criteria_tests', 'build'),
    const GraphEdge('build', 'checks'),
    const GraphEdge('checks', 'icon', label: 'phone app'),
    const GraphEdge('checks', 'review'),
    const GraphEdge('icon', 'review'),
    const GraphEdge('review', 'build', label: 'fix round'),
    const GraphEdge('review', 'approve_result'),
    const GraphEdge('approve_result', 'deliver', label: 'accept'),
    const GraphEdge('approve_result', 'learn', label: 'correct'),
    const GraphEdge('learn', 'deliver'),
    for (final s in stages) GraphEdge(s, s, label: 'retry', kind: 'retry'),
    for (final s in stages) GraphEdge(s, 'stopped', label: 'cap', kind: 'stop'),
  ]);
}

RunSummary summary(String id,
        {String status = 'running',
        String? stage,
        double cost = 0,
        int unknown = 0,
        String? stopReason,
        RunSource source = const RunSource.typed(),
        String? appId,
        String kind = 'new',
        String? request,
        String? idea,
        DateTime? createdAt}) =>
    RunSummary(
      runId: id,
      createdAt: createdAt ?? DateTime.utc(2026, 12, 4, 20),
      updatedAt: (createdAt ?? DateTime.utc(2026, 12, 4, 20)).add(const Duration(minutes: 1)),
      status: status,
      stopReason: stopReason,
      currentStage: stage,
      cost: Cost(cost, unknown),
      source: source,
      appId: appId,
      kind: kind,
      request: request,
      idea: idea,
    );

/// A row of `GET /apps`.
AppSummary appSummary(String id,
        {String title = 'Todo',
        String state = 'delivered',
        int runs = 1,
        int waiting = 0,
        double? cost = 0.12,
        int unknown = 0,
        DateTime? updatedAt,
        List<Outstanding> outstanding = const [],
        String? iconRun,
        DateTime? createdAt,
        DateTime? lastRunAt,
        String? target}) =>
    AppSummary(
      appId: id,
      title: title,
      state: state,
      runs: runs,
      waiting: waiting,
      lastCost: Cost(cost, unknown),
      updatedAt: updatedAt ?? DateTime.utc(2026, 12, 5, 10),
      outstanding: outstanding,
      iconRun: iconRun,
      createdAt: createdAt,
      lastRunAt: lastRunAt,
      target: target,
    );

/// `GET /apps/{id}`: runs given oldest first are fine; the page sorts them.
AppView appView(String id,
        {String title = 'Todo',
        String state = 'delivered',
        String? head = '0123456789abcdef',
        List<RunSummary>? runs,
        List<WaitingRequest> waiting = const [],
        List<Outstanding> outstanding = const [],
        String? target,
        String? deliveredRun,
        String? iconRun,
        SpecOverview? overview,
        PitchStatus? pitch,
        AppRun? run}) =>
    AppView(
      appId: id,
      title: title,
      state: state,
      head: head,
      runs: runs ??
          [summary('r-first', status: 'delivered', appId: id, idea: 'a todo app', cost: 0.1)],
      waiting: waiting,
      outstanding: outstanding,
      target: target,
      deliveredRun: deliveredRun,
      iconRun: iconRun,
      overview: overview,
      pitch: pitch,
      run: run,
    );

/// An outstanding item (M23 contract) with the engine's fixed title for its kind.
Outstanding item(String kind,
        {String? id,
        String detail = 'Speedometer',
        String? appId = 'a-1',
        String? runId,
        String? ruleId,
        String? requestId,
        DateTime? since}) =>
    Outstanding(
      id: id ?? '$kind:${runId ?? ruleId ?? requestId ?? appId ?? detail}',
      kind: kind,
      title: outstandingTitles[kind] ?? kind,
      detail: detail,
      appId: appId,
      runId: runId,
      ruleId: ruleId,
      requestId: requestId,
      since: since ?? DateTime.utc(2026, 12, 11, 12),
    );

class FollowUpCall {
  FollowUpCall(this.appId, this.request, this.kind);
  final String appId;
  final String request;
  final String kind;
}

class AnswerCall {
  AnswerCall(this.runId, this.kind, this.answer);
  final String runId;
  final String kind;
  final Map<String, dynamic> answer;
}

class FakeEngineClient implements EngineClient {
  FakeEngineClient({
    EngineGraph? graph,
    this.runList = const [],
    Map<String, RunView>? views,
    this.mode = 'scripted',
  })  : graphValue = graph ?? engineGraph(),
        views = views ?? {};

  final EngineGraph graphValue;
  List<RunSummary> runList;
  final Map<String, RunView> views;
  String mode;

  final StreamController<EngineEvent> eventsController = StreamController.broadcast();
  final List<String> started = [];
  final List<AnswerCall> answers = [];
  final List<String> eventsRequests = [];

  /// When set, `start` throws it (after recording the idea).
  Exception? startError;

  /// When set, `answer` throws it.
  Exception? answerError;

  /// `GET /info` calls, to see the banner re-read it.
  int infoCalls = 0;

  SetupStatus? setupValue;
  int setupCalls = 0;

  @override
  Future<SetupStatus?> setup() async {
    setupCalls++;
    return setupValue;
  }

  /// An engine from before ADR-004: `/info` without `server` and `local`.
  bool oldInfo = false;

  @override
  Future<EngineInfo> info() async {
    infoCalls++;
    if (oldInfo) return EngineInfo(mode: mode, version: '0.1.0');
    final m = modelSettingsValue;
    return EngineInfo(
      mode: mode,
      version: '0.1.0',
      server: mode == 'scripted' ? 'scripted' : m.server,
      local: mode != 'scripted' && m.local,
    );
  }

  /// The model server settings as `.env` gives them, and as they are now.
  ModelSettings envModelSettings = openRouterSettings();
  late ModelSettings modelSettingsValue = envModelSettings;

  /// Whether `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` are set in `.env` (ADR-008).
  bool anthropicKey = true;
  bool openaiKey = true;

  /// "GET", "PUT", "DELETE", "TEST", in order.
  final List<String> settingsCalls = [];
  final List<Map<String, String>> savedSettings = [];

  /// When set, `saveModelSettings` / `testModelConnection` throw it.
  Exception? saveError;
  Exception? testError;

  /// When set, `modelSettings` throws it (a bad settings file or bad `.env` values);
  /// `resetModelSettings` clears it, as removing the settings file does, unless
  /// `resetError` is set, which it then throws (the `.env` values are bad too).
  Exception? loadError;
  Exception? resetError;
  ConnectionTest testResult =
      const ConnectionTest(ok: true, modelId: 'qwen3:8b', durationMs: 1234, error: null);

  ModelSettings _withMode(ModelSettings m) => ModelSettings(
        mode: mode,
        server: m.server,
        baseUrl: m.baseUrl,
        builderModel: m.builderModel,
        lightModel: m.lightModel,
        local: m.local,
        keyPresent: m.keyPresent,
        source: m.source,
        localSetBy: m.localSetBy,
      );

  @override
  Future<ModelSettings> modelSettings() async {
    settingsCalls.add('GET');
    if (loadError != null) throw loadError!;
    return _withMode(modelSettingsValue);
  }

  @override
  Future<ModelSettings> saveModelSettings({
    required String server,
    required String baseUrl,
    required String builderModel,
    required String lightModel,
  }) async {
    settingsCalls.add('PUT');
    savedSettings.add({
      'server': server,
      'base_url': baseUrl,
      'builder_model': builderModel,
      'light_model': lightModel,
    });
    if (saveError != null) throw saveError!;
    final host = Uri.tryParse(baseUrl)?.host ?? '';
    modelSettingsValue = ModelSettings(
      mode: mode,
      server: server,
      baseUrl: baseUrl,
      builderModel: builderModel,
      lightModel: lightModel,
      local: server == 'custom' &&
          (host == 'localhost' || host.startsWith('127.') || host.startsWith('192.168.') || host.startsWith('10.')),
      keyPresent: switch (server) {
        'openrouter' => envModelSettings.keyPresent,
        'anthropic' => anthropicKey,
        'openai' => openaiKey,
        _ => false,
      },
      source: 'settings',
    );
    return _withMode(modelSettingsValue);
  }

  @override
  Future<ModelSettings> resetModelSettings() async {
    settingsCalls.add('DELETE');
    if (resetError != null) throw resetError!;
    loadError = null;
    modelSettingsValue = envModelSettings;
    return _withMode(modelSettingsValue);
  }

  @override
  Future<ConnectionTest> testModelConnection() async {
    settingsCalls.add('TEST');
    if (mode == 'scripted') throw const EngineRefused(409, 'scripted mode');
    if (testError != null) throw testError!;
    return testResult;
  }

  @override
  Future<EngineGraph> graph() async => graphValue;

  @override
  Future<List<RunSummary>> runs() async => runList;

  @override
  Future<RunView> run(String runId) async {
    final v = views[runId];
    if (v == null) throw const EngineRefused(404, 'run not found');
    return v;
  }

  @override
  Future<String> start(String idea) async {
    started.add(idea);
    if (startError != null) throw startError!;
    final id = 'r-new-${started.length}';
    views[id] = RunView(summary: summary(id, stage: 'intake', idea: idea), stages: const []);
    runList = [summary(id, stage: 'intake', idea: idea), ...runList];
    final appId = 'a-new-${started.length}';
    final title = idea.length > 60 ? idea.substring(0, 60) : idea;
    appList = [appSummary(appId, title: title, state: 'building', cost: 0), ...appList];
    appViews[appId] = AppView(
        appId: appId,
        title: title,
        state: 'building',
        runs: [summary(id, stage: 'intake', appId: appId, idea: idea)]);
    return id;
  }

  /// Apps (ADR-013). `startFollowUp` and `startRequest` record their calls and create a
  /// run, unless their error is set, which they then throw.
  List<AppSummary> appList = [];
  final Map<String, AppView> appViews = {};
  int appsCalls = 0;
  final List<String> appCalls = [];
  Exception? appsError;
  final List<FollowUpCall> followUps = [];
  Exception? followUpError;
  final List<(String, String)> startedRequests = [];
  Exception? startRequestError;

  @override
  Future<List<AppSummary>> apps() async {
    appsCalls++;
    if (appsError != null) throw appsError!;
    return appList;
  }

  @override
  Future<AppView> app(String appId) async {
    appCalls.add(appId);
    final v = appViews[appId];
    if (v == null) throw const EngineRefused(404, 'app not found');
    return v;
  }

  String _newRun(String appId, String id, String kind, String request) {
    views[id] = RunView(summary: summary(id, stage: 'intake', appId: appId, kind: kind), stages: const []);
    runList = [summary(id, stage: 'intake', appId: appId, kind: kind), ...runList];
    final v = appViews[appId];
    if (v != null) {
      appViews[appId] = AppView(
        appId: v.appId,
        title: v.title,
        state: 'building',
        head: v.head,
        deliveredRun: v.deliveredRun,
        target: v.target,
        runs: [
          summary(id, stage: 'intake', appId: appId, kind: kind, request: request,
              createdAt: DateTime.utc(2026, 12, 6)),
          ...v.runs,
        ],
        waiting: v.waiting,
        outstanding: v.outstanding,
        iconRun: v.iconRun,
        overview: v.overview,
        pitch: v.pitch,
      );
    }
    return id;
  }

  @override
  Future<String> startFollowUp(String appId, String request, String kind) async {
    followUps.add(FollowUpCall(appId, request, kind));
    if (followUpError != null) throw followUpError!;
    return _newRun(appId, 'r-follow-${followUps.length}', kind, request);
  }

  @override
  Future<String> startRequest(String appId, String requestId) async {
    startedRequests.add((appId, requestId));
    if (startRequestError != null) throw startRequestError!;
    final v = appViews[appId];
    final w = v?.waiting.where((w) => w.requestId == requestId).firstOrNull;
    if (v == null || w == null) throw const EngineRefused(404, 'request not found');
    appViews[appId] = AppView(
        appId: v.appId,
        title: v.title,
        state: v.state,
        head: v.head,
        deliveredRun: v.deliveredRun,
        target: v.target,
        runs: v.runs,
        waiting: [for (final x in v.waiting) if (x.requestId != requestId) x]);
    return _newRun(appId, 'r-req-${startedRequests.length}', w.kind, w.title);
  }

  @override
  Future<void> answer(String runId, String kind, Map<String, dynamic> answer) async {
    answers.add(AnswerCall(runId, kind, answer));
    if (answerError != null) throw answerError!;
  }

  /// `recheck` (review F3): returns [recheckView], else the run's view; [recheckError] is
  /// thrown instead. Each call is noted in [rechecks].
  RunView? recheckView;
  Exception? recheckError;
  final List<String> rechecks = [];

  @override
  Future<RunView> recheck(String runId) async {
    rechecks.add(runId);
    if (recheckError != null) throw recheckError!;
    final v = recheckView ?? views[runId];
    if (v == null) throw const EngineRefused(404, 'run not found');
    return v;
  }

  @override
  Stream<EngineEvent> events({int after = 0, String? runId}) {
    eventsRequests.add('after=$after run_id=$runId');
    return eventsController.stream;
  }

  /// The rulebook. `decideRule` changes a rule's status here, as the engine would.
  List<Rule> ruleList = [];
  final List<DecisionCall> decisions = [];
  final List<String?> rulesRequests = [];

  /// When set, `decideRule` throws it (and changes nothing).
  Exception? decideError;

  /// M37 B3: what `createRule` was sent, and an error it throws instead (nothing added).
  final List<Map<String, Object?>> createdRules = [];
  Exception? createRuleError;

  @override
  Future<Rule> createRule({
    required String principle,
    required String reason,
    required String scope,
    String? appliesWhen,
    String? example,
    String? group,
    String? checkableFrom,
  }) async {
    createdRules.add({
      'principle': principle,
      'reason': reason,
      'scope': scope,
      'applies_when': appliesWhen,
      'example': example,
      'group': group,
      'checkable_from': checkableFrom,
    });
    if (createRuleError != null) throw createRuleError!;
    final n = ruleList.where((r) => r.id.startsWith('hand-')).length + 1;
    final rule = makeRule('hand-${n.toString().padLeft(3, '0')}',
        principle: principle,
        reason: reason,
        example: example,
        appliesWhen: appliesWhen,
        scope: scope,
        from: 'hand');
    ruleList = [...ruleList, rule];
    return rule;
  }

  @override
  Future<SearchResult> searchApps(String q) async {
    searchAppsRequests.add(q);
    return searchAppsResult ?? SearchResult.empty;
  }

  @override
  Future<SearchResult> searchRules(String q, {String? status}) async {
    searchRulesRequests.add((q, status));
    return searchRulesResult ?? SearchResult.empty;
  }

  /// M26: what [searchApps] and [searchRules] answer (null: empty) and what they were asked.
  SearchResult? searchAppsResult;
  SearchResult? searchRulesResult;
  final List<String> searchAppsRequests = [];
  final List<(String, String?)> searchRulesRequests = [];

  @override
  Future<List<Rule>> rules({String? status}) async {
    rulesRequests.add(status);
    return [for (final r in ruleList) if (status == null || r.status == status) r];
  }

  @override
  Future<Rule> rule(String ruleId) async {
    for (final r in ruleList) {
      if (r.id == ruleId) return r;
    }
    throw const EngineRefused(404, 'rule not found');
  }

  @override
  Future<Rule> decideRule(String ruleId, String decision,
      {String? reason, Map<String, Object?>? fields}) async {
    decisions.add(DecisionCall(ruleId, decision, reason, fields));
    if (decideError != null) throw decideError!;
    final i = ruleList.indexWhere((r) => r.id == ruleId);
    if (i < 0) throw const EngineRefused(404, 'rule not found');
    final old = ruleList[i];
    final status = decision == 'approve' || decision == 'edit' ? 'approved' : 'retired';
    final now = '2026-12-05T10:00:00Z';
    final changed = makeRule(old.id,
        principle: '${fields?['principle'] ?? old.principle}',
        reason: old.reason,
        example: old.example,
        appliesWhen: (fields?['applies_when'] as String?) ?? old.appliesWhen,
        scope: (fields?['scope'] as String?) ?? old.scope,
        status: status,
        from: old.source.from,
        history: [
          for (final h in old.history)
            {'at': h.at, 'status': h.status, 'decision': h.decision, 'by': h.by, 'reason': h.reason},
          {'at': now, 'status': status, 'decision': decision, 'by': 'api', 'reason': reason ?? 'approved'},
        ]);
    final kept = withCard(changed, old.card); // a decision does not change the card
    ruleList = [...ruleList]..[i] = kept;
    return kept;
  }

  /// Ideas from the phone (ADR-007). Null: an engine without `/ideas` (404).
  IdeasStatus? ideasValue;
  int ideasCalls = 0;
  int pollCalls = 0;
  final List<String> startedIdeas = [];

  /// When set, `pollIdeas` / `startIdea` throw it.
  Exception? pollError;
  Exception? startIdeaError;

  @override
  Future<IdeasStatus?> ideas() async {
    ideasCalls++;
    return ideasValue;
  }

  @override
  Future<IdeasStatus> pollIdeas() async {
    pollCalls++;
    if (pollError != null) throw pollError!;
    final v = ideasValue;
    if (v == null) throw const EngineRefused(404, 'Not Found');
    return v;
  }

  @override
  Future<String> startIdea(String ideaId) async {
    startedIdeas.add(ideaId);
    if (startIdeaError != null) throw startIdeaError!;
    final v = ideasValue!;
    final i = v.ideas.indexWhere((x) => x.ideaId == ideaId);
    if (i < 0) throw const EngineRefused(404, 'idea not found');
    final idea = v.ideas[i];
    final runId = 'r-phone-${startedIdeas.length}';
    ideasValue = ideasStatus(
      enabled: v.enabled,
      autostart: v.autostart,
      lastPollAt: v.lastPollAt,
      lastError: v.lastError,
      ideas: [...v.ideas]
        ..[i] = phoneIdea(idea.ideaId, idea.title, state: 'started', runId: runId),
    );
    runList = [summary(runId, stage: 'intake', source: RunSource.phone(idea.ideaId, idea.title)), ...runList];
    return runId;
  }

  /// Traces by run id (ADR-018 section 1.3). A run without one answers 404 "run not
  /// found" unless it has a view, which then gets an empty trace. [traceMissing]: an
  /// engine without the route (null). [traceError]: thrown instead.
  final Map<String, RunTrace> traces = {};
  bool traceMissing = false;
  Exception? traceError;
  final List<String> traceCalls = [];

  @override
  Future<RunTrace?> trace(String runId) async {
    traceCalls.add(runId);
    if (traceError != null) throw traceError!;
    if (traceMissing) return null;
    final t = traces[runId];
    if (t != null) return t;
    if (views.containsKey(runId)) return runTrace(runId, const []);
    throw const EngineRefused(404, 'run not found');
  }

  /// The model per stage (ADR-018 section 3.4). Null: an engine without the route.
  /// `putStageModels` checks the keys and tiers as the engine does (422 naming them),
  /// records the call, and stores the tiers with source "settings".
  StageModels? stageModelsValue = stageModelsOf();
  Exception? stageModelsError;
  Exception? putStageModelsError;
  final List<Map<String, String>> savedStages = [];

  /// "GET", "PUT", in order (apart from [settingsCalls], the model server's).
  final List<String> stageCalls = [];

  @override
  Future<StageModels?> stageModels() async {
    stageCalls.add('GET');
    if (stageModelsError != null) throw stageModelsError!;
    return stageModelsValue;
  }

  @override
  Future<StageModels> putStageModels(Map<String, String> tiers) async {
    stageCalls.add('PUT');
    savedStages.add(Map.of(tiers));
    if (putStageModelsError != null) throw putStageModelsError!;
    final current = stageModelsValue;
    if (current == null) throw const EngineRefused(404, 'Not Found');
    final bad = [
      for (final k in tiers.keys) if (!stageNames.contains(k) || !tierNames.contains(tiers[k])) k,
      for (final k in stageNames) if (!tiers.containsKey(k)) k,
    ];
    if (bad.isNotEmpty) throw EngineRefused(422, 'invalid settings', bad);
    final saved = StageModels(stages: Map.of(tiers), models: current.models, source: 'settings');
    stageModelsValue = saved;
    return saved;
  }

  /// The trust number (ADR-018 section 4.3). Null: an engine without the route.
  TrustView? trustValue = const TrustView(minRuns: 5, kinds: []);
  Exception? trustError;
  int trustCalls = 0;

  @override
  Future<TrustView?> trust() async {
    trustCalls++;
    if (trustError != null) throw trustError!;
    return trustValue;
  }

  /// Screenshots by `"<run id>/<round>"` (ADR-019 section 12); a missing one is null, as
  /// the engine's 404. [screenshotError]: thrown instead. Each call is noted.
  final Map<String, Uint8List> screenshots = {};
  Exception? screenshotError;
  final List<(String, int)> screenshotCalls = [];

  @override
  Future<Uint8List?> screenshot(String runId, int round) async {
    screenshotCalls.add((runId, round));
    if (screenshotError != null) throw screenshotError!;
    return screenshots['$runId/$round'];
  }

  /// `GET /devices` (ADR-021 section 1); null: an engine without the route.
  DeviceList? devicesValue = const DeviceList(devices: [], adb: true);
  int devicesCalls = 0;

  @override
  Future<DeviceList?> devices() async {
    devicesCalls++;
    return devicesValue;
  }

  /// Each `connectDevice` call as `host:port`; the answer is [connectResult].
  final List<String> connectCalls = [];
  ConnectResult connectResult = const ConnectResult(ok: true);

  @override
  Future<ConnectResult> connectDevice(String host, int port) async {
    connectCalls.add('$host:$port');
    return connectResult;
  }

  /// Each `install` call as `(run, device, replace)`. [installResults] answer in order
  /// (the last one again when they run out); [installGate], when set, holds the answer
  /// until it completes (the progress line).
  final List<(String, String, bool)> installCalls = [];
  List<InstallResult> installResults = [const InstallResult(status: 'installed')];
  Completer<void>? installGate;

  @override
  Future<InstallResult> install(String runId, String device, {bool replace = false}) async {
    installCalls.add((runId, device, replace));
    final gate = installGate;
    if (gate != null) await gate.future;
    final n = installCalls.length - 1;
    return installResults[n < installResults.length ? n : installResults.length - 1];
  }

  /// Icons by run id (ADR-021 section 4); a missing one is null, as the engine's 404.
  final Map<String, Uint8List> icons = {};
  final List<String> iconCalls = [];

  @override
  Future<Uint8List?> icon(String runId) async {
    iconCalls.add(runId);
    return icons[runId];
  }

  /// `GET /settings/icon-models`; null: an engine without the route.
  IconModels? iconModelsValue = const IconModels(models: []);
  int iconModelsCalls = 0;

  @override
  Future<IconModels?> iconModels() async {
    iconModelsCalls++;
    return iconModelsValue;
  }

  /// Each `putIconModel` call; the answer is [iconModelsValue] with the new choice, or
  /// [putIconModelError] thrown.
  final List<String> putIconModelCalls = [];
  Exception? putIconModelError;

  @override
  Future<IconModels> putIconModel(String model) async {
    putIconModelCalls.add(model);
    if (putIconModelError != null) throw putIconModelError!;
    final now = iconModelsValue ?? const IconModels(models: []);
    iconModelsValue = IconModels(
      models: now.models,
      model: model.isEmpty ? now.defaultModel : model,
      defaultModel: now.defaultModel,
      fromSettings: model.isNotEmpty,
    );
    return iconModelsValue!;
  }

  /// Each `redrawIcon` call as `(run, model)`; the answer is [redrawResult] (and
  /// [redrawBytes] becomes the run's icon), or [redrawError] thrown. [redrawGate], when
  /// set, holds the answer until it completes.
  final List<(String, String?)> redrawCalls = [];
  IconInfo redrawResult = const IconInfo(drawn: true, model: 'openai/gpt-image-2');
  Uint8List? redrawBytes;
  Exception? redrawError;
  Completer<void>? redrawGate;

  @override
  Future<IconInfo> redrawIcon(String runId, {String? model}) async {
    redrawCalls.add((runId, model));
    final gate = redrawGate;
    if (gate != null) await gate.future;
    if (redrawError != null) throw redrawError!;
    if (redrawBytes != null) icons[runId] = redrawBytes!;
    return redrawResult;
  }

  /// M23 (ADR-026): what is outstanding, the usage metrics, the run's resume and the
  /// pitch routes. Each records its calls; an error field set is thrown.
  List<Outstanding> outstandingList = [];
  int outstandingCalls = 0;
  Exception? outstandingError;
  Completer<void>? outstandingGate;

  @override
  Future<List<Outstanding>> outstanding() async {
    outstandingCalls++;
    final gate = outstandingGate;
    if (gate != null) await gate.future;
    if (outstandingError != null) throw outstandingError!;
    return outstandingList;
  }

  Metrics? metricsValue;
  int metricsCalls = 0;

  @override
  Future<Metrics?> metrics() async {
    metricsCalls++;
    return metricsValue;
  }

  /// M34 D5: `GET /board`. Null is the engine's 404; an error set is thrown.
  BoardView? boardValue;
  Exception? boardError;
  int boardCalls = 0;

  @override
  Future<BoardView?> board() async {
    boardCalls++;
    if (boardError != null) throw boardError!;
    return boardValue;
  }

  final List<String> resumed = [];
  Exception? resumeError;

  @override
  Future<void> resume(String runId, {bool raiseCap = false, String? cap, int? stageRows}) async {
    resumed.add(runId);
    if (raiseCap) {
      raisedCaps.add(runId);
      raiseConfirms.add((cap: cap, stageRows: stageRows));
    }
    if (resumeError != null) throw resumeError!;
  }

  /// M60: the runs resumed with the cap that stopped them raised.
  final List<String> raisedCaps = [];

  /// M60 review F5: what each raise confirmed: the cap and the stop's stage count.
  final List<({String? cap, int? stageRows})> raiseConfirms = [];

  /// M60: the runs discarded, in order; [discard] also drops the run from [runList] and
  /// marks its view `discarded`, as the engine does.
  final List<String> discarded = [];

  @override
  Future<RunView> discard(String runId) async {
    discarded.add(runId);
    final listed = [for (final r in runList) if (r.runId == runId) r];
    runList = [for (final r in runList) if (r.runId != runId) r];
    final v = views[runId] ?? (listed.isEmpty ? null : RunView(summary: listed.first, stages: const []));
    if (v == null) throw const EngineRefused(404, 'run not found');
    final s = v.summary;
    return views[runId] = RunView(
      summary: RunSummary(
        runId: s.runId,
        createdAt: s.createdAt,
        updatedAt: s.updatedAt,
        status: 'discarded',
        stopReason: s.stopReason,
        currentStage: s.currentStage,
        cost: s.cost,
        source: s.source,
        appId: s.appId,
        kind: s.kind,
        request: s.request,
        idea: s.idea,
      ),
      stages: v.stages,
      progress: v.progress,
    );
  }

  final Map<String, PitchStatus> pitches = {};
  final List<String> pitchStarts = [];
  final List<String> pitchOpened = [];
  Exception? pitchStartError;
  Uint8List? pitchPdfBytes;
  final Map<int, Uint8List> pitchPages = {};

  @override
  Future<PitchStatus> appPitch(String appId) async =>
      pitches[appId] ?? const PitchStatus(state: 'none');

  @override
  Future<void> startPitch(String appId) async {
    pitchStarts.add(appId);
    if (pitchStartError != null) throw pitchStartError!;
    pitches[appId] = const PitchStatus(state: 'drawing');
  }

  @override
  Future<Uint8List?> pitchPdf(String appId) async => pitchPdfBytes;

  @override
  Future<Uint8List?> pitchPage(String appId, int page) async => pitchPages[page];

  @override
  Future<void> markPitchOpened(String appId) async => pitchOpened.add(appId);

  /// M56 (ADR-033): the question per run (absent: an engine without the route, null), each
  /// answer as `(run, approve)`; [markDoneAnswer] answers them (default: done or declined),
  /// [markDoneError] is thrown instead when set.
  final Map<String, MarkDoneStatus> markDoneStatus = {};
  final List<(String, bool)> markDoneCalls = [];
  MarkDoneStatus Function(String runId, bool approve)? markDoneAnswer;
  Exception? markDoneError;

  /// Thrown by [markDone] when set (the status could not be loaded).
  Exception? markDoneLoadError;

  @override
  Future<MarkDoneStatus?> markDone(String runId) async {
    if (markDoneLoadError != null) throw markDoneLoadError!;
    return markDoneStatus[runId];
  }

  @override
  Future<MarkDoneStatus> answerMarkDone(String runId, {required bool approve}) async {
    markDoneCalls.add((runId, approve));
    if (markDoneError != null) throw markDoneError!;
    final before = markDoneStatus[runId];
    final after = markDoneAnswer?.call(runId, approve) ??
        MarkDoneStatus(
          state: approve ? 'done' : 'declined',
          ideaId: before?.ideaId,
          repo: before?.repo,
          commit: approve ? 'c' * 40 : null,
        );
    markDoneStatus[runId] = after;
    return after;
  }

  @override
  void close() {}
}

/// A model call of a trace (ADR-018 section 1.3's first sample, by default).
TraceItem traceModel({
  DateTime? start,
  String stage = 'build',
  int round = 0,
  int attempt = 0,
  String what = 'builder:r0',
  String model = 'claude-sonnet',
  String server = 'custom',
  int? inputTokens = 5120,
  int? outputTokens = 812,
  int durationMs = 4210,
  double? costUsd,
  String costStatus = 'unknown',
  String outcome = 'ok',
  String? error,
}) =>
    TraceItem(
      kind: 'model',
      start: start ?? DateTime.utc(2026, 12, 7, 1, 2, 3, 4),
      stage: stage,
      round: round,
      attempt: attempt,
      what: what,
      model: model,
      server: server,
      inputTokens: inputTokens,
      outputTokens: outputTokens,
      durationMs: durationMs,
      costUsd: costUsd,
      costStatus: costStatus,
      outcome: outcome,
      error: error,
    );

/// A tool call of a trace (ADR-018 section 1.3's second sample, by default).
TraceItem traceTool({
  DateTime? start,
  String stage = 'build',
  String what = 'write_file',
  int durationMs = 12,
  String outcome = 'ok',
}) =>
    TraceItem(
      kind: 'tool',
      start: start ?? DateTime.utc(2026, 12, 7, 1, 2, 7, 300),
      stage: stage,
      what: what,
      durationMs: durationMs,
      costStatus: 'none',
      outcome: outcome,
    );

/// A trace with totals counted from [items] (known costs summed, unknown ones counted).
RunTrace runTrace(String runId, List<TraceItem> items, {int truncated = 0}) {
  final models = items.where((i) => !i.isTool).toList();
  var known = 0.0;
  var unknown = 0;
  for (final m in models) {
    if (m.costUsd == null) {
      unknown++;
    } else {
      known += m.costUsd!;
    }
  }
  return RunTrace(
    runId: runId,
    items: items,
    totals: TraceTotals(
      modelCalls: models.length,
      toolCalls: items.length - models.length,
      inputTokens: models.fold(0, (s, m) => s + (m.inputTokens ?? 0)),
      outputTokens: models.fold(0, (s, m) => s + (m.outputTokens ?? 0)),
      tokensMissing: models.where((m) => m.inputTokens == null || m.outputTokens == null).length,
      cost: Cost(known, unknown),
    ),
    truncated: truncated,
  );
}

/// `GET /settings/stages` as a scripted engine answers it (ADR-018 section 3.4).
StageModels stageModelsOf({
  Map<String, String>? stages,
  String light = 'scripted-light',
  String builder = 'scripted-builder',
  String source = 'default',
}) =>
    StageModels(
      stages: stages ?? {for (final s in stageNames) s: 'balanced'},
      models: {
        for (final s in stageNames)
          s: {'cheap': light, 'balanced': s == 'build' ? builder : light, 'best': builder},
      },
      source: source,
    );

/// A trust line (ADR-018 section 4.3); [number] null means "not enough runs".
TrustKind trustKind(String? kind,
        {int first = 4, int picked = 5, int without = 7, int answered = 9, double? number = 0.78}) =>
    TrustKind(
      kind: kind,
      layoutFirst: first,
      layoutPicked: picked,
      acceptedWithout: without,
      acceptedAnswered: answered,
      number: number,
    );

/// A rule's `card` as the engine's JSON has it (ADR-018 section 2.2's sample, by default).
Map<String, dynamic> ruleCardJson({
  String from = 'run',
  String? runId = 'r-1',
  String? appId = 'a-20261205-abcdef',
  String? appTitle = 'Shopping list',
  String? correction = 'Put the add button next to the field',
  String? date = '2026-12-05',
  int applied = 3,
  int overridden = 1,
  int notRecorded = 5,
  String? since = '2026-12-07T00:10:00.000Z',
}) =>
    {
      'source': {
        'from': from,
        'run_id': from == 'run' ? runId : null,
        'app_id': from == 'run' ? appId : null,
        'app_title': from == 'run' ? appTitle : null,
        'correction': from == 'run' ? correction : null,
        'date': date,
      },
      'applied_apps': applied,
      'overridden_apps': overridden,
      'not_recorded_apps': notRecorded,
      'since': since,
    };

IdeasStatus ideasStatus(
        {bool enabled = true,
        bool autostart = false,
        DateTime? lastPollAt,
        String? lastError,
        List<PhoneIdea> ideas = const []}) =>
    IdeasStatus(
      enabled: enabled,
      autostart: autostart,
      source: 'github:someone/ideas',
      lastPollAt: lastPollAt ?? DateTime.utc(2026, 12, 4, 12, 4),
      lastError: lastError,
      ideas: ideas,
    );

PhoneIdea phoneIdea(String id, String title, {String state = 'pulled', String? runId}) => PhoneIdea(
      ideaId: id,
      title: title,
      state: state,
      runId: runId,
      skippedReason: state == 'skipped' ? 'before baseline' : null,
      receivedAt: DateTime.utc(2026, 12, 4, 12, 3),
    );

ModelSettings openRouterSettings({bool keyPresent = true, String source = 'env', String mode = 'live'}) =>
    ModelSettings(
      mode: mode,
      server: 'openrouter',
      baseUrl: 'https://openrouter.ai/api/v1',
      builderModel: 'anthropic/claude-sonnet-5.5',
      lightModel: 'anthropic/claude-haiku-5.5',
      local: false,
      keyPresent: keyPresent,
      source: source,
    );

ModelSettings localSettings({bool keyPresent = false, String source = 'settings', String mode = 'live'}) =>
    ModelSettings(
      mode: mode,
      server: 'custom',
      baseUrl: 'http://127.0.0.1:11434/v1',
      builderModel: 'qwen3-coder:30b',
      lightModel: 'qwen3:8b',
      local: true,
      keyPresent: keyPresent,
      source: source,
    );

ModelSettings anthropicSettings({bool keyPresent = true, String source = 'settings', String mode = 'live'}) =>
    ModelSettings(
      mode: mode,
      server: 'anthropic',
      baseUrl: 'https://api.anthropic.com',
      builderModel: 'claude-opus-5-5',
      lightModel: 'claude-haiku-5-5',
      local: false,
      keyPresent: keyPresent,
      source: source,
    );

ModelSettings openaiSettings({bool keyPresent = true, String source = 'settings', String mode = 'live'}) =>
    ModelSettings(
      mode: mode,
      server: 'openai',
      baseUrl: 'https://api.openai.com/v1',
      builderModel: 'gpt-6',
      lightModel: 'gpt-6-mini',
      local: false,
      keyPresent: keyPresent,
      source: source,
    );

int _seq = 0;
void resetSeq() => _seq = 0;

EngineEvent ev(String type, {String runId = 'r1', String? stage, Map<String, dynamic> data = const {}, int? seq}) =>
    EngineEvent(
      seq: seq ?? ++_seq,
      runId: runId,
      at: DateTime.utc(2026, 12, 4, 20, 0, _seq % 60),
      type: type,
      stage: stage,
      data: data,
    );

/// A rule as the engine's JSON has it (ADR-003 section 13.11's sample).
Rule makeRule(String id,
        {String principle = 'Say what the page is for.',
        String reason = 'I could not tell what it did',
        Object? example = const {'run_id': 'r-1', 'correction': 'add a title'},
        String? appliesWhen,
        String? scope = 'wording',
        String status = 'proposed',
        String from = 'run r-1',
        List<Map<String, dynamic>> nearest = const [],
        List<Map<String, dynamic>> history = const [],
        Map<String, dynamic>? card}) =>
    Rule.fromJson({
      'id': id,
      'principle': principle,
      'reason': reason,
      'example': example,
      'counter_example': null,
      'applies_when': appliesWhen,
      'scope': scope,
      'group': scope == null ? null : (houseScopes.contains(scope) ? 'house' : 'taste'),
      'checkable_from': 'diff',
      'check': null,
      'priority_note': null,
      'status': status,
      'source': {'from': from, 'date': '2026-12-04', 'kind': 'recorded', 'run_id': 'r-1'},
      'nearest': nearest,
      'history': history,
      'card': ?card,
    });

/// [r] with its card replaced.
Rule withCard(Rule r, RuleCard? card) => Rule(
      id: r.id,
      principle: r.principle,
      reason: r.reason,
      example: r.example,
      counterExample: r.counterExample,
      appliesWhen: r.appliesWhen,
      scope: r.scope,
      group: r.group,
      checkableFrom: r.checkableFrom,
      check: r.check,
      priorityNote: r.priorityNote,
      status: r.status,
      source: r.source,
      nearest: r.nearest,
      history: r.history,
      card: card,
    );

class DecisionCall {
  DecisionCall(this.ruleId, this.decision, this.reason, this.fields);
  final String ruleId;
  final String decision;
  final String? reason;
  final Map<String, Object?>? fields;
}
