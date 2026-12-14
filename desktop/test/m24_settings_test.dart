// M24 C1 and C3: Settings says when FACTORY_MODEL_LOCAL made a custom server local, and the
// image model shows as set by .env when FACTORY_IMAGE_MODEL names it (no choice offered).
import 'package:app_factory_desktop/engine/icon_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

ModelSettings custom({required bool local, String? setBy}) => ModelSettings(
      mode: 'live',
      server: 'custom',
      baseUrl: 'https://myserver.lan/v1',
      builderModel: 'big',
      lightModel: 'small',
      local: local,
      keyPresent: false,
      source: 'env',
      localSetBy: setBy,
    );

Future<FakeEngineClient> open(WidgetTester tester, FakeEngineClient fake) async {
  tester.view.physicalSize = const Size(1400, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  // M63: the model's settings are behind the Model drawer.
  await tester.pumpWidget(MaterialApp(home: SettingsScreen(client: fake, openAtModel: true)));
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  test('C1: local_set_by is read from the engine', () {
    final m = ModelSettings.fromJson({
      'mode': 'live',
      'server': 'custom',
      'base_url': 'https://myserver.lan/v1',
      'builder_model': 'b',
      'light_model': 'l',
      'local': true,
      'local_set_by': 'FACTORY_MODEL_LOCAL',
      'key_present': false,
      'source': 'env',
    });
    expect(m.localSetBy, 'FACTORY_MODEL_LOCAL');
    expect(localWords(m), contains('local (set by FACTORY_MODEL_LOCAL)'));
    expect(localWords(custom(local: true)), isNot(contains('set by')));
    expect(localWords(custom(local: false)), isNull);
  });

  testWidgets('C1: Settings shows "local (set by FACTORY_MODEL_LOCAL)"', (tester) async {
    await open(
        tester,
        FakeEngineClient(mode: 'live')
          ..envModelSettings = custom(local: true, setBy: 'FACTORY_MODEL_LOCAL'));
    final text = tester.widget<Text>(find.byKey(const Key('local-status'))).data ?? '';
    expect(text, contains('local (set by FACTORY_MODEL_LOCAL)'));
  });

  testWidgets('C1: a custom server that is not local says nothing about it', (tester) async {
    await open(tester, FakeEngineClient(mode: 'live')..envModelSettings = custom(local: false));
    expect(find.byKey(const Key('local-status')), findsNothing);
  });

  testWidgets('C3: the image model set by .env is shown, with no choice', (tester) async {
    final value = IconModels.fromJson({
      'models': [
        {'id': 'my-image', 'jpeg': false},
      ],
      'model': 'my-image',
      'default': 'my-image',
      'source': 'env',
      'answered': true,
      'line': null,
    });
    expect(value.fromEnv, isTrue);
    await open(tester, FakeEngineClient(mode: 'live')..iconModelsValue = value);
    final text = tester.widget<Text>(find.byKey(const Key('image-model-env'))).data ?? '';
    expect(text, contains('my-image'));
    expect(text, contains('set by .env'));
    expect(find.byKey(const Key('image-model-choice')), findsNothing);
  });
}
