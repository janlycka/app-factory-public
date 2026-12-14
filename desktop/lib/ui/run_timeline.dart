// M41 V1 (docs/milestones/M41.criteria.md): an opened run's moments as a metro line map, on
// the glass column of the run page. One station per timepoint: each stage's start (a fix
// round says so; its finish, when there is one, is the station's detail line), the
// approvals, the layout pick, the guard's stops, a resume, and the run's stop or finish.
// Each dot in its stage's or event's colour, a line between consecutive dots blending
// from one colour into the next, the time beside each dot, the current one (the newest)
// ringed. Newest first, as "What happened" was (M14 D1). It replaces M37 N1's chain of runs
// on the Runs tab, which was a misreading (Jan, 13 December).
import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import '../engine/run_progress.dart';
import 'glass.dart';
import 'words.dart';

/// The event types that are stations on the line: every one "What happened" listed, and
/// each stage's start.
const timelineTypes = {...whatHappenedTypes, 'stage_started'};

/// The colours of the events' stations, bright enough on the navy glass.
abstract final class TimelineColors {
  /// Waiting for your answer: the "needs you" blue.
  static const waiting = Color(0xFF60A5FA);

  /// An approval given.
  static const approved = Color(0xFF86EFAC);

  /// A stop: the run's, a refusal, or the guard's.
  static const stopped = Color(0xFFF87171);
  static const guard = Color(0xFFFB7185);

  /// The run delivered.
  static const finished = GlassColors.delivered;

  /// The run picked up again.
  static const resumed = Color(0xFFFCD34D);

  /// A stage this version does not know.
  static const other = Color(0xFFCBD5E1);

  /// One colour per stage, in the line's order, like the lines of a metro map.
  static const stages = <String, Color>{
    'intake': Color(0xFF7DD3FC),
    'shape': Color(0xFFA78BFA),
    'layouts': Color(0xFFF472B6),
    'plan': Color(0xFF22D3EE),
    'criteria_tests': Color(0xFF2DD4BF),
    'build': Color(0xFFFBBF24),
    'checks': Color(0xFFFB923C),
    'icon': Color(0xFFE879F9),
    'review': Color(0xFF818CF8),
    'learn': Color(0xFFA3E635),
    'deliver': Color(0xFF34D399),
  };
}

/// A stage's colour on the line ("tests" is the criteria tests' stage).
Color stageColor(String? stage) =>
    TimelineColors.stages[stage == 'tests' ? 'criteria_tests' : stage] ?? TimelineColors.other;

/// The colour of [e]'s station: the event's own, else its stage's.
Color timepointColor(EngineEvent e) => switch (e.type) {
      'waiting_for_approval' => TimelineColors.waiting,
      'approval_given' => e.data['decision'] == 'approve' ? TimelineColors.approved : TimelineColors.stopped,
      'run_finished' => e.data['outcome'] == 'delivered' ? TimelineColors.finished : TimelineColors.stopped,
      'run_stopped' => TimelineColors.stopped,
      'guard_stop' => TimelineColors.guard,
      'run_resumed' => TimelineColors.resumed,
      _ => stageColor(e.stage),
    };

/// The run's line: its stations newest first, the newest ringed. [log] is the run's
/// events, oldest first (stage finishes in it give the stations their detail).
class RunTimeline extends StatelessWidget {
  const RunTimeline({super.key, required this.log, this.graph, this.running = false});

  final List<EngineEvent> log;
  final EngineGraph? graph;

  /// The run is still going: a stage started and not finished is "running now".
  final bool running;

  /// The stations, newest first.
  static List<EngineEvent> stations(List<EngineEvent> log) =>
      [for (final e in log.reversed) if (timelineTypes.contains(e.type)) e];

  @override
  Widget build(BuildContext context) {
    final shown = stations(log);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (i, e) in shown.indexed)
          TimelineStop(
            key: Key('timeline-$i'),
            index: i,
            event: e,
            label: _label(e),
            detail: _detail(e, current: i == 0),
            color: timepointColor(e),
            above: i == 0 ? null : timepointColor(shown[i - 1]),
            below: i == shown.length - 1 ? null : timepointColor(shown[i + 1]),
            current: i == 0,
          ),
      ],
    );
  }

  String _label(EngineEvent e) {
    if (e.type != 'stage_started') return eventLine(e, graph);
    final name = stageWords(e.stage, graph);
    final round = (e.data['round'] as int?) ?? 0;
    final title = name.isEmpty ? name : name[0].toUpperCase() + name.substring(1);
    return round > 0 ? '$title · fix round $round' : title;
  }

  /// A stage's station: how its stage ended (from its finish), or "running now".
  String? _detail(EngineEvent e, {required bool current}) {
    if (e.type != 'stage_started') return null;
    final round = (e.data['round'] as int?) ?? 0;
    final start = log.indexOf(e);
    for (final f in log.skip(start + 1)) {
      if (f.type == 'stage_started' && f.stage == e.stage) break;
      if (f.type != 'stage_finished' || f.stage != e.stage || ((f.data['round'] as int?) ?? 0) != round) continue;
      final d = f.data;
      final cost = Cost(
          d.containsKey('cost_usd') && d['cost_usd'] == null ? null : (d['cost_usd'] as num?)?.toDouble() ?? 0,
          (d['unknown_calls'] as int?) ?? 0);
      return [
        outcomeWords('${d['outcome'] ?? 'ok'}'),
        formatDuration(d['duration_ms'] as int?),
        cost.label,
      ].join('  ·  ');
    }
    return current && running ? 'running now' : null;
  }
}

