// Plain words for what the engine sends (brief section 7: "idea", "spec", "build",
// "review", "rule"; no specialist terms on screen).
import '../engine/models.dart';
import 'dates.dart';

String formatDuration(int? ms) {
  if (ms == null) return 'time unknown';
  if (ms < 1000) return '$ms ms';
  if (ms < 60000) return '${(ms / 1000).toStringAsFixed(1)} s';
  final m = ms ~/ 60000, s = (ms % 60000) ~/ 1000;
  return '$m min $s s';
}

/// A time as local "HH:MM:SS".
String clockWords(DateTime t) {
  final l = t.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(l.hour)}:${two(l.minute)}:${two(l.second)}';
}

String statusWords(String status) => switch (status) {
      'running' => 'running',
      'waiting' => 'waiting for your answer',
      'stopped' => 'stopped',
      'delivered' => 'delivered',
      'interrupted' => 'interrupted (can be resumed)',
      'discarded' => 'deleted',
      _ => status,
    };

/// M29 A2: a run's status on its chip, capitalised, as short as a chip wants.
String statusChipWords(String status) => switch (status) {
      'running' => 'Running',
      'waiting' => 'Waiting for you',
      'stopped' => 'Stopped',
      'delivered' => 'Delivered',
      'interrupted' => 'Interrupted',
      'discarded' => 'Deleted',
      '' => 'Unknown',
      _ => status[0].toUpperCase() + status.substring(1),
    };

String outcomeWords(String outcome) => switch (outcome) {
      'ok' => 'ok',
      'failed' => 'failed',
      'killed' => 'cut off',
      'capped' => 'stopped at a limit',
      _ => outcome,
    };

/// A stage id in plain words when no graph label is at hand ("approve_spec" ->
/// "approve spec").
String stageWords(String? id, [EngineGraph? graph]) {
  if (id == null) return '-';
  return graph?.labelOf(id) ?? id.replaceAll('_', ' ');
}

/// Every stop reason the engine can give a run (M24 B3): the engine's `caps.STOP_REASONS`,
/// copied; `engine/tests/test_m24_busy_server.py` checks the two lists are the same. `{...}`
/// stands for a value known only at run time.
const stopReasons = <String>[
  'cap:retries',
  'cap:steps',
  'cap:time',
  'cap:cost',
  'daily taste cost cap reached',
  'refused:meter',
  'refused:not-approved',
  'spec-rejected',
  'workspace changed outside the factory',
  'loop: a file went back to an earlier state twice',
  'loop: the same tool call {n} times',
  'loop: the same check failed {n} times with the same error',
  'stall: {n} steps with no new criterion passing',
  'the builder changed the criteria tests twice',
  'builder: {name} not found',
  'builder: web-small only',
  'workspace: holds a link or an agent file',
  'workspace: .git could not be held',
  'workspace: an instruction file above the workspace',
  'flutter: the skeleton could not be made',
  'flutter: {item}',
  'red first: pub get --offline failed',
  'criterion {id} passes on an empty app',
  'the criteria tests do not compile',
];

/// Plain words for each of [stopReasons]; `$1` is the value the reason carries.
const _stopWhy = <String, String>{
  'cap:steps': 'the run reached its limit on steps',
  'cap:time': 'the run reached its time limit',
  'cap:cost': 'the run reached its cost limit',
  'daily taste cost cap reached': "today's cost limit for reviews was reached",
  'refused:meter': 'the cost of a model call could not be recorded, so nothing more was sent',
  'refused:not-approved': 'a step needed your approval and did not have it',
  'spec-rejected': 'you rejected the spec',
  'workspace changed outside the factory': "the app's folder was changed outside App Factory",
  'loop: a file went back to an earlier state twice':
      'the build went in circles: a file went back to an earlier state twice',
  'loop: the same tool call {n} times':
      'the build went in circles: the same tool call \$1 times',
  'loop: the same check failed {n} times with the same error':
      'the build went in circles: the same check failed \$1 times the same way',
  'stall: {n} steps with no new criterion passing':
      'the build made no progress: \$1 steps with no new criterion passing',
  'the builder changed the criteria tests twice': 'the builder changed the criteria tests twice',
  'builder: {name} not found': 'the builder "\$1" is not installed on this computer',
  'builder: web-small only': 'this builder builds small web pages only',
  'workspace: holds a link or an agent file': "the app's folder holds a link or an agent file",
  'workspace: .git could not be held':
      "the app's version history could not be kept safe during the build",
  'workspace: an instruction file above the workspace':
      "an instruction file lies in a folder above the app's folder",
  'flutter: the skeleton could not be made': "the phone app's starting files could not be made",
  'flutter: {item}': 'this computer is not ready for phone apps (missing: \$1)',
  'red first: pub get --offline failed':
      "the phone app's packages could not be fetched before the build",
  'criterion {id} passes on an empty app':
      'criterion \$1 passes on an empty app, so it checks nothing',
  'the criteria tests do not compile': 'the criteria tests do not compile',
};

