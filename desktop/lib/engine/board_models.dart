// M34 D5 (docs/milestones/M34.criteria.md, ADR-031): `GET /board`, Jan's board script's JSON
// as the engine passes it through ({"board": {...}, "read_at": "..."}). The shape is the
// skill shelf's `orchestrate/scripts/board.py --json`. Every parser is loose: a missing or
// mistyped field is null or empty, an extra one is ignored, never a throw. Every string here
// is data from outside the engine: shown as plain text only.

String? _s(Object? v) => v is String ? v : (v is num ? '$v' : null);
double? _d(Object? v) => v is num ? v.toDouble() : null;
bool _b(Object? v) => v == true;
DateTime? _t(Object? v) => v is String ? DateTime.tryParse(v) : null;
List<Map<dynamic, dynamic>> _maps(Object? v) => [if (v is List) for (final x in v) if (x is Map) x];

/// The whole board, as read at [readAt].
class BoardView {
  const BoardView({
    this.now,
    this.readAt,
    this.accounts = const [],
    this.running = const [],
    this.runners = const [],
    this.budgetTool = false,
  });

  /// From the engine's answer: the script's JSON under `board`, the time under `read_at`.
  factory BoardView.fromResponse(Object? v) {
    final j = v is Map ? v : const {};
    return BoardView.fromJson(j['board'], readAt: _t(j['read_at']));
  }

  factory BoardView.fromJson(Object? v, {DateTime? readAt}) {
    final j = v is Map ? v : const {};
    return BoardView(
      now: _t(j['now']),
      readAt: readAt,
      accounts: [for (final a in _maps(j['accounts'])) BoardAccount.fromJson(a)],
      running: [for (final r in _maps(j['running'])) BoardWork.fromJson(r)],
      runners: [for (final r in _maps(j['runners'])) BoardRunner.fromJson(r)],
      budgetTool: _b(j['budget_tool']),
    );
  }

  /// The script's clock; resets are counted from it.
  final DateTime? now;
  final DateTime? readAt;
  final List<BoardAccount> accounts;
  final List<BoardWork> running;
  final List<BoardRunner> runners;

  /// Whether the budget tool answered (no accounts without it).
  final bool budgetTool;
}

/// One subscription: what is left of it (the tightest window), the reserve held back.
class BoardAccount {
  const BoardAccount({
    this.worker,
    this.plan,
    this.left,
    this.reserve,
    this.room,
    this.windows = const [],
    this.stale = false,
    this.isSelf = false,
    this.updated,
  });

  factory BoardAccount.fromJson(Map<dynamic, dynamic> j) => BoardAccount(
        worker: _s(j['worker']),
        plan: _s(j['plan']),
        left: _d(j['left']),
        reserve: _d(j['reserve']),
        room: _d(j['room']),
        windows: [for (final w in _maps(j['windows'])) BoardWindow.fromJson(w)],
        stale: _b(j['stale']),
        isSelf: _b(j['self']),
        updated: _t(j['updated']),
      );

  final String? worker;
  final String? plan;

  /// Per cent left, 0–100; null unknown.
  final double? left;
  final double? reserve;
  final double? room;
  final List<BoardWindow> windows;
  final bool stale;

  /// The account this session runs on.
  final bool isSelf;
  final DateTime? updated;

  /// The window that sets [left]: the one with the least left. Null without one.
  BoardWindow? get tightest => _tightestOf(windows);

  /// M35 L1: the short window ("5 hours"); null when the account has none.
  BoardWindow? get fiveHour => _of(WindowKind.fiveHour);

  /// M35 L1: the weekly window ("7 days"); null when the account has none.
  BoardWindow? get week => _of(WindowKind.week);

  /// The tightest window of [kind]; the first of them when none says what is left.
  BoardWindow? _of(WindowKind kind) {
    final all = [for (final w in windows) if (w.kind == kind) w];
    return _tightestOf(all) ?? (all.isEmpty ? null : all.first);
  }

  static BoardWindow? _tightestOf(List<BoardWindow> windows) {
    BoardWindow? best;
    for (final w in windows) {
      if (w.left == null) continue;
      if (best == null || w.left! < best.left!) best = w;
    }
    return best;
  }
}

/// What a window measures, from its name: hours (the 5 h window), days or a week, or other.
enum WindowKind { fiveHour, week, other }

final _hours = RegExp(r'hour|\d\s*h\b');
final _days = RegExp(r'day|week|\d\s*d\b');

/// One usage window of an account ("5 hours", "7 days").
class BoardWindow {
  const BoardWindow({this.name, this.used, this.left, this.resets, this.fresh = false});

  factory BoardWindow.fromJson(Map<dynamic, dynamic> j) => BoardWindow(
        name: _s(j['name']),
        used: _d(j['used']),
        left: _d(j['left']),
        resets: _t(j['resets']),
        fresh: _b(j['fresh']),
      );

  final String? name;
  final double? used;
  final double? left;
  final DateTime? resets;

  /// Already reset: it starts again on the next use.
  final bool fresh;

  /// M35 L1: "5 hours" and "5h" are [WindowKind.fiveHour]; "7 days", "weekly" are
  /// [WindowKind.week]; any other name is [WindowKind.other].
  WindowKind get kind {
    final n = (name ?? '').toLowerCase();
    if (_hours.hasMatch(n)) return WindowKind.fiveHour;
    if (_days.hasMatch(n)) return WindowKind.week;
    return WindowKind.other;
  }
}

/// Something running now: an agent in a folder.
class BoardWork {
  const BoardWork({this.agent, this.project, this.branch, this.elapsedS, this.last, this.resumed = false});

  factory BoardWork.fromJson(Map<dynamic, dynamic> j) => BoardWork(
        agent: _s(j['agent']),
        project: _s(j['project']),
        branch: _s(j['branch']),
        elapsedS: _d(j['elapsed_s']),
        last: _s(j['last']),
        resumed: _b(j['resumed']),
      );

  final String? agent;
  final String? project;
  final String? branch;
  final double? elapsedS;
  final String? last;
  final bool resumed;
}

/// A series runner's log: its last event, and when it wakes if asleep at a limit.
class BoardRunner {
  const BoardRunner({this.log, this.at, this.last, this.wakes, this.finished = false});

  factory BoardRunner.fromJson(Map<dynamic, dynamic> j) => BoardRunner(
        log: _s(j['log']),
        at: _t(j['at']),
        last: _s(j['last']),
        wakes: _t(j['wakes']),
        finished: _b(j['finished']),
      );

  final String? log;
  final DateTime? at;
  final String? last;
  final DateTime? wakes;
  final bool finished;

  /// The runner's name: the folder its log is in ("…/m34/runner.log" → "m34").
  String get name {
    final parts = (log ?? '').split('/')..removeWhere((p) => p.isEmpty);
    if (parts.length >= 2) return parts[parts.length - 2];
    return parts.isEmpty ? 'runner' : parts.last;
  }
}
