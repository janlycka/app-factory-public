// M35 S1, S2 (docs/milestones/M35.criteria.md): the Dashboard's metrics as indicators on a
// panel of frosted glass. Beside the two columns ([SideBySide]) the indicators stack top to
// bottom; narrower, the same indicators wrap in one row under the production line band.
// Each is a picture (a doughnut or a big number) with its label and (i) under it, the help
// text the Usage table's row had (M26 D1). The cost is in euro at the engine's
// `eur_per_usd`; an unknown cost is said as such, never 0 (hard rule 7).
// M36 G1–G3 (docs/milestones/M36.criteria.md): the glass is the shared [GlassPanel]
// (glass.dart); Rules is its own indicator; stacked, the indicators spread over the
// sidebar's full height with even gaps.
// M37 D5 (docs/milestones/M37.criteria.md): a Vendors doughnut, the week's tokens split by
// vendor (`vendor_tokens_7d`), one segment per vendor in its colour, the largest share in
// the centre and a small legend under it.
import 'dart:math' as math;

import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import 'glass.dart';
import 'help.dart';
import 'indicator_carousel.dart';

export 'glass.dart';

/// The sidebar's width beside the columns (S1: 200–240 px).
const sidebarWidth = 224.0;

/// Below this width the sidebar is a row under the band (S2).
const sidebarBreakpoint = 1400.0;

/// "950", "9.8k", "797k", "1.2M", "23M".
String shortCount(int n) {
  String scaled(double v, String unit) {
    if (v >= 10) return '${v.round()}$unit';
    final t = (v * 10).round() / 10;
    return '${t == t.roundToDouble() ? t.round() : t.toStringAsFixed(1)}$unit';
  }

  final a = n.abs();
  final sign = n < 0 ? '-' : '';
  if (a < 1000) return '$n';
  if (a < 999500) return '$sign${scaled(a / 1000, 'k')}';
  return '$sign${scaled(a / 1000000, 'M')}';
}

/// M37 D7: hours with one decimal: "0.0", "12.5", "1,234.5".
String hoursDigits(double hours) {
  final tenths = (hours * 10).round();
  final whole = (tenths ~/ 10).toString();
  final grouped = StringBuffer();
  for (var i = 0; i < whole.length; i++) {
    if (i > 0 && (whole.length - i) % 3 == 0) grouped.write(',');
    grouped.write(whole[i]);
  }
  return '$grouped.${tenths % 10}';
}

/// [usd] in euro at [rate]: "4.13"; four digits under a cent, as [Cost.label] does.
String euroDigits(double usd, double rate) {
  final eur = usd * rate;
  return eur.toStringAsFixed(eur > 0 && eur < 0.01 ? 4 : 2);
}

/// A ring with [fraction] of it filled clockwise from the top in [color], over a faint track.
class DoughnutPainter extends CustomPainter {
  const DoughnutPainter({required this.fraction, required this.color, this.stroke = 9});

  /// 0 to 1.
  final double fraction;
  final Color color;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    final side = math.min(size.width, size.height);
    final rect = Rect.fromCenter(center: size.center(Offset.zero), width: side - stroke, height: side - stroke);
    canvas.drawArc(
      rect,
      0,
      2 * math.pi,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..color = GlassColors.track,
    );
    final f = fraction.clamp(0.0, 1.0);
    if (f <= 0) return;
    final sweep = 2 * math.pi * f;
    final arc = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = f >= 1 ? StrokeCap.butt : StrokeCap.round;
    // A soft glow under the arc, then the arc itself, a shade lighter at its end.
    canvas.drawArc(
      rect,
      -math.pi / 2,
      sweep,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke + 4
        ..strokeCap = arc.strokeCap
        ..color = color.withValues(alpha: 0.35)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
    );
    arc.shader = SweepGradient(
      startAngle: 0,
      endAngle: 2 * math.pi,
      transform: const GradientRotation(-math.pi / 2),
      colors: [Color.lerp(color, Colors.black, 0.15)!, color, Color.lerp(color, Colors.white, 0.25)!],
      stops: [0, f * 0.6, f],
    ).createShader(rect);
    canvas.drawArc(rect, -math.pi / 2, sweep, false, arc);
  }

  @override
  bool shouldRepaint(DoughnutPainter old) => old.fraction != fraction || old.color != color || old.stroke != stroke;
}

