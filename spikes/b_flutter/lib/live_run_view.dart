// Spike B (throwaway): the live view — graph on top, event log below.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'engine_event.dart';
import 'graph_painter.dart';

class LiveRunView extends StatefulWidget {
  const LiveRunView({super.key, required this.graph, required this.events});

  final GraphSpec graph;
  final Stream<EngineEvent> events;

  @override
  State<LiveRunView> createState() => _LiveRunViewState();
}

class _LiveRunViewState extends State<LiveRunView> {
  RunState _state = RunState.empty();
  StreamSubscription<EngineEvent>? _sub;
  String? _error;
  bool _done = false;

  @override
  void initState() {
    super.initState();
    _sub = widget.events.listen(
      (e) => setState(() => _state = _state.apply(e)),
      onError: (Object err) => setState(() => _error = '$err'),
      onDone: () => setState(() => _done = true),
    );
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final status = _error ??
        (_state.current != null
            ? 'Now: ${_state.current}'
            : _done
                ? 'Run finished'
                : 'Waiting');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: Text(
            '$status   ·   cost \$${_state.costUsd.toStringAsFixed(2)}',
            key: const Key('status'),
          ),
        ),
        SizedBox(
          height: 160,
          child: CustomPaint(
            key: const Key('graph'),
            painter: GraphPainter(
              graph: widget.graph,
              current: _state.current,
              finished: _state.finished,
              colors: colors,
            ),
          ),
        ),
        const Divider(),
        Expanded(
          child: ListView.builder(
            key: const Key('log'),
            itemCount: _state.events.length,
            itemBuilder: (_, i) {
              final e = _state.events[_state.events.length - 1 - i];
              return ListTile(
                dense: true,
                title: Text('#${e.seq} ${e.type} ${e.stage}'),
                subtitle: Text(
                    '${e.at.toIso8601String()}  \$${e.costUsd.toStringAsFixed(2)}'),
              );
            },
          ),
        ),
      ],
    );
  }
}
