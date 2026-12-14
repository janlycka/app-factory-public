import 'dart:math' as math;

import 'package:flutter/foundation.dart' show listEquals;
import 'package:flutter/semantics.dart' show SemanticsProperties;
import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import '../engine/run_progress.dart' show stageLogTypes;
import 'diagram_painter.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'words.dart';

class SequenceView extends StatefulWidget {
  const SequenceView({
    super.key,
    required this.graph,
    required this.layout,
    required this.view,
    required this.events,
    required this.controller,
  });

  final EngineGraph graph;
  final DiagramLayout layout;
  final RunView view;
  final List<EngineEvent> events;
  final ScrollController controller;

  @override
  State<SequenceView> createState() => _SequenceViewState();
}

class _SequenceViewState extends State<SequenceView> {
  late var _events = _sequenceEvents(widget.events);
  late var _entries = _timeline(widget.graph, widget.view, _events);
  _SequencePainter? _painter;

  @override
  void didUpdateWidget(SequenceView oldWidget) {
    super.didUpdateWidget(oldWidget);
    final events = widget.events == oldWidget.events
        ? _events
        : _sequenceEvents(widget.events);
    if (widget.view == oldWidget.view &&
        widget.graph == oldWidget.graph &&
        listEquals(events, _events)) {
      return;
    }
    _events = events;
    final hadEntries = _entries.isNotEmpty;
    _entries = _timeline(widget.graph, widget.view, _events);
    final controller = widget.controller;
    if (!hadEntries || !controller.hasClients) return;
    final position = controller.position;
    final offset = position.pixels;
    if (position.extentAfter > 1) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted &&
          identical(controller, widget.controller) &&
          controller.hasClients &&
          identical(position, controller.position) &&
          position.pixels == offset &&
          position.maxScrollExtent > offset) {
        position.jumpTo(position.maxScrollExtent);
      }
    });
  }

  @override
  void dispose() {
    _painter?.disposeCaptions();
    super.dispose();
  }

  void _showStep(_Step step) {
    final graph = widget.graph;
    final fields = [
      ('Stage', stageWords(step.stage, graph)),
      ('Round', step.round?.toString() ?? '-'),
      ('Attempt', step.attempt?.toString() ?? '-'),
      ('Started', clockWords(step.at)),
      ('Finished', step.finished == null ? '-' : clockWords(step.finished!)),
      (
        'Duration',
        step.durationMs == null ? '-' : formatDuration(step.durationMs),
      ),
      ('Cost', step.cost?.label ?? '-'),
      ('Outcome', step.outcome == null ? '-' : outcomeWords(step.outcome!)),
      if (step.error case final String error when error.isNotEmpty)
        ('Error', error),
    ];
    showDialog<void>(
      context: context,
      builder: (context) => DocumentDialog(
        title: 'Step details',
        width: 520,
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
        children: [
          if (step.summary case final String summary when summary.isNotEmpty) ...[
            // At the top of the dialog: the heading's style without its space above.
            Padding(
              padding: const EdgeInsets.only(
                bottom: DocumentStyle.headingBelow,
              ),
              child: Text(
                'What this step did',
                style: DocumentHeading.style(Theme.of(context)),
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(bottom: DocumentStyle.section),
              child: Text(summary),
            ),
          ],
          for (final (label, value) in fields)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(width: 110, child: Text(label)),
                  Expanded(child: Text(value)),
                ],
              ),
            ),
          if (step.log.isNotEmpty) const DocumentHeading('Log'),
          for (final e in step.log)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Text(eventLine(e, graph)),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final next = _SequencePainter(
      graph: widget.graph,
      layout: widget.layout,
      entries: _entries,
      colors: Theme.of(context).colorScheme,
      textScaler: MediaQuery.textScalerOf(context),
      onStep: _showStep,
    );
    final previous = _painter;
    if (previous == null || next.shouldRepaint(previous)) {
      previous?.disposeCaptions();
      _painter = next;
    }
    final painter = _painter!;
    return LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        key: const PageStorageKey('sequence-scroll'),
        controller: widget.controller,
        child: MouseRegion(
          hitTestBehavior: HitTestBehavior.deferToChild,
          cursor: SystemMouseCursors.click,
          child: GestureDetector(
            excludeFromSemantics: true,
            onTapUp: (details) => painter.tap(details.localPosition),
            child: CustomPaint(
              key: const Key('sequence'),
              size: Size(
                constraints.maxWidth,
                math.max(constraints.maxHeight, painter.height),
              ),
              painter: painter,
            ),
          ),
        ),
      ),
    );
  }
}