/// One station: the time, the dot on the line, what happened and its detail.
class TimelineStop extends StatelessWidget {
  const TimelineStop({
    super.key,
    required this.index,
    required this.event,
    required this.label,
    required this.color,
    this.detail,
    this.above,
    this.below,
    this.current = false,
  });

  final int index;
  final EngineEvent event;

  /// Plain text (a phone idea's or a layout's name is data).
  final String label;
  final String? detail;
  final Color color;

  /// The colours of the stations above and below; null at an end of the line.
  final Color? above;
  final Color? below;

  /// The run's present station: ringed.
  final bool current;

  /// The dot's centre below the row's top: level with the first line of text.
  static const double dotY = 15;
  static const double timeWidth = 52;
  static const double lineWidth = 32;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    const figures = [FontFeature.tabularFigures()];
    final body = t.bodyMedium ?? const TextStyle(fontSize: 14);
    final time = clockWords(event.at).substring(0, 5);
    return Tooltip(
      message: clockWords(event.at),
      waitDuration: const Duration(milliseconds: 600),
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: timeWidth,
              child: Padding(
                padding: const EdgeInsets.only(top: dotY - 10),
                child: Text(
                  time,
                  key: Key('timeline-time-$index'),
                  textAlign: TextAlign.right,
                  maxLines: 1,
                  style: body.copyWith(
                    height: 20 / (body.fontSize ?? 14),
                    color: current ? GlassColors.text : GlassColors.muted,
                    fontWeight: current ? FontWeight.w600 : FontWeight.w400,
                    fontFeatures: figures,
                  ),
                ),
              ),
            ),
            const SizedBox(width: 6),
            SizedBox(
              width: lineWidth,
              child: CustomPaint(
                key: Key('timeline-dot-$index'),
                painter: TimelinePainter(color: color, above: above, below: below, current: current),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.only(top: dotY - 10, bottom: 14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: body.copyWith(
                        height: 20 / (body.fontSize ?? 14),
                        color: GlassColors.text,
                        fontWeight: event.type == 'stage_started' || current ? FontWeight.w600 : FontWeight.w400,
                      ),
                    ),
                    if (detail case final d?)
                      Text(
                        d,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: t.bodySmall?.copyWith(color: GlassColors.muted, fontFeatures: figures),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A station's stretch of the line: the line in from the station above (blending from
/// its colour) to the dot, on to the station below; the dot over it with a light rim; the
/// current one ringed, with a soft glow of its colour.
class TimelinePainter extends CustomPainter {
  const TimelinePainter({required this.color, this.above, this.below, this.current = false});

  final Color color;
  final Color? above;
  final Color? below;
  final bool current;

  static const double dot = 6;
  static const double line = 4;

  @override
  void paint(Canvas canvas, Size size) {
    final c = Offset(size.width / 2, TimelineStop.dotY);
    void segment(Offset from, Color fromColor, Offset to, Color toColor) {
      if ((to - from).distance < 0.5) return;
      canvas.drawLine(
        from,
        to,
        Paint()
          ..strokeWidth = line
          ..shader = LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [fromColor, toColor],
          ).createShader(Rect.fromPoints(from, to)),
      );
    }

    // Each half of the gap between two stations takes half the blend, so the line runs on
    // without a step at the rows' edge.
    if (above case final a?) segment(Offset(c.dx, 0), Color.lerp(a, color, 0.5)!, c, color);
    if (below case final b?) segment(c, color, Offset(c.dx, size.height), Color.lerp(color, b, 0.5)!);
    if (current) {
      canvas
        ..drawCircle(c, dot + 9, Paint()..color = color.withValues(alpha: 0.22))
        ..drawCircle(
          c,
          dot + 5,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2
            ..color = GlassColors.text,
        );
    }
    canvas
      ..drawCircle(c, dot + 1.5, Paint()..color = const Color(0xF2FFFFFF))
      ..drawCircle(c, dot, Paint()..color = color);
  }

  @override
  bool shouldRepaint(TimelinePainter old) =>
      old.color != color || old.above != above || old.below != below || old.current != current;
}
