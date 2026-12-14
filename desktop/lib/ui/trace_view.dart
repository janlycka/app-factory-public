// M14 D2 (ADR-018 sections 1.3 and 1.4): the run's trace, one row per model call and
// tool call, with its time, stage, what, model, tokens, time taken, cost and outcome.
// An unknown cost reads "unknown", never $0 (hard rule 7). Loaded once, with Reload.
import 'package:material_ui/material_ui.dart';

import '../engine/details_models.dart';
import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'words.dart';

/// A cost in the trace's words (ADR-018 section 1.4).
String traceCostWords(TraceItem i) {
  if (i.isTool) return '–';
  switch (i.costStatus) {
    case 'local':
      return '\$0 (own server)';
    case 'scripted':
      return '\$0 (scripted)';
    case 'reported':
    case 'estimate':
      final usd = i.costUsd;
      return usd == null ? 'unknown' : Cost(usd, 0).label;
    default:
      return 'unknown';
  }
}

/// The model column: the model, "outside builder" for an outside builder's totals, "–".
String traceModelWords(TraceItem i) => i.isOutside ? 'outside builder' : i.model ?? '–';

/// "5,120 / 812"; "–" for a tool call or a count not reported.
String traceTokenWords(TraceItem i) {
  if (i.isTool) return '–';
  String n(int? v) => v == null ? '–' : groupDigits(v);
  return '${n(i.inputTokens)} / ${n(i.outputTokens)}';
}

/// "ok", "deadline (TimeoutError)".
String traceOutcomeWords(TraceItem i) =>
    i.error == null || i.error!.isEmpty ? i.outcome : '${i.outcome} (${i.error})';

/// "50,210".
String groupDigits(int n) {
  final s = n.abs().toString();
  final b = StringBuffer(n < 0 ? '-' : '');
  for (var k = 0; k < s.length; k++) {
    if (k > 0 && (s.length - k) % 3 == 0) b.write(',');
    b.write(s[k]);
  }
  return b.toString();
}

String _count(int n, String one, String many) => '${groupDigits(n)} ${n == 1 ? one : many}';

/// "14 model calls, 31 tool calls, 50,210 tokens in, 6,120 out, cost $0.12 + unknown".
String traceTotalsWords(TraceTotals t) {
  final missing = t.tokensMissing > 0
      ? ' (${_count(t.tokensMissing, 'call', 'calls')} without token counts)'
      : '';
  return '${_count(t.modelCalls, 'model call', 'model calls')}, '
      '${_count(t.toolCalls, 'tool call', 'tool calls')}, '
      '${groupDigits(t.inputTokens)} tokens in, ${groupDigits(t.outputTokens)} out$missing, '
      'cost ${t.cost.label}';
}

/// The columns: heading and width.
const traceColumns = [
  ('Time', 76.0),
  ('Stage', 120.0),
  ('What', 170.0),
  ('Model', 200.0),
  ('Tokens in / out', 130.0),
  ('Time taken', 90.0),
  ('Cost', 130.0),
  ('Outcome', 170.0),
];
const double _pad = 16;
final double traceTableWidth = traceColumns.fold(_pad * 2, (s, c) => s + c.$2);

/// A row's stage: the diagram's label, else the id in words with a capital first letter,
/// so a stage without a node (`library`) reads like the labelled ones.
String traceStageWords(String? id, EngineGraph? graph) {
  final words = stageWords(id, graph);
  return words.isEmpty ? words : words[0].toUpperCase() + words.substring(1);
}

class TraceView extends StatefulWidget {
  const TraceView({super.key, required this.client, required this.runId, this.graph});

  final EngineClient client;
  final String runId;

  /// For the stages' labels; the stage id in words without it.
  final EngineGraph? graph;

  @override
  State<TraceView> createState() => _TraceViewState();
}

class _TraceViewState extends State<TraceView> with AutomaticKeepAliveClientMixin {
  /// Kept while the Details screen is open: switching tabs does not load it again.
  @override
  bool get wantKeepAlive => true;

  RunTrace? _trace;
  bool _loading = true;
  bool _missing = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final t = await widget.client.trace(widget.runId);
      if (!mounted) return;
      setState(() {
        _trace = t;
        _missing = t == null;
      });
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Widget _cell(String text, double width, {Key? key, TextStyle? style}) => SizedBox(
        width: width,
        child: Padding(
          padding: const EdgeInsets.only(right: 8),
          child: Text(text, key: key, maxLines: 1, overflow: TextOverflow.ellipsis, style: style),
        ),
      );

  Widget _row(int index, TraceItem i, ColorScheme colors) {
    final failed = i.outcome != 'ok';
    final values = [
      clockWords(i.start),
      traceStageWords(i.stage, widget.graph),
      i.what,
      traceModelWords(i),
      traceTokenWords(i),
      i.durationMs == null ? '–' : formatDuration(i.durationMs),
      traceCostWords(i),
      traceOutcomeWords(i),
    ];
    return Padding(
      key: Key('trace-row-$index'),
      padding: const EdgeInsets.symmetric(horizontal: _pad, vertical: 4),
      child: Row(children: [
        for (final (c, v) in values.indexed)
          _cell(v, traceColumns[c].$2,
              key: Key('trace-$index-$c'),
              style: c == 7 && failed ? TextStyle(color: colors.error) : null),
      ]),
    );
  }

  Widget _table(RunTrace t, ColorScheme colors, TextTheme text) {
    return SingleChildScrollView(
      key: const Key('trace-scroll'),
      scrollDirection: Axis.horizontal,
      child: SizedBox(
        width: traceTableWidth,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: _pad, vertical: 4),
              child: Row(children: [
                for (final (h, w) in traceColumns) _cell(h, w, style: text.labelLarge),
              ]),
            ),
            const Divider(height: 1),
            Expanded(
              child: t.items.isEmpty
                  ? const Padding(
                      padding: EdgeInsets.all(_pad),
                      child: Text('No model or tool calls yet.', key: Key('trace-empty')),
                    )
                  : ListView.builder(
                      key: const Key('trace-table'),
                      itemCount: t.items.length,
                      itemBuilder: (_, k) => _row(k, t.items[k], colors),
                    ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final colors = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    final t = _trace;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(_pad, 8, _pad, 4),
          child: Row(children: [
            Expanded(
              child: t == null
                  ? const SizedBox.shrink()
                  : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(traceTotalsWords(t.totals), key: const Key('trace-totals')),
                      if (t.truncated > 0)
                        Text('and ${groupDigits(t.truncated)} more not shown',
                            key: const Key('trace-truncated')),
                    ]),
            ),
            const SizedBox(width: 8),
            OutlinedButton.icon(
              key: const Key('trace-reload'),
              onPressed: _loading ? null : _load,
              icon: const Icon(Icons.refresh),
              label: const Text('Reload'),
            ),
          ]),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: _pad),
            child: Text(_error!, key: const Key('trace-error'), style: TextStyle(color: colors.error)),
          ),
        Expanded(
          child: _missing
              ? const Padding(
                  padding: EdgeInsets.all(_pad),
                  child: Text('This engine does not keep a trace. Update the engine to see it.',
                      key: Key('trace-missing')),
                )
              : t == null
                  ? Center(child: _loading ? const CircularProgressIndicator() : const SizedBox.shrink())
                  : _table(t, colors, text),
        ),
      ],
    );
  }
}
