// M36 A1 (docs/milestones/M36.criteria.md): each live account as the compact card of Jan's
// AI Usage app, re-drawn: the account name as the title; per limit window one line
// "5h | in 3:22 at 20:47" with the % used in bold at its right, then an 8 px bar with 4 px
// rounded ends, amber from 70 % used and red from 90 %; no capacity dot, no side number.
// Two accounts per row where the column is wide enough.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm35_board_test.dart' show pumpBoard, textOf, twoBarBoard;

/// "20:47" for [iso] in this machine's time zone, as the card shows it.
String hm(String iso) {
  final l = DateTime.parse(iso).toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
}

Finder inCard(int i, Finder f) => find.descendant(of: find.byKey(Key('board-card-$i')), matching: f);

void main() {
  test('short window names: 5 hours is 5h, 7 days is Week, others keep their name', () {
    expect(windowLabel(const BoardWindow(name: '5 hours')), '5h');
    expect(windowLabel(const BoardWindow(name: '7 days')), 'Week');
    expect(windowLabel(const BoardWindow(name: 'weekly')), 'Week');
    expect(windowLabel(const BoardWindow(name: 'monthly')), 'monthly');
  });

  test('the line: label, then "in h:mm at hh:mm"; fresh, due and unknown say so', () {
    final now = DateTime.utc(2026, 12, 12, 21);
    final at = DateTime.utc(2026, 12, 12, 23, 22);
    expect(windowLine(BoardWindow(name: '5 hours', resets: at), now),
        '5h | in 2:22 at ${hm(at.toIso8601String())}');
    final far = DateTime.utc(2026, 12, 15, 21, 5);
    final week = windowLine(BoardWindow(name: '7 days', resets: far), now);
    expect(week, startsWith('Week | in 3d 0:05 at '));
    expect(week, endsWith(hm(far.toIso8601String())));
    expect(windowLine(const BoardWindow(name: '5 hours', fresh: true), now), '5h | starts on next use');
    expect(windowLine(BoardWindow(name: '5 hours', resets: now.subtract(const Duration(minutes: 1))), now),
        '5h | reset due');
    expect(windowLine(const BoardWindow(name: '5 hours'), now), '5h');
  });

  test('% used from used, else from what is left; the bar amber from 70, red from 90', () {
    expect(windowUsed(const BoardWindow(used: 20, left: 80)), 20);
    expect(windowUsed(const BoardWindow(left: 30)), 70);
    expect(windowUsed(const BoardWindow()), isNull);
    const base = Color(0xFF123456);
    expect(usedColor(null, base), base);
    expect(usedColor(69.4, base), base);
    expect(usedColor(70, base), usedAmber);
    expect(usedColor(89.9, base), usedAmber);
    expect(usedColor(90, base), usedRed);
  });

  testWidgets('the name as title; per window one line, the % used in bold at its right, an 8 px bar',
      (tester) async {
    await pumpBoard(tester, twoBarBoard());
    final title = tester.widget<Text>(find.byKey(const Key('board-title-0')));
    expect(title.data, 'claude-bootcamp');
    expect(title.style!.fontWeight!.value, greaterThanOrEqualTo(600));

    // Board "now" is 22:00 +01:00 (21:00 UTC); 5 h resets 02:10 UTC: in 5:10.
    expect(textOf(tester, 'board-line-0-5h'), '5h | in 5:10 at ${hm('2026-12-13T02:10:00Z')}');
    expect(textOf(tester, 'board-line-0-week'), startsWith('Week | in 2d 0:00 at '));
    expect(textOf(tester, 'board-line-1-5h'), '5h | in 1:30 at ${hm('2026-12-12T23:30:00+01:00')}');
    expect(textOf(tester, 'board-used-0-5h'), '0%');
    expect(textOf(tester, 'board-used-0-week'), '50%');
    expect(textOf(tester, 'board-used-1-5h'), '97%');

    for (final key in ['0-5h', '0-week', '1-5h', '3-week']) {
      final used = find.byKey(Key('board-used-$key'));
      expect(tester.widget<Text>(used).style!.fontWeight, FontWeight.bold, reason: key);
      final line = tester.getRect(find.byKey(Key('board-line-$key')));
      final track = tester.getRect(find.byKey(Key('board-meter-$key')));
      final u = tester.getRect(used);
      expect(u.right, moreOrLessEquals(track.right, epsilon: 1), reason: '$key: % at the right');
      expect(u.center.dy, moreOrLessEquals(line.center.dy, epsilon: 2), reason: '$key: on the line');
      expect(line.bottom, lessThanOrEqualTo(track.top), reason: '$key: the bar under its line');
      expect(track.height, 8, reason: key);
      final meter = tester.widget<Container>(find.byKey(Key('board-meter-$key')));
      expect((meter.decoration! as BoxDecoration).borderRadius, BorderRadius.circular(4));
    }

    // The fill is the share used.
    for (final (key, used) in [('0-5h', 0.0), ('0-week', 0.5), ('1-5h', 0.97), ('3-week', 0.2)]) {
      final track = tester.getRect(find.byKey(Key('board-meter-$key')));
      final fill = tester.getRect(find.byKey(Key('board-fill-$key')));
      expect(fill.width / track.width, moreOrLessEquals(used, epsilon: 0.01), reason: key);
    }
    Color fillColor(String key) =>
        (tester.widget<Container>(find.byKey(Key('board-fill-$key'))).decoration! as BoxDecoration).color!;
    expect(fillColor('1-5h'), usedRed, reason: '97 % used');
    // M37 D1: on glass, the bar under 70 % is the glass's cyan.
    expect(fillColor('0-week'), GlassColors.local, reason: '50 % used');

    // The reserve tick, kept: at the used share where only the reserve is left (90 % for 10).
    final track = tester.getRect(find.byKey(const Key('board-meter-1-5h')));
    final tick = tester.getRect(find.byKey(const Key('board-reserve-1-5h')));
    expect((tick.center.dx - track.left) / track.width, moreOrLessEquals(0.90, epsilon: 0.01));
    expect(tick.center.dy, moreOrLessEquals(track.center.dy, epsilon: 1));
    expect(tester.takeException(), isNull);
  });

  testWidgets('no capacity dot and no side number', (tester) async {
    await pumpBoard(tester, twoBarBoard());
    for (var i = 0; i < 4; i++) {
      final dots = tester.widgetList<Container>(inCard(i, find.byType(Container))).where((c) =>
          c.decoration is BoxDecoration && (c.decoration! as BoxDecoration).shape == BoxShape.circle);
      // M38 M3: the one round dot is the vendor's (a StateDot), not a capacity dot.
      expect(dots.length, inCard(i, find.byType(StateDot)).evaluate().length, reason: 'card $i');
      expect(inCard(i, find.byType(StateDot)), findsOneWidget, reason: 'card $i');
      // The only per-cent numbers are the % used of each line (and the reserve in words).
      final numbers = [
        for (final t in tester.widgetList<Text>(inCard(i, find.byType(Text))))
          if (RegExp(r'^\d+%$').hasMatch(t.data ?? '')) t,
      ];
      final keyed = [for (final t in numbers) if ('${t.key}'.contains('board-used-')) t];
      expect(numbers.length, keyed.length, reason: 'card $i');
    }
  });

  testWidgets('two accounts per row when wide, the cards of a row equally tall; one when narrow',
      (tester) async {
    await pumpBoard(tester, twoBarBoard());
    Rect card(int i) => tester.getRect(find.byKey(Key('board-card-$i')));
    expect(card(1).top, card(0).top);
    expect(card(1).left, greaterThan(card(0).right));
    expect(card(1).height, card(0).height);
    expect(card(2).top, greaterThan(card(0).bottom));
    expect(card(3).top, card(2).top);

    await pumpBoard(tester, twoBarBoard(), width: 360);
    expect(card(1).top, greaterThan(card(0).bottom));
    expect(tester.takeException(), isNull);
  });
}