sealed class _Entry {
  _Entry(this.at, {this.seq = -1});
  DateTime at;
  int seq;
}

class _Step extends _Entry {
  _Step(this.stage, super.at, {this.round, this.attempt, super.seq});

  factory _Step.fromRow(StageRow row) =>
      _Step(row.stage, row.startedAt, round: row.round, attempt: row.attempt)
        ..finished = row.endedAt
        ..durationMs = row.durationMs
        ..outcome = row.outcome
        ..cost = row.cost
        ..error = row.error
        ..summary = row.summary;

  /// [reason] is the engine's stop reason; it is kept in plain words (M24 B3).
  factory _Step.stopped(DateTime at, {int seq = -1, String? reason, int? failures}) =>
      _Step('stopped', at, seq: seq)
        ..finished = at
        ..outcome = 'stopped'
        ..error = reason == null ? null : stopWhy(reason, failures: failures);

  final String stage;
  final int? round;
  final int? attempt;
  DateTime? finished;
  int? durationMs;
  String? outcome;
  Cost? cost;
  String? error;

  /// The engine's plain-words summary of a build step (M29 D3); plain text (rule 6).
  String? summary;
  final log = <EngineEvent>[];

  void finish(EngineEvent event) {
    final data = event.data;
    finished = event.at;
    durationMs = data['duration_ms'] as int? ?? durationMs;
    outcome = data['outcome'] as String? ?? outcome ?? 'ok';
    error = data['error'] as String? ?? error;
    if (data.containsKey('cost_usd') || cost == null) {
      cost = Cost(
        data.containsKey('cost_usd')
            ? (data['cost_usd'] as num?)?.toDouble()
            : 0,
        data['unknown_calls'] as int? ?? 0,
      );
    }
  }
}

class _Wait extends _Entry {
  _Wait(this.stage, super.at, {super.seq});
  final String stage;
  _WaitEnd? end;
}

class _WaitEnd extends _Entry {
  _WaitEnd(EngineEvent event) : super(event.at, seq: event.seq);
}

String? _approvalStage(EngineEvent e) => switch (e.data['kind']) {
  'spec' => 'approve_spec',
  'result' => 'approve_result',
  _ => null,
};

typedef _Attempt = (String stage, int round, int attempt);

List<EngineEvent> _sequenceEvents(List<EngineEvent> events) => [
  for (final event in events)
    if (event.type != 'run_started' && stageLogTypes.contains(event.type))
      event,
];

