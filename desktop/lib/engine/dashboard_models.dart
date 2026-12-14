// M23 (docs/milestones/M23.criteria.md, ADR-026): what is outstanding, the usage metrics and
// an app's pitch, as the engine's `GET /outstanding`, `GET /metrics` and
// `GET /apps/{id}/pitch` send them. Every parser here is loose: a malformed field is
// dropped or null, never a throw (the dashboard must open whatever the engine sends).

/// The fixed title the engine sends for each kind of item.
const outstandingTitles = {
  'spec': 'Answer the spec',
  'result': 'Approve the result',
  'resume': 'Resume the run',
  'request': 'Start the request',
  'rule': 'Decide on a proposed rule',
  'pitch': 'Look at the pitch',
  'setup': 'Finish the setup',
  'mark_done': 'Mark the idea done in the ideas repo',
};

String? _str(Object? v) => v is String ? v : (v is num ? '$v' : null);
int? _int(Object? v) => v is num ? v.toInt() : null;
double? _double(Object? v) => v is num ? v.toDouble() : null;
DateTime? _time(Object? v) => v is String ? DateTime.tryParse(v) : null;

/// One thing waiting for the person: an approval, a stopped run, a phone request, a
/// proposed rule, an unopened pitch or a red setup row. Titles and details are data.
class Outstanding {
  const Outstanding({
    required this.id,
    required this.kind,
    required this.title,
    this.detail = '',
    this.appId,
    this.runId,
    this.ruleId,
    this.requestId,
    this.since,
  });

  /// Stable for the same item: the session's notifications use it to say "new".
  final String id;

  /// spec | result | resume | request | rule | pitch | setup (a newer engine may send
  /// another kind: shown, opening nothing).
  final String kind;
  final String title;

  /// The app's title, the rule's principle or the setup row's text.
  final String detail;
  final String? appId;
  final String? runId;
  final String? ruleId;
  final String? requestId;
  final DateTime? since;

  /// "Answer the spec — Speedometer".
  String get label => detail.isEmpty ? title : '$title — $detail';

  /// The item in [v], or null when it has no id or kind.
  static Outstanding? tryParse(Object? v) {
    if (v is! Map) return null;
    final id = _str(v['id']), kind = _str(v['kind']);
    if (id == null || id.isEmpty || kind == null || kind.isEmpty) return null;
    return Outstanding(
      id: id,
      kind: kind,
      title: _str(v['title']) ?? outstandingTitles[kind] ?? kind,
      detail: _str(v['detail']) ?? '',
      appId: _str(v['app_id']),
      runId: _str(v['run_id']),
      ruleId: _str(v['rule_id']),
      requestId: _str(v['request_id']),
      since: _time(v['since']),
    );
  }

  /// Every well-formed item in [v], newest first by `since` (items without one last, in
  /// the engine's order). Not a list: none.
  static List<Outstanding> listFrom(Object? v) {
    if (v is! List) return const [];
    final items = [for (final x in v) ?tryParse(x)];
    final indexed = [for (var i = 0; i < items.length; i++) (i, items[i])];
    indexed.sort((a, b) {
      final sa = a.$2.since, sb = b.$2.since;
      if (sa != null && sb != null && sa != sb) return sb.compareTo(sa);
      if (sa == null && sb != null) return 1;
      if (sa != null && sb == null) return -1;
      return a.$1.compareTo(b.$1);
    });
    return [for (final x in indexed) x.$2];
  }
}

/// `GET /metrics`. Null means the engine has no value (none finished, a wrong type):
/// shown as such, never as 0.
class Metrics {
  const Metrics({
    this.runs7d,
    this.delivered7d,
    this.stopped7d,
    this.deliveredRate30d,
    this.costTodayUsd,
    this.cost7dUsd,
    this.cost30dUsd,
    this.unknownCostCalls30d = 0,
    this.modelCalls7d,
    this.localCalls7d,
    this.tokens7d,
    this.medianRunMinutes30d,
    this.apps,
    this.rulesApproved,
    this.daily,
    this.eurPerUsd = defaultEurPerUsd,
    this.vendorTokens7d,
    this.workingHoursTotal,
    this.workingHours7d,
    this.trend,
    this.trendWeeks,
  });

  /// M37 D5: the vendors of [vendorTokens7d], in the order the doughnut draws them.
  static const vendors = ['claude', 'codex', 'grok', 'own'];

  /// The engine's `FACTORY_EUR_PER_USD` default (M35 S1).
  static const defaultEurPerUsd = 0.92;

