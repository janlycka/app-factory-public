// M39 T2, T3 (docs/milestones/M39.criteria.md): "Is the factory getting better?" replaces the
// M34/M35 usage chart (eight lines each scaled to its own maximum, which Jan could not read).
// In the chart's place and space, four tiles in a 2 x 2 grid, each a per-run quality measure
// in real units: Tokens per delivered app, Delivered rate, Minutes per run, Fix rounds per
// run. Each shows its latest value, the change against last week's median (green when
// better, red when worse), and a sparkline with its min/max in real units, last week's median
// dashed and the latest point ringed. The Per run / Per week switch (key `usage-mode`, kept
// in desktop.json) draws the runs or the weekly medians.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import 'document_page.dart';
import 'help.dart';

/// What the sparklines draw (M39 T3): one point per finished run, or one per local week
/// (its median). Stored in desktop.json by name; older names are read by
/// `ViewPreferences.readUsageMode`.
enum UsageMode { perRun, perWeek }

/// The four measures, in the grid's order (left to right, top to bottom).
enum TrendMeasure { tokens, delivered, minutes, fixRounds }

/// Ink on the white tiles: dark text, a grey label, a fainter note.
const trendInk = Color(0xFF1B2333);
const trendLabel = Color(0xFF586274);
const trendFaint = Color(0xFF7D8696);

/// A change for the better and for the worse; both at least 4.5:1 on white.
const trendBetter = Color(0xFF15803D);
const trendWorse = Color(0xFFC62828);

/// The tiles' edge and the sparkline's guide lines.
const trendEdge = Color(0xFFE1E5EC);
const trendGrid = Color(0xFFE8EBF0);
const trendMedianLine = Color(0xFF98A1B0);

extension TrendMeasureText on TrendMeasure {
  String get key => switch (this) {
        TrendMeasure.tokens => 'tokens',
        TrendMeasure.delivered => 'delivered',
        TrendMeasure.minutes => 'minutes',
        TrendMeasure.fixRounds => 'fix-rounds',
      };

  String get title => switch (this) {
        TrendMeasure.tokens => 'Tokens per delivered app',
        TrendMeasure.delivered => 'Delivered rate',
        TrendMeasure.minutes => 'Minutes per run',
        TrendMeasure.fixRounds => 'Fix rounds per run',
      };

  /// The line's colour: four hues apart, each readable on white.
  Color get color => switch (this) {
        TrendMeasure.tokens => const Color(0xFF7C4DFF),
        TrendMeasure.delivered => const Color(0xFF16A34A),
        TrendMeasure.minutes => const Color(0xFF0891B2),
        TrendMeasure.fixRounds => const Color(0xFFD97706),
      };

  /// Only the delivered rate is better higher.
  bool get lowerIsBetter => this != TrendMeasure.delivered;

  /// The latest value as the tile shows it large: "69k", "80 %", "3.1 min", "1.3".
  String value(double v) => switch (this) {
        TrendMeasure.tokens => compactCount(v),
        TrendMeasure.delivered => '${(v * 100).round()} %',
        TrendMeasure.minutes => '${shortNumber(v)} min',
        TrendMeasure.fixRounds => shortNumber(v),
      };

  /// A min/max label beside the sparkline: "97k", "80 %", "5.2", "2".
  String axis(double v) => switch (this) {
        TrendMeasure.tokens => compactCount(v),
        TrendMeasure.delivered => '${(v * 100).round()} %',
        TrendMeasure.minutes || TrendMeasure.fixRounds => shortNumber(v),
      };
}

/// 850, "1.2k", "69k", "1.4M": a token count in three characters or so.
String compactCount(double v) {
  final a = v.abs();
  String trim(double x) => x >= 10 ? x.round().toString() : shortNumber(x);
  if (a >= 1e6) return '${trim(v / 1e6)}M';
  if (a >= 1e3) return '${trim(v / 1e3)}k';
  return v.round().toString();
}

/// One decimal under 10, none from 10 on, and no ".0": "3.1", "1", "42".
String shortNumber(double v) {
  if (v.abs() >= 10) return v.round().toString();
  final s = v.toStringAsFixed(1);
  return s.endsWith('.0') ? s.substring(0, s.length - 2) : s;
}

/// "−0.8" with a real minus, "+12".
String _signed(String digits, double v) => v < 0 ? '−$digits' : '+$digits';

