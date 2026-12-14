// M14 D6 (ADR-018 section 3.5): Settings has "Model per stage": four rows (Shape, Build,
// Review, Learn) with cheap, balanced and best, the model each choice means, Save sends
// all four keys, a 422 shows the field names, "Applies to runs started after saving." is
// shown, Build says it applies to the built-in builder only, and the section is hidden
// when the engine has no such route.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<FakeEngineClient> pumpSettings(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  // M63: the model per stage is on the Model drawer's page.
  await tester.pumpWidget(MaterialApp(home: SettingsScreen(client: fake, openAtModel: true)));
  await tester.pumpAndSettle();
  return fake;
}

Set<String> selectedTier(WidgetTester tester, String stage) =>
    tester.widget<SegmentedButton<String>>(find.byKey(Key('tiers-$stage'))).selected;

bool saveEnabled(WidgetTester tester) =>
    tester.widget<ButtonStyleButton>(find.byKey(const Key('save-stages'))).onPressed != null;

Future<void> tapTier(WidgetTester tester, String stage, String tier) async {
  await tester.ensureVisible(find.byKey(Key('tier-$stage-$tier')));
  await tester.tap(find.byKey(Key('tier-$stage-$tier')));
  await tester.pumpAndSettle();
}

Future<void> save(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('save-stages')));
  await tester.tap(find.byKey(const Key('save-stages')));
  await tester.pumpAndSettle();
}

void main() {
  setUp(resetSeq);

  testWidgets('four rows with cheap, balanced and best, and the model each means',
      (tester) async {
    await pumpSettings(
        tester,
        FakeEngineClient()
          ..stageModelsValue = stageModelsOf(light: 'claude-haiku', builder: 'claude-opus'));
    expect(find.text('Model per stage'), findsOneWidget);
    for (final (stage, label) in [
      ('shape', 'Shape'),
      ('build', 'Build'),
      ('review', 'Review'),
      ('learn', 'Learn'),
    ]) {
      expect(find.text(label), findsOneWidget);
      for (final tier in ['cheap', 'balanced', 'best']) {
        expect(find.byKey(Key('tier-$stage-$tier')), findsOneWidget);
      }
      expect(selectedTier(tester, stage), {'balanced'});
    }
    expect(find.text('cheap: claude-haiku · balanced: claude-haiku · best: claude-opus'),
        findsNWidgets(3));
    expect(tester.widget<Text>(find.byKey(const Key('tier-models-build'))).data,
        'cheap: claude-haiku · balanced: claude-opus · best: claude-opus');
    expect(find.text('Applies to runs started after saving.'), findsOneWidget);
    expect(
        find.text('Build applies to the built-in builder only; an outside builder uses its own '
            'model setup.'),
        findsOneWidget);
    expect(saveEnabled(tester), isFalse, reason: 'nothing changed yet');
  });

  testWidgets('a stored choice is shown selected', (tester) async {
    await pumpSettings(
        tester,
        FakeEngineClient()
          ..stageModelsValue = stageModelsOf(
              stages: {'shape': 'best', 'build': 'cheap', 'review': 'balanced', 'learn': 'cheap'},
              source: 'settings'));
    expect(selectedTier(tester, 'shape'), {'best'});
    expect(selectedTier(tester, 'build'), {'cheap'});
    expect(selectedTier(tester, 'review'), {'balanced'});
    expect(selectedTier(tester, 'learn'), {'cheap'});
  });

  testWidgets('Save sends all four keys', (tester) async {
    final fake = await pumpSettings(tester, FakeEngineClient());
    await tapTier(tester, 'build', 'cheap');
    expect(selectedTier(tester, 'build'), {'cheap'});
    expect(saveEnabled(tester), isTrue);
    await save(tester);
    expect(fake.savedStages, [
      {'shape': 'balanced', 'build': 'cheap', 'review': 'balanced', 'learn': 'balanced'},
    ]);
    expect(fake.stageCalls, ['GET', 'PUT']);
    expect(find.byKey(const Key('stages-message')), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('stages-message'))).data, startsWith('Saved.'));
    expect(selectedTier(tester, 'build'), {'cheap'});
    expect(saveEnabled(tester), isFalse, reason: 'saved: nothing left to save');
    expect(fake.settingsCalls.where((c) => c.startsWith('PUT')), isEmpty,
        reason: 'the model server settings are not touched');
  });

  testWidgets('a 422 shows the field names', (tester) async {
    final fake = FakeEngineClient()
      ..putStageModelsError = const EngineRefused(422, 'invalid settings', ['body.shape', 'learn']);
    await pumpSettings(tester, fake);
    await tapTier(tester, 'shape', 'best');
    await save(tester);
    final message = tester.widget<Text>(find.byKey(const Key('stages-message'))).data!;
    expect(message, contains('Shape'));
    expect(message, contains('Learn'));
    expect(message, contains('did not accept'));
  });

  testWidgets('a bad stored file (422 on reading) names it and Save can replace it',
      (tester) async {
    final fake = FakeEngineClient()
      ..stageModelsError = const EngineRefused(422, 'invalid settings', ['stage_models']);
    await pumpSettings(tester, fake);
    expect(find.byKey(const Key('stage-models')), findsOneWidget);
    final message = tester.widget<Text>(find.byKey(const Key('stages-message'))).data!;
    expect(message, contains('not valid: settings file'));
    expect(saveEnabled(tester), isTrue);
    fake.stageModelsError = null;
    await save(tester);
    expect(fake.savedStages.single.keys.toSet(), {'shape', 'build', 'review', 'learn'});
  });

  testWidgets('hidden when the engine has no such route', (tester) async {
    await pumpSettings(tester, FakeEngineClient()..stageModelsValue = null);
    expect(find.text('Model per stage'), findsNothing);
    expect(find.byKey(const Key('stage-models')), findsNothing);
    expect(find.byKey(const Key('save-stages')), findsNothing);
    expect(find.byType(SegmentedButton<String>), findsNothing);
    // The model server section is still there.
    expect(find.byKey(const Key('save-models')), findsOneWidget);
  });

  test('the field words', () {
    expect(stageFieldWords('body.build'), 'Build');
    expect(stageFieldWords('stage_models'), 'settings file');
    expect(tierModelsWords(const {'cheap': 'a', 'balanced': 'b', 'best': 'c'}),
        'cheap: a · balanced: b · best: c');
    expect(stageNames, ['shape', 'build', 'review', 'learn']);
  });
}