  factory Metrics.fromJson(Object? v) {
    final j = v is Map ? v : const {};
    final daily = j['daily'];
    final trend = j['trend'];
    final weeks = j['trend_weeks'];
    return Metrics(
      trend: trend is List ? [for (final t in trend) if (t is Map) TrendRun.fromJson(t)] : null,
      trendWeeks: weeks is List ? [for (final w in weeks) if (w is Map) TrendWeek.fromJson(w)] : null,
      daily: daily is List ? [for (final d in daily) if (d is Map) DailyMetrics.fromJson(d)] : null,
      runs7d: _int(j['runs_7d']),
      delivered7d: _int(j['delivered_7d']),
      stopped7d: _int(j['stopped_7d']),
      deliveredRate30d: _double(j['delivered_rate_30d']),
      costTodayUsd: _double(j['cost_today_usd']),
      cost7dUsd: _double(j['cost_7d_usd']),
      cost30dUsd: _double(j['cost_30d_usd']),
      unknownCostCalls30d: _int(j['unknown_cost_calls_30d']) ?? 0,
      modelCalls7d: _int(j['model_calls_7d']),
      localCalls7d: _int(j['local_calls_7d']),
      tokens7d: _int(j['tokens_7d']),
      medianRunMinutes30d: _double(j['median_run_minutes_30d']),
      apps: _int(j['apps']),
      rulesApproved: _int(j['rules_approved']),
      eurPerUsd: switch (_double(j['eur_per_usd'])) {
        final r? when r.isFinite && r > 0 => r,
        _ => defaultEurPerUsd,
      },
      vendorTokens7d: _vendors(j['vendor_tokens_7d']),
      workingHoursTotal: _double(j['working_hours_total']),
      workingHours7d: _double(j['working_hours_7d']),
    );
  }

  /// Every vendor of [vendors] with its tokens (a missing or negative count as 0); null
  /// from an engine before M37.
  static Map<String, int>? _vendors(Object? v) {
    if (v is! Map) return null;
    return {for (final k in vendors) k: switch (_int(v[k])) { final n? when n > 0 => n, _ => 0 }};
  }

  final int? runs7d;
  final int? delivered7d;
  final int? stopped7d;

  /// Delivered / finished over 30 days; null with none finished.
  final double? deliveredRate30d;
  final double? costTodayUsd;
  final double? cost7dUsd;
  final double? cost30dUsd;

  /// Calls in the last 30 days that reported no cost (hard rule 7).
  final int unknownCostCalls30d;
  final int? modelCalls7d;

  /// Calls booked to a server on this computer or the local network.
  final int? localCalls7d;
  final int? tokens7d;

  /// Null with no run finished in 30 days.
  final double? medianRunMinutes30d;
  final int? apps;
  final int? rulesApproved;

  /// M34: the last 14 days, oldest first, today last. Null from an engine before M34.
  final List<DailyMetrics>? daily;

  /// M35 S1: euro per US dollar, from the engine's `FACTORY_EUR_PER_USD`; the default when
  /// an older engine sends none.
  final double eurPerUsd;

  /// M37 D5: the week's tokens by vendor (`claude`, `codex`, `grok`, `own`), from each
  /// booked call's model name. Null from an engine before M37.
  final Map<String, int>? vendorTokens7d;

  /// M37 D7: the hours the factory has worked, all time and in the last 7 days (every
  /// run's span from its start to its end). Null from an engine before M37.
  final double? workingHoursTotal;
  final double? workingHours7d;

  /// M39 T1: the last 12 finished runs, oldest first. Null from an engine before M39.
  final List<TrendRun>? trend;

  /// M39 T1: the last 6 local weeks, this week last. Null from an engine before M39.
  final List<TrendWeek>? trendWeeks;
}

/// M39 T1 (docs/milestones/M39.criteria.md): one finished run of `/metrics`' `trend`.
/// [tokens] is null when none of its calls reported tokens (unknown, never 0).
class TrendRun {
  const TrendRun({
    required this.runId,
    required this.status,
    this.finishedAt,
    this.tokens,
    this.minutes,
    this.fixRounds,
  });

  factory TrendRun.fromJson(Map<dynamic, dynamic> j) => TrendRun(
        runId: _str(j['run_id']) ?? '',
        status: _str(j['status']) ?? '',
        finishedAt: _time(j['finished_at']),
        tokens: _int(j['tokens']),
        minutes: _double(j['minutes']),
        fixRounds: _int(j['fix_rounds']),
      );

  final String runId;

  /// delivered | stopped
  final String status;
  final DateTime? finishedAt;
  final int? tokens;
  final double? minutes;
  final int? fixRounds;

  bool get delivered => status == 'delivered';
}

/// M39 T1: one local week of `/metrics`' `trend_weeks`: the runs finished in it and the
/// medians of their measures, each null when the week has none to measure.
class TrendWeek {
  const TrendWeek({
    required this.weekStart,
    this.finished = 0,
    this.delivered = 0,
    this.deliveredRate,
    this.tokens,
    this.minutes,
    this.fixRounds,
  });

