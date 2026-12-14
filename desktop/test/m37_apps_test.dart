// M37 P1 (docs/milestones/M37.criteria.md): Apps has no "Ideas from the phone" line and no
// "Check now" (the phone's new ideas still arrive, with Start); the app cards are tinted
// glass in their state's colour; a glass column on the left, the control panel, holds the
// search with its (i), the list/grid switch, the legend and the trust table; the apps fill
// the rest. A narrow window puts the panel above the apps. M52 A1, A2: the panel is the glass
// pane of one window with the white sheet; the cards are the Dashboard's pearl rows.
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/status_colors.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm26_apps_test.dart' show newPreferencesPath, pumpApps, rectOf;
import 'm29_trust_table_test.dart' show trust;

final panel = find.byKey(const Key('control-panel'));
Finder inPanel(Finder f) => find.descendant(of: panel, matching: f);

/// Four apps, one per state colour: delivered, building, stopped, and one with a to-do.
FakeEngineClient fourApps() => FakeEngineClient()
  ..trustValue = trust
  ..appList = [
    appSummary('a-0', title: 'Speedometer', updatedAt: DateTime.utc(2026, 12, 13, 12)),
    appSummary('a-1', title: 'Timer', state: 'building', updatedAt: DateTime.utc(2026, 12, 13, 11)),
    appSummary('a-2', title: 'Notes', state: 'stopped', updatedAt: DateTime.utc(2026, 12, 13, 10)),
    appSummary(
      'a-3',
      title: 'Plates',
      state: 'building',
      updatedAt: DateTime.utc(2026, 12, 13, 9),
      outstanding: [item('approve_spec', appId: 'a-3', runId: 'r-3')],
    ),
  ];

const expected = {
  'a-0': StatusColor.done,
  'a-1': StatusColor.building,
  'a-2': StatusColor.error,
  'a-3': StatusColor.attention,
};

/// The glass an app's card is made of.
GlassPanel glassOf(WidgetTester tester, String id) => tester.widget<GlassPanel>(
  find.descendant(of: find.byKey(Key('app-$id')), matching: find.byType(GlassPanel), matchRoot: true).first,
);

