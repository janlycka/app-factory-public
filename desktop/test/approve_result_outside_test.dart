// M11 D2 (ADR-017 section 7): the result approval of an outside build shows "Built by
// OpenCode" and a "What App Factory could not see" list from `outside.unseen`, with the
// removed items and escaped processes in plain words; nothing of this for a native build.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const unseen = [
  'Its single steps and tool calls: only totals.',
  'Commands it ran. (OpenCode: shell commands are denied.)',
];

Map<String, dynamic> removed({
  int links = 0,
  int linksOut = 0,
  List<String> agentFiles = const [],
  List<String> dotEntries = const [],
}) =>
    {
      'links': links,
      'links_out': linksOut,
      'hard_links': 0,
      'special': 0,
      'agent_files': agentFiles,
      'dot_entries': dotEntries,
      'unlisted': 0,
    };

Map<String, dynamic> invocation(int n, Map<String, dynamic> removed, {int escaped = 0}) => {
      'n': n,
      'exit': 0,
      'killed': false,
      'seconds': 3.5,
      'calls': 2,
      'removed': removed,
      'odd_files': 0,
      'over_limits': false,
      'escaped': escaped,
    };

ResultPending result({Map<String, dynamic>? outside}) => ResultPending.fromJson({
      'kind': 'result',
      'build': {
        'summary': 'Built the page.',
        'outside': ?outside,
      },
      'checks': {'passed': true, 'items': <Object>[]},
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });

Future<void> pumpResult(WidgetTester tester, ResultPending r) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
      home: ApproveResultScreen(client: FakeEngineClient(), runId: 'r1', result: r)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('an OpenCode build: built by, removed items and escaped processes, unseen',
      (tester) async {
    await pumpResult(
      tester,
      result(outside: {
        'builder': 'opencode',
        'version': '2.4.5',
        'invocations': [
          invocation(1, removed(links: 2, linksOut: 1, agentFiles: ['AGENTS.md'])),
          invocation(2, removed(dotEntries: ['.opencode']), escaped: 1),
        ],
        'trace': <Object>[],
        'unseen': unseen,
      }),
    );
    expect(find.text('Built by OpenCode (2.4.5)'), findsOneWidget);
    expect(find.text('Removed 2 links it left (1 pointing outside the build folder).'),
        findsOneWidget);
    expect(find.text('Removed files that give an agent instructions: AGENTS.md.'), findsOneWidget);
    expect(find.text('Removed hidden files or folders: .opencode.'), findsOneWidget);
    expect(find.text('Stopped 1 process it started that had left its group.'), findsOneWidget);
    final unseenSection = find.text('What App Factory could not see (${unseen.length})');
    expect(unseenSection, findsOneWidget);
    await tester.tap(unseenSection);
    await tester.pumpAndSettle();
    for (final line in unseen) {
      expect(find.text('• $line'), findsOneWidget);
    }
  });

  testWidgets('a cut invocation\'s clean-up is counted too', (tester) async {
    await pumpResult(
      tester,
      result(outside: {
        'builder': 'claude-code',
        'version': '',
        'invocations': [invocation(1, removed())],
        'cut': {'removed': removed(agentFiles: ['CLAUDE.md']), 'escaped': 0},
        'unseen': unseen,
      }),
    );
    expect(find.text('Built by Claude Code'), findsOneWidget);
    expect(find.text('Removed files that give an agent instructions: CLAUDE.md.'), findsOneWidget);
  });

  testWidgets('a clean outside build lists no removals but still what was not seen',
      (tester) async {
    await pumpResult(
      tester,
      result(outside: {
        'builder': 'opencode',
        'version': '2.4.5',
        'invocations': [invocation(1, removed())],
        'unseen': unseen,
      }),
    );
    expect(find.byKey(const Key('outside-fact-0')), findsNothing);
    expect(find.textContaining('Removed'), findsNothing);
    expect(find.text('What App Factory could not see (${unseen.length})'), findsOneWidget);
  });

  testWidgets('a native build shows none of it', (tester) async {
    await pumpResult(tester, result());
    expect(find.byKey(const Key('built-by')), findsNothing);
    expect(find.textContaining('Built by'), findsNothing);
    expect(find.textContaining('What App Factory could not see'), findsNothing);
  });
}
