// Review F3 (M16 task 4): a phone spec blocked because this computer was not ready (or no
// outside builder was found) can be unblocked without a new idea: "Check again" asks the
// engine (`POST /runs/{id}/recheck`) for the pending approval's targets and builders now,
// and the screen takes the fresh ones, keeping the spec text, answers and criteria as
// edited. Review F7: on a phone spec the first available outside builder is picked, even
// when the engine's default is another one.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_spec_target_test.dart' show approveButton, builderChip, pumpSpec, specFor;
import 'fake_engine_client.dart';
import 'fake_transport.dart';

Map<String, dynamic> pendingJson({
  bool phoneAvailable = true,
  List<String> missing = const [],
  bool opencode = true,
  bool claude = true,
}) =>
    {
      'kind': 'spec',
      'spec': {'title': 'Workout log', 'text': 'A phone app to log sets.'},
      'questions': ['Who uses it?'],
      'builders': [
        {
          'name': 'native',
          'label': 'Built-in builder',
          'available': false,
          'warning': null,
          'why': 'web only',
        },
        {'name': 'opencode', 'label': 'OpenCode', 'available': opencode, 'warning': 'w'},
        {'name': 'claude-code', 'label': 'Claude Code', 'available': claude, 'warning': 'w'},
      ],
      'builder_default': 'opencode',
      'target': flutterTarget,
      'targets': [
        {'name': 'web-small', 'label': 'Small web page', 'available': true, 'missing': <String>[]},
        {
          'name': flutterTarget,
          'label': 'Android phone app (Flutter)',
          'available': phoneAvailable,
          'missing': missing,
          'warning': 'slow',
        },
      ],
    };

RunView viewWith(Map<String, dynamic> pending) => RunView(
      summary: summary('r1', status: 'waiting'),
      stages: const [],
      waitingFor: 'spec',
      pending: pending,
    );

Future<void> tapRecheck(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('recheck')));
  await tester.tap(find.byKey(const Key('recheck')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a phone spec not ready: Check again takes the fresh targets, keeps the edits',
      (tester) async {
    final spec = SpecPending.fromJson(
        pendingJson(phoneAvailable: false, missing: ['run factory flutter setup']));
    final fake = await pumpSpec(tester, spec);
    // M22: the spec and the answers are on page 1, Approve and Check again on page 2.
    await tester.enterText(find.byKey(const Key('spec-text')), 'A phone app to log sets, edited.');
    await tester.enterText(find.byKey(const Key('answer-0')), 'Me at the gym');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(approveButton(tester).onPressed, isNull);
    fake.recheckView = viewWith(pendingJson());
    await tapRecheck(tester);
    expect(fake.rechecks, ['r1']);
    expect(find.byKey(const Key('target-missing')), findsNothing);
    expect(find.byKey(const Key('recheck')), findsNothing);
    expect(approveButton(tester).onPressed, isNotNull);
    await tester.tap(find.byKey(const Key('back')));
    await tester.pumpAndSettle();
    expect(find.text('A phone app to log sets, edited.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('approve')));
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    final answer = fake.answers.single.answer;
    expect(answer['edited_text'], 'A phone app to log sets, edited.');
    expect(answer['answers'], {'Who uses it?': 'Me at the gym'});
    expect(answer['target'], flutterTarget);
    expect(answer['builder'], 'opencode');
  });

  testWidgets('no outside builder found: Check again picks the one installed meanwhile',
      (tester) async {
    final fake = await pumpSpec(
        tester, SpecPending.fromJson(pendingJson(opencode: false, claude: false)));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(approveButton(tester).onPressed, isNull);
    expect(find.byKey(const Key('target-no-builder')), findsOneWidget);
    fake.recheckView = viewWith(pendingJson(opencode: false));
    await tapRecheck(tester);
    expect(builderChip(tester, 'claude-code').selected, isTrue);
    expect(find.byKey(const Key('target-no-builder')), findsNothing);
    expect(approveButton(tester).onPressed, isNotNull);
  });

  testWidgets('still not ready after Check again: the new missing lines, Approve stays off',
      (tester) async {
    final fake = await pumpSpec(
        tester,
        SpecPending.fromJson(
            pendingJson(phoneAvailable: false, missing: ['run factory flutter setup'])));
    fake.recheckView =
        viewWith(pendingJson(phoneAvailable: false, missing: ['Android SDK not found']));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tapRecheck(tester);
    expect(find.text('• Android SDK not found'), findsOneWidget);
    expect(find.text('• run factory flutter setup'), findsNothing);
    expect(approveButton(tester).onPressed, isNull);
    expect(find.byKey(const Key('recheck')), findsOneWidget);
  });

  testWidgets('an engine that refuses the check shows its reason in place', (tester) async {
    final fake = await pumpSpec(
        tester, SpecPending.fromJson(pendingJson(phoneAvailable: false, missing: ['x'])));
    fake.recheckError = const EngineRefused(404, 'not found');
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tapRecheck(tester);
    expect(find.byKey(const Key('message')), findsOneWidget);
    expect(approveButton(tester).onPressed, isNull);
  });

  testWidgets('a ready phone spec and a web spec show no Check again', (tester) async {
    await pumpSpec(tester, SpecPending.fromJson(pendingJson()));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('recheck')), findsNothing);
  });

  testWidgets('F7: a phone spec picks OpenCode, the first, over a Claude Code default',
      (tester) async {
    final fake =
        await pumpSpec(tester, specFor(target: flutterTarget, builderDefault: 'claude-code'));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'opencode').selected, isTrue);
    expect(builderChip(tester, 'claude-code').selected, isFalse);
    await tester.ensureVisible(find.byKey(const Key('approve')));
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer['builder'], 'opencode');
  });

  testWidgets('F7: a web spec keeps the engine default', (tester) async {
    await pumpSpec(tester, specFor(builderDefault: 'claude-code'));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'claude-code').selected, isTrue);
  });

  test('the HTTP client posts /runs/{id}/recheck with the token and reads the view', () async {
    final t = FakeTransport((req, _) => req.method == 'POST' && req.url.path == '/runs/r-1/recheck'
        ? jsonResponse({
            'summary': {
              'run_id': 'r-1',
              'created_at': '2026-12-07T10:00:00Z',
              'updated_at': '2026-12-07T10:00:00Z',
              'status': 'waiting',
            },
            'stages': <Object>[],
            'waiting_for': 'spec',
            'pending': pendingJson(),
          })
        : jsonResponse({'detail': {'error': 'not found'}}, status: 404));
    final c = HttpEngineClient(Uri.parse('http://127.0.0.1:9999'), 'tok', transport: t);
    final spec = (await c.recheck('r-1')).specPending!;
    expect(spec.shapedTarget?.available, isTrue);
    expect(t.sent.single.headers['authorization'], 'Bearer tok');
    await expectLater(c.recheck('r-2'), throwsA(isA<EngineRefused>()));
  });
}