void main() {
  setUp(resetSeq);

  group('no phone line, no Check now', () {
    testWidgets('neither the line nor Check now is on the page', (tester) async {
      final fake = fourApps()..ideasValue = ideasStatus(lastPollAt: DateTime(2026, 12, 13, 9, 30));
      await pumpApps(tester, fake);
      expect(find.byKey(const Key('ideas-line')), findsNothing);
      expect(find.byKey(const Key('check-now')), findsNothing);
      expect(find.textContaining('Ideas from the phone'), findsNothing);
      expect(find.text('Check now'), findsNothing);
    });

    testWidgets('the phone ideas still arrive, with Start', (tester) async {
      final fake = fourApps()..ideasValue = ideasStatus(ideas: [phoneIdea('idea-1', 'A timer')]);
      await pumpApps(tester, fake);
      expect(find.byKey(const Key('idea-idea-1')), findsOneWidget);
      await tester.tap(find.byKey(const Key('start-idea-idea-1')));
      await tester.pumpAndSettle();
      expect(fake.startedIdeas, ['idea-1']);
    });
  });

  // M52 A2 (was: each card tinted glass in its state's colour, list and grid): the cards
  // are the Dashboard's pearl rows; the state's colour is the dot before the state.
  // M57 V3, V4: the grid is home-screen tiles with no card (m57_apps_test) and the table
  // rows (m57_apps_test); only the list keeps the pearl cards.
  for (final layout in [AppsLayout.list]) {
    testWidgets('${layout.name}: each card is a pearl card, its dot in its state\'s colour', (tester) async {
      final preferences = ViewPreferences(newPreferencesPath());
      preferences.writeAppsLayout(layout);
      await pumpApps(tester, fourApps(), preferences: preferences);
      expect(tester.takeException(), isNull);
      for (final MapEntry(key: id, value: color) in expected.entries) {
        expect(find.descendant(of: find.byKey(Key('app-$id')), matching: find.byType(PearlCard)), findsOneWidget);
        expect(find.descendant(of: find.byKey(Key('app-$id')), matching: find.byType(GlassPanel)), findsNothing);
        expect(
          tester.widget<StateDot>(find.byKey(Key('app-dot-$id'))).color,
          PearlCard.dotColor(color.stripe),
          reason: '$id in ${color.name}',
        );
      }
    });
  }

  group('the control panel', () {
    // M52 A1: the column is the glass pane of one window with the white sheet (as Runs).
    testWidgets('a glass column on the left with the search, the switch, the legend and the trust table', (
      tester,
    ) async {
      await pumpApps(tester, fourApps());
      expect(tester.takeException(), isNull);
      expect(tester.widget(panel), isA<GlassPanel>());
      for (final key in ['search', 'help-search', 'apps-layout', 'help-appsLayout', 'legend', 'trust-table']) {
        expect(inPanel(find.byKey(Key(key))), findsOneWidget, reason: key);
      }
      expect(inPanel(find.byKey(const Key('app-a-0'))), findsNothing, reason: 'the apps are outside it');
      // M52 A1: the apps sit on the white sheet right of the pane.
      expect(
        find.descendant(of: find.byKey(const Key('page-sheet')), matching: find.byKey(const Key('app-a-0'))),
        findsOneWidget,
      );

      final p = rectOf(tester, panel);
      expect(p.left, closeTo(24, 1));
      expect(p.width, lessThan(480), reason: 'a column, not a band');
      final grid = rectOf(tester, find.byKey(const Key('apps-grid')));
      expect(grid.left, greaterThanOrEqualTo(p.right + 16), reason: 'the apps right of it');
      // The apps fill the rest: the cards reach the sheet's inner margin.
      final card = rectOf(tester, find.byKey(const Key('app-a-1'))); // the list: one per row
      expect(card.right, closeTo(1920 - 24 - 24, 2));
      expect(p.bottom, closeTo(1200 - 24, 1), reason: 'the column runs to the page\'s foot');
    });

    testWidgets('the legend a vertical list; the trust table the column\'s full width', (tester) async {
      await pumpApps(tester, fourApps());
      final rows = [
        for (final c in ['done', 'attention', 'building', 'error']) rectOf(tester, find.byKey(Key('legend-dot-$c'))),
      ];
      for (var i = 1; i < rows.length; i++) {
        expect(rows[i].top, greaterThanOrEqualTo(rows[i - 1].bottom), reason: 'one colour per line');
        expect(rows[i].left, closeTo(rows[0].left, 1), reason: 'aligned');
      }
      final p = rectOf(tester, panel);
      final table = rectOf(tester, find.byKey(const Key('trust-table')));
      final search = rectOf(tester, find.byKey(const Key('search')));
      expect(table.left, closeTo(search.left, 1));
      expect(table.width, greaterThan(p.width - 2 * 24 - 2), reason: 'full column width');
      expect(table.right, lessThanOrEqualTo(p.right));
      for (var i = 0; i < trust.kinds.length; i++) {
        final kind = rectOf(tester, find.byKey(Key('trust-kind-$i')));
        final value = rectOf(tester, find.byKey(Key('trust-value-$i')));
        expect(value.top, greaterThanOrEqualTo(kind.bottom), reason: 'the value under its kind');
      }
    });

    testWidgets('the search still filters the apps', (tester) async {
      await pumpApps(tester, fourApps());
      await tester.enterText(find.byKey(const Key('search')), 'Tim');
      await tester.pumpAndSettle(const Duration(seconds: 1));
      expect(find.byKey(const Key('app-a-1')), findsOneWidget);
      expect(find.byKey(const Key('app-a-0')), findsNothing);
    });

    for (final width in [800.0, 640.0]) {
      // M52 A1 (was: the panel above the apps): one window at every width, as Runs.
      testWidgets('narrow ($width px): still the pane beside the sheet, nothing overflows', (tester) async {
        await pumpApps(tester, fourApps(), size: Size(width, 1200));
        expect(tester.takeException(), isNull);
        final p = rectOf(tester, panel);
        final card = rectOf(tester, find.byKey(const Key('app-a-0')));
        expect(card.left, greaterThanOrEqualTo(p.right), reason: 'the apps right of the pane');
        expect(card.right, lessThanOrEqualTo(width - 24), reason: 'inside the window');
      });
    }
  });
}
