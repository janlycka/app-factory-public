// M7 D1 (ADR-013 section 3): the app page shows title, state, the short head and the
// history of runs newest first (a row opens the run view); the waiting requests with
// Start; "Ask for a feature or a fix" with Feature and Fix enabled only when the app is
// delivered; a 409 shows its reason. The spec approval shows carried criteria as their own
// group, "Kept from earlier runs", above the new ones.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';

const appId = 'a-20261205-abc123';

Future<FakeEngineClient> pumpApp(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1400, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: fake, appId: appId)));
  await tester.pumpAndSettle();
  return fake;
}

String textsIn(WidgetTester tester, Finder f) => tester
    .widgetList<Text>(find.descendant(of: f, matching: find.byType(Text), matchRoot: true))
    .map((t) => t.data)
    .join(' ');

FakeEngineClient withApp({String state = 'delivered', List<WaitingRequest> waiting = const []}) {
  final fake = FakeEngineClient();
  fake.appViews[appId] = appView(appId, state: state, waiting: waiting, runs: [
    summary('r-1', status: 'delivered', appId: appId, idea: 'a todo app', cost: 0.1,
        createdAt: DateTime.utc(2026, 12, 3, 9)),
    summary('r-3', status: 'stopped', appId: appId, kind: 'fix', request: 'the button does nothing',
        cost: 0, unknown: 1, createdAt: DateTime.utc(2026, 12, 5, 9)),
    summary('r-2', status: 'delivered', appId: appId, kind: 'feature', request: 'add due dates',
        cost: 0.2, createdAt: DateTime.utc(2026, 12, 4, 9)),
  ]);
  for (final id in ['r-1', 'r-2', 'r-3']) {
    fake.views[id] = RunView(summary: summary(id, status: 'delivered', appId: appId), stages: const []);
  }
  return fake;
}

bool enabled(WidgetTester tester, String key) =>
    tester.widget<ButtonStyleButton>(find.byKey(Key(key))).onPressed != null;

