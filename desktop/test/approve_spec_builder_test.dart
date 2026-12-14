// M11 D1 (ADR-017 section 2.2): the spec approval's "Builder" section lists the payload's
// builders with the default picked; an unavailable one is disabled with "not found on this
// computer"; picking an outside builder shows the payload's warning text verbatim, next to
// the choice and above Approve; Approve sends `builder` and `builder_warning_shown: true`
// only for an outside builder, and neither for native; an old payload without `builders`
// shows no section and sends neither.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

// Not the engine's constant on purpose: the screen must show whatever text the payload
// sends, so a test text that differs proves it is not hard-coded.
const warning = 'This builder uses its own tools; App Factory checks its result, not its steps.';
const otherWarning = 'Test warning <b>as sent</b>, never rewritten.';

SpecPending specWith({
  String builderDefault = 'native',
  bool claudeAvailable = false,
  String opencodeWarning = warning,
  bool withBuilders = true,
}) =>
    SpecPending.fromJson({
      'kind': 'spec',
      'spec': {'title': 'Shopping list', 'text': 'A one-page list.'},
      'questions': <String>[],
      if (withBuilders) ...{
        'builders': [
          {'name': 'native', 'label': 'Built-in builder', 'available': true, 'warning': null},
          {'name': 'opencode', 'label': 'OpenCode', 'available': true, 'warning': opencodeWarning},
          {
            'name': 'claude-code',
            'label': 'Claude Code',
            'available': claudeAvailable,
            'warning': warning,
          },
        ],
        'builder_default': builderDefault,
      },
    });

Future<FakeEngineClient> pumpSpec(WidgetTester tester, SpecPending spec) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => Scaffold(
        body: TextButton(
          onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => ApproveSpecScreen(client: fake, runId: 'r1', spec: spec))),
          child: const Text('open'),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
  return fake;
}

ChoiceChip chip(WidgetTester tester, String name) =>
    tester.widget<ChoiceChip>(find.byKey(Key('builder-$name')));

Future<Map<String, dynamic>> approve(WidgetTester tester, FakeEngineClient fake) async {
  await tester.tap(find.byKey(const Key('approve')));
  await tester.pumpAndSettle();
  return fake.answers.single.answer;
}

void main() {
  testWidgets('lists the builders with the default picked and no warning for native',
      (tester) async {
    await pumpSpec(tester, specWith());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('Builder'), findsOneWidget);
    expect(find.text('Built-in builder'), findsOneWidget);
    expect(find.text('OpenCode'), findsOneWidget);
    expect(chip(tester, 'native').selected, isTrue);
    expect(chip(tester, 'opencode').selected, isFalse);
    expect(find.byKey(const Key('builder-warning')), findsNothing);
    expect(find.text(warning), findsNothing);
  });

  testWidgets('an unavailable builder is disabled: "not found on this computer"',
      (tester) async {
    await pumpSpec(tester, specWith());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('Claude Code: not found on this computer'), findsOneWidget);
    expect(chip(tester, 'claude-code').onSelected, isNull);
    expect(chip(tester, 'opencode').onSelected, isNotNull);
    await tester.tap(find.byKey(const Key('builder-claude-code')));
    await tester.pumpAndSettle();
    expect(chip(tester, 'native').selected, isTrue);
  });

  testWidgets('picking an outside builder shows the payload warning verbatim above Approve',
      (tester) async {
    await pumpSpec(tester, specWith(opencodeWarning: otherWarning));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('builder-opencode')));
    await tester.pumpAndSettle();
    expect(chip(tester, 'opencode').selected, isTrue);
    final shown = find.descendant(
        of: find.byKey(const Key('builder-warning')), matching: find.text(otherWarning));
    expect(shown, findsOneWidget);
    // next to the choice and above Approve
    final chipBottom = tester.getBottomLeft(find.byKey(const Key('builder-opencode'))).dy;
    final warnTop = tester.getTopLeft(find.byKey(const Key('builder-warning'))).dy;
    final approveTop = tester.getTopLeft(find.byKey(const Key('approve'))).dy;
    expect(warnTop, greaterThanOrEqualTo(chipBottom));
    expect(warnTop - chipBottom, lessThan(40));
    expect(approveTop, greaterThan(warnTop));
    // back to native: the warning goes
    await tester.tap(find.byKey(const Key('builder-native')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('builder-warning')), findsNothing);
  });

  testWidgets('Approve with OpenCode sends builder and builder_warning_shown', (tester) async {
    final fake = await pumpSpec(tester, specWith());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('builder-opencode')));
    await tester.pumpAndSettle();
    final answer = await approve(tester, fake);
    expect(answer['decision'], 'approve');
    expect(answer['builder'], 'opencode');
    expect(answer['builder_warning_shown'], isTrue);
  });

  testWidgets('Approve with native sends neither field', (tester) async {
    final fake = await pumpSpec(tester, specWith());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    final answer = await approve(tester, fake);
    expect(answer.containsKey('builder'), isFalse);
    expect(answer.containsKey('builder_warning_shown'), isFalse);
  });

  testWidgets('an outside default is picked and its warning shown on opening', (tester) async {
    final fake = await pumpSpec(tester, specWith(builderDefault: 'opencode'));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(chip(tester, 'opencode').selected, isTrue);
    expect(find.text(warning), findsOneWidget);
    final answer = await approve(tester, fake);
    expect(answer['builder'], 'opencode');
    expect(answer['builder_warning_shown'], isTrue);
  });

  testWidgets('an unavailable default falls back to native', (tester) async {
    final fake = await pumpSpec(tester, specWith(builderDefault: 'claude-code'));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(chip(tester, 'native').selected, isTrue);
    expect(find.byKey(const Key('builder-warning')), findsNothing);
    final answer = await approve(tester, fake);
    expect(answer.containsKey('builder'), isFalse);
  });

  testWidgets('Reject never sends a builder', (tester) async {
    final fake = await pumpSpec(tester, specWith(builderDefault: 'opencode'));
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {'decision': 'reject'});
  });

  testWidgets('an old payload without builders shows no section and sends neither',
      (tester) async {
    final fake = await pumpSpec(tester, specWith(withBuilders: false));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('Builder'), findsNothing);
    expect(find.byType(ChoiceChip), findsNothing);
    final answer = await approve(tester, fake);
    expect(answer.containsKey('builder'), isFalse);
    expect(answer.containsKey('builder_warning_shown'), isFalse);
  });
}