/// M37 D5: a model's vendor from its name, as the engine's `dashboard.vendor_of`:
/// `claude`, `codex`, `grok`, else `own`. The board's agents and accounts use it too.
String vendorOf(String model) {
  final name = model.trim().toLowerCase();
  bool any(List<String> prefixes) => prefixes.any(name.startsWith);
  if (any(const ['claude', 'anthropic/'])) return 'claude';
  if (any(const ['gpt', 'o1', 'o3', 'o4', 'codex', 'openai/'])) return 'codex';
  if (any(const ['grok', 'x-ai/'])) return 'grok';
  return 'own';
}

/// M37 D5: one colour per vendor, distinct from each other and bright enough to read on
/// the glass: Claude's warm orange, a violet for Codex, a rose for Grok, and the Own
/// server indicator's cyan for his own server.
abstract final class VendorColors {
  static const claude = Color(0xFFF2A066);
  static const codex = Color(0xFFA594FF);
  static const grok = Color(0xFFFF7AAE);
  static const own = GlassColors.local;

  static Color of(String vendor) => switch (vendor) {
    'claude' => claude,
    'codex' => codex,
    'grok' => grok,
    _ => own,
  };

  static String name(String vendor) => switch (vendor) {
    'claude' => 'Claude',
    'codex' => 'Codex',
    'grok' => 'Grok',
    _ => 'Own',
  };
}

/// M37 D5: a ring of [segments] (a colour and its amount), clockwise from the top, a small
/// gap between two segments, over the faint track; empty, only the track.
class VendorDoughnutPainter extends CustomPainter {
  const VendorDoughnutPainter({required this.segments, this.stroke = 9});

  final List<(Color, int)> segments;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    final side = math.min(size.width, size.height);
    final rect = Rect.fromCenter(center: size.center(Offset.zero), width: side - stroke, height: side - stroke);
    canvas.drawArc(
      rect,
      0,
      2 * math.pi,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..color = GlassColors.track,
    );
    final total = segments.fold<int>(0, (a, s) => a + s.$2);
    if (total <= 0) return;
    // The gap as an angle: about 3 px on the ring, none with one segment.
    final gap = segments.length > 1 ? 3 / (rect.width / 2) : 0.0;
    var start = -math.pi / 2;
    for (final (color, amount) in segments) {
      final sweep = 2 * math.pi * amount / total;
      final drawn = math.max(0.0, sweep - gap);
      if (drawn > 0) {
        final from = start + gap / 2;
        canvas.drawArc(
          rect,
          from,
          drawn,
          false,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = stroke + 4
            ..color = color.withValues(alpha: 0.3)
            ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
        );
        canvas.drawArc(
          rect,
          from,
          drawn,
          false,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = stroke
            ..shader = LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color.lerp(color, Colors.white, 0.2)!, color],
            ).createShader(rect),
        );
      }
      start += sweep;
    }
  }

  @override
  bool shouldRepaint(VendorDoughnutPainter old) => !_same(old.segments, segments) || old.stroke != stroke;

  static bool _same(List<(Color, int)> a, List<(Color, int)> b) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i] != b[i]) return false;
    }
    return true;
  }
}

/// The Dashboard's indicators on [GlassPanel]: stacked ([horizontal] false, beside the
/// columns) or in one wrapping row (under the band).
class DashboardSidebar extends StatelessWidget {
  const DashboardSidebar({
    super.key,
    required this.metrics,
    required this.read,
    this.horizontal = false,
    this.waiting,
  });

  /// Null: still loading ([read] false) or not available from this engine.
  final Metrics? metrics;
  final bool read;
  final bool horizontal;

  /// M49 L2: the held runs on the production line, for the Waiting tile at the top; null:
  /// no Waiting tile.
  final ({int forYou, int interrupted})? waiting;

  /// An indicator's width in the row.
  static const double tileWidth = 160;

  static const _big = TextStyle(
    fontSize: 30,
    height: 1.1,
    fontWeight: FontWeight.w600,
    letterSpacing: -0.5,
    color: GlassColors.text,
    fontFeatures: [FontFeature.tabularFigures()],
  );
  static const _unit = TextStyle(fontSize: 15, fontWeight: FontWeight.w500, color: GlassColors.muted, letterSpacing: 0);
  static const _note = TextStyle(fontSize: 12, height: 1.3, color: GlassColors.muted);