final _codeLike = RegExp(r'^[a-z][a-z_-]*:');

RegExp _templateRegExp(String template) {
  final parts = template.split(RegExp(r'\{[^}]*\}'));
  return RegExp('^${parts.map(RegExp.escape).join('(.+)')}\$');
}

/// Why a run stopped, in plain words, without a leading "Stopped" (M24 B3). [failures]
/// is how many times the last stage failed in a row, when known (see [retryFailures]).
/// A reason this version does not know is shown as sent when it reads as words, and
/// never when it looks like a code ("cap:…").
String stopWhy(String? reason, {int? failures}) {
  if (reason == null || reason.trim().isEmpty) return 'no reason given';
  if (reason == 'cap:retries') {
    // M24 review fix 6: the real count from the run's failed rows; 1 when retries are off.
    if (failures == 1) return "a step failed (retries are off, see the run's details)";
    final times = failures == null || failures < 1 ? 'several' : '$failures';
    return "a step failed $times times in a row (see the run's details)";
  }
  for (final template in stopReasons) {
    final match = _templateRegExp(template).firstMatch(reason);
    if (match == null) continue;
    final words = _stopWhy[template];
    if (words == null) break;
    return words.replaceAll(r'$1', match.groupCount > 0 ? match.group(1)! : '');
  }
  if (_codeLike.hasMatch(reason)) return "a reason this version does not know (see the run's details)";
  return reason;
}

/// The engine's fixed reason for a call cut by a timeout (M24 B2).
const serverTimedOut = 'the model server timed out';

/// The pause before a retry from a `stage_finished` event's `wait` (M24 B1): "" when there
/// was none; else ", then waited 5 s (why)" or, when the time cap was too near,
/// ", no time left to wait 15 s (why)".
String waitWords(Object? wait) {
  if (wait is! Map) return '';
  final why = wait['why'] is String ? ' (${wait['why']})' : '';
  final seconds = wait['seconds'];
  final needed = wait['needed'];
  String secs(Object? v) => v is num ? '${v % 1 == 0 ? v.toInt() : v} s' : 'a while';
  if (wait['cut_short'] == true) return ', the wait before the retry was cut short$why';
  if (needed != null && (seconds == null || seconds == 0)) {
    return ', no time left to wait ${secs(needed)}$why';
  }
  return ', then waited ${secs(seconds)}$why';
}

/// "Stopped: …" for a run's stop reason (M24 B3).
String stopWords(String? reason, {int? failures}) =>
    'Stopped: ${stopWhy(reason, failures: failures)}';

/// How many attempts of the last failed stage and round failed (the N of `cap:retries`);
/// null when no attempt failed.
int? retryFailures(List<StageRow> stages) {
  StageRow? last;
  for (final s in stages) {
    if (s.outcome == 'failed') last = s;
  }
  if (last == null) return null;
  return stages
      .where((s) => s.stage == last!.stage && s.round == last.round && s.outcome == 'failed')
      .length;
}

String _approvalWords(String? kind, String? decision) {
  // ADR-014: an adjust on the spec approval asks for the picked layout to be redrawn.
  if (kind == 'spec' && decision == 'adjust') return 'Layout redrawn on request';
  final what = switch (kind) {
    'spec' => 'Spec',
    'result' => 'Result',
    'install' => 'Install on a device', // ADR-021 section 1
    'mark_done' => 'Marking the idea done in the ideas repo', // ADR-033
    _ => 'Publishing',
  };
  final how = switch (decision) {
    'approve' => 'approved',
    'reject' => 'rejected',
    'accept' => 'accepted',
    'correct' => 'corrected',
    'decline' => 'declined',
    _ => decision ?? 'answered',
  };
  return '$what $how';
}

