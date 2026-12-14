// M37 D1–D5 (docs/milestones/M37.criteria.md): the Dashboard's account cards on glass and
// no "Accounts" label; Recent apps and Recent runs as tinted glass in their state's colour;
// the To do buttons as glass buttons; the To do and Usage columns equally tall; the running
// processes as glass cards in a full-width card under the columns, from the same `/board`
// poll; a Vendors doughnut in the sidebar from `/metrics`' `vendor_tokens_7d`. D6–D8 (Jan):
// Apps and Rules one unit again; a Working hours indicator; a bevel on the white cards.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/board_view.dart';
import 'package:app_factory_desktop/ui/dashboard_sidebar.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_dashboard_test.dart' show metrics, sectionText;
import 'm34_board_test.dart' show boardJson;
import 'm34_dashboard_test.dart' show filled, pumpDashboard;
import 'm34_theme_test.dart' show contrast;
import 'm40_sidebar_test.dart' show showIndicator;

Map<String, Object?> work(int i, {String agent = 'claude'}) => {
  'pid': 100 + i,
  'agent': agent,
  'project': 'project-$i',
  'branch': 'branch-$i',
  'elapsed_s': 60 * (i + 1),
  'last': 'last line $i',
  'resumed': false,
};

BoardView boardWith({List<Map<String, Object?>>? running, List<Object?>? accounts}) => BoardView.fromResponse({
  'board': {...boardJson, 'running': ?running, 'accounts': ?accounts},
  'read_at': '2026-12-12T22:00:01+01:00',
});

FakeEngineClient withBoard({List<Map<String, Object?>>? running, int apps = 6, int runs = 6, int todo = 7}) =>
    filled(apps: apps, runs: runs, todo: todo)..boardValue = boardWith(running: running);

Finder glassAround(Finder f) => find.ancestor(of: f, matching: find.byType(GlassPanel));

/// The glass a keyed card is drawn on: around it, or the card's own.
Finder glassOf(Finder f) => find.descendant(of: f, matching: find.byType(GlassPanel)).evaluate().isNotEmpty
    ? find.descendant(of: f, matching: find.byType(GlassPanel))
    : glassAround(f);

