// M34 D5 (docs/milestones/M34.criteria.md, ADR-031): under the Usage table, the "Live" board
// from `GET /board`: the accounts (plan, % left, reserve, next reset), what is running
// (agent, project, branch, elapsed) and the runners. Read every 5 s while the Dashboard is
// shown and not after it is left; a 404 shows no section; an error one line. Every text from
// the board is plain text.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';
import 'm23_client_test.dart' show clientWith;
import 'm23_dashboard_test.dart' show metrics, sectionText;
import 'm23_helpers.dart';

/// The shape of Jan's board.py --json (12 December), with an extra field and markup in a
/// project name.
final boardJson = {
  'now': '2026-12-12T22:00:00+01:00',
  'accounts': [
    {
      'worker': 'claude-bootcamp',
      'plan': 'Claude Max 5x',
      'left': 50.0,
      'reserve': 5.0,
      'room': 45.0,
      'windows': [
        {'name': '5 hours', 'used': 0.0, 'left': 100.0, 'resets': '2026-12-13T02:10:00Z', 'fresh': false},
        {'name': '7 days', 'used': 50.0, 'left': 50.0, 'resets': '2026-12-14T21:00:00Z', 'fresh': false},
      ],
      'stale': false,
      'updated': '2026-12-12T21:30:10Z',
      'self': true,
      'something_new': [1, 2],
    },
    {
      'worker': 'codex',
      'plan': 'ChatGPT Plus',
      'left': 3.0,
      'reserve': 10.0,
      'room': 0.0,
      'windows': [
        {'name': '5 hours', 'used': 97.0, 'left': 3.0, 'resets': '2026-12-12T23:30:00+01:00', 'fresh': false},
      ],
      'stale': true,
    },
    {'worker': 'grok'},
  ],
  'running': [
    {
      'pid': 1,
      'agent': 'claude',
      'folder': '/x',
      'project': '<b>app-factory</b>',
      'branch': 'm34-dash',
      'resumed': true,
      'log': null,
      'result': '',
      'elapsed_s': 3720,
      'last': '**writing** tests',
    },
  ],
  'runners': [
    {'log': '/home/x/runs/series-a/runner.log', 'at': '2026-12-12T21:50', 'last': 'sleeping 30 min',
     'wakes': '2026-12-12T22:20', 'finished': false},
    {'log': '/home/x/runs/old/runner.log', 'at': '2026-12-12T20:00', 'last': 'series finished',
     'wakes': null, 'finished': true},
  ],
  'queued': [],
  'recent': [],
  'budget_tool': true,
};

BoardView board() => BoardView.fromResponse({'board': boardJson, 'read_at': '2026-12-12T22:00:01+01:00'});