/// Match the replay to snapshot attempts. A wait starts before the engine records
/// the approval attempt; its log lines belong to the attempt that answers it.
List<_Entry> _timeline(
  EngineGraph graph,
  RunView view,
  List<EngineEvent> events,
) {
  final nodes = {for (final node in graph.nodes) node.id};
  final attempts = <_Attempt, _Step>{
    for (final row in view.stages)
      if (nodes.contains(row.stage))
        (row.stage, row.round, row.attempt): _Step.fromRow(row),
  };
  final entries = <_Entry>[];
  final counts = <(String, int), int>{};
  final latest = <String, _Step>{};
  final waiting = <String, _Wait>{};
  final approvals = <String, List<EngineEvent>>{};
  final summary = view.summary;
  final failures = retryFailures(view.stages);
  final pending = 'approve_${view.waitingFor}';
  var snapshotWait = summary.status == 'waiting' && nodes.contains(pending)
      ? _Wait(pending, summary.updatedAt)
      : null;
  final stops = <_Step>[];
  _Step? activeStop;

  _Step? attemptFor(EngineEvent e, String stage) {
    final round = e.data['round'] as int?;
    final attempt = e.data['attempt'] as int?;
    if (attempt != null) return attempts[(stage, round ?? 0, attempt)];
    final current = latest[stage];
    if (current != null && (round == null || current.round == round)) {
      return current;
    }
    // A snapshot can have the attempt before the stream delivers its log lines.
    _Step? found;
    for (final step in attempts.values) {
      if (step.stage == stage &&
          (round == null || step.round == round) &&
          !step.at.isAfter(e.at) &&
          (found == null || !step.at.isBefore(found.at))) {
        found = step;
      }
    }
    return found;
  }

  for (final e in events) {
    final stage = e.stage ?? _approvalStage(e);
    switch (e.type) {
      case 'stage_started':
        if (stage == null || !nodes.contains(stage)) continue;
        final round = e.data['round'] as int? ?? 0;
        final count = counts.update(
          (stage, round),
          (n) => n + 1,
          ifAbsent: () => 1,
        );
        final attempt = e.data['attempt'] as int? ?? count;
        final step = attempts.putIfAbsent((
          stage,
          round,
          attempt,
        ), () => _Step(stage, e.at, round: round, attempt: attempt));
        step
          ..at = e.at
          ..seq = e.seq
          ..log.addAll(approvals.remove(stage) ?? const [])
          ..log.add(e);
        latest[stage] = step;
      case 'stage_finished':
      case 'guard_stop':
      case 'done_refused':
        if (stage == null) continue;
        final step = attemptFor(e, stage);
        if (step == null) continue;
        step.log.add(e);
        if (e.type == 'stage_finished') step.finish(e);
      case 'waiting_for_approval':
        if (!nodes.contains(stage) || waiting.containsKey(stage)) continue;
        final wait = _Wait(stage!, e.at, seq: e.seq);
        waiting[stage] = wait;
        entries.add(wait);
        approvals.putIfAbsent(stage, () => []).add(e);
      case 'approval_given':
        if (stage == null || !nodes.contains(stage)) continue;
        var wait = waiting.remove(stage);
        if (snapshotWait != null &&
            stage == snapshotWait.stage &&
            !e.at.isBefore(snapshotWait.at)) {
          if (wait == null) {
            wait = snapshotWait;
            entries.add(wait);
          }
          snapshotWait = null;
        }
        if (wait != null) {
          final end = _WaitEnd(e);
          wait.end = end;
          entries.add(end);
        }
        approvals.putIfAbsent(stage, () => []).add(e);
      case 'run_stopped':
        final stop = _Step.stopped(
          e.at,
          seq: e.seq,
          reason: e.data['reason'] as String? ?? summary.stopReason,
          failures: failures,
        )..log.add(e);
        stops.add(stop);
        activeStop = stop;
      case 'run_finished':
        if (e.data['outcome'] != 'stopped') continue;
        if (activeStop == null) {
          activeStop = _Step.stopped(
            e.at,
            seq: e.seq,
            reason: summary.stopReason,
            failures: failures,
          );
          stops.add(activeStop);
        }
        activeStop.log.add(e);
      case 'run_resumed':
        activeStop?.log.add(e);
        activeStop = null;
    }
  }

  if (snapshotWait != null && !waiting.containsKey(pending)) {
    entries.add(snapshotWait);
  }
  if (nodes.contains('stopped')) {
    if (stops.isEmpty &&
        summary.status == 'stopped' &&
        !attempts.values.any((step) => step.stage == 'stopped')) {
      stops.add(_Step.stopped(summary.updatedAt,
          reason: summary.stopReason, failures: failures));
    }
    entries.addAll(stops);
  }
  entries.addAll(
    attempts.values.where((step) => step.stage != 'stopped' || stops.isEmpty),
  );
  final ordered = entries.indexed.toList()
    ..sort((a, b) {
      final time = a.$2.at.compareTo(b.$2.at);
      if (time != 0) return time;
      final seq = a.$2.seq.compareTo(b.$2.seq);
      return seq == 0 ? a.$1.compareTo(b.$1) : seq;
    });
  return [for (final (_, entry) in ordered) entry];
}

