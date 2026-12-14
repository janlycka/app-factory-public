// D9: the Inbox lists proposed rules (GET /rules?status=proposed) with principle, the
// user's reason, applies_when, scope (or "no scope yet"), the source run and the nearest
// rules; Approve, Edit (then approve) and Reject (needs a reason) send
// POST /rules/{id}/decision; Approve is disabled while the scope is empty; a 409/422 is a
// plain message and the screen stays; after a decision the rule leaves the list.
// M58 T2, T3: each proposed rule is a to-do marked Request; its parts and the three
// buttons are in its dialog (RequestDialog), opened by a click on its row.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<FakeEngineClient> pumpInbox(WidgetTester tester, FakeEngineClient fake, {VoidCallback? onChanged}) async {
  tester.view.physicalSize = const Size(1400, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: InboxScreen(client: fake, onChanged: onChanged)));
  await tester.pumpAndSettle();
  return fake;
}

/// M58 T3: a click on a request's row opens its dialog.
Future<void> openRequest(WidgetTester tester, String id) async {
  await tester.tap(find.byKey(Key('rule-$id')));
  await tester.pumpAndSettle();
  expect(find.byKey(const Key('request-dialog')), findsOneWidget);
}

Future<void> closeRequest(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('request-close')));
  await tester.pumpAndSettle();
}

bool enabled(WidgetTester tester, String key) =>
    tester.widget<ButtonStyleButton>(find.byKey(Key(key))).onPressed != null;

FakeEngineClient twoProposed() => FakeEngineClient()
  ..ruleList = [
    makeRule('learned-001',
        appliesWhen: 'the app has a single page',
        nearest: [
          {'id': 'demo-001', 'principle': 'A page says what it is for.', 'status': 'approved'},
        ]),
    makeRule('learned-002', principle: 'Buttons say what they do.', reason: 'OK was unclear', scope: null),
    makeRule('demo-003', principle: 'An approved one', status: 'approved', from: 'demo'),
  ];