void main() {
  group('D1 Live: accounts on glass, no "Accounts" label, no running work', () {
    testWidgets('each account card sits on glass', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0), work(1)]), size: const Size(1920, 1200));
      final live = find.byKey(const Key('board'));
      expect(live, findsOneWidget);
      final text = sectionText(tester, 'board');
      expect(text.toLowerCase(), isNot(contains('accounts')));
      for (var i = 0; i < 3; i++) {
        final card = find.byKey(Key('board-card-$i'));
        expect(card, findsOneWidget);
        // M38 M3: on frosted pearl now.
        expect(tester.widget(card), isA<PearlCard>(), reason: 'account $i on pearl');
      }
      // The running work is not in Live any more.
      expect(text, isNot(contains('RUNNING')));
      expect(text, isNot(contains('project-0')));
      expect(find.descendant(of: live, matching: find.byKey(const Key('process-0'))), findsNothing);
    });
  });

  group('D2 tinted glass cards and glass buttons', () {
    testWidgets('Recent apps and Recent runs show their state colour (M38 M3: as a dot on pearl)', (tester) async {
      final fake = withBoard();
      fake.appList = [
        appSummary('a-0', title: 'Built', state: 'delivered', updatedAt: DateTime.utc(2026, 12, 10, 3)),
        appSummary('a-1', title: 'Building', state: 'building', updatedAt: DateTime.utc(2026, 12, 10, 2)),
        appSummary('a-2', title: 'Stopped', state: 'stopped', updatedAt: DateTime.utc(2026, 12, 10, 1)),
      ];
      fake.runList = [
        summary('r-0', status: 'waiting', createdAt: DateTime.utc(2026, 12, 10, 3)),
        summary('r-1', status: 'delivered', createdAt: DateTime.utc(2026, 12, 10, 2)),
        summary('r-2', status: 'stopped', createdAt: DateTime.utc(2026, 12, 10, 1)),
      ];
      await pumpDashboard(tester, fake);
      // M38 M3 (Jan): the tinted glass became frosted pearl, the state a dot in its colour.
      PearlCard pearlOf(String key) =>
          tester.widget<PearlCard>(find.ancestor(of: find.byKey(Key(key)), matching: find.byType(PearlCard)).first);
      Color dotOf(String key) => tester
          .widget<StateDot>(find.descendant(of: find.byWidget(pearlOf(key)), matching: find.byType(StateDot)))
          .color;
      for (final a in fake.appList) {
        expect(dotOf('recent-${a.appId}'), PearlCard.dotColor(appColor(state: a.state, outstanding: 0).stripe));
      }
      for (final r in fake.runList) {
        expect(dotOf('recent-run-${r.runId}'), PearlCard.dotColor(runColor(r.status).stripe));
      }
      // The three colours differ, so the state is noticeable.
      expect({for (final a in fake.appList) dotOf('recent-${a.appId}')}.length, 3);
      // The titles are dark on the pearl.
      final title = tester.widget<Text>(
        find.descendant(of: find.byKey(const Key('recent-a-0')), matching: find.text('Built')),
      );
      final style = DefaultTextStyle.of(tester.element(find.text('Built'))).style.merge(title.style);
      final color = ListTileTheme.of(tester.element(find.text('Built'))).titleTextStyle?.color ?? style.color!;
      expect(color.computeLuminance(), lessThan(0.2));
    });

    testWidgets('the To do buttons are glass buttons: solid navy (M47), light edge, radius 12, readable', (tester) async {
      await pumpDashboard(tester, withBoard(todo: 3));
      for (var i = 0; i < 3; i++) {
        final button = find.byKey(Key('todo-setup:$i'));
        expect(button, findsOneWidget);
        expect(tester.widget(button), isA<GlassButton>());
        expect(find.descendant(of: button, matching: find.text('Finish')), findsOneWidget);
      }
      expect(GlassButton.radius, 12);
      // M47 G3 (Jan): solid dark navy on the light card, no longer translucent.
      expect(GlassButton.fill.a, 1.0, reason: 'solid');
      expect(GlassButton.edge.computeLuminance(), greaterThan(0.7), reason: 'a light edge');
      // Readable on the sheet it sits on.
      final sheet = DocumentStyle.sheetColor(const ColorScheme.light());
      final under = Color.alphaBlend(GlassButton.fill, sheet);
      expect(contrast(GlassButton.text, under), greaterThanOrEqualTo(4.5));
      expect(tester.widget<GlassButton>(find.byKey(const Key('todo-setup:0'))).onPressed, isNotNull);
    });

    testWidgets('a disabled glass button does nothing', (tester) async {
      var taps = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Center(
            child: Column(
              children: [
                GlassButton(key: const Key('off'), onPressed: null, child: const Text('Off')),
                GlassButton(key: const Key('on'), onPressed: () => taps++, child: const Text('On')),
              ],
            ),
          ),
        ),
      );
      await tester.tap(find.byKey(const Key('off')));
      await tester.tap(find.byKey(const Key('on')));
      expect(taps, 1);
    });
  });

  group('D3 the To do and Usage columns are equally tall', () {
    // M49 R1, R2: equally tall with nothing running; a pill under the To do card shortens it
    // (m49_waiting_test.dart), so these boards have no running process and no runner.
    BoardView idle({List<Object?>? accounts}) => BoardView.fromResponse({
      'board': {...boardJson, 'running': [], 'runners': [], 'accounts': ?accounts},
      'read_at': '2026-12-12T22:00:01+01:00',
    });
    for (final (name, fake) in [
      ('left taller', () => withBoard(running: [], todo: 7)..boardValue = idle(accounts: [])),
      ('right taller', () => withBoard(apps: 0, runs: 0, todo: 0)..boardValue = idle()),
    ]) {
      for (final size in [const Size(1920, 1200), const Size(1600, 1000)]) {
        testWidgets('$name at ${size.width.toInt()}', (tester) async {
          await pumpDashboard(tester, fake(), size: size);
          final left = tester.getRect(find.byKey(const Key('dashboard-left')));
          final right = tester.getRect(find.byKey(const Key('dashboard-right')));
          expect(left.top, moreOrLessEquals(right.top));
          expect(left.height, moreOrLessEquals(right.height), reason: 'equally tall');
          expect(left.width, moreOrLessEquals(right.width, epsilon: 1));
        });
      }
    }
  });

  // M40 R1, R2 replaced the full-width card: the items, their place and look are in
  // m40_running_test.dart.
  group('D4 the running processes from the same poll', () {
    testWidgets('without a board (404) the card is not shown', (tester) async {
      await pumpDashboard(tester, filled()); // boardValue null: the engine's 404
      expect(find.byKey(const Key('running-heading')), findsNothing);
      expect(find.byKey(const Key('board')), findsNothing);
    });

    testWidgets('a new read updates the cards', (tester) async {
      final fake = withBoard(running: [work(0)]);
      await pumpDashboard(tester, fake);
      expect(find.byKey(const Key('process-1')), findsNothing);
      fake.boardValue = boardWith(running: [work(0), work(1)]);
      await tester.pump(boardEvery);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('process-1')), findsOneWidget);
      // One poll for Live and the processes.
      expect(fake.boardCalls, 2);
    });
  });

  group('D5 Vendors doughnut', () {
    test('vendorOf follows the model name', () {
      expect(vendorOf('claude-opus-5-5'), 'claude');
      expect(vendorOf('anthropic/claude-haiku-5.5'), 'claude');
      expect(vendorOf('gpt-6-luna'), 'codex');
      expect(vendorOf('o3-mini'), 'codex');
      expect(vendorOf('codex'), 'codex');
      expect(vendorOf('openai/gpt-oss'), 'codex');
      expect(vendorOf('Grok-4'), 'grok');
      expect(vendorOf('x-ai/grok-code'), 'grok');
      expect(vendorOf('qwen3'), 'own');
    });

    test('Metrics reads vendor_tokens_7d', () {
      final m = Metrics.fromJson({
        'vendor_tokens_7d': {'claude': 10, 'codex': 5, 'grok': -3, 'own': 'x'},
      });
      expect(m.vendorTokens7d, {'claude': 10, 'codex': 5, 'grok': 0, 'own': 0});
      expect(Metrics.fromJson(const {}).vendorTokens7d, isNull);
    });

    test('the vendors have distinct colours that read on the glass', () {
      final colors = [for (final v in Metrics.vendors) VendorColors.of(v)];
      expect(colors.toSet().length, 4);
      for (var i = 0; i < colors.length; i++) {
        for (var j = i + 1; j < colors.length; j++) {
          final a = HSVColor.fromColor(colors[i]), b = HSVColor.fromColor(colors[j]);
          final hue = ((a.hue - b.hue).abs() % 360);
          expect(hue > 180 ? 360 - hue : hue, greaterThan(40), reason: 'hues $i, $j apart');
        }
        // 3:1 for a graphic against the glass's lightest spot over navy (about #3A4560).
        expect(contrast(colors[i], const Color(0xFF3A4560)), greaterThanOrEqualTo(3));
      }
    });

    testWidgets('one segment per vendor, the largest share in the centre, a legend', (tester) async {
      final fake = withBoard();
      fake.metricsValue = Metrics(
        tokens7d: 1000,
        vendorTokens7d: const {'claude': 600, 'codex': 250, 'grok': 0, 'own': 150},
      );
      await pumpDashboard(tester, fake, size: const Size(1920, 1200));
      await showIndicator(tester, 'indicator-vendors'); // M40 C1: a slide of the doughnuts
      final indicator = find.byKey(const Key('indicator-vendors'));
      expect(indicator, findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('dashboard-sidebar')), matching: indicator), findsOneWidget);
      expect(find.descendant(of: indicator, matching: find.text('Vendors')), findsOneWidget);
      final paint = tester.widget<CustomPaint>(find.byKey(const Key('indicator-vendors-doughnut')));
      final painter = paint.painter! as VendorDoughnutPainter;
      expect(painter.segments, [
        (VendorColors.of('claude'), 600),
        (VendorColors.of('codex'), 250),
        (VendorColors.of('own'), 150),
      ]);
      expect(find.descendant(of: indicator, matching: find.text('60%')), findsOneWidget);
      for (final v in ['claude', 'codex', 'grok', 'own']) {
        expect(
          find.descendant(of: indicator, matching: find.byKey(Key('vendor-$v'))),
          findsOneWidget,
          reason: v,
        );
      }
      final legend = sectionText(tester, 'indicator-vendors');
      for (final name in ['Claude', 'Codex', 'Grok', 'Own']) {
        expect(legend, contains(name));
      }
    });

    testWidgets('no calls: an empty ring and "no calls this week"', (tester) async {
      final fake = withBoard();
      fake.metricsValue = const Metrics(vendorTokens7d: {'claude': 0, 'codex': 0, 'grok': 0, 'own': 0});
      await pumpDashboard(tester, fake, size: const Size(1920, 1200));
      await showIndicator(tester, 'indicator-vendors');
      final paint = tester.widget<CustomPaint>(find.byKey(const Key('indicator-vendors-doughnut')));
      expect((paint.painter! as VendorDoughnutPainter).segments, isEmpty);
      expect(sectionText(tester, 'indicator-vendors'), contains('no calls this week'));
    });

    testWidgets('in the row under the band too (narrow window)', (tester) async {
      final fake = withBoard();
      fake.metricsValue = metrics;
      await pumpDashboard(tester, fake, size: const Size(1200, 1000));
      await showIndicator(tester, 'indicator-vendors');
      expect(find.byKey(const Key('indicator-vendors')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  // D6 (Apps and Rules one unit) was replaced by M40 C2: each its own slide
  // (m40_sidebar_test.dart).

  group('D7 Working hours', () {
    test('Metrics reads the hours', () {
      final m = Metrics.fromJson(const {'working_hours_total': 123.45, 'working_hours_7d': 6});
      expect(m.workingHoursTotal, 123.45);
      expect(m.workingHours7d, 6);
      expect(Metrics.fromJson(const {}).workingHoursTotal, isNull);
    });

    test('one decimal, grouped', () {
      expect(hoursDigits(0), '0.0');
      expect(hoursDigits(12.46), '12.5');
      expect(hoursDigits(1234.5), '1,234.5');
    });

    testWidgets('a big number with "h", this week under it, and its (i)', (tester) async {
      final fake = withBoard();
      fake.metricsValue = const Metrics(workingHoursTotal: 1234.46, workingHours7d: 18.04);
      await pumpDashboard(tester, fake, size: const Size(1920, 1200));
      await showIndicator(tester, 'indicator-hours'); // M40 C2: a slide of the runs carousel
      final indicator = find.byKey(const Key('indicator-hours'));
      expect(indicator, findsOneWidget);
      final text = sectionText(tester, 'indicator-hours');
      expect(text, contains('1,234.5'));
      expect(text, contains(' h'));
      expect(text, contains('Working hours'));
      expect(text, contains('this week: 18.0 h'));
      final tip = tester.widget<HelpTip>(find.descendant(of: indicator, matching: find.byType(HelpTip)));
      expect(tip.topic, HelpTopic.metricWorkingHours);
      expect(
        helpText(HelpTopic.metricWorkingHours).body,
        contains('waited for you'),
        reason: 'the (i) says how a paused run counts',
      );
    });
  });

  group('D8 a bevel on the white cards', () {
    testWidgets('To do, Usage and the running processes carry it', (tester) async {
      await pumpDashboard(tester, withBoard(running: [work(0)]), size: const Size(1920, 1200));
      // M40 R1: the running processes have no card of their own any more.
      for (final key in ['dashboard-left', 'dashboard-right']) {
        final paint = find
            .ancestor(of: find.byKey(Key(key)), matching: find.byType(CustomPaint))
            .evaluate()
            .map((e) => (e.widget as CustomPaint).foregroundPainter);
        expect(paint.whereType<SheetBevelPainter>(), isNotEmpty, reason: key);
        // As large as the card.
        final bevel = find.ancestor(of: find.byKey(Key(key)), matching: find.byType(SheetBevel));
        expect(tester.getRect(bevel.first), tester.getRect(find.byKey(Key(key))), reason: key);
      }
      final sheet = DocumentStyle.sheetColor(const ColorScheme.light());
      expect(SheetBevelPainter.highlight.computeLuminance(), greaterThan(sheet.computeLuminance()));
      expect(
        Color.alphaBlend(SheetBevelPainter.shade, sheet).computeLuminance(),
        lessThan(sheet.computeLuminance() - 0.1),
        reason: 'a visible shade',
      );
    });
  });
}
