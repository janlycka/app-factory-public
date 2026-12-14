// Spike B (throwaway): the event record and graph description sent by the engine.

class EngineEvent {
  const EngineEvent({
    required this.seq,
    required this.runId,
    required this.type,
    required this.stage,
    required this.at,
    required this.costUsd,
  });

  factory EngineEvent.fromJson(Map<String, dynamic> j) => EngineEvent(
        seq: j['seq'] as int,
        runId: j['run_id'] as String,
        type: j['type'] as String,
        stage: j['stage'] as String,
        at: DateTime.parse(j['at'] as String),
        costUsd: (j['cost_usd'] as num).toDouble(),
      );

  final int seq;
  final String runId;
  final String type; // stage_started | stage_finished
  final String stage;
  final DateTime at;
  final double costUsd;
}

class GraphNode {
  const GraphNode(this.id, this.label, this.kind);
  final String id;
  final String label;
  final String kind; // stage | approval
}

class GraphEdge {
  const GraphEdge(this.from, this.to, this.kind);
  final String from;
  final String to;
  final String kind; // next | fix
}

class GraphSpec {
  const GraphSpec(this.nodes, this.edges);

  factory GraphSpec.fromJson(Map<String, dynamic> j) => GraphSpec(
        [
          for (final n in j['nodes'] as List<dynamic>)
            GraphNode(n['id'] as String, n['label'] as String,
                n['kind'] as String),
        ],
        [
          for (final e in j['edges'] as List<dynamic>)
            GraphEdge(e['from'] as String, e['to'] as String,
                e['kind'] as String),
        ],
      );

  final List<GraphNode> nodes;
  final List<GraphEdge> edges;
}

/// What the screen shows, folded from the events seen so far.
class RunState {
  RunState(this.events, this.current, this.finished, this.costUsd);
  RunState.empty() : this(const [], null, const {}, 0);

  final List<EngineEvent> events;

  /// The stage running now (started, not yet finished), or null.
  final String? current;
  final Set<String> finished;
  final double costUsd;

  /// The last seq seen: the resume point.
  int get lastSeq => events.isEmpty ? 0 : events.last.seq;

  RunState apply(EngineEvent e) {
    if (e.seq <= lastSeq) return this; // duplicate after a reconnect
    final fin = {...finished};
    String? cur = current;
    if (e.type == 'stage_started') {
      cur = e.stage;
      fin.remove(e.stage); // a fix round re-runs it
    } else if (e.type == 'stage_finished') {
      fin.add(e.stage);
      if (cur == e.stage) cur = null;
    }
    return RunState([...events, e], cur, fin, costUsd + e.costUsd);
  }
}