/// What a tile draws: the points oldest first, the latest last; last week's median (null
/// when that week had nothing to measure); and whether the latest point is newer than last
/// week (in Per week, when this week has no point, the latest is last week itself and there
/// is no change to show).
class TrendSeries {
  const TrendSeries(this.measure, this.points, this.lastWeek, {this.latestAfterLastWeek = true});

  final TrendMeasure measure;
  final List<double> points;
  final double? lastWeek;
  final bool latestAfterLastWeek;

  /// Two points make a line; with fewer the tile says so.
  bool get enough => points.length >= 2;
  double? get latest => points.isEmpty ? null : points.last;
}

/// How many finished runs each Delivered rate point looks back over (itself included).
const deliveredWindow = 5;

double? _weekValue(TrendMeasure m, TrendWeek w) => switch (m) {
      TrendMeasure.tokens => w.tokens,
      TrendMeasure.delivered => w.deliveredRate,
      TrendMeasure.minutes => w.minutes,
      TrendMeasure.fixRounds => w.fixRounds,
    };

/// The points of [m] in [mode]. Per run: tokens of the delivered runs whose tokens are
/// known; at each run the share delivered of the last [deliveredWindow] finished runs (fewer
/// at the start); each run's minutes and fix rounds. Per week: each week's median (its
/// delivered share), weeks without one left out. Last week is the week before the last of
/// [weeks] (the engine sends this week last).
TrendSeries trendSeries(TrendMeasure m, UsageMode mode, List<TrendRun> runs, List<TrendWeek> weeks) {
  final lastWeek = weeks.length >= 2 ? _weekValue(m, weeks[weeks.length - 2]) : null;
  if (mode == UsageMode.perWeek) {
    final values = [for (final w in weeks) _weekValue(m, w)];
    final points = [for (final v in values) ?v];
    final newest = values.lastIndexWhere((v) => v != null);
    return TrendSeries(m, points, lastWeek, latestAfterLastWeek: newest == weeks.length - 1);
  }
  final points = switch (m) {
    TrendMeasure.tokens => [
        for (final r in runs)
          if (r.delivered && r.tokens != null) r.tokens!.toDouble(),
      ],
    TrendMeasure.delivered => [
        for (var i = 0; i < runs.length; i++)
          runs.sublist(math.max(0, i - deliveredWindow + 1), i + 1).where((r) => r.delivered).length /
              (i + 1 - math.max(0, i - deliveredWindow + 1)),
      ],
    TrendMeasure.minutes => [
        for (final r in runs) ?r.minutes,
      ],
    TrendMeasure.fixRounds => [
        for (final r in runs)
          if (r.fixRounds != null) r.fixRounds!.toDouble(),
      ],
  };
  return TrendSeries(m, points, lastWeek);
}

/// The change line under a tile's value: its words, which way it went (the tile draws the
/// arrow: ▼ or ▲ are not in every font) and whether it is better; null when there is
/// nothing to compare with.
class TrendChange {
  const TrendChange(this.words, this.better, {this.falling = false, this.same = false});

  /// "−25 % vs last week".
  final String words;
  final bool better;
  final bool falling;

  /// No change at the shown precision (grey, no arrow).
  final bool same;

  /// The line as text, with its arrow: "▼ −25 % vs last week".
  String get line => same ? words : '${falling ? '▼' : '▲'} $words';

  Color get color => same ? trendFaint : (better ? trendBetter : trendWorse);
}

/// [latest] against [lastWeek]: tokens in per cent, the delivered rate in percentage points,
/// minutes and fix rounds as the difference: "▼ −25 % vs last week".
TrendChange? trendChange(TrendMeasure m, double? latest, double? lastWeek) {
  if (latest == null || lastWeek == null) return null;
  final double diff;
  final String unit;
  switch (m) {
    case TrendMeasure.tokens:
      if (lastWeek <= 0) return null;
      diff = ((latest - lastWeek) / lastWeek * 100).roundToDouble();
      unit = ' %';
    case TrendMeasure.delivered:
      diff = ((latest - lastWeek) * 100).roundToDouble();
      unit = ' pts';
    case TrendMeasure.minutes:
      diff = double.parse(shortNumber(latest - lastWeek));
      unit = ' min';
    case TrendMeasure.fixRounds:
      diff = double.parse(shortNumber(latest - lastWeek));
      unit = '';
  }
  if (diff == 0) return const TrendChange('same as last week', true, same: true);
  final better = m.lowerIsBetter ? diff < 0 : diff > 0;
  return TrendChange('${_signed(shortNumber(diff.abs()), diff)}$unit vs last week', better, falling: diff < 0);
}