void main() {
  setUp(resetSeq);

  testWidgets('title, state, short head, and the history newest first', (tester) async {
    await pumpApp(tester, withApp());
    expect(find.text('Todo'), findsWidgets);
    // M29: the state as a chip, its word capitalised.
    expect(textsIn(tester, find.byKey(const Key('app-state'))), contains('Delivered'));
    final head = textsIn(tester, find.byKey(const Key('app-head')));
    expect(head, contains('0123456'));
    expect(head, isNot(contains('0123456789abcdef')), reason: 'short');

    // M57 P3: the history is the Runs view, the Runs tab's table (no kind word).
    await tester.tap(find.byKey(const Key('show-runs')));
    await tester.pumpAndSettle();
    final tops = [
      for (final id in ['r-3', 'r-2', 'r-1']) tester.getTopLeft(find.byKey(Key('app-run-$id'))).dy,
    ];
    expect(tops[0] < tops[1] && tops[1] < tops[2], isTrue, reason: 'newest first');

    final fix = textsIn(tester, find.byKey(const Key('app-run-r-3')));
    expect(fix, contains('the button does nothing'));
    expect(fix, contains('stopped'));
    expect(fix, contains('unknown'));
    final feature = textsIn(tester, find.byKey(const Key('app-run-r-2')));
    expect(feature, contains('add due dates'));
    expect(feature, contains(r'$0.20'));
    final first = textsIn(tester, find.byKey(const Key('app-run-r-1')));
    expect(first, contains('a todo app'));
    expect(first, contains('delivered'));
    d7.expectPlainWords(tester, 'App page');
  });

  testWidgets('a history row opens the run view', (tester) async {
    await pumpApp(tester, withApp());
    await tester.tap(find.byKey(const Key('show-runs')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('app-run-r-2')));
    await tester.pumpAndSettle();
    expect(find.byType(RunViewScreen), findsOneWidget);
  });

  testWidgets('a waiting request has Start, which starts it', (tester) async {
    final fake = await pumpApp(
        tester,
        withApp(waiting: const [
          WaitingRequest(requestId: '7', kind: 'fix', title: 'the list is empty', reportedOn: '2026-12-05'),
        ]));
    final row = find.byKey(const Key('request-7'));
    expect(textsIn(tester, row), contains('the list is empty'));
    expect(textsIn(tester, row), contains('Fix'));
    await tester.tap(find.byKey(const Key('start-request-7')));
    await tester.pumpAndSettle();
    expect(fake.startedRequests, [(appId, '7')]);
    expect(find.byType(RunViewScreen), findsOneWidget, reason: 'the started run opens');
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('request-7')), findsNothing, reason: 'reloaded');
  });

  testWidgets('a refused Start shows its reason', (tester) async {
    final fake = withApp(waiting: const [WaitingRequest(requestId: '7', kind: 'feature', title: 'x')])
      ..startRequestError = const EngineRefused(409, 'request already started');
    await pumpApp(tester, fake);
    await tester.tap(find.byKey(const Key('start-request-7')));
    await tester.pumpAndSettle();
    expect(textsIn(tester, find.byKey(const Key('app-message'))), contains('request already started'));
  });

  testWidgets('Feature and Fix are enabled only when the app is delivered', (tester) async {
    final fake = await pumpApp(tester, withApp(state: 'building'));
    expect(find.text('Ask for a feature or a fix'), findsOneWidget);
    expect(enabled(tester, 'feature'), isFalse);
    expect(enabled(tester, 'fix'), isFalse);

    fake.appViews[appId] = appView(appId, state: 'stopped', head: null, runs: const []);
    fake.eventsController.add(ev('app_changed', runId: 'apps', data: {'app_id': appId}));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(enabled(tester, 'feature'), isFalse, reason: 'never delivered');

    fake.appViews[appId] = appView(appId, state: 'delivered');
    fake.eventsController.add(ev('app_changed', runId: 'apps', data: {'app_id': appId}));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(enabled(tester, 'feature'), isTrue);
    expect(enabled(tester, 'fix'), isTrue);
  });

  testWidgets('Feature sends the request as a feature; Fix as a fix', (tester) async {
    final fake = await pumpApp(tester, withApp());
    await tester.tap(find.byKey(const Key('feature')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('follow-up-text')), 'add a due date');
    await tester.pump();
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(fake.followUps.single.appId, appId);
    expect(fake.followUps.single.request, 'add a due date');
    expect(fake.followUps.single.kind, 'feature');
    expect(find.byType(RunViewScreen), findsOneWidget, reason: 'the new run opens');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('show-runs')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-run-r-follow-1')), findsOneWidget, reason: 'reloaded');

    fake.appViews[appId] = appView(appId);
    await tester.tap(find.byKey(const Key('ribbon-refresh')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('feature')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('follow-up-text'))).controller!.text, isEmpty);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('fix')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('follow-up-text')), 'the button does nothing');
    await tester.pump();
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(fake.followUps.last.kind, 'fix');
    expect(fake.followUps.last.request, 'the button does nothing');
  });

  testWidgets("a 409 shows the engine's reason and keeps the text", (tester) async {
    final fake = withApp()..followUpError = const EngineRefused(409, 'app is busy');
    await pumpApp(tester, fake);
    await tester.tap(find.byKey(const Key('feature')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('follow-up-text')), 'add a due date');
    await tester.pump();
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(textsIn(tester, find.byKey(const Key('app-message'))), contains('app is busy'));
    expect(find.byType(RunViewScreen), findsNothing);
    expect(tester.widget<TextField>(find.byKey(const Key('follow-up-text'))).controller!.text,
        'add a due date');
  });

  testWidgets('an unknown app says so', (tester) async {
    await pumpApp(tester, FakeEngineClient());
    expect(find.byKey(const Key('error')), findsOneWidget);
    expect(find.textContaining('does not know this app'), findsOneWidget);
  });

  group('spec approval of a follow-up', () {
    Future<FakeEngineClient> pumpSpec(WidgetTester tester, SpecPending spec) async {
      tester.view.physicalSize = const Size(1400, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final fake = FakeEngineClient();
      await tester.pumpWidget(MaterialApp(home: ApproveSpecScreen(client: fake, runId: 'r-f', spec: spec)));
      await tester.pumpAndSettle();
      return fake;
    }

    Map<String, dynamic> criterion(String id, String says) => {
          'id': id,
          'says': says,
          'steps': [
            {'click': 'button.add'},
          ],
          'expect': [
            {'visible': '#list'},
          ],
        };

    final followUp = SpecPending.fromJson({
      'kind': 'spec',
      'spec': {
        'title': 'Due dates',
        'said': ['add due dates'],
        'implied': [],
        'gaps': [],
        'text': 'Each item gets a due date.',
        'criteria': [
          criterion('c01', 'Adding an item shows it'),
          criterion('c02', 'Items survive a reload'),
          criterion('c03', 'An item shows its due date'),
        ],
        'carried_ids': ['c01', 'c02'],
      },
      'questions': [],
    });

    testWidgets('carried criteria are their own group, "Kept from earlier runs", above the new ones',
        (tester) async {
      await pumpSpec(tester, followUp);
      expect(followUp.carriedIds, ['c01', 'c02']);
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      final kept = tester.getTopLeft(find.text('Kept from earlier runs')).dy;
      final c01 = tester.getTopLeft(find.byKey(const Key('criterion-c01'))).dy;
      final c02 = tester.getTopLeft(find.byKey(const Key('criterion-c02'))).dy;
      final fresh = tester.getTopLeft(find.text('New in this spec')).dy;
      final c03 = tester.getTopLeft(find.byKey(const Key('criterion-c03'))).dy;
      expect(kept < c01 && c01 < c02 && c02 < fresh && fresh < c03, isTrue);
      d7.expectPlainWords(tester, 'Approve spec (follow-up)');
    });

    testWidgets('a carried criterion can be dropped like any other', (tester) async {
      final fake = await pumpSpec(tester, followUp);
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('criterion-c02')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.answer['criteria'], ['c01', 'c03']);
    });

    testWidgets('a new idea (no carried ids) shows no groups', (tester) async {
      await pumpSpec(
          tester,
          SpecPending.fromJson({
            'kind': 'spec',
            'spec': {
              'title': 'Todo',
              'said': [],
              'implied': [],
              'gaps': [],
              'text': 'A todo app.',
              'criteria': [criterion('c01', 'Adding an item shows it')],
            },
            'questions': [],
          }));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('Kept from earlier runs'), findsNothing);
      expect(find.text('New in this spec'), findsNothing);
      expect(find.byKey(const Key('criterion-c01')), findsOneWidget);
    });
  });
}