/// One line of the stage log.
String eventLine(EngineEvent e, [EngineGraph? graph]) {
  final stage = stageWords(e.stage, graph);
  final round = (e.data['round'] as int?) ?? 0;
  final roundText = round > 0 ? ' (fix round $round)' : '';
  switch (e.type) {
    case 'run_started':
      return 'Run started';
    case 'stage_started':
      return '$stage started$roundText';
    case 'stage_finished':
      final d = e.data;
      final cost = Cost(d.containsKey('cost_usd') && d['cost_usd'] == null
              ? null
              : (d['cost_usd'] as num?)?.toDouble() ?? 0,
          (d['unknown_calls'] as int?) ?? 0);
      final line = '$stage finished$roundText: ${outcomeWords('${d['outcome'] ?? 'ok'}')}, '
          '${formatDuration(d['duration_ms'] as int?)}, cost ${cost.label}';
      // M24: a timeout in words, and the pause before the retry.
      final timedOut = d['error'] == serverTimedOut ? ' ($serverTimedOut)' : '';
      return '$line$timedOut${waitWords(d['wait'])}';
    case 'waiting_for_approval':
      return 'Waiting for your answer on the ${e.data['kind'] == 'spec' ? 'spec' : 'result'}';
    case 'approval_given':
      return _approvalWords(e.data['kind'] as String?, e.data['decision'] as String?);
    case 'layouts_failed':
      final reason = '${e.data['reason'] ?? ''}'.trim();
      return reason.isEmpty ? 'No layouts this time' : 'No layouts this time: $reason';
    case 'layout_picked':
      return 'Layout picked: ${e.data['name'] ?? ''}';
    case 'precedents_keyword_only':
      // ADR-015 section 3: the plan stage fell back to keyword search.
      const line = 'Similar earlier builds found by keyword only';
      final reason = '${e.data['reason'] ?? ''}'.trim();
      if (reason.isEmpty) return line;
      final why = switch (reason) {
        'no-embeddings' => 'this server has no embeddings',
        'deadline' => 'the embedding call took too long',
        'host' || 'transport' || 'http' || 'reply' => 'the embedding call failed',
        final other => other,
      };
      return '$line ($why)';
    case 'run_resumed':
      return 'Run resumed';
    case 'run_stopped':
      return 'Run stopped: ${stopWhy(e.data['reason'] as String?)}';
    case 'run_finished':
      return 'Run finished: ${e.data['outcome'] ?? ''}';
    case 'guard_stop':
      final kind = e.data['kind'];
      if (kind == null) return 'Build stopped by the guard';
      final detail = e.data['detail'];
      final why = switch ('$kind') {
        'loop:file' => 'a file went back to an earlier state',
        'loop:call' => 'the same tool call was repeated',
        'loop:check' => 'the same check failed the same way',
        'stall' => 'no new criterion passed for a while',
        'tests:changed' => 'the criteria tests were changed',
        _ => 'the build went wrong',
      };
      return 'Build stopped: $why${detail == null || '$detail'.isEmpty ? '' : ' ($detail)'}';
    case 'done_refused':
      final failing = e.data['failing'];
      return failing is List && failing.isNotEmpty
          ? 'Build said it was done; criteria still failing: ${failing.join(', ')}'
          : 'Build said it was done; criteria still failing';
    default:
      return '${e.type.replaceAll('_', ' ')} $stage';
  }
}

/// A rule's group in plain words.
String groupWords(String? group) => switch (group) {
      'taste' => 'Taste',
      'house' => 'House',
      _ => 'no group',
    };

/// Where a rule can be checked from (`checkable_from`).
String checkableWords(String v) => switch (v) {
      'diff' => 'the code',
      'screenshot' => 'a screenshot',
      'both' => 'the code and a screenshot',
      'neither' => 'cannot be checked',
      _ => v,
    };

/// A rule's source: "From run r-1, 2026-12-04".
String sourceWords(Rule r) {
  // M27 N2: the date as dd.MM.yy; the raw text when it does not parse.
  final day = DateTime.tryParse(r.source.date);
  final date = r.source.date.isEmpty ? '' : ', ${day == null ? r.source.date : shortDay(day)}';
  return 'From ${r.source.from}$date';
}

/// A timestamp from the engine as "2026-12-04 23:10"; the raw text when it does not parse.
String timeWords(String at) {
  final t = DateTime.tryParse(at)?.toLocal();
  if (t == null) return at;
  String two(int n) => n.toString().padLeft(2, '0');
  return '${t.year}-${two(t.month)}-${two(t.day)} ${two(t.hour)}:${two(t.minute)}';
}

/// Any step or expectation this app does not know: its keys and values, as plain text.
String _other(Map<String, dynamic> m) =>
    [for (final e in m.entries) e.value == true ? e.key : '${e.key} ${e.value}'].join(' ');

/// One step of a criterion (ADR-009 payloads): `fill #new with "milk"`.
String stepWords(Map<String, dynamic> s) {
  if (s.containsKey('fill')) return 'fill ${s['fill']} with "${s['value'] ?? ''}"';
  if (s.containsKey('press')) return 'press ${s['key'] ?? ''} in ${s['press']}';
  if (s.containsKey('click')) return 'click ${s['click']}';
  if (s.containsKey('reload')) return 'reload the page';
  return _other(s);
}