/// The Dashboard's usage section (M39): the heading "Trends" (M48 H1; M39 had "Is the
/// factory getting better?") with the Usage (i) and the Per run / Per week switch on the right of the same line, then the
/// four tiles. Without [trend] (an engine before M39) nothing is drawn under the heading.
class UsageSection extends StatefulWidget {
  const UsageSection({
    super.key,
    required this.trend,
    this.trendWeeks,
    this.initialMode = UsageMode.perRun,
    this.onModeChanged,
  });

  /// The last finished runs, oldest first; null when the engine does not send them.
  final List<TrendRun>? trend;

  /// The last local weeks, this week last.
  final List<TrendWeek>? trendWeeks;

  /// The mode shown first; a new value (the saved choice, read later) is taken over.
  final UsageMode initialMode;

  /// Told each time the switch is changed (the Dashboard keeps the choice).
  final ValueChanged<UsageMode>? onModeChanged;

  /// The section's heading.
  // M48 H1 (Jan): "Trends".
  static const heading = 'Trends';

  @override
  State<UsageSection> createState() => _UsageSectionState();
}

class _UsageSectionState extends State<UsageSection> {
  late UsageMode _mode = widget.initialMode;

  @override
  void didUpdateWidget(UsageSection old) {
    super.didUpdateWidget(old);
    if (old.initialMode != widget.initialMode) _mode = widget.initialMode;
  }

  void _choose(UsageMode mode) {
    if (mode == _mode) return;
    setState(() => _mode = mode);
    widget.onModeChanged?.call(mode);
  }

  Widget _toggle(DocumentStyle style) => SegmentedButton<UsageMode>(
        key: const Key('usage-mode'),
        showSelectedIcon: false,
        style: ButtonStyle(
          visualDensity: const VisualDensity(horizontal: -2, vertical: -3),
          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
          padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 12)),
          textStyle: WidgetStatePropertyAll(style.note.copyWith(fontSize: 12.5, fontWeight: FontWeight.w600)),
        ),
        segments: const [
          ButtonSegment(value: UsageMode.perRun, label: Text('Per run')),
          ButtonSegment(value: UsageMode.perWeek, label: Text('Per week')),
        ],
        selected: {_mode},
        onSelectionChanged: (s) => _choose(s.single),
      );

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    final runs = widget.trend;
    final shown = runs != null;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        LayoutBuilder(
          builder: (context, c) => Row(
            children: [
              const Expanded(child: DocumentHeading(UsageSection.heading, help: HelpTopic.dashboardUsage)),
              if (shown)
                Padding(
                  padding: const EdgeInsets.only(left: 12, top: DocumentHeading.above, bottom: DocumentHeading.below),
                  // On a narrow column the switch shrinks rather than push the heading out.
                  child: ConstrainedBox(
                    constraints: BoxConstraints(maxWidth: math.max(0, c.maxWidth * 0.4)),
                    child: FittedBox(fit: BoxFit.scaleDown, child: _toggle(style)),
                  ),
                ),
            ],
          ),
        ),
        if (shown)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: TrendGrid(runs: runs, weeks: widget.trendWeeks ?? const [], mode: _mode),
          ),
      ],
    );
  }
}

/// The 2 x 2 grid's height: the old chart's place (its 150 px plot, axis labels, legend and
/// readout came to about 228 px under the heading).
const trendGridHeight = 222.0;
const trendGap = 10.0;

/// The four tiles, two by two, filling the section's width.
class TrendGrid extends StatelessWidget {
  const TrendGrid({super.key, required this.runs, required this.weeks, required this.mode});

  final List<TrendRun> runs;
  final List<TrendWeek> weeks;
  final UsageMode mode;

  @override
  Widget build(BuildContext context) {
    Widget tile(TrendMeasure m) => Expanded(child: TrendTile(series: trendSeries(m, mode, runs, weeks), mode: mode));
    return SizedBox(
      key: const Key('trend-grid'),
      height: trendGridHeight,
      child: Column(
        children: [
          Expanded(child: Row(children: [tile(TrendMeasure.tokens), const SizedBox(width: trendGap), tile(TrendMeasure.delivered)])),
          const SizedBox(height: trendGap),
          Expanded(child: Row(children: [tile(TrendMeasure.minutes), const SizedBox(width: trendGap), tile(TrendMeasure.fixRounds)])),
        ],
      ),
    );
  }
}