class _SequencePainter extends CustomPainter {
  _SequencePainter({
    required this.graph,
    required this.layout,
    required this.entries,
    required this.colors,
    required this.textScaler,
    required this.onStep,
  });

  final EngineGraph graph;
  final DiagramLayout layout;
  final List<_Entry> entries;
  final ColorScheme colors;
  final TextScaler textScaler;
  final ValueChanged<_Step> onStep;

  final _hits = <(Rect, Rect, _Step)>[];
  final _labels = <CustomPainterSemantics>[];
  final _captions = <_Entry, TextPainter>{};
  Size? _lastSize;

  static const double _dash = 6;
  static const double _gap = 4;

  double get _rowHeight => math.max(38, textScaler.scale(13) * 1.5 + 18);
  double _heightOf(_Entry entry) => entry is _WaitEnd ? 8 : _rowHeight;
  double get height =>
      entries.fold(16.0, (height, entry) => height + _heightOf(entry));
  double _x(String stage) => layout.lifelineX(stage);

  void tap(Offset point) {
    final step = _stepAt(point);
    if (step != null) onStep(step);
  }

  @override
  bool hitTest(Offset position) => _stepAt(position) != null;

  _Step? _stepAt(Offset point) {
    for (final (arrow, label, step) in _hits) {
      if (arrow.contains(point) || label.contains(point)) return step;
    }
    return null;
  }

  @override
  void paint(Canvas canvas, Size size) => _draw(size, canvas);

  @override
  SemanticsBuilderCallback get semanticsBuilder => (size) {
    if (size != _lastSize) _draw(size);
    return List.of(_labels);
  };