  @override
  Widget build(BuildContext context) {
    final m = metrics;
    // M49 L2: the Waiting tile stands still above (or before) the carousels; it comes from
    // the runs, so it shows before the metrics have come.
    final still = waiting == null ? null : _waitingTile(waiting!);
    final Widget body;
    if (m == null) {
      final note = read
          ? const Padding(
              padding: EdgeInsets.all(8),
              child: Text('Usage is not available from this engine.', style: _note, textAlign: TextAlign.center),
            )
          : const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2))),
            );
      body = still == null
          ? note
          : Column(mainAxisSize: MainAxisSize.min, children: [still, const SizedBox(height: 20), note]);
    } else {
      final tiles = [?still, ..._carousels(m)];
      body = horizontal
          // M36: as few rows as fit, each with the same number of items, spread evenly.
          ? LayoutBuilder(
              builder: (context, box) {
                const gap = 12.0;
                final fit = math.max(1, ((box.maxWidth + gap) / (tileWidth + gap)).floor());
                final rows = (tiles.length / fit).ceil();
                final per = (tiles.length / rows).ceil();
                return Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    for (var start = 0; start < tiles.length; start += per)
                      Padding(
                        padding: EdgeInsets.only(top: start == 0 ? 0 : 20),
                        // M40: a row's carousels equally tall, so their dots line up.
                        child: IntrinsicHeight(
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              for (final t in tiles.skip(start).take(per)) SizedBox(width: tileWidth, child: t),
                            ],
                          ),
                        ),
                      ),
                  ],
                );
              },
            )
          // M51 D2: the Waiting tile and the four carousels spaced around the sidebar's height.
          : _EvenShares(children: tiles);
    }
    final content = m == null || horizontal
        ? Align(alignment: Alignment.topCenter, heightFactor: 1, child: body)
        : body;
    return GlassPanel(
      padding: horizontal
          ? const EdgeInsets.symmetric(horizontal: 16, vertical: 20)
          : const EdgeInsets.fromLTRB(16, 22, 16, 22),
      child: content,
    );
  }

  /// M40 C1, C2: the four carousels and the indicators on each, in order.
  static const carousels = [
    ('doughnut-carousel', ['indicator-delivered', 'indicator-local', 'indicator-vendors']),
    ('cost-carousel', ['indicator-cost', 'indicator-tokens']),
    ('runs-carousel', ['indicator-runs', 'indicator-median', 'indicator-hours']),
    ('apps-carousel', ['indicator-apps', 'indicator-rules']),
  ];

  /// Stacked, a carousel's pictures share one height, so its labels stay put as it turns;
  /// in the row under the band every picture is 100 high.
  static const _stackedPictures = {'cost-carousel': 54.0, 'runs-carousel': 36.0, 'apps-carousel': 36.0};

  /// M40 C2: the carousels, each turning on its own beat (0 to 3), so no two turn at once.
  List<Widget> _carousels(Metrics m) {
    final carouselOf = {
      for (final (id, keys) in carousels)
        for (final k in keys) k: id,
    };
    final indicators = _indicators(m, (k) => horizontal ? 100.0 : _stackedPictures[carouselOf[k]]);
    return [
      for (final (i, (id, keys)) in carousels.indexed)
        IndicatorCarousel(id: id, slot: i, slides: [for (final k in keys) indicators[k]!]),
    ];
  }

  /// M49 L2: how many runs on the line are held, and what they are.
  Widget _waitingTile(({int forYou, int interrupted}) w) {
    final parts = [if (w.forYou > 0) '${w.forYou} for you', if (w.interrupted > 0) '${w.interrupted} interrupted'];
    return _Indicator(
      pictureHeight: horizontal ? 100.0 : 36.0,
      id: 'indicator-waiting',
      label: 'Waiting',
      help: HelpTopic.dashboardWaiting,
      picture: _number('${w.forYou + w.interrupted}'),
      notes: [_noteText(parts.isEmpty ? 'none' : parts.join(' · '))],
    );
  }

  /// Every indicator by its key; [h] the height of a picture, so in one carousel (or the
  /// row under the band) the labels line up.
  Map<String, Widget> _indicators(Metrics m, double? Function(String) h) {
    final rate = m.deliveredRate30d;
    final calls = m.modelCalls7d;
    final local = m.localCalls7d;
    final localShare = calls != null && local != null && calls > 0 ? local / calls : null;
    final runParts = [if (m.delivered7d case final d?) '$d delivered', if (m.stopped7d case final s?) '$s stopped'];
    final median = m.medianRunMinutes30d;
    final all = [
      _Indicator(
        pictureHeight: h('indicator-delivered'),
        id: 'indicator-delivered',
        label: 'Delivered',
        help: HelpTopic.metricDelivered,
        picture: _doughnut(
          'indicator-delivered-doughnut',
          rate ?? 0,
          GlassColors.delivered,
          rate == null ? '–' : '${(rate * 100).round()}%',
        ),
        notes: [_noteText(rate == null ? 'no finished run yet' : 'of finished runs, 30 days')],
      ),
      _Indicator(
        pictureHeight: h('indicator-cost'),
        id: 'indicator-cost',
        label: 'Cost',
        help: HelpTopic.metricCostEuro,
        picture: _costPicture(m),
        notes: _costNotes(m),
      ),
      _Indicator(
        pictureHeight: h('indicator-runs'),
        id: 'indicator-runs',
        label: 'Runs this week',
        help: HelpTopic.metricRuns,
        picture: _number(m.runs7d == null ? '–' : '${m.runs7d}'),
        notes: [if (runParts.isNotEmpty) _noteText(runParts.join(' · '))],
      ),
      _Indicator(
        pictureHeight: h('indicator-local'),
        id: 'indicator-local',
        label: 'Own server',
        help: HelpTopic.metricLocalCalls,
        picture: _doughnut(
          'indicator-local-doughnut',
          localShare ?? 0,
          GlassColors.local,
          localShare == null ? '–' : '${(localShare * 100).round()}%',
        ),
        notes: [_noteText('${local ?? 'unknown'} of ${calls ?? 'unknown'}')],
      ),
      _Indicator(
        pictureHeight: h('indicator-tokens'),
        id: 'indicator-tokens',
        label: 'Tokens this week',
        help: HelpTopic.metricTokens,
        picture: _number(m.tokens7d == null ? '–' : shortCount(m.tokens7d!)),
      ),
      _vendors(m, h('indicator-vendors')),
      _Indicator(
        pictureHeight: h('indicator-median'),
        id: 'indicator-median',
        label: 'Median run',
        help: HelpTopic.metricMedian,
        picture: median == null ? _number('–') : _number('${median.round()}', unit: 'min'),
        notes: [if (median == null) _noteText('no run finished yet')],
      ),
      // M37 D7: how long the factory has worked.
      _Indicator(
        pictureHeight: h('indicator-hours'),
        id: 'indicator-hours',
        label: 'Working hours',
        help: HelpTopic.metricWorkingHours,
        picture: _number(m.workingHoursTotal == null ? '–' : hoursDigits(m.workingHoursTotal!), unit: 'h'),
        notes: [
          _noteText(m.workingHours7d == null ? 'this week: unknown' : 'this week: ${hoursDigits(m.workingHours7d!)} h'),
        ],
      ),
      // M40 C2: Apps and Rules each their own slide.
      _Indicator(
        pictureHeight: h('indicator-apps'),
        id: 'indicator-apps',
        label: 'Apps',
        help: HelpTopic.metricApps,
        picture: _number(m.apps == null ? '–' : '${m.apps}'),
      ),
      _Indicator(
        pictureHeight: h('indicator-rules'),
        id: 'indicator-rules',
        label: 'Rules',
        help: HelpTopic.metricRules,
        picture: _number(m.rulesApproved == null ? '–' : '${m.rulesApproved}'),
      ),
    ];
    return {for (final w in all) ((w as _Indicator).id): w};
  }

  /// M37 D5: the week's tokens by vendor: a ring of one segment per vendor with tokens,
  /// the largest share's % in the centre with its vendor under it, then a legend of all
  /// four. No calls: the empty ring and "no calls this week".
  Widget _vendors(Metrics m, double? pictureHeight) {
    final tokens = m.vendorTokens7d;
    final total = tokens == null ? 0 : tokens.values.fold<int>(0, (a, b) => a + b);
    final segments = [
      if (tokens != null)
        for (final v in Metrics.vendors)
          if ((tokens[v] ?? 0) > 0) (VendorColors.of(v), tokens[v]!),
    ];
    String? top;
    for (final v in Metrics.vendors) {
      if ((tokens?[v] ?? 0) > 0 && (top == null || tokens![v]! > tokens[top]!)) top = v;
    }
    String share(String v) => total == 0 ? '' : '${((tokens?[v] ?? 0) * 100 / total).round()}%';
    Widget entry(String v) => Row(
      key: Key('vendor-$v'),
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(color: VendorColors.of(v), shape: BoxShape.circle),
        ),
        const SizedBox(width: 5),
        Text.rich(
          TextSpan(
            children: [
              TextSpan(text: VendorColors.name(v), style: _legend),
              if (total > 0)
                TextSpan(
                  text: ' ${share(v)}',
                  style: _legend.copyWith(color: GlassColors.muted),
                ),
            ],
          ),
          maxLines: 1,
        ),
      ],
    );
    final picture = SizedBox.square(
      dimension: 96,
      child: CustomPaint(
        key: const Key('indicator-vendors-doughnut'),
        painter: VendorDoughnutPainter(segments: segments),
        child: Center(
          child: top == null
              ? Text('–', style: _big.copyWith(fontSize: 21, letterSpacing: -0.3))
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(share(top), style: _big.copyWith(fontSize: 21, letterSpacing: -0.3)),
                    Text(
                      VendorColors.name(top),
                      style: _note.copyWith(fontSize: 10.5, height: 1.1, color: VendorColors.of(top)),
                    ),
                  ],
                ),
        ),
      ),
    );
    return _Indicator(
      pictureHeight: pictureHeight,
      id: 'indicator-vendors',
      label: 'Vendors',
      help: HelpTopic.metricVendors,
      picture: picture,
      notes: [
        if (total == 0) _noteText(tokens == null ? 'not reported by this engine' : 'no calls this week'),
        // Two columns of two, each left-aligned, the block centred; scaled down in the
        // narrow row under the band.
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final (i, column) in const [('claude', 'grok'), ('codex', 'own')].indexed) ...[
                  if (i > 0) const SizedBox(width: 14),
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [entry(column.$1), const SizedBox(height: 3), entry(column.$2)],
                  ),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }

  static const _legend = TextStyle(fontSize: 11.5, height: 1.3, color: GlassColors.text);

  static Widget _number(String value, {String? unit, TextStyle style = _big}) => Text.rich(
    TextSpan(
      children: [
        TextSpan(text: value, style: style),
        if (unit != null) TextSpan(text: ' $unit', style: _unit),
      ],
    ),
    textAlign: TextAlign.center,
    maxLines: 1,
    overflow: TextOverflow.ellipsis,
  );

  static Widget _doughnut(String key, double fraction, Color color, String centre) => SizedBox.square(
    dimension: 96,
    child: CustomPaint(
      key: Key(key),
      painter: DoughnutPainter(fraction: fraction, color: color),
      child: Center(child: Text(centre, style: _big.copyWith(fontSize: 21, letterSpacing: -0.3))),
    ),
  );

  /// The 30 days' known cost in euro, "+ unknown" under it when some calls reported none;
  /// "unknown" when nothing known is left to show. Never 0 for an unknown cost.
  static Widget _costPicture(Metrics m) {
    final month = Cost(m.cost30dUsd, m.unknownCostCalls30d);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        month.isUnknown
            ? _number('unknown', style: _big.copyWith(fontSize: 24))
            : _number(euroDigits(month.knownUsd!, m.eurPerUsd), unit: '€'),
        if (m.unknownCostCalls30d > 0 && !month.isUnknown)
          Text(
            '+ unknown',
            style: _note.copyWith(color: GlassColors.text, fontWeight: FontWeight.w600),
          ),
      ],
    );
  }

  /// How many calls had no cost (with that (i)), and today's and the week's cost.
  static List<Widget> _costNotes(Metrics m) {
    String part(double? usd) => usd == null ? 'unknown' : '${euroDigits(usd, m.eurPerUsd)} €';
    final unknown = m.unknownCostCalls30d;
    return [
      if (unknown > 0)
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(
                unknown == 1 ? '1 call without a cost' : '$unknown calls without a cost',
                style: _note,
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(width: 2),
            const HelpTip(HelpTopic.metricUnknownCost, size: 12, dense: true),
          ],
        ),
      _noteText('today ${part(m.costTodayUsd)} · week ${part(m.cost7dUsd)}'),
    ];
  }

  static Widget _noteText(String text) => Text(text, style: _note, textAlign: TextAlign.center);
}

