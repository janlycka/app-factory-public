// M23 test helpers: a fake engine with one item of every kind and the views they open, and
// the shell pumped with a fake system notifier.
import 'dart:io';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/notifications.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const resultPending = {
  'kind': 'result',
  'target': 'web-small',
  'build': {'summary': 'Built a speedometer'},
  'checks': {
    'passed': true,
    'items': [
      {'name': 'launches', 'passed': true},
    ],
  },
  'assumptions': <String>[],
  'cost': {'known_usd': 0.25, 'unknown_calls': 0},
};

const specPending = {
  'kind': 'spec',
  'spec': {'title': 'Speedometer', 'text': 'Shows the speed.'},
  'questions': <String>[],
};

/// One item of every kind, and the runs, app and request they point to.
FakeEngineClient everyKind() {
  final fake = FakeEngineClient(
    views: {
      'r-spec': RunView(
        summary: summary('r-spec', status: 'waiting', stage: 'approve_spec', appId: 'a-1'),
        stages: const [],
        waitingFor: 'spec',
        pending: specPending,
      ),
      'r-result': RunView(
        summary: summary('r-result', status: 'waiting', stage: 'approve_result', appId: 'a-2'),
        stages: const [],
        waitingFor: 'result',
        pending: resultPending,
      ),
      'r-stopped': RunView(
        summary: summary('r-stopped', status: 'stopped', stage: 'build', appId: 'a-3',
            stopReason: 'cap: steps'),
        stages: const [],
      ),
    },
  );
  fake
    ..outstandingList = [
      item('spec', runId: 'r-spec', appId: 'a-1', detail: 'Speedometer',
          since: DateTime.utc(2026, 12, 11, 12, 20)),
      item('result', runId: 'r-result', appId: 'a-2', detail: 'Timer',
          since: DateTime.utc(2026, 12, 11, 12, 10)),
      item('resume', runId: 'r-stopped', appId: 'a-3', detail: 'Notes',
          since: DateTime.utc(2026, 12, 11, 12)),
      item('request', id: 'request:a-2:4', appId: 'a-2', requestId: '4', detail: 'Timer',
          since: DateTime.utc(2026, 12, 11, 11)),
      item('rule', id: 'rule:learned-001', appId: null, ruleId: 'learned-001',
          detail: 'Buttons say what they do.', since: DateTime.utc(2026, 12, 11, 10)),
      item('pitch', id: 'pitch:a-3', appId: 'a-3', detail: 'Notes',
          since: DateTime.utc(2026, 12, 11, 9)),
      item('setup', id: 'setup:model', appId: null, detail: 'Model server answers',
          since: DateTime.utc(2026, 12, 11, 8)),
    ]
    ..ruleList = [makeRule('learned-001', principle: 'Buttons say what they do.')]
    ..appList = [
      appSummary('a-1', title: 'Speedometer', state: 'building',
          updatedAt: DateTime.utc(2026, 12, 11, 12, 20)),
      appSummary('a-2', title: 'Timer', updatedAt: DateTime.utc(2026, 12, 11, 12, 10)),
      appSummary('a-3', title: 'Notes', state: 'stopped', updatedAt: DateTime.utc(2026, 12, 11, 12)),
    ]
    ..appViews['a-1'] = appView('a-1', title: 'Speedometer', state: 'building')
    ..appViews['a-2'] = appView('a-2', title: 'Timer',
        waiting: [const WaitingRequest(requestId: '4', kind: 'feature', title: 'Add a lap button')])
    ..appViews['a-3'] = appView('a-3', title: 'Notes', state: 'stopped')
    ..setupValue = const SetupStatus(complete: false, items: []);
  return fake;
}

/// A fake `notify-send`: `which` answers [installed]; every call is recorded.
class FakeProcesses {
  FakeProcesses({this.installed = true});
  bool installed;
  final List<List<String>> calls = [];

  Future<ProcessResult> run(String executable, List<String> arguments) async {
    calls.add([executable, ...arguments]);
    if (executable == 'which') {
      return ProcessResult(0, installed ? 0 : 1, installed ? '/usr/bin/notify-send\n' : '', '');
    }
    return ProcessResult(0, 0, '', '');
  }

  List<List<String>> get notifications => [for (final c in calls) if (c.first == 'notify-send') c];
}

/// The shell alone in a MaterialApp without page transitions, as the app has it.
Future<void> pumpShell(
  WidgetTester tester,
  FakeEngineClient fake, {
  FakeProcesses? processes,
  bool systemNotifications = true,
  Size size = const Size(1600, 1200),
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData(pageTransitionsTheme: noPageTransitions),
      home: HomeShell(
        client: fake,
        systemNotifier: processes == null ? null : SystemNotifier(run: processes.run),
        systemNotifications: systemNotifications,
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}
