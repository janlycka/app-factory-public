// D11: the app's navigation reaches Runs, Inbox (with the count of proposed rules) and
// Rulebook. M7 D1: Apps is the first entry and the start screen; Runs is second. The count polls GET /rules?status=proposed every 5 s and on a rule_proposed
// event (ADR-003 section 13.11).
import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/rulebook_screen.dart';
import 'package:app_factory_desktop/ui/runs_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'full_app.dart';

const settings = ConnectionSettings(
  baseUrl: defaultBaseUrl,
  token: 't',
  tokenSource: 'test',
);

Future<FakeEngineClient> pumpApp(
  WidgetTester tester,
  FakeEngineClient fake,
) async {
  tester.view.physicalSize = const Size(1800, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: tempPreferencesPath(),
    ),
  );
  await tester.pumpAndSettle();
  return fake;
}

FakeEngineClient withRules() =>
    FakeEngineClient(runList: [summary('r1', stage: 'build')])
      ..ruleList = [
        makeRule('learned-001'),
        makeRule('learned-002', principle: 'Buttons say what they do.'),
        makeRule(
          'demo-001',
          principle: 'A page says what it is for.',
          scope: 'layout',
          status: 'approved',
          from: 'demo',
        ),
      ];

Finder count(String n) => find.descendant(
  of: find.byKey(const Key('inbox-count')),
  matching: find.text(n),
);

void main() {
  setUp(resetSeq);

  testWidgets(
    'Apps at start; Runs, Inbox with its count, and Rulebook are reachable',
    (tester) async {
      await pumpFullApp(tester, withRules(), settings);
      await tester.tap(find.byKey(const Key('nav-apps'))); // M23: opens on the Dashboard
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
      expect(find.byType(RunsScreen), findsNothing);
      expect(count('2'), findsOneWidget);

      await tester.tap(find.byKey(const Key('nav-runs')));
      await tester.pumpAndSettle();
      expect(find.byType(RunsScreen), findsOneWidget);
      expect(find.byKey(const Key('run-r1')), findsOneWidget);

      await tester.tap(find.byKey(const Key('nav-inbox')));
      await tester.pumpAndSettle();
      expect(find.byType(InboxScreen), findsOneWidget);
      expect(find.text('Buttons say what they do.'), findsOneWidget);
      d7.expectPlainWords(tester, 'Inbox');

      // M58 T3: a request's decision is in its dialog.
      await tester.tap(find.byKey(const Key('rule-learned-001')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('approve-learned-001')));
      await tester.pumpAndSettle();
      expect(
        count('1'),
        findsOneWidget,
        reason: 'a decision refreshes the count',
      );

      await tester.tap(find.byKey(const Key('nav-rulebook')));
      await tester.pumpAndSettle();
      expect(find.byType(RulebookScreen), findsOneWidget);
      expect(find.text('A page says what it is for.'), findsOneWidget);
      d7.expectPlainWords(tester, 'Rulebook');
      expect(d7.screenTexts(tester).join(' ').toLowerCase(), contains('rule'));

      await tester.tap(find.byKey(const Key('nav-apps')));
      await tester.pumpAndSettle();
      expect(find.byType(AppsScreen), findsOneWidget);
    },
  );

  testWidgets('the count polls every 5 s and on a rule_proposed event', (
    tester,
  ) async {
    final fake = await pumpApp(tester, withRules());
    expect(count('2'), findsOneWidget);

    fake.ruleList = [...fake.ruleList, makeRule('learned-003')];
    await tester.pump(const Duration(seconds: 1));
    expect(
      count('2'),
      findsOneWidget,
      reason: 'not yet: the next poll is due at 5 s',
    );
    await tester.pump(const Duration(seconds: 5));
    await tester.pump();
    expect(count('3'), findsOneWidget);

    fake.ruleList = [...fake.ruleList, makeRule('learned-004')];
    fake.eventsController.add(
      ev('rule_proposed', stage: 'learn', data: {'rule_id': 'learned-004'}),
    );
    await tester.pump();
    await tester.pump();
    expect(
      count('4'),
      findsOneWidget,
      reason: 'a rule_proposed event refreshes at once',
    );
  });

  testWidgets('no count is shown when nothing is proposed', (tester) async {
    await pumpApp(tester, FakeEngineClient());
    expect(find.byKey(const Key('nav-inbox')), findsOneWidget);
    expect(count('0'), findsNothing);
  });
}