/// One measure: its name across the top; under it on the left the latest value large, the
/// change against last week and "lower is better" or "higher is better"; the sparkline on
/// the right.
class TrendTile extends StatelessWidget {
  const TrendTile({super.key, required this.series, required this.mode});

  final TrendSeries series;
  final UsageMode mode;

  @override
  Widget build(BuildContext context) {
    final base = DocumentStyle.of(context).note.copyWith(height: 1.2, color: trendInk);
    final m = series.measure;
    final k = m.key;
    final name = Text(m.title,
        key: Key('trend-$k-name'),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: base.copyWith(fontSize: 12.5, fontWeight: FontWeight.w500, color: trendLabel));
    final change = series.latestAfterLastWeek ? trendChange(m, series.latest, series.lastWeek) : null;
    return Container(
      key: Key('trend-$k'),
      padding: const EdgeInsets.fromLTRB(14, 9, 12, 8),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: trendEdge),
        boxShadow: const [BoxShadow(color: Color(0x0D1B2333), blurRadius: 6, offset: Offset(0, 1))],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          name,
          Expanded(
            child: !series.enough
                ? Center(
                    child: Text('not enough finished runs yet',
                        key: Key('trend-$k-empty'), style: base.copyWith(fontSize: 12.5, color: trendFaint)),
                  )
                : LayoutBuilder(
                    builder: (context, c) => Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        SizedBox(
                          width: (c.maxWidth * 0.42).clamp(84.0, 140.0),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const SizedBox(height: 2),
                              FittedBox(
                                fit: BoxFit.scaleDown,
                                alignment: Alignment.centerLeft,
                                child: Text(m.value(series.latest!),
                                    key: Key('trend-$k-value'),
                                    style: base.copyWith(
                                        fontSize: 27, fontWeight: FontWeight.w700, height: 1.1, letterSpacing: -0.3)),
                              ),
                              const SizedBox(height: 3),
                              if (change != null)
                                FittedBox(
                                  fit: BoxFit.scaleDown,
                                  alignment: Alignment.centerLeft,
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      if (!change.same) ...[
                                        TrendArrow(falling: change.falling, color: change.color),
                                        const SizedBox(width: 4),
                                      ],
                                      Text(change.words,
                                          key: Key('trend-$k-change'),
                                          semanticsLabel: change.line,
                                          style: base.copyWith(
                                              fontSize: 11.5, fontWeight: FontWeight.w700, color: change.color)),
                                    ],
                                  ),
                                ),
                              const Spacer(),
                              Text(m.lowerIsBetter ? 'lower is better' : 'higher is better',
                                  key: Key('trend-$k-better'),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: base.copyWith(fontSize: 10.5, color: trendFaint)),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: CustomPaint(
                            key: Key('trend-$k-spark'),
                            painter: TrendSparkPainter(
                              points: series.points,
                              lastWeek: series.lastWeek,
                              color: m.color,
                              label: m.axis,
                              textStyle: base.copyWith(fontSize: 10, color: trendFaint, height: 1),
                            ),
                            size: Size.infinite,
                          ),
                        ),
                      ],
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

/// The change line's arrow: a small solid triangle, down or up.
class TrendArrow extends StatelessWidget {
  const TrendArrow({super.key, required this.falling, required this.color});

  final bool falling;
  final Color color;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: const Size(8, 7), painter: _ArrowPainter(falling, color));
}

class _ArrowPainter extends CustomPainter {
  _ArrowPainter(this.falling, this.color);

  final bool falling;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final (tip, base) = falling ? (size.height, 0.0) : (0.0, size.height);
    canvas.drawPath(
      Path()
        ..moveTo(0, base)
        ..lineTo(size.width, base)
        ..lineTo(size.width / 2, tip)
        ..close(),
      Paint()
        ..color = color
        ..isAntiAlias = true,
    );
  }

  @override
  bool shouldRepaint(_ArrowPainter old) => old.falling != falling || old.color != color;
}

bool _same(List<double> a, List<double> b) =>
    a.length == b.length && [for (var i = 0; i < a.length; i++) a[i] == b[i]].every((x) => x);

/// A sparkline: the points as a line over a soft fill, the highest and lowest value as
/// faint guide lines with their labels in real units on the right, last week's median as a
/// dashed line and the latest point ringed.
class TrendSparkPainter extends CustomPainter {
  TrendSparkPainter({
    required this.points,
    required this.color,
    required this.label,
    required this.textStyle,
    this.lastWeek,
  });