/// M40 C2, M51 D2, D3: [children] top to bottom. With a height: spaced around (CSS's
/// `justify-content: space-around`): the free height split into one share per child, half a
/// share above the first and below the last, a whole share between two, with a hairline in
/// the middle of each gap. When they don't fit, each keeps its own height, one under another.
/// Without a height: as tall as the children with [gap] between them.
class _EvenShares extends MultiChildRenderObjectWidget {
  const _EvenShares({required super.children});

  static const double gap = 28;

  @override
  RenderObject createRenderObject(BuildContext context) => RenderEvenShares();
}

class _EvenParentData extends ContainerBoxParentData<RenderBox> {}

class RenderEvenShares extends RenderBox
    with
        ContainerRenderObjectMixin<RenderBox, _EvenParentData>,
        RenderBoxContainerDefaultsMixin<RenderBox, _EvenParentData> {
  /// Where the hairlines go, from the top.
  final List<double> _lines = [];

  /// M51 D3: the hairlines' y, from the top, for tests.
  @visibleForTesting
  List<double> get lines => List.unmodifiable(_lines);

  @override
  void setupParentData(RenderBox child) {
    if (child.parentData is! _EvenParentData) child.parentData = _EvenParentData();
  }

  @override
  void performLayout() {
    final width = constraints.maxWidth;
    final heights = <double>[];
    for (var c = firstChild; c != null; c = childAfter(c)) {
      c.layout(BoxConstraints.tightFor(width: width), parentUsesSize: true);
      heights.add(c.size.height);
    }
    final n = heights.length;
    final natural = heights.fold<double>(0, (a, b) => a + b);
    final bounded = constraints.hasBoundedHeight;
    final full = bounded
        ? math.max(constraints.maxHeight, constraints.minHeight)
        : natural + _EvenShares.gap * math.max(0, n - 1);
    final share = !bounded
        ? _EvenShares.gap
        : n == 0
        ? 0.0
        : math.max(0.0, full - natural) / n;
    final tops = <double>[];
    var y = bounded ? share / 2 : 0.0;
    for (final h in heights) {
      tops.add(y);
      y += h + share;
    }
    _lines.clear();
    var i = 0;
    for (var c = firstChild; c != null; c = childAfter(c), i++) {
      (c.parentData! as _EvenParentData).offset = Offset(0, tops[i]);
      if (i > 0) _lines.add(((tops[i - 1] + heights[i - 1]) + tops[i]) / 2);
    }
    size = constraints.constrain(Size(width, full));
  }

  @override
  void paint(PaintingContext context, Offset offset) {
    final line = Paint()..color = GlassColors.hairline;
    for (final y in _lines) {
      context.canvas.drawRect(Rect.fromLTWH(offset.dx, offset.dy + y.roundToDouble(), size.width, 1), line);
    }
    defaultPaint(context, offset);
  }

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) =>
      defaultHitTestChildren(result, position: position);
}

