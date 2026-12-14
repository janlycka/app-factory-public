// M39 (docs/milestones/M39.criteria.md) replaced the chart with the trend tiles
// (m39_trend_test.dart); what is left here: `daily` still parses, and an engine without it
// shows no chart. The original criterion, for the record:
// M34 D4 (docs/milestones/M34.criteria.md): under "Usage", above the table, a small line
// chart of the 14 days: one smooth line per metric, each scaled to its own maximum, eight
// colours no two alike (RGB distance at least 60), a legend naming each line beside a swatch
// in its colour. A metric that is zero every day lies flat at the bottom; an engine without
// `daily` shows no chart and the table as before.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';
import 'fake_engine_client.dart';

/// 14 days ending 12 December; tokens zero every day.
List<DailyMetrics> fortnight() => [
      for (var i = 0; i < 14; i++)
        DailyMetrics(
          day: '2026-12-${(i + 1).toString().padLeft(2, '0')}',
          runs: i % 4,
          delivered: i % 3,
          stopped: i % 2,
          costUsd: i * 0.1,
          modelCalls: 10 + i,
          localCalls: i,
          tokens: 0,
          medianRunMinutes: i.isEven ? 12.0 + i : null,
        ),
    ];

Metrics withDaily(List<DailyMetrics>? daily) => Metrics(
      runs7d: metrics.runs7d,
      delivered7d: metrics.delivered7d,
      stopped7d: metrics.stopped7d,
      deliveredRate30d: metrics.deliveredRate30d,
      costTodayUsd: metrics.costTodayUsd,
      cost7dUsd: metrics.cost7dUsd,
      cost30dUsd: metrics.cost30dUsd,
      modelCalls7d: metrics.modelCalls7d,
      localCalls7d: metrics.localCalls7d,
      tokens7d: metrics.tokens7d,
      medianRunMinutes30d: metrics.medianRunMinutes30d,
      daily: daily,
    );

void main() {
  test('the daily list parses loosely: oldest first, a missing count 0, a missing median null', () {
    final m = Metrics.fromJson({
      'runs_7d': 2,
      'daily': [
        {'day': '2026-12-11', 'runs': 3, 'delivered': 1, 'stopped': 1, 'cost_usd': 0.42,
         'unknown_cost_calls': 2, 'model_calls': 57, 'local_calls': 50, 'tokens': 812345,
         'median_run_minutes': 14.5, 'extra': 'ignored'},
        {'day': '2026-12-12', 'runs': 'x'},
        'not a day',
      ],
    });
    expect(m.runs7d, 2);
    expect(m.daily!.length, 2);
    final d = m.daily!.first;
    expect([d.day, d.runs, d.delivered, d.stopped, d.costUsd, d.unknownCostCalls, d.modelCalls,
        d.localCalls, d.tokens, d.medianRunMinutes],
        ['2026-12-11', 3, 1, 1, 0.42, 2, 57, 50, 812345, 14.5]);
    expect(m.daily!.last.runs, 0);
    expect(m.daily!.last.medianRunMinutes, isNull);
    expect(Metrics.fromJson({'runs_7d': 2}).daily, isNull);
  });

  testWidgets('an engine without daily: no chart, the metrics as before (M35: in the sidebar)', (tester) async {
    await pumpShell(tester, FakeEngineClient()..metricsValue = metrics);
    expect(find.byKey(const Key('usage-chart')), findsNothing);
    expect(find.byKey(const Key('indicator-runs')), findsOneWidget);
  });
}