  final List<double> points;
  final double? lastWeek;
  final Color color;
  final String Function(double) label;
  final TextStyle textStyle;

  /// Room on the right for the min/max labels.
  static const labelWidth = 34.0;

  /// Where the line goes in a sparkline of [size]: room for the latest ring and the labels.
  static Rect plotRect(Size size) => Rect.fromLTRB(5, 7, size.width - labelWidth - 10, size.height - 7);

  /// The lowest and highest value drawn: the points' and last week's median; a flat line
  /// gets a band around it so it sits in the middle.
  static (double, double) range(List<double> points, double? lastWeek) {
    final all = [...points, ?lastWeek];
    var lo = all.reduce(math.min);
    var hi = all.reduce(math.max);
    if (hi - lo < 1e-9) {
      final pad = lo.abs() < 1e-9 ? 1.0 : lo.abs() * 0.1;
      lo -= pad;
      hi += pad;
    }
    return (lo, hi);
  }

  /// One point per value, left to right; the highest value at the top.
  static List<Offset> pointsFor(List<double> points, double? lastWeek, Size size) {
    final plot = plotRect(size);
    final (lo, hi) = range(points, lastWeek);
    final n = points.length;
    return [
      for (var i = 0; i < n; i++)
        Offset(
          n == 1 ? plot.right : plot.left + plot.width * i / (n - 1),
          plot.bottom - plot.height * (points[i] - lo) / (hi - lo),
        ),
    ];
  }

  double _y(double v, Rect plot, double lo, double hi) => plot.bottom - plot.height * (v - lo) / (hi - lo);

  @override
  void paint(Canvas canvas, Size size) {
    if (points.isEmpty || size.width <= labelWidth + 20) return;
    final plot = plotRect(size);
    final (lo, hi) = range(points, lastWeek);
    final top = points.reduce(math.max);
    final bottom = points.reduce(math.min);
    final grid = Paint()
      ..color = trendGrid
      ..strokeWidth = 1;
    // The guide lines at the highest and lowest point, each with its value on the right.
    for (final v in {top, bottom}) {
      final y = _y(v, plot, lo, hi).roundToDouble() + 0.5;
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), grid);
      final tp = TextPainter(text: TextSpan(text: label(v), style: textStyle), textDirection: TextDirection.ltr)
        ..layout(maxWidth: labelWidth);
      tp.paint(canvas, Offset(size.width - labelWidth, (y - tp.height / 2).clamp(0, size.height - tp.height)));
    }
    final p = pointsFor(points, lastWeek, size);
    // The soft fill under the line, fading downwards.
    final line = Path()..moveTo(p.first.dx, p.first.dy);
    for (final o in p.skip(1)) {
      line.lineTo(o.dx, o.dy);
    }
    final area = Path.from(line)
      ..lineTo(p.last.dx, size.height)
      ..lineTo(p.first.dx, size.height)
      ..close();
    canvas.drawPath(
      area,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [color.withValues(alpha: 0.16), color.withValues(alpha: 0.03)],
        ).createShader(Rect.fromLTRB(0, plot.top, size.width, size.height)),
    );
    // Last week's median, dashed.
    if (lastWeek case final w?) {
      final y = _y(w, plot, lo, hi).roundToDouble() + 0.5;
      final dash = Paint()
        ..color = trendMedianLine
        ..strokeWidth = 1.2;
      for (var x = plot.left; x < plot.right; x += 7) {
        canvas.drawLine(Offset(x, y), Offset(math.min(x + 4, plot.right), y), dash);
      }
    }
    canvas.drawPath(
      line,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.round
        ..isAntiAlias = true,
    );
    final white = Paint()..color = Colors.white;
    final ring = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4;
    if (p.length <= 16) {
      for (final o in p.take(p.length - 1)) {
        canvas.drawCircle(o, 2.4, white);
        canvas.drawCircle(o, 2.4, ring);
      }
    }
    // The latest point, ringed.
    canvas.drawCircle(p.last, 4.6, white);
    canvas.drawCircle(p.last, 4.6, ring..strokeWidth = 2);
  }

  @override
  bool shouldRepaint(TrendSparkPainter old) =>
      !_same(old.points, points) || old.lastWeek != lastWeek || old.color != color || old.textStyle != textStyle;
}