/// One indicator: its picture, then its label and (i), then its lines of detail. In the
/// row under the band every picture gets [pictureHeight], so the labels line up.
class _Indicator extends StatelessWidget {
  const _Indicator({
    required this.id,
    required this.label,
    required this.help,
    required this.picture,
    this.notes = const [],
    this.pictureHeight,
  });

  final String id;
  final String label;
  final HelpTopic help;
  final Widget picture;
  final List<Widget> notes;
  final double? pictureHeight;

  @override
  Widget build(BuildContext context) => Column(
    key: Key(id),
    mainAxisSize: MainAxisSize.min,
    children: [
      KeyedSubtree(
        key: Key('$id-picture'),
        child: pictureHeight == null
            ? picture
            : SizedBox(
                height: pictureHeight,
                child: Center(child: picture),
              ),
      ),
      const SizedBox(height: 8),
      Row(
        key: Key('$id-label'),
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                letterSpacing: 0.3,
                color: GlassColors.text,
              ),
            ),
          ),
          const SizedBox(width: 2),
          HelpTip(help, size: 14, dense: true),
        ],
      ),
      for (final n in notes) Padding(padding: const EdgeInsets.only(top: 2), child: n),
    ],
  );
}

/// [main] with [side] at its right: [side] is [sideWidth] wide, [margin] from the right
/// edge, [inset] from the top and bottom, and as tall as the taller of the two, and of
/// [minHeight] (S1: the sidebar the full height of the page; M36 G2, G3: [main] is the band
/// and the columns, [minHeight] the window's, so the sidebar runs to its foot). [main] gets
/// the rest of the width.
/// M43 F1: [side] is laid out twice on every layout, first without a height, then with it.
/// Nothing in it may change its structure with its constraints: before M42 a LayoutBuilder
/// wrapped the indicators in an Expanded only with a height, so each relayout (each board
/// poll) made new carousel States, and their beat never reached its first turn.
class SideBySide extends MultiChildRenderObjectWidget {
  SideBySide({
    super.key,
    required Widget main,
    required Widget side,
    required this.sideWidth,
    required this.margin,
    required this.inset,
    this.bottomInset,
    this.minHeight = 0,
  }) : super(children: [main, side]);

