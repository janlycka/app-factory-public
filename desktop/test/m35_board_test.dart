// M36 A1 updated these: "5h" and "Week" lines with the % used, "5h | no limit" for a missing one.
// M35 L1 (docs/milestones/M35.criteria.md): in Live, each account shows two progress bars,
// "5 h" and "week", each with its % left and its reset time ("resets in 2 h 10 min"); an
// account with only one window shows that bar and a muted "no 5 h limit" (or "no weekly
// limit") line in place of the other. The reserve tick stays on each bar.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm34_board_test.dart' show boardJson;

/// Jan's board with a weekly-only account (and a window the board does not know) and the
/// m34 accounts: both windows, 5 h only, none.
BoardView twoBarBoard() {
  final json = Map<String, Object?>.of(boardJson);
  json['accounts'] = [
    ...(boardJson['accounts']! as List),
    {
      'worker': 'grok-heavy',
      'plan': 'SuperGrok',
      'left': 80.0,
      'reserve': 5.0,
      'room': 75.0,
      'windows': [
        {'name': 'weekly', 'used': 20.0, 'left': 80.0, 'resets': '2026-12-15T21:00:00Z'},
        {'name': 'monthly', 'used': 10.0, 'left': 90.0},
      ],
    },
  ];
  return BoardView.fromResponse({'board': json, 'read_at': '2026-12-12T22:00:01+01:00'});
}

Future<void> pumpBoard(WidgetTester tester, BoardView board, {double width = 640}) async {
  tester.view.physicalSize = const Size(1200, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: Align(
          alignment: Alignment.topLeft,
          child: SizedBox(width: width, child: LiveBoard(client: FakeEngineClient()..boardValue = board)),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
}

String textOf(WidgetTester tester, String key) => tester.widget<Text>(find.byKey(Key(key))).data!;

void main() {
  test('windows are told apart by hours or days; other names are neither', () {
    String? kind(String? name) => BoardWindow(name: name).kind.name;
    expect(kind('5 hours'), 'fiveHour');
    expect(kind('5h'), 'fiveHour');
    expect(kind('7 days'), 'week');
    expect(kind('weekly'), 'week');
    expect(kind('Week (all models)'), 'week');
    expect(kind('monthly'), 'other');
    expect(kind(null), 'other');
    final accounts = twoBarBoard().accounts;
    expect(accounts[0].fiveHour!.name, '5 hours');
    expect(accounts[0].week!.name, '7 days');
    expect(accounts[1].fiveHour!.left, 3);
    expect(accounts[1].week, isNull);
    expect(accounts[3].fiveHour, isNull);
    expect(accounts[3].week!.name, 'weekly');
  });

  // M36 A1 changed the look: "5h" over "Week", each line with its reset and the % used,
  // the bar filled by the share used (m36_accounts_test.dart has the rest).
  testWidgets('two bars per account, "5h" over "Week", each with % used, reset and reserve tick',
      (tester) async {
    await pumpBoard(tester, twoBarBoard());
    final h = find.byKey(const Key('board-bar-0-5h'));
    final w = find.byKey(const Key('board-bar-0-week'));
    expect(textOf(tester, 'board-line-0-5h'), startsWith('5h | '));
    expect(textOf(tester, 'board-line-0-week'), startsWith('Week | '));
    expect(tester.getRect(h).bottom, lessThanOrEqualTo(tester.getRect(w).top));
    expect(textOf(tester, 'board-used-0-5h'), '0%');
    expect(textOf(tester, 'board-used-0-week'), '50%');
    // 5 h resets 02:10 UTC = 03:10 +01:00, 5 h 10 min after the board's "now" (22:00 +01:00).
    expect(textOf(tester, 'board-line-0-5h'), startsWith('5h | in 5:10 at '));
    expect(textOf(tester, 'board-line-0-week'), startsWith('Week | in 2d '));
    expect(textOf(tester, 'board-line-1-5h'), startsWith('5h | in 1:30 at '));
    for (final (key, used) in [('0-5h', 0.0), ('0-week', 0.5), ('1-5h', 0.97), ('3-week', 0.2)]) {
      final track = tester.getRect(find.byKey(Key('board-meter-$key')));
      final fill = tester.getRect(find.byKey(Key('board-fill-$key')));
      expect(fill.width / track.width, moreOrLessEquals(used, epsilon: 0.01), reason: key);
      final tick = tester.getRect(find.byKey(Key('board-reserve-$key')));
      expect(tick.center.dy, moreOrLessEquals(track.center.dy, epsilon: 1), reason: key);
    }
    // The tick where only the reserve is left: 95% used for the first account, 90% for the second.
    for (final (key, at) in [('0-5h', 0.95), ('1-5h', 0.90)]) {
      final track = tester.getRect(find.byKey(Key('board-meter-$key')));
      final tick = tester.getRect(find.byKey(Key('board-reserve-$key')));
      expect((tick.center.dx - track.left) / track.width, moreOrLessEquals(at, epsilon: 0.01), reason: key);
    }
    // Each bar's colour from its own share used: 97% is red.
    final fill = tester.widget<Container>(find.byKey(const Key('board-fill-1-5h')));
    expect((fill.decoration! as BoxDecoration).color, usedRed);
    expect(tester.takeException(), isNull);
  });

  testWidgets('one window only: that bar and a muted line for the missing one', (tester) async {
    await pumpBoard(tester, twoBarBoard());
    // Codex: 5 h only.
    expect(find.byKey(const Key('board-bar-1-5h')), findsOneWidget);
    expect(find.byKey(const Key('board-meter-1-week')), findsNothing);
    final noWeek = tester.widget<Text>(find.byKey(const Key('board-missing-1-week')));
    expect(noWeek.data, 'Week | no limit');
    // M37 D1: on glass, the muted shade of the glass's theme.
    final glass = Theme.of(tester.element(find.byKey(const Key('board-missing-1-week')))).colorScheme;
    expect(noWeek.style!.color, glass.onSurfaceVariant);
    // Grok: weekly only (its monthly window is not shown).
    expect(find.byKey(const Key('board-bar-3-week')), findsOneWidget);
    expect(textOf(tester, 'board-missing-3-5h'), '5h | no limit');
    expect(find.textContaining('monthly'), findsNothing);
    // The missing line sits where its bar would: 5 h above week.
    expect(tester.getRect(find.byKey(const Key('board-missing-3-5h'))).bottom,
        lessThanOrEqualTo(tester.getRect(find.byKey(const Key('board-bar-3-week'))).top));
  });

  testWidgets('an account without windows says so; nothing overflows when narrow', (tester) async {
    await pumpBoard(tester, twoBarBoard(), width: 360);
    expect(textOf(tester, 'board-none-2'), 'No limits reported.');
    expect(find.byKey(const Key('board-bar-2-5h')), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