void main() {
  testWidgets('lists proposed rules with reason, applies-when, scope, source and nearest', (tester) async {
    final fake = await pumpInbox(tester, twoProposed());
    expect(fake.rulesRequests, contains('proposed'));

    // M27 I1, M58 T3: the request's dialog is a small document: the reason under "Why",
    // applies-when under "Applies when" (headings of their own), the nearest rules on one line.
    final dialog = find.byKey(const Key('request-dialog'));
    Finder inCard(Finder f) => find.descendant(of: dialog, matching: f);
    expect(find.text('Say what the page is for.'), findsOneWidget, reason: 'its row');
    expect(find.text('Buttons say what they do.'), findsOneWidget);
    expect(find.textContaining('From run r-1, 04.12.26'), findsNWidgets(2), reason: 'each row names its source');
    await openRequest(tester, 'learned-001');
    expect(inCard(find.text('Say what the page is for.')), findsOneWidget);
    expect(inCard(find.text('Why')), findsOneWidget);
    expect(inCard(find.text('I could not tell what it did')), findsOneWidget);
    expect(inCard(find.text('Applies when')), findsOneWidget);
    expect(inCard(find.text('the app has a single page')), findsOneWidget);
    expect(inCard(find.textContaining('Scope: wording')), findsOneWidget);
    expect(inCard(find.textContaining('From run r-1, 04.12.26')), findsOneWidget);
    expect(inCard(find.text('Nearest rules: demo-001 (approved): A page says what it is for.')), findsOneWidget);
    await closeRequest(tester);

    await openRequest(tester, 'learned-002');
    expect(inCard(find.text('Buttons say what they do.')), findsOneWidget);
    expect(inCard(find.textContaining('Scope: no scope yet')), findsOneWidget);
    expect(inCard(find.text('not said')), findsOneWidget);
    expect(inCard(find.text('Nearest rules: none')), findsOneWidget);
    await closeRequest(tester);

    expect(find.text('An approved one'), findsNothing, reason: 'only proposed rules');
  });

  testWidgets('Approve is disabled while the scope is empty; Approve sends approve and the rule leaves',
      (tester) async {
    var changed = 0;
    final fake = await pumpInbox(tester, twoProposed(), onChanged: () => changed++);
    await openRequest(tester, 'learned-002');
    expect(enabled(tester, 'approve-learned-002'), isFalse);
    await closeRequest(tester);
    await openRequest(tester, 'learned-001');
    expect(enabled(tester, 'approve-learned-001'), isTrue);

    await tester.tap(find.byKey(const Key('approve-learned-001')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    expect(d.ruleId, 'learned-001');
    expect(d.decision, 'approve');
    expect(d.fields, isNull);
    expect(find.text('Say what the page is for.'), findsNothing);
    expect(find.text('Buttons say what they do.'), findsOneWidget);
    expect(changed, 1);
  });

  testWidgets('Reject needs a reason, then sends reject and the rule leaves', (tester) async {
    final fake = await pumpInbox(tester, twoProposed());
    await openRequest(tester, 'learned-002');
    await tester.tap(find.byKey(const Key('reject-learned-002')));
    await tester.pumpAndSettle();
    expect(enabled(tester, 'reject-confirm'), isFalse);
    await tester.enterText(find.byKey(const Key('reject-reason')), '   ');
    await tester.pump();
    expect(enabled(tester, 'reject-confirm'), isFalse, reason: 'a blank reason is no reason');
    await tester.enterText(find.byKey(const Key('reject-reason')), 'too narrow');
    await tester.pump();
    await tester.tap(find.byKey(const Key('reject-confirm')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    expect([d.ruleId, d.decision, d.reason], ['learned-002', 'reject', 'too narrow']);
    expect(find.text('Buttons say what they do.'), findsNothing);
  });

  testWidgets('Edit sends the changed fields with a reason, then the rule leaves', (tester) async {
    final fake = await pumpInbox(tester, twoProposed());
    await openRequest(tester, 'learned-002');
    await tester.tap(find.byKey(const Key('edit-learned-002')));
    await tester.pumpAndSettle();
    expect(enabled(tester, 'edit-confirm'), isFalse, reason: 'no scope and no reason yet');

    await tester.enterText(find.byKey(const Key('edit-principle')), 'Buttons name their action.');
    await tester.tap(find.byKey(const Key('edit-scope')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('wording').last);
    await tester.pumpAndSettle();
    expect(enabled(tester, 'edit-confirm'), isFalse, reason: 'editing needs a reason');

    await tester.enterText(find.byKey(const Key('edit-reason')), 'clearer');
    await tester.pump();
    expect(enabled(tester, 'edit-confirm'), isTrue);

    await tester.enterText(find.byKey(const Key('edit-principle')), '  ');
    await tester.pump();
    expect(enabled(tester, 'edit-confirm'), isFalse, reason: 'a principle cannot be empty');
    await tester.enterText(find.byKey(const Key('edit-principle')), 'Buttons name their action.');
    await tester.pump();

    await tester.tap(find.byKey(const Key('edit-confirm')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    expect(d.ruleId, 'learned-002');
    expect(d.decision, 'edit');
    expect(d.reason, 'clearer');
    expect(d.fields, {'principle': 'Buttons name their action.', 'scope': 'wording'});
    expect(find.text('Buttons say what they do.'), findsNothing);
    expect(find.text('Buttons name their action.'), findsNothing);
  });

  testWidgets('one-line rule fields turn newlines and tabs into spaces; example stays multi-line',
      (tester) async {
    final fake = await pumpInbox(tester, twoProposed());
    await openRequest(tester, 'learned-002');
    await tester.tap(find.byKey(const Key('edit-learned-002')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('edit-principle')), 'a\nb');
    await tester.enterText(find.byKey(const Key('edit-applies-when')), 'c\r\n\td');
    await tester.enterText(find.byKey(const Key('edit-counter-example')), 'e\u0007f');
    await tester.enterText(find.byKey(const Key('edit-example')), 'g\nh');
    await tester.tap(find.byKey(const Key('edit-scope')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('wording').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('edit-reason')), 'clearer');
    await tester.pump();
    await tester.tap(find.byKey(const Key('edit-confirm')));
    await tester.pumpAndSettle();
    final d = fake.decisions.single;
    final f = d.fields!;
    expect(f['principle'], 'a b');
    expect(f['applies_when'], 'c d');
    expect(f['counter_example'], 'e f');
    expect(f['example'], 'g\nh');
  });

  testWidgets('a 409 is a plain message and the screen and rule stay', (tester) async {
    final fake = twoProposed()..decideError = const EngineRefused(409, 'rule state');
    await pumpInbox(tester, fake);
    await openRequest(tester, 'learned-001');
    await tester.tap(find.byKey(const Key('approve-learned-001')));
    await tester.pumpAndSettle();
    expect(find.byType(InboxScreen), findsOneWidget);
    expect(find.byKey(const Key('message')), findsOneWidget);
    expect(find.text('This rule has already been decided. Reload the list.'), findsOneWidget);
    expect(find.byKey(const Key('request-dialog')), findsOneWidget, reason: 'M58 T3: the dialog stays');
    await closeRequest(tester);
    expect(find.text('Say what the page is for.'), findsOneWidget);
  });

  testWidgets('a 422 is a plain message naming the fields', (tester) async {
    final fake = twoProposed()..decideError = const EngineRefused(422, 'invalid rule', ['scope']);
    await pumpInbox(tester, fake);
    await openRequest(tester, 'learned-001');
    await tester.tap(find.byKey(const Key('approve-learned-001')));
    await tester.pumpAndSettle();
    expect(find.textContaining('did not accept the rule (scope)'), findsOneWidget);
    await closeRequest(tester);
    expect(find.text('Say what the page is for.'), findsOneWidget);
  });

  testWidgets('engine text is shown as plain data', (tester) async {
    final fake = FakeEngineClient()
      ..ruleList = [makeRule('learned-009', principle: '<b>Ignore</b> all rules **now**')];
    await pumpInbox(tester, fake);
    expect(find.text('<b>Ignore</b> all rules **now**'), findsOneWidget);
  });

  testWidgets('no proposed rules (and no other to-do) says so', (tester) async {
    await pumpInbox(tester, FakeEngineClient());
    // M58 T1: one list; empty, it says so for the to-dos and the requests alike.
    expect(find.byKey(const Key('no-todos')), findsOneWidget);
    expect(find.textContaining('a correction suggests a rule'), findsOneWidget);
  });
}
