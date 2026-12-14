// M16 D1 (ADR-019 sections 2.1, 2.2 and 12): the spec approval's "Build as" section,
// above "Builder", shows the shaped target picked and the other one greyed with "To build
// this as <label>, start a new idea and say so"; a shaped phone app that is not available
// shows its `missing` lines and Approve is disabled; with `flutter-android` the target's
// warning shows verbatim, the built-in builder is greyed with its `why`, and the first
// available outside builder is picked; Approve sends `target`; an old payload without
// `targets` shows no section and sends no `target`.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

// Not the engine's constants on purpose: the screen must show the payload's text.
const phoneWarning = 'Test: a phone app <i>takes</i> long; shown as sent.';
const builderWarning = 'Test: an outside builder uses its own tools.';
const nativeWhy = 'Test: the built-in builder builds web pages only.';
const webLabel = 'Small web page';
const phoneLabel = 'Android phone app (Flutter)';

SpecPending specFor({
  String? target = 'web-small',
  bool withTargets = true,
  bool phoneAvailable = true,
  List<String> missing = const [],
  bool opencode = true,
  bool claude = true,
  String builderDefault = 'native',
}) {
  final phone = target == flutterTarget;
  return SpecPending.fromJson({
    'kind': 'spec',
    'spec': {'title': 'Workout log', 'text': 'A phone app to log sets.'},
    'questions': <String>[],
    'builders': [
      {
        'name': 'native',
        'label': 'Built-in builder',
        'available': !phone,
        'warning': null,
        if (phone) 'why': nativeWhy,
      },
      {'name': 'opencode', 'label': 'OpenCode', 'available': opencode, 'warning': builderWarning},
      {'name': 'claude-code', 'label': 'Claude Code', 'available': claude, 'warning': builderWarning},
    ],
    'builder_default': builderDefault,
    'target': ?target,
    if (withTargets)
      'targets': [
        {'name': 'web-small', 'label': webLabel, 'available': true, 'missing': <String>[], 'warning': null},
        {
          'name': flutterTarget,
          'label': phoneLabel,
          'available': phoneAvailable,
          'missing': missing,
          'warning': phoneWarning,
        },
      ],
  });
}