  final double sideWidth;
  final double margin;
  final double inset;

  /// M46 T1: the margin under [side]; null: [inset].
  final double? bottomInset;
  final double minHeight;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      RenderSideBySide(
          sideWidth: sideWidth, margin: margin, inset: inset, bottomInset: bottomInset ?? inset, minHeight: minHeight);

  @override
  void updateRenderObject(BuildContext context, RenderSideBySide renderObject) => renderObject
    ..sideWidth = sideWidth
    ..margin = margin
    ..inset = inset
    ..bottomInset = bottomInset ?? inset
    ..minHeight = minHeight;
}

class _SideParentData extends ContainerBoxParentData<RenderBox> {}

class RenderSideBySide extends RenderBox
    with
        ContainerRenderObjectMixin<RenderBox, _SideParentData>,
        RenderBoxContainerDefaultsMixin<RenderBox, _SideParentData> {
  RenderSideBySide({
    required double sideWidth,
    required double margin,
    required double inset,
    double? bottomInset,
    double minHeight = 0,
  }) : _sideWidth = sideWidth, // ignore: prefer_initializing_formals
      _bottomInset = bottomInset ?? inset,
      _margin = margin, // ignore: prefer_initializing_formals
      _inset = inset, // ignore: prefer_initializing_formals
      _minHeight = minHeight; // ignore: prefer_initializing_formals

  double _minHeight;
  set minHeight(double v) {
    if (v == _minHeight) return;
    _minHeight = v;
    markNeedsLayout();
  }

  double _sideWidth;
  set sideWidth(double v) {
    if (v == _sideWidth) return;
    _sideWidth = v;
    markNeedsLayout();
  }

  double _margin;
  set margin(double v) {
    if (v == _margin) return;
    _margin = v;
    markNeedsLayout();
  }

  double _bottomInset;
  set bottomInset(double v) {
    if (v == _bottomInset) return;
    _bottomInset = v;
    markNeedsLayout();
  }

  double _inset;
  set inset(double v) {
    if (v == _inset) return;
    _inset = v;
    markNeedsLayout();
  }

  @override
  void setupParentData(RenderBox child) {
    if (child.parentData is! _SideParentData) child.parentData = _SideParentData();
  }

  @override
  void performLayout() {
    final main = firstChild!;
    final side = childAfter(main)!;
    final width = constraints.maxWidth;
    final mainWidth = math.max(0.0, width - _sideWidth - _margin);
    main.layout(BoxConstraints.tightFor(width: mainWidth), parentUsesSize: true);
    // The side as tall as its content first, then stretched to the page.
    side.layout(BoxConstraints.tightFor(width: _sideWidth), parentUsesSize: true);
    final height = math.max(math.max(main.size.height, _minHeight), side.size.height + _inset + _bottomInset);
    side.layout(BoxConstraints.tightFor(width: _sideWidth, height: height - _inset - _bottomInset), parentUsesSize: true);
    (main.parentData! as _SideParentData).offset = Offset.zero;
    (side.parentData! as _SideParentData).offset = Offset(mainWidth, _inset);
    size = constraints.constrain(Size(width, height));
  }

  @override
  void paint(PaintingContext context, Offset offset) => defaultPaint(context, offset);

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) =>
      defaultHitTestChildren(result, position: position);
}