  factory TrendWeek.fromJson(Map<dynamic, dynamic> j) => TrendWeek(
        weekStart: _str(j['week_start']) ?? '',
        finished: _int(j['finished']) ?? 0,
        delivered: _int(j['delivered']) ?? 0,
        deliveredRate: _double(j['delivered_rate']),
        tokens: _double(j['tokens']),
        minutes: _double(j['minutes']),
        fixRounds: _double(j['fix_rounds']),
      );

  /// The week's Monday, "2026-12-07".
  final String weekStart;
  final int finished;
  final int delivered;

  /// Delivered / finished, 0 to 1.
  final double? deliveredRate;

  /// Median tokens of the week's delivered runs.
  final double? tokens;
  final double? minutes;
  final double? fixRounds;
}

/// M34 (docs/milestones/M34.criteria.md, Contract): one local calendar day of `/metrics`'
/// `daily`. A missing count is 0; [costUsd] is the known cost only (calls without a cost
/// are in [unknownCostCalls]); [medianRunMinutes] is null when no run finished that day.
class DailyMetrics {
  const DailyMetrics({
    required this.day,
    this.runs = 0,
    this.delivered = 0,
    this.stopped = 0,
    this.costUsd = 0,
    this.unknownCostCalls = 0,
    this.modelCalls = 0,
    this.localCalls = 0,
    this.tokens = 0,
    this.medianRunMinutes,
  });

  factory DailyMetrics.fromJson(Map<dynamic, dynamic> j) => DailyMetrics(
        day: _str(j['day']) ?? '',
        runs: _int(j['runs']) ?? 0,
        delivered: _int(j['delivered']) ?? 0,
        stopped: _int(j['stopped']) ?? 0,
        costUsd: _double(j['cost_usd']) ?? 0,
        unknownCostCalls: _int(j['unknown_cost_calls']) ?? 0,
        modelCalls: _int(j['model_calls']) ?? 0,
        localCalls: _int(j['local_calls']) ?? 0,
        tokens: _int(j['tokens']) ?? 0,
        medianRunMinutes: _double(j['median_run_minutes']),
      );

  /// "2026-12-12".
  final String day;
  final int runs;
  final int delivered;
  final int stopped;
  final double costUsd;
  final int unknownCostCalls;
  final int modelCalls;
  final int localCalls;
  final int tokens;
  final double? medianRunMinutes;
}

/// `GET /apps/{id}/pitch` and the app's `pitch` field.
class PitchStatus {
  const PitchStatus({
    required this.state,
    this.reason,
    this.pages = 2,
    this.updatedAt,
    this.commit,
    this.opened = false,
  });

  static const states = {'none', 'drawing', 'ready', 'failed'};

  /// The pitch in [v], or null when it is not an object. An unknown state is "none".
  static PitchStatus? tryParse(Object? v) {
    if (v is! Map) return null;
    final state = _str(v['state']);
    return PitchStatus(
      state: states.contains(state) ? state! : 'none',
      reason: _str(v['reason']),
      pages: _int(v['pages']) ?? 2,
      updatedAt: _time(v['updated_at']),
      commit: _str(v['commit']),
      opened: v['opened'] == true,
    );
  }

  /// none | drawing | ready | failed
  final String state;

  /// Why it failed; null otherwise.
  final String? reason;
  final int pages;
  final DateTime? updatedAt;

  /// The `App Factory pitch` commit in the app's repository.
  final String? commit;
  final bool opened;

  bool get isReady => state == 'ready';
  bool get isDrawing => state == 'drawing';
  bool get isFailed => state == 'failed';
}

/// How a delivered app runs here (`GET /apps/{id}`'s `run`): a web app's `index.html` to
/// open in the browser, or a phone app's delivered run to install on a device.
class AppRun {
  const AppRun.web(String this.path)
      : kind = 'web',
        runId = null;
  const AppRun.phone(String this.runId)
      : kind = 'phone',
        path = null;

  /// web | phone
  final String kind;

  /// The absolute path of the delivered `index.html` (web).
  final String? path;

  /// The delivered run (phone).
  final String? runId;

  bool get isWeb => kind == 'web';
  bool get isPhone => kind == 'phone';

  /// The run in [v], or null when it is missing or malformed (an unknown kind, an empty
  /// or missing path or run id, a path that is not absolute).
  static AppRun? tryParse(Object? v) {
    if (v is! Map) return null;
    switch (v['kind']) {
      case 'web':
        final path = v['path'];
        return path is String && path.startsWith('/') ? AppRun.web(path) : null;
      case 'phone':
        final runId = v['run_id'];
        return runId is String && runId.isNotEmpty ? AppRun.phone(runId) : null;
    }
    return null;
  }
}
