// M9 L5 (ADR-015 section 5): the result approval shows "Built on: …" with each precedent
// the run was planned with (demo ones marked "(demo)"); the app page shows each run's
// precedents under that run. Nothing is shown for an empty or missing list, an older
// engine without the key does not crash, and wrong types are ignored.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const appId = 'a-20261206-abc123';

Map<String, dynamic> resultJson([Map<String, dynamic> extra = const {}]) => {
      'kind': 'result',
      'build': {'summary': 'round 1: wrote index.html'},
      'checks': {'passed': true, 'items': <dynamic>[]},
      'findings': <dynamic>[],
      'assumptions': <dynamic>[],
      'cost': {'known_usd': 0.1, 'unknown_calls': 0},
      ...extra,
    };

const twoPrecedents = [
  {'id': 'lib-1', 'title': 'Shopping list', 'source': 'own'},
  {'id': 'demo-2', 'title': 'Habit tracker', 'source': 'demo'},
];

Future<void> pumpResult(WidgetTester tester, Map<String, dynamic> json) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
      home: ApproveResultScreen(
          client: FakeEngineClient(), runId: 'r1', result: ResultPending.fromJson(json))));
  await tester.pumpAndSettle();
}

Map<String, dynamic> runJson(String id, {Object? precedents, bool withKey = true}) => {
      'run_id': id,
      'created_at': '2026-12-0${id.endsWith('1') ? 4 : 5}T09:00:00Z',
      'updated_at': '2026-12-05T09:01:00Z',
      'status': 'delivered',
      'cost_known_usd': 0.1,
      'unknown_calls': 0,
      'app_id': appId,
      'kind': id.endsWith('1') ? 'new' : 'feature',
      if (withKey) 'precedents': precedents,
    };

Future<void> pumpApp(WidgetTester tester, List<Map<String, dynamic>> runs) async {
  tester.view.physicalSize = const Size(1400, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  fake.appViews[appId] = AppView.fromJson({
    'app_id': appId,
    'title': 'Todo',
    'state': 'delivered',
    'head': '0123456789',
    'runs': runs,
    'waiting': <dynamic>[],
  });
  await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: fake, appId: appId)));
  await tester.pumpAndSettle();
  // M57 P3: the runs are on the Runs view of the app's page.
  await tester.tap(find.byKey(const Key('show-runs')));
  await tester.pumpAndSettle();
}

String textsIn(WidgetTester tester, Finder f) => tester
    .widgetList<Text>(find.descendant(of: f, matching: find.byType(Text), matchRoot: true))
    .map((t) => t.data)
    .join(' ');

void main() {
  group('parsing', () {
    test('reads id, title and source', () {
      final p = Precedent.listFromJson(twoPrecedents);
      expect(p.map((e) => e.id), ['lib-1', 'demo-2']);
      expect(p.map((e) => e.title), ['Shopping list', 'Habit tracker']);
      expect(p.map((e) => e.source), ['own', 'demo']);
      expect(p[1].isDemo, isTrue);
      expect(p[0].isDemo, isFalse);
    });

    test('missing, null or not a list gives an empty list', () {
      expect(Precedent.listFromJson(null), isEmpty);
      expect(Precedent.listFromJson('lib-1'), isEmpty);
      expect(Precedent.listFromJson({'id': 'x'}), isEmpty);
    });

    test('wrong types are ignored, not fatal', () {
      final p = Precedent.listFromJson([
        'lib-1',
        3,
        {'id': 'x', 'title': 42, 'source': 'own'},
        {'id': 'y', 'title': '', 'source': 'own'},
        {'id': 7, 'title': 'Notes', 'source': 9},
      ]);
      expect(p.single.title, 'Notes');
      expect(p.single.source, isNull, reason: 'a source that is not text is dropped');
    });

    test('the words: demo marked, own plain, an unknown source shown as is', () {
      expect(builtOnWords(Precedent.listFromJson(twoPrecedents)),
          'Built on: Shopping list, Habit tracker (demo)');
      expect(
          builtOnWords(Precedent.listFromJson([
            {'id': 'a', 'title': 'Notes', 'source': 'shared'},
            {'id': 'b', 'title': 'Timer'},
          ])),
          'Built on: Notes (shared), Timer');
      expect(builtOnWords(const []), isNull);
    });
  });

  group('result approval', () {
    testWidgets('shows "Built on:" with each precedent, demo marked', (tester) async {
      await pumpResult(tester, resultJson({'precedents': twoPrecedents}));
      final line = textsIn(tester, find.byKey(const Key('built-on')));
      expect(line, 'Built on: Shopping list, Habit tracker (demo)');
    });

    testWidgets('an empty list shows nothing', (tester) async {
      await pumpResult(tester, resultJson({'precedents': <dynamic>[]}));
      expect(find.byKey(const Key('built-on')), findsNothing);
      expect(find.textContaining('Built on'), findsNothing);
    });

    testWidgets('an older engine without the key shows nothing and does not crash', (tester) async {
      await pumpResult(tester, resultJson());
      expect(find.byKey(const Key('built-on')), findsNothing);
      expect(find.text('Checks: all passed'), findsOneWidget);
    });

    testWidgets('a wrong type shows nothing and does not crash', (tester) async {
      await pumpResult(tester, resultJson({'precedents': 'lib-1'}));
      expect(find.byKey(const Key('built-on')), findsNothing);
    });
  });

  group('app page', () {
    testWidgets("each run's precedents under that run", (tester) async {
      await pumpApp(tester, [
        runJson('r-1', precedents: [twoPrecedents[1]]),
        runJson('r-2', precedents: [twoPrecedents[0]]),
      ]);
      expect(textsIn(tester, find.byKey(const Key('app-run-r-1'))),
          contains('Built on: Habit tracker (demo)'));
      final second = textsIn(tester, find.byKey(const Key('app-run-r-2')));
      expect(second, contains('Built on: Shopping list'));
      expect(second, isNot(contains('Habit tracker')), reason: 'each run its own');
      expect(second, isNot(contains('(demo)')));
    });

    testWidgets('empty, missing or wrong lists show nothing and do not crash', (tester) async {
      await pumpApp(tester, [
        runJson('r-1', precedents: <dynamic>[]),
        runJson('r-2', withKey: false),
        runJson('r-3', precedents: 5),
      ]);
      expect(find.byKey(const Key('app-run-r-1')), findsOneWidget);
      expect(find.byKey(const Key('app-run-r-2')), findsOneWidget);
      expect(find.byKey(const Key('app-run-r-3')), findsOneWidget);
      expect(find.textContaining('Built on'), findsNothing);
    });

    testWidgets('a run with two precedents lists both on one line', (tester) async {
      await pumpApp(tester, [runJson('r-1', precedents: twoPrecedents)]);
      expect(find.text('Built on: Shopping list, Habit tracker (demo)'), findsOneWidget);
    });
  });
}