  void _draw(Size size, [Canvas? canvas]) {
    if (size.width != _lastSize?.width) disposeCaptions();
    _lastSize = size;
    _hits.clear();
    _labels.clear();
    if (graph.nodes.isEmpty) return;

    final lifeline = Paint()..color = colors.outlineVariant;
    for (final node in graph.nodes) {
      final x = _x(node.id);
      if (!layout.isSide(node.id)) {
        canvas?.drawLine(Offset(x, 0), Offset(x, size.height), lifeline);
        continue;
      }
      // a side-row node (Stopped): dashed, beside the line of the node above it
      for (var y = 0.0; y < size.height; y += _dash + _gap) {
        final end = math.min(y + _dash, size.height);
        canvas?.drawLine(Offset(x, y), Offset(x, end), lifeline);
      }
    }

    var top = 8.0;
    final tops = <_Entry, double>{};
    for (final entry in entries) {
      tops[entry] = top;
      top += _heightOf(entry);
    }

    Rect caption(
      _Entry entry,
      String label,
      double top,
      double x, {
      bool beside = false,
    }) {
      final text = _captions.putIfAbsent(
        entry,
        () => TextPainter(
          text: TextSpan(
            text: label,
            style: TextStyle(fontSize: 13, color: colors.onSurface),
          ),
          textDirection: TextDirection.ltr,
          textScaler: textScaler,
          maxLines: 1,
          ellipsis: '…',
        )..layout(maxWidth: size.width - 16),
      );
      final rightmost = size.width - text.width - 8;
      final preferredLeft = beside
          ? (x + 12 <= rightmost ? x + 12 : x - text.width - 12)
          : x - text.width / 2;
      final left = preferredLeft.clamp(8.0, rightmost);
      final rect = Offset(left, top) & text.size;
      if (canvas != null) {
        canvas.drawRect(rect.inflate(3), Paint()..color = colors.surface);
        text.paint(canvas, rect.topLeft);
      }
      final step = entry is _Step ? entry : null;
      _labels.add(
        CustomPainterSemantics(
          rect: rect,
          properties: SemanticsProperties(
            label: label,
            textDirection: TextDirection.ltr,
            button: step == null ? null : true,
            onTap: step == null ? null : () => onStep(step),
          ),
        ),
      );
      return rect.inflate(3);
    }

    final edges = {
      for (final edge in graph.flowEdges)
        if (edge.label != null) (edge.source, edge.target): edge.label!,
    };
    var previous = layout.column.containsKey('intake')
        ? 'intake'
        : graph.nodes.first.id;
    var first = true;
    for (final entry in entries) {
      final y = tops[entry]!;
      switch (entry) {
        case _Wait():
          final x = _x(entry.stage);
          final bottom = entry.end == null ? top : tops[entry.end]! + 4;
          final bar = Rect.fromLTRB(x - 4, y, x + 4, bottom);
          canvas?.drawRRect(
            RRect.fromRectAndRadius(bar, const Radius.circular(3)),
            Paint()..color = colors.tertiary,
          );
          final until = entry.end == null ? 'now' : clockWords(entry.end!.at);
          caption(
            entry,
            '${clockWords(entry.at)}–$until  waiting for you',
            y + 3,
            x,
            beside: true,
          );
        case _Step():
          final from = _x(previous);
          final to = _x(entry.stage);
          final color = from > to || entry.stage == 'stopped'
              ? colors.error
              : colors.primary;
          final arrow = _arrow(
            canvas,
            from,
            to,
            y + _rowHeight - 8,
            color,
            dot: first && previous == entry.stage,
          );
          final name =
              edges[(previous, entry.stage)] ?? stageWords(entry.stage, graph);
          final result = switch (entry.outcome) {
            _ when entry.stage == 'stopped' => '',
            null => ' · running',
            final outcome =>
              ' · ${formatDuration(entry.durationMs)} · ${outcomeWords(outcome)}',
          };
          final label = caption(
            entry,
            '${clockWords(entry.at)}  $name$result',
            y + 2,
            (from + to) / 2,
          );
          _hits.add((arrow, label, entry));
          if (entry.stage != 'stopped') {
            previous = entry.stage;
            first = false;
          }
        case _WaitEnd():
          break;
      }
    }
  }

  void disposeCaptions() {
    for (final caption in _captions.values) {
      caption.dispose();
    }
    _captions.clear();
  }

  Rect _arrow(
    Canvas? canvas,
    double from,
    double to,
    double y,
    Color color, {
    required bool dot,
  }) {
    final paint = Paint()
      ..color = color
      ..strokeWidth = 1.5;
    final start = Offset(from, y);
    final end = Offset(to, y);
    if (dot) {
      canvas?.drawCircle(end, 4, paint);
      return Rect.fromCircle(center: end, radius: 8);
    }

    final double headDirection;
    final Rect shaft;
    if (from == to) {
      // A retry or two nodes sharing a column still have an arrowhead.
      final path = Path()
        ..moveTo(from, y - 10)
        ..lineTo(from + 22, y - 10)
        ..lineTo(from + 22, y)
        ..lineTo(to, y);
      canvas?.drawPath(
        path,
        Paint()
          ..color = color
          ..strokeWidth = 1.5
          ..style = PaintingStyle.stroke,
      );
      headDirection = 1;
      shaft = path.getBounds();
    } else {
      canvas?.drawLine(start, end, paint);
      headDirection = (from - to).sign;
      shaft = Rect.fromPoints(start, end);
    }
    for (final rise in [-4.0, 4.0]) {
      canvas?.drawLine(end, end + Offset(7 * headDirection, rise), paint);
    }
    return shaft.inflate(7);
  }

  @override
  bool shouldRepaint(_SequencePainter oldDelegate) =>
      entries != oldDelegate.entries ||
      layout != oldDelegate.layout ||
      colors != oldDelegate.colors ||
      textScaler != oldDelegate.textScaler;
}
