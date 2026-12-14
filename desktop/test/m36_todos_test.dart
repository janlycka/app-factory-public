// M36 T1 (docs/milestones/M36.criteria.md): the Inbox becomes To-dos (rail key nav-inbox
// kept). Two columns side by side: To-dos (every outstanding item, as the Dashboard's To do
// list shows them, each with its one-click button) and Requests (the proposed rules, as the
// Inbox showed them: search, Approve, Edit, Reject). Under 1100 px they stack. The rail's
// badge counts both; the Dashboard's To do "Show all" opens the page.
// M58 T1-T3: the two columns are one list in a window as Runs (the search on the glass
// pane); each proposed rule is a to-do marked Request whose click opens its dialog.
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/notifications.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';

/// Five items (more than the Dashboard's three), one of them a proposed rule, and two
/// proposed rules.
FakeEngineClient fiveAndTwo() => everyKind()
  ..outstandingList = [
    for (final i in everyKind().outstandingList)
      if (i.kind != 'request' && i.kind != 'setup') i,
  ]
  ..ruleList = [
    makeRule('learned-001', principle: 'Buttons say what they do.'),
    makeRule('learned-002', principle: 'A page says what it is for.'),
    makeRule('demo-003', principle: 'An approved one', status: 'approved'),
  ];

Future<OutstandingFeed> pumpTodos(WidgetTester tester, FakeEngineClient fake, {required Size size}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final feed = OutstandingFeed(client: fake);
  addTearDown(feed.dispose);
  await feed.refresh();
  await tester.pumpWidget(MaterialApp(
    theme: ThemeData(pageTransitionsTheme: noPageTransitions),
    home: InboxScreen(client: fake, feed: feed),
  ));
  await tester.pumpAndSettle();
  return feed;
}

/// M58 T1: the one list on the white sheet; the glass pane beside it.
Finder inList(Finder f) => find.descendant(of: find.byKey(const Key('todo-list')), matching: f);
Finder inPane(Finder f) => find.descendant(of: find.byKey(const Key('todos-panel')), matching: f);

Finder badge(String n) =>
    find.descendant(of: find.byKey(const Key('inbox-count')), matching: find.text(n));

void main() {
  testWidgets('the page is called To-dos; one list called To-dos, no Requests column', (tester) async {
    await pumpTodos(tester, fiveAndTwo(), size: const Size(1400, 1000));
    expect(tester.widget<Text>(find.byKey(const Key('ribbon-title'))).data, 'To-dos');
    expect(inList(find.text('To-dos')), findsOneWidget);
    expect(find.text('Requests'), findsNothing);
    expect(find.byKey(const Key('requests-column')), findsNothing);
    expect(find.textContaining('Inbox'), findsNothing);
  });

  testWidgets('every outstanding item with its button, the requests in the same list', (tester) async {
    final fake = fiveAndTwo();
    await pumpTodos(tester, fake, size: const Size(1400, 1000));

    // Every item, not three; each with the Dashboard's one-click button and verb.
    for (final (id, verb) in [
      ('spec:r-spec', 'Answer'),
      ('result:r-result', 'Approve'),
      ('resume:r-stopped', 'Resume'),
      ('rule:learned-001', 'Decide'),
      ('pitch:a-3', 'Look'),
    ]) {
      final button = inList(find.byKey(Key('todo-$id')));
      expect(button, findsOneWidget, reason: id);
      expect(find.descendant(of: button, matching: find.text(verb)), findsOneWidget, reason: id);
    }
    expect(inList(find.textContaining('Speedometer')), findsOneWidget);

    // The search on the pane; each proposed rule a Request row in the list.
    expect(inPane(find.byKey(const Key('search'))), findsOneWidget);
    for (final id in ['learned-001', 'learned-002']) {
      expect(inList(find.byKey(Key('request-tag-$id'))), findsOneWidget, reason: id);
    }
    expect(find.text('An approved one'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('narrow (1000 px): the same window, a narrower pane, nothing overflows', (tester) async {
    await pumpTodos(tester, fiveAndTwo(), size: const Size(1000, 1000));
    final pane = tester.getRect(find.byKey(const Key('todos-panel')));
    final list = tester.getRect(find.byKey(const Key('todo-list')));
    expect(list.left, greaterThanOrEqualTo(pane.right - 0.5));
    expect(inList(find.byKey(const Key('rule-learned-002'))), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a to-do\'s button opens its page in one click; a rule\'s opens its request',
      (tester) async {
    final fake = fiveAndTwo();
    await pumpTodos(tester, fake, size: const Size(1400, 1000));
    await tester.tap(find.byKey(const Key('todo-resume:r-stopped')));
    await tester.pumpAndSettle();
    expect(fake.resumed, ['r-stopped']);
    expect(find.byType(InboxScreen), findsNothing, reason: 'the run opened over the page');
    tester.state<NavigatorState>(find.byType(Navigator).first).pop();
    await tester.pumpAndSettle();

    // A rule's item does not open a second To-dos page: its request's dialog opens.
    await tester.tap(find.byKey(const Key('todo-rule:learned-001')));
    await tester.pumpAndSettle();
    expect(find.byType(InboxScreen), findsOneWidget);
    expect(find.byKey(const Key('request-dialog')), findsOneWidget);
    expect(find.byKey(const Key('approve-learned-001')), findsOneWidget);
  });

  testWidgets('without a feed of its own (opened from the bell), it reads the items itself',
      (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = fiveAndTwo();
    await tester.pumpWidget(MaterialApp(home: InboxScreen(client: fake)));
    await tester.pumpAndSettle();
    expect(inList(find.byKey(const Key('todo-pitch:a-3'))), findsOneWidget);
  });

  group('in the shell', () {
    testWidgets('badge: to-dos besides rules plus proposed rules, and it follows the feed',
        (tester) async {
      final fake = fiveAndTwo();
      await pumpShell(tester, fake);
      expect(badge('6'), findsOneWidget);
      fake.outstandingList = [...fake.outstandingList, item('setup', id: 'setup:model', appId: null)];
      // The feed reads again on its timer; the badge follows it.
      await tester.pump(const Duration(seconds: 16));
      await tester.pumpAndSettle();
      expect(badge('7'), findsOneWidget);
    });

    testWidgets('the rail opens it with the shell\'s items; the Dashboard\'s Show all opens it too',
        (tester) async {
      final fake = fiveAndTwo();
      await pumpShell(tester, fake);
      await tapKey(tester, 'show-all-todo');
      expect(find.byType(InboxScreen), findsOneWidget);
      expect(tester.widget<InboxScreen>(find.byType(InboxScreen)).feed, isNotNull,
          reason: 'the shell hands its feed over');
      // M37 S1: a top-level tab shows no title; the rail names it.
      expect(find.descendant(of: find.byKey(const Key('rail')), matching: find.text('To-dos')), findsOneWidget);
      expect(inList(find.byKey(const Key('todo-pitch:a-3'))), findsOneWidget);

      await tapKey(tester, 'nav-dashboard');
      await tapKey(tester, 'nav-inbox');
      expect(find.byType(InboxScreen), findsOneWidget);
      expect(inList(find.byKey(const Key('request-tag-learned-002'))), findsOneWidget);
    });
  });
}
