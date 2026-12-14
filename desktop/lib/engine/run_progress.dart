// What the Run view shows, folded from the run's snapshot and its events. Adapted from
// Spike B's `RunState.apply` (spikes/b_flutter/lib/engine_event.dart): drops seq <= last
// seen; a stage started again (a fix round) is no longer finished.
// ADR-009: also the latest criteria progress (`build_progress`), and the guard's events in
// the stage log.
import 'models.dart';

/// How a finished stage went: the latest attempt's numbers.
class StageResult {
  const StageResult({required this.durationMs, required this.cost, required this.outcome, this.round = 0});
  final int? durationMs;
  final Cost cost;

  /// ok | failed | killed | capped
  final String outcome;
  final int round;
}

/// The event types the full stage log lists, on the Details screen (model calls are in
/// its Trace tab).
const stageLogTypes = {
  'run_started',
  'stage_started',
  'stage_finished',
  'waiting_for_approval',
  'approval_given',
  'run_resumed',
  'run_stopped',
  'run_finished',
  'guard_stop',
  'done_refused',
};

/// M14 (ADR-018 section 1.1): the event types the Run view's "What happened" lists:
/// decisions and exceptions only; no stage starts and finishes.
const whatHappenedTypes = {
  'waiting_for_approval',
  'approval_given',
  'layout_picked',
  'guard_stop',
  'run_stopped',
  'run_finished',
  'run_resumed',
  'precedents_keyword_only',
};

/// The stages during which the progress bar shows (ADR-009 payloads).
const criteriaStages = {'build', 'checks'};

class RunProgress {
  const RunProgress({
    this.current,
    this.finished = const {},
    this.log = const [],
    this.lastSeq = 0,
    this.over = false,
    this.criteria,
  });

  /// Seeds from the snapshot, so the diagram is right before any event arrives.
  factory RunProgress.fromView(RunView view) {
    final finished = <String, StageResult>{};
    for (final row in view.stages) {
      if (row.outcome != null) {
        finished[row.stage] = StageResult(
            durationMs: row.durationMs, cost: row.cost, outcome: row.outcome!, round: row.round);
      } else {
        finished.remove(row.stage);
      }
    }
    final status = view.summary.status;
    String? current;
    if (status == 'waiting' && view.waitingFor != null) {
      current = 'approve_${view.waitingFor}';
    } else if (status == 'running') {
      final open = view.stages.where((r) => r.outcome == null);
      current = open.isEmpty ? null : open.last.stage;
    }
    return RunProgress(
      current: current,
      finished: finished,
      over: status == 'delivered' || status == 'stopped' || status == 'discarded',
      criteria: view.progress,
    );
  }

  /// The stage running or waiting now, or null.
  final String? current;
  final Map<String, StageResult> finished;

  /// The events of both lists, oldest first.
  final List<EngineEvent> log;

  /// The full stage log (Details screen), oldest first.
  List<EngineEvent> get stageLog => [for (final e in log) if (stageLogTypes.contains(e.type)) e];

  /// "What happened" (Run view), oldest first.
  List<EngineEvent> get whatHappened =>
      [for (final e in log) if (whatHappenedTypes.contains(e.type)) e];

  final int lastSeq;
  final bool over;

  /// How many criteria pass; null until the first probe.
  final CriteriaProgress? criteria;

  /// The progress bar shows while build or checks is current and there is progress.
  bool get showsCriteria => criteria != null && criteriaStages.contains(current);

  RunProgress apply(EngineEvent e) {
    if (e.seq <= lastSeq) return this; // a duplicate after a reconnect
    var cur = current;
    var fin = finished;
    var isOver = over;
    var crit = criteria;
    switch (e.type) {
      case 'stage_started':
        cur = e.stage;
        fin = {...finished}..remove(e.stage);
        isOver = false;
      case 'stage_finished':
        final d = e.data;
        fin = {
          ...finished,
          e.stage!: StageResult(
            durationMs: d['duration_ms'] as int?,
            cost: Cost(d.containsKey('cost_usd') && d['cost_usd'] == null
                    ? null
                    : (d['cost_usd'] as num?)?.toDouble() ?? 0,
                (d['unknown_calls'] as int?) ?? 0),
            outcome: (d['outcome'] as String?) ?? 'ok',
            round: (d['round'] as int?) ?? 0,
          ),
        };
        if (cur == e.stage) cur = null;
      case 'waiting_for_approval':
        cur = e.stage ?? 'approve_${e.data['kind']}';
      case 'run_finished':
      case 'run_stopped':
        cur = null;
        isOver = true;
      case 'build_progress':
        crit = CriteriaProgress.tryParse(e.data) ?? crit;
    }
    return RunProgress(
      current: cur,
      finished: fin,
      log: stageLogTypes.contains(e.type) || whatHappenedTypes.contains(e.type) ? [...log, e] : log,
      lastSeq: e.seq,
      over: isOver,
      criteria: crit,
    );
  }
}