void main() {
  group('GET /board', () {
    test('parses the board under "board", tolerating missing and extra fields', () async {
      final t = FakeTransport((req, _) => jsonResponse({'board': boardJson, 'read_at': '2026-12-12T21:00:01Z'}));
      final b = (await clientWith(t).board())!;
      expect(t.sent.single.url.path, '/board');
      expect(b.readAt, DateTime.utc(2026, 12, 12, 21, 0, 1));
      expect(b.accounts.map((a) => a.worker), ['claude-bootcamp', 'codex', 'grok']);
      final a = b.accounts.first;
      expect([a.plan, a.left, a.reserve, a.room, a.isSelf, a.stale], ['Claude Max 5x', 50, 5, 45, true, false]);
      expect(a.tightest!.name, '7 days');
      expect(b.accounts.last.left, isNull);
      expect(b.accounts.last.windows, isEmpty);
      expect(b.running.single.elapsedS, 3720);
      expect(b.runners.first.name, 'series-a');
      expect(b.budgetTool, isTrue);
    });

    test('404 (not set up) is null; 502 is thrown with its reason', () async {
      final missing = FakeTransport((req, _) => jsonResponse({'detail': 'board not set up'}, status: 404));
      expect(await clientWith(missing).board(), isNull);
      final failing = FakeTransport((req, _) => jsonResponse({'detail': 'board script failed'}, status: 502));
      await expectLater(clientWith(failing).board(),
          throwsA(isA<EngineRefused>().having((e) => e.statusCode, 'status', 502)));
    });

    test('a malformed answer is an empty board, never a throw', () {
      final b = BoardView.fromResponse({'board': 'nonsense'});
      expect(b.accounts, isEmpty);
      expect(b.running, isEmpty);
      expect(BoardView.fromResponse(null).runners, isEmpty);
    });
  });

  testWidgets('the Live section under the Usage table: accounts, running work, runners', (tester) async {
    await pumpShell(tester, FakeEngineClient()
      ..metricsValue = metrics
      ..boardValue = board());
    final section = find.byKey(const Key('board'));
    expect(section, findsOneWidget);
    expect(tester.getRect(section).top, greaterThanOrEqualTo(tester.getRect(find.byKey(const Key('usage'))).bottom));
    // M37 D4: the running work and runners moved out of Live; M40 R1: as items under it
    // (M49 R1: pills placed one by one, no section around them).
    final text = [for (final k in ['board', 'process-0', 'runner-0']) sectionText(tester, k)].join('\n');
    for (final s in [
      // M36 A1: the % used and "5h | in 1:30 at …" in place of "% left" and "resets in".
      // M48 H2: the heading "Usage", was "Live".
      'Usage', 'claude-bootcamp', 'Claude Max 5x', '50%', 'reserve 5%', 'ChatGPT Plus', '97%',
      'reserve 10%', '5h | in 1:30 at', 'claude (resumed)', 'm34-dash', '1 h 02 min',
      'series-a', 'asleep until 22:20', 'stale', 'this session',
    ]) {
      expect(text, contains(s), reason: s);
    }
    // 7 days left 50% resets 14 Dec 21:00 UTC = 22:00 +01:00, 2 days after "now".
    expect(text, contains('Week | in 2d'));
    // A finished runner is not shown.
    expect(text, isNot(contains('old')));
    // One meter per window, its bar as wide as the per cent used (M36 A1).
    for (final (i, left) in [('0-week', 0.5), ('1-5h', 0.97)]) {
      final track = tester.getRect(find.byKey(Key('board-meter-$i')));
      final fill = tester.getRect(find.byKey(Key('board-fill-$i')));
      expect(fill.width / track.width, moreOrLessEquals(left, epsilon: 0.01));
      expect(find.byKey(Key('board-reserve-$i')), findsOneWidget);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('every text from the board is shown as plain text', (tester) async {
    await pumpShell(tester, FakeEngineClient()
      ..metricsValue = metrics
      ..boardValue = board());
    expect(find.text('<b>app-factory</b>'), findsOneWidget);
    // M40 R2: the last line is in the item's tooltip, as it came.
    final tip = find.ancestor(of: find.text('<b>app-factory</b>'), matching: find.byType(Tooltip)).first;
    expect(tester.widget<Tooltip>(tip).message, '**writing** tests');
    // Only plain Text widgets inside the board: no rich text built from its strings.
    final rich = [
      for (final key in ['board', 'process-0', 'runner-0'])
        ...tester.widgetList<RichText>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(RichText))),
    ];
    for (final r in rich) {
      final span = r.text;
      expect(span is TextSpan && (span.children == null || span.children!.isEmpty), isTrue,
          reason: span.toPlainText());
    }
  });

  testWidgets('read every 5 s while the Dashboard is shown, and not after it is left', (tester) async {
    final fake = FakeEngineClient()
      ..metricsValue = metrics
      ..boardValue = board();
    await pumpShell(tester, fake);
    expect(fake.boardCalls, 1);
    await tester.pump(const Duration(seconds: 5));
    expect(fake.boardCalls, 2);
    await tester.pump(const Duration(seconds: 5));
    expect(fake.boardCalls, 3);
    await tester.tap(find.byKey(const Key('nav-apps')));
    await tester.pumpAndSettle();
    final left = fake.boardCalls;
    await tester.pump(const Duration(seconds: 30));
    expect(fake.boardCalls, left);
  });

  testWidgets('404: no section, and no more reads', (tester) async {
    final fake = FakeEngineClient()..metricsValue = metrics;
    await pumpShell(tester, fake);
    expect(find.byKey(const Key('board')), findsNothing);
    // M48 H2: the section is called "Usage".
    expect(find.text('Usage'), findsNothing);
    await tester.pump(const Duration(seconds: 15));
    expect(fake.boardCalls, 1);
  });

  testWidgets('an error: one line saying the board could not be read; it reads again', (tester) async {
    final fake = FakeEngineClient()
      ..metricsValue = metrics
      ..boardError = const EngineRefused(502, 'board script timed out');
    await pumpShell(tester, fake);
    expect(find.byKey(const Key('board')), findsOneWidget);
    final line = tester.widget<Text>(find.byKey(const Key('board-error'))).data!;
    expect(line, contains('Could not read the board'));
    expect(line, contains('board script timed out'));
    fake
      ..boardError = null
      ..boardValue = board();
    await tester.pump(const Duration(seconds: 5));
    await tester.pump();
    expect(find.byKey(const Key('board-error')), findsNothing);
    expect(sectionText(tester, 'board'), contains('claude-bootcamp'));
  });

  test('durations in words', () {
    expect(durationWords(const Duration(seconds: 3)), '3 s');
    expect(durationWords(const Duration(minutes: 4, seconds: 10)), '4 min');
    expect(durationWords(const Duration(hours: 1, minutes: 2)), '1 h 02 min');
    expect(durationWords(const Duration(days: 2, hours: 3)), '2 d 3 h');
  });
}