/// One expectation of a criterion: `ul li contains "milk"`, `ul li: exactly 1`.
String expectWords(Map<String, dynamic> x) {
  if (x.containsKey('visible')) return '${x['visible']} is visible';
  if (x.containsKey('absent')) return '${x['absent']} is absent';
  if (x.containsKey('text')) return '${x['text']} contains "${x['contains'] ?? ''}"';
  if (x.containsKey('count')) return '${x['count']}: exactly ${x['equals']}';
  return _other(x);
}

/// A criterion's steps and expectations as two plain lines ("Do: ...", "Then: ...").
String criterionWords(Criterion c) => [
      if (c.steps.isNotEmpty) 'Do: ${c.steps.map(stepWords).join(', ')}',
      if (c.expect.isNotEmpty) 'Then: ${c.expect.map(expectWords).join(', ')}',
    ].join('\n');

/// "Built on: A, B (demo)" for a run's precedents (ADR-015 section 5); null when there are
/// none. An own entry is unmarked; any other source is shown in brackets as it is.
String? builtOnWords(List<Precedent> precedents) {
  if (precedents.isEmpty) return null;
  final names = [
    for (final p in precedents)
      p.source == null || p.source!.isEmpty || p.source == 'own' ? p.title : '${p.title} (${p.source})',
  ];
  return 'Built on: ${names.join(', ')}';
}

/// Shown beside a builder the engine cannot use for this run (ADR-017 section 2.2).
const builderNotFound = 'not found on this computer';

/// Under the target a spec was not shaped for (ADR-019 section 12): there is no switch,
/// only a new idea. The phone target names the words that ask for it.
String otherTargetWords(TargetOption t) => t.name == flutterTarget
    ? "To build this as ${t.label}, start a new idea and say so "
        "(for example 'Flutter' or 'phone app')."
    : 'To build this as ${t.label}, start a new idea and say so.';

/// A phone app with no outside builder found (ADR-019 section 0: Flutter forces one).
const noOutsideBuilder =
    'A phone app needs an outside builder (OpenCode or Claude Code), and none was found '
    'on this computer.';

/// Above a phone app's missing items at the spec approval.
const targetMissingHeading = 'This computer is not ready to build a phone app:';

/// Above "Check again" on a blocked phone spec (review F3).
const recheckHint = 'Fixed it? Check again; your edits stay.';

/// When a recheck finds the run no longer waiting for this spec (review F3).
const recheckNotWaiting = 'This run is no longer waiting for the spec. Go back to the run.';

/// The caption of a phone app's screenshot at the result approval (ADR-019 section 12).
const phoneShotCaption = 'First screen on the Android emulator';

/// The line about the criteria tests of a phone app (ADR-019 section 12), with "restored
/// N times" only when N > 0.
String criteriaTestsWords(int restored) {
  const base = 'Criteria tests written by App Factory before the build';
  if (restored <= 0) return base;
  return '$base, restored ${restored == 1 ? '1 time' : '$restored times'}';
}

/// A seconds figure as on a check line ("21.4 s").
String secondsWords(double s) => '${s.toStringAsFixed(1)} s';

/// An outside builder's name as people know it ("OpenCode", "Claude Code").
String builderLabel(String name) => switch (name) {
      'opencode' => 'OpenCode',
      'claude-code' => 'Claude Code',
      'native' => 'Built-in builder',
      _ => name,
    };

String _count(int n, String one, String many) => n == 1 ? '1 $one' : '$n $many';

/// What App Factory removed or stopped after an outside builder's invocations (ADR-017
/// sections 6.1 and 7), one plain line each; nothing when there was nothing.
List<String> outsideFactsWords(OutsideBuild o) => [
      if (o.links > 0)
        'Removed ${_count(o.links, 'link', 'links')} it left'
            '${o.linksOut > 0 ? ' (${o.linksOut} pointing outside the build folder)' : ''}.',
      if (o.hardLinks > 0) 'Removed ${_count(o.hardLinks, 'hard-linked file', 'hard-linked files')}.',
      if (o.special > 0) 'Removed ${_count(o.special, 'special file', 'special files')}.',
      if (o.agentFiles.isNotEmpty)
        'Removed files that give an agent instructions: ${o.agentFiles.join(', ')}.',
      if (o.dotEntries.isNotEmpty) 'Removed hidden files or folders: ${o.dotEntries.join(', ')}.',
      if (o.unlisted > 0) 'Removed ${_count(o.unlisted, 'more entry', 'more entries')}, not listed.',
      if (o.oddFiles > 0)
        'Kept ${_count(o.oddFiles, 'file', 'files')} of a type the built-in builder does not write.',
      if (o.overLimits) 'The build is larger than the built-in builder may make; kept.',
      if (o.escaped > 0)
        'Stopped ${_count(o.escaped, 'process', 'processes')} it started that had left its group.',
    ];