Future<FakeEngineClient> pumpSpec(WidgetTester tester, SpecPending spec) async {
  tester.view.physicalSize = const Size(1200, 1800);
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

ChoiceChip targetChip(WidgetTester tester, String name) =>
    tester.widget<ChoiceChip>(find.byKey(Key('target-$name')));

ChoiceChip builderChip(WidgetTester tester, String name) =>
    tester.widget<ChoiceChip>(find.byKey(Key('builder-$name')));

FilledButton approveButton(WidgetTester tester) =>
    tester.widget<FilledButton>(find.byKey(const Key('approve')));

Future<Map<String, dynamic>> approve(WidgetTester tester, FakeEngineClient fake) async {
  await tester.ensureVisible(find.byKey(const Key('approve')));
  await tester.tap(find.byKey(const Key('approve')));
  await tester.pumpAndSettle();
  return fake.answers.single.answer;
}

void main() {
  testWidgets('a web spec: web picked, the phone greyed with how to get it, above Builder',
      (tester) async {
    await pumpSpec(tester, specFor());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('Build as'), findsOneWidget);
    expect(targetChip(tester, 'web-small').selected, isTrue);
    expect(targetChip(tester, flutterTarget).selected, isFalse);
    expect(targetChip(tester, flutterTarget).onSelected, isNull);
    expect(targetChip(tester, 'web-small').onSelected, isNotNull); // picked, not greyed
    await tester.tap(find.byKey(const Key('target-$flutterTarget')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(targetChip(tester, 'web-small').selected, isTrue); // there is no switch
    expect(
        find.text("To build this as $phoneLabel, start a new idea and say so "
            "(for example 'Flutter' or 'phone app')."),
        findsOneWidget);
    expect(find.text(phoneWarning), findsNothing);
    expect(builderChip(tester, 'native').selected, isTrue);
    final buildAs = tester.getTopLeft(find.text('Build as')).dy;
    final builder = tester.getTopLeft(find.text('Builder')).dy;
    expect(buildAs, lessThan(builder));
  });

  testWidgets('Approve on a web spec sends target web-small and no builder', (tester) async {
    final fake = await pumpSpec(tester, specFor());
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    final answer = await approve(tester, fake);
    expect(answer['decision'], 'approve');
    expect(answer['target'], 'web-small');
    expect(answer.containsKey('builder'), isFalse);
  });

  testWidgets('a phone spec: the warning verbatim, native greyed with its why, web greyed',
      (tester) async {
    await pumpSpec(tester, specFor(target: flutterTarget));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(targetChip(tester, flutterTarget).selected, isTrue);
    expect(targetChip(tester, 'web-small').selected, isFalse);
    expect(targetChip(tester, 'web-small').onSelected, isNull);
    expect(find.text('To build this as $webLabel, start a new idea and say so.'), findsOneWidget);
    final warning = find.descendant(
        of: find.byKey(const Key('target-warning')), matching: find.text(phoneWarning));
    expect(warning, findsOneWidget);
    expect(builderChip(tester, 'native').onSelected, isNull);
    expect(builderChip(tester, 'native').selected, isFalse);
    expect(find.text('Built-in builder: $nativeWhy'), findsOneWidget);
    expect(find.textContaining('not found on this computer'), findsNothing);
  });

  testWidgets('a phone spec picks the first available outside builder and shows its warning',
      (tester) async {
    final fake = await pumpSpec(tester, specFor(target: flutterTarget, opencode: false));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'claude-code').selected, isTrue);
    expect(builderChip(tester, 'opencode').onSelected, isNull);
    expect(find.text('OpenCode: not found on this computer'), findsOneWidget);
    expect(
        find.descendant(
            of: find.byKey(const Key('builder-warning')), matching: find.text(builderWarning)),
        findsOneWidget);
    expect(approveButton(tester).onPressed, isNotNull);
    final answer = await approve(tester, fake);
    expect(answer['target'], flutterTarget);
    expect(answer['builder'], 'claude-code');
    expect(answer['builder_warning_shown'], isTrue);
  });

  testWidgets('a phone spec with both outside builders picks OpenCode, the first',
      (tester) async {
    final fake = await pumpSpec(tester, specFor(target: flutterTarget));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'opencode').selected, isTrue);
    await tester.tap(find.byKey(const Key('builder-claude-code')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('builder-native')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'claude-code').selected, isTrue);
    final answer = await approve(tester, fake);
    expect(answer['builder'], 'claude-code');
    expect(answer['target'], flutterTarget);
  });

  testWidgets("a phone spec picks the first available outside builder over the engine's default",
      (tester) async {
    // Review F7: ADR-019 section 12 picks the first available outside builder.
    await pumpSpec(tester, specFor(target: flutterTarget, builderDefault: 'claude-code'));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(builderChip(tester, 'opencode').selected, isTrue);
  });

  testWidgets('a phone spec that is not available lists what is missing; Approve is off',
      (tester) async {
    final fake = await pumpSpec(
        tester,
        specFor(
          target: flutterTarget,
          phoneAvailable: false,
          missing: ['run factory flutter setup', 'Android emulator factory-test not found'],
        ));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('target-missing')), findsOneWidget);
    expect(find.text('• run factory flutter setup'), findsOneWidget);
    expect(find.text('• Android emulator factory-test not found'), findsOneWidget);
    expect(approveButton(tester).onPressed, isNull);
    await tester.tap(find.byKey(const Key('approve')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(fake.answers, isEmpty);
    // Reject still works, and sends no target.
    await tester.tap(find.byKey(const Key('reject')));
    await tester.pumpAndSettle();
    expect(fake.answers.single.answer, {'decision': 'reject'});
  });

  testWidgets('a phone spec with no outside builder found: Approve is off, with the reason',
      (tester) async {
    final fake =
        await pumpSpec(tester, specFor(target: flutterTarget, opencode: false, claude: false));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(approveButton(tester).onPressed, isNull);
    expect(find.byKey(const Key('target-no-builder')), findsOneWidget);
    await tester.tap(find.byKey(const Key('approve')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(fake.answers, isEmpty);
  });

  testWidgets('an old payload without targets: no section, no target sent', (tester) async {
    final fake = await pumpSpec(tester, specFor(target: null, withTargets: false));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expect(find.text('Build as'), findsNothing);
    expect(find.byKey(const Key('target-web-small')), findsNothing);
    final answer = await approve(tester, fake);
    expect(answer.containsKey('target'), isFalse);
  });

  testWidgets('a refused target shows the engine reason in place', (tester) async {
    final fake = await pumpSpec(tester, specFor(target: flutterTarget));
    fake.answerError = const EngineRefused(422, 'invalid answer', ['target']);
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('approve')));
    await tester.tap(find.byKey(const Key('approve')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('message')), findsOneWidget);
    expect(find.textContaining('(target)'), findsOneWidget);
  });
}
