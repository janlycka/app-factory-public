// D12: the Settings screen for the model server (ADR-004 sections 6 and 10). Shows mode,
// server choice, base URL, model ids, where the values come from and whether a key is
// present; Save sends PUT (the full object of four fields), "Back to .env" sends DELETE,
// "Test the connection" sends POST .../test and shows ok or the error class; disabled in
// scripted mode; a 422 names the field; the banner shows the server and is re-read after
// a change. Never a key field.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'full_app.dart';

Future<FakeEngineClient> openSettings(WidgetTester tester, FakeEngineClient fake, {bool full = false}) async {
  if (full) {
    await pumpFullApp(tester, fake, d7.settings);
  } else {
    await d7.pumpApp(tester, fake);
  }
  await tester.tap(find.byKey(const Key('nav-settings')));
  await tester.pumpAndSettle();
  expect(find.byType(SettingsScreen), findsOneWidget);
  // M63: the model's settings are behind the Model drawer.
  await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
  await tester.pumpAndSettle();
  return fake;
}

String textOf(WidgetTester tester, String key) =>
    tester.widget<Text>(find.byKey(Key(key))).data ?? '';

String fieldText(WidgetTester tester, String key) => tester
    .widget<EditableText>(
        find.descendant(of: find.byKey(Key(key)), matching: find.byType(EditableText)))
    .controller
    .text;

bool enabled(WidgetTester tester, String key) =>
    tester.widget<ButtonStyleButton>(find.byKey(Key(key))).onPressed != null;

bool chipSelected(WidgetTester tester, String key) =>
    tester.widget<ChoiceChip>(find.byKey(Key(key))).selected;

/// No field on the screen asks for a key or a token. M26: the engine's own address and
/// token (the desktop's connection, formerly a dialog) are Settings' Connection section;
/// the check covers every other field, the model server's included.
void expectNoKeyField(WidgetTester tester) {
  final connection = find.descendant(
      of: find.byKey(const Key('connection-section')), matching: find.byType(TextField));
  final inConnection = tester.widgetList<TextField>(connection).toSet();
  for (final f in tester.widgetList<TextField>(find.byType(TextField))) {
    if (inConnection.contains(f)) continue;
    final label = '${f.decoration?.labelText} ${f.decoration?.hintText}'.toLowerCase();
    expect(label, isNot(contains('key')));
    expect(label, isNot(contains('token')));
    expect(f.obscureText, isFalse);
  }
}

void main() {
  setUp(resetSeq);

  testWidgets('shows mode, OpenRouter, model ids, source and key found', (tester) async {
    await openSettings(tester, FakeEngineClient(mode: 'live'), full: true);
    expect(textOf(tester, 'settings-mode'), contains('live'));
    expect(find.textContaining('Restart the engine to change it'), findsOneWidget);
    expect(chipSelected(tester, 'server-openrouter'), isTrue);
    expect(chipSelected(tester, 'server-custom'), isFalse);
    expect(find.text('OpenRouter'), findsOneWidget);
    expect(find.text('Local or other server (OpenAI-compatible)'), findsOneWidget);
    expect(find.byKey(const Key('base-url')), findsNothing, reason: 'OpenRouter needs no URL');
    expect(fieldText(tester, 'builder-model'), 'anthropic/claude-sonnet-5.5');
    expect(fieldText(tester, 'light-model'), 'anthropic/claude-haiku-5.5');
    expect(textOf(tester, 'settings-source'), contains('from .env'));
    expect(textOf(tester, 'key-status'), 'Key found in .env');
    expect(enabled(tester, 'test-connection'), isTrue);
    expect(enabled(tester, 'reset-models'), isFalse, reason: 'already from .env');
    expectNoKeyField(tester);
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('OpenRouter without a key says which variable is missing', (tester) async {
    await openSettings(
        tester, FakeEngineClient(mode: 'live')..envModelSettings = openRouterSettings(keyPresent: false));
    expect(textOf(tester, 'key-status'), contains('OPENROUTER_API_KEY missing in .env'));
  });

  testWidgets('a local server shows its URL with the hints, and the key note', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..envModelSettings = localSettings(source: 'env');
    await openSettings(tester, fake);
    expect(chipSelected(tester, 'server-custom'), isTrue);
    expect(fieldText(tester, 'base-url'), 'http://127.0.0.1:11434/v1');
    final field = tester.widget<TextField>(find.byKey(const Key('base-url')));
    final help = '${field.decoration?.hintText} ${field.decoration?.helperText}';
    expect(help, contains('http://127.0.0.1:11434/v1'));
    expect(help, contains('Ollama'));
    expect(help, contains('http://<IP>:<port>/v1'));
    expect(textOf(tester, 'key-status'),
        'No key set — put FACTORY_MODEL_API_KEY in .env if your server needs one');
    expectNoKeyField(tester);
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('Save sends PUT with the four fields, then the banner is re-read', (tester) async {
    final fake = await openSettings(tester, FakeEngineClient(mode: 'live'));
    expect(d7.modeChipText('Live — OpenRouter'), findsOneWidget);

    await tester.tap(find.byKey(const Key('server-custom')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('base-url')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('base-url')), 'http://127.0.0.1:11434/v1');
    await tester.enterText(find.byKey(const Key('builder-model')), 'qwen3-coder:30b');
    await tester.enterText(find.byKey(const Key('light-model')), 'qwen3:8b');
    await tester.pump();
    final before = fake.infoCalls;
    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();

    expect(fake.settingsCalls.where((c) => c == 'PUT'), hasLength(1));
    expect(fake.savedSettings.single, {
      'server': 'custom',
      'base_url': 'http://127.0.0.1:11434/v1',
      'builder_model': 'qwen3-coder:30b',
      'light_model': 'qwen3:8b',
    });
    expect(textOf(tester, 'settings-source'), contains('set here'));
    expect(textOf(tester, 'settings-message'), contains('Saved'));
    expect(fake.infoCalls, greaterThan(before), reason: 'the banner re-reads /info');
    expect(d7.modeChipText('Live — local server'), findsOneWidget);
    expect(enabled(tester, 'reset-models'), isTrue);
  });

  testWidgets('Save with OpenRouter sends the OpenRouter address', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..envModelSettings = localSettings(source: 'env');
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('server-openrouter')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();
    expect(fake.savedSettings.single['server'], 'openrouter');
    expect(fake.savedSettings.single['base_url'], 'https://openrouter.ai/api/v1');
    expect(fake.savedSettings.single.keys, {'server', 'base_url', 'builder_model', 'light_model'});
  });

  testWidgets('Back to .env sends DELETE and shows the .env values', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..modelSettingsValue = localSettings();
    await openSettings(tester, fake);
    expect(textOf(tester, 'settings-source'), contains('set here'));
    expect(d7.modeChipText('Live — local server'), findsOneWidget);
    await tester.tap(find.byKey(const Key('reset-models')));
    await tester.pumpAndSettle();
    expect(fake.settingsCalls.last, 'DELETE');
    expect(textOf(tester, 'settings-source'), contains('from .env'));
    expect(chipSelected(tester, 'server-openrouter'), isTrue);
    expect(fieldText(tester, 'builder-model'), 'anthropic/claude-sonnet-5.5');
    expect(d7.modeChipText('Live — OpenRouter'), findsOneWidget, reason: 'the banner re-reads /info');
  });

  testWidgets('a 422 names the field in plain words', (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..saveError = const EngineRefused(422, 'invalid settings', ['base_url']);
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('server-custom')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('base-url')), 'http://example.com/v1');
    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();
    final msg = textOf(tester, 'settings-message');
    expect(msg, contains('base URL'));
    expect(msg, isNot(contains('example.com')));
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('Test the connection shows ok with the model id and the time', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..modelSettingsValue = localSettings();
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(fake.settingsCalls.last, 'TEST');
    final msg = textOf(tester, 'test-result');
    expect(msg, contains('qwen3:8b'));
    expect(msg, contains('1.2 s'));
    expect(msg.toLowerCase(), contains('ok'));
  });

  testWidgets('a failed test shows the error class', (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..modelSettingsValue = localSettings()
      ..testResult = const ConnectionTest(
          ok: false, modelId: 'qwen3:8b', durationMs: 40, error: 'APIConnectionError');
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(textOf(tester, 'test-result'), contains('APIConnectionError'));
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('a 429 says to wait; a 422 names the missing key variable', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..testError = const EngineRefused(429, 'too soon');
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(textOf(tester, 'test-result'), contains('wait a few seconds'));

    fake.testError = const EngineRefused(422, 'invalid settings', ['OPENROUTER_API_KEY']);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(textOf(tester, 'test-result'), contains('OPENROUTER_API_KEY'));
  });

  testWidgets('scripted mode: the test is disabled and nothing is sent', (tester) async {
    final fake = await openSettings(tester, FakeEngineClient(mode: 'scripted'), full: true);
    expect(textOf(tester, 'settings-mode'), contains('scripted'));
    expect(enabled(tester, 'test-connection'), isFalse);
    await tester.tap(find.byKey(const Key('test-connection')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(fake.settingsCalls, isNot(contains('TEST')));
    expect(enabled(tester, 'save-models'), isTrue, reason: 'settings apply to the next live run');
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('unsaved changes: the test waits for Save', (tester) async {
    await openSettings(tester, FakeEngineClient(mode: 'live'));
    await tester.enterText(find.byKey(const Key('light-model')), 'other/model');
    await tester.pump();
    expect(enabled(tester, 'test-connection'), isFalse);
    expect(find.textContaining('Save first'), findsOneWidget);
  });

  testWidgets('a bad settings file: the error names the fields, Back to .env repairs it',
      (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..modelSettingsValue = localSettings()
      ..loadError = const EngineRefused(422, 'invalid settings', ['builder_model', 'base_url']);
    await openSettings(tester, fake);
    final msg = textOf(tester, 'settings-load-error');
    expect(msg, contains('builder model'));
    expect(msg, contains('base URL'));
    expect(find.text('Try again'), findsOneWidget);
    expect(enabled(tester, 'reset-models'), isTrue);
    d7.expectPlainWords(tester, 'Settings');

    final info = fake.infoCalls;
    final gets = fake.settingsCalls.where((c) => c == 'GET').length;
    await tester.tap(find.byKey(const Key('reset-models')));
    await tester.pumpAndSettle();
    expect(fake.settingsCalls, contains('DELETE'));
    expect(fake.settingsCalls.where((c) => c == 'GET').length, greaterThan(gets),
        reason: 'the settings are read again');
    expect(fake.infoCalls, greaterThan(info), reason: 'the banner re-reads /info');
    expect(find.byKey(const Key('settings-load-error')), findsNothing);
    expect(textOf(tester, 'settings-source'), contains('from .env'));
    expect(chipSelected(tester, 'server-openrouter'), isTrue);
    expect(d7.modeChipText('Live — OpenRouter'), findsOneWidget);
  });

  testWidgets('bad .env values: Back to .env says to fix the FACTORY_MODEL_ lines',
      (tester) async {
    const bad = EngineRefused(422, 'invalid settings', ['FACTORY_MODEL_BUILDER']);
    final fake = FakeEngineClient(mode: 'live')
      ..loadError = bad
      ..resetError = bad;
    await openSettings(tester, fake);
    expect(textOf(tester, 'settings-load-error'), contains('FACTORY_MODEL_BUILDER'));
    await tester.tap(find.byKey(const Key('reset-models')));
    await tester.pumpAndSettle();
    expect(fake.settingsCalls, contains('DELETE'));
    final msg = textOf(tester, 'settings-message');
    expect(msg, contains('Fix the FACTORY_MODEL_ lines in .env and restart the engine'));
    expect(msg, contains('FACTORY_MODEL_BUILDER'));
    expect(find.text('Try again'), findsOneWidget);
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('Try again reads the settings again', (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..loadError = const EngineRefused(422, 'invalid settings', ['model_settings']);
    await openSettings(tester, fake);
    expect(textOf(tester, 'settings-load-error'), contains('settings file'));
    fake.loadError = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('settings-load-error')), findsNothing);
    expect(textOf(tester, 'settings-source'), contains('from .env'));
  });

  // D15 (ADR-008 section 5): Anthropic and OpenAI with the user's own API key.
  testWidgets('D15: the two kinds are offered; Anthropic shows its fixed URL and defaults',
      (tester) async {
    final fake = await openSettings(tester, FakeEngineClient(mode: 'live'));
    expect(find.text('Anthropic (your API key)'), findsOneWidget);
    expect(find.text('OpenAI (your API key)'), findsOneWidget);
    await tester.tap(find.byKey(const Key('server-anthropic')));
    await tester.pumpAndSettle();
    expect(chipSelected(tester, 'server-anthropic'), isTrue);
    expect(find.byKey(const Key('base-url')), findsNothing, reason: 'the address is fixed');
    expect(textOf(tester, 'fixed-url'), contains('https://api.anthropic.com'));
    expect(fieldText(tester, 'builder-model'), 'claude-opus-5-5');
    expect(fieldText(tester, 'light-model'), 'claude-haiku-5-5');
    expectNoKeyField(tester);
    d7.expectPlainWords(tester, 'Settings');

    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();
    expect(fake.savedSettings.single, {
      'server': 'anthropic',
      'base_url': 'https://api.anthropic.com',
      'builder_model': 'claude-opus-5-5',
      'light_model': 'claude-haiku-5-5',
    });
    expect(textOf(tester, 'key-status'), 'ANTHROPIC_API_KEY set in .env');
    expect(d7.modeChipText('Live — Anthropic'), findsOneWidget, reason: 'the banner re-reads /info');
  });

  testWidgets('D15: OpenAI shows its fixed URL, empty model fields that are required',
      (tester) async {
    final fake = await openSettings(tester, FakeEngineClient(mode: 'live'));
    await tester.tap(find.byKey(const Key('server-openai')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('base-url')), findsNothing);
    expect(textOf(tester, 'fixed-url'), contains('https://api.openai.com/v1'));
    expect(fieldText(tester, 'builder-model'), '');
    expect(fieldText(tester, 'light-model'), '');
    expect(enabled(tester, 'save-models'), isFalse, reason: 'both model ids are required');
    expect(find.textContaining('both model ids'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('builder-model')), 'gpt-6');
    await tester.pump();
    expect(enabled(tester, 'save-models'), isFalse);
    await tester.enterText(find.byKey(const Key('light-model')), 'gpt-6-mini');
    await tester.pump();
    expect(enabled(tester, 'save-models'), isTrue);
    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();
    expect(fake.savedSettings.single, {
      'server': 'openai',
      'base_url': 'https://api.openai.com/v1',
      'builder_model': 'gpt-6',
      'light_model': 'gpt-6-mini',
    });
    expect(textOf(tester, 'key-status'), 'OPENAI_API_KEY set in .env');
    expect(d7.modeChipText('Live — OpenAI'), findsOneWidget);
    d7.expectPlainWords(tester, 'Settings');
  });

  testWidgets('D15: a missing key says which variable and what to do', (tester) async {
    await openSettings(tester,
        FakeEngineClient(mode: 'live')..modelSettingsValue = anthropicSettings(keyPresent: false));
    expect(chipSelected(tester, 'server-anthropic'), isTrue);
    expect(textOf(tester, 'key-status'),
        'ANTHROPIC_API_KEY missing in .env. Add it there, or choose another server.');
    await tester.pumpWidget(Container());
    await openSettings(tester,
        FakeEngineClient(mode: 'live')..modelSettingsValue = openaiSettings(keyPresent: false));
    expect(chipSelected(tester, 'server-openai'), isTrue);
    expect(textOf(tester, 'fixed-url'), contains('https://api.openai.com/v1'));
    expect(fieldText(tester, 'builder-model'), 'gpt-6');
    expect(textOf(tester, 'key-status'),
        'OPENAI_API_KEY missing in .env. Add it there, or choose another server.');
    expectNoKeyField(tester);
  });

  testWidgets('D15: a 422 naming the Anthropic key says it is missing in .env', (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..modelSettingsValue = anthropicSettings(keyPresent: false)
      ..testError = const EngineRefused(422, 'invalid settings', ['ANTHROPIC_API_KEY']);
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(textOf(tester, 'test-result'),
        'ANTHROPIC_API_KEY missing in .env. Add it there, or choose another server.');
  });

  testWidgets('D15: Test the connection works for Anthropic as for the other servers',
      (tester) async {
    final fake = FakeEngineClient(mode: 'live')
      ..modelSettingsValue = anthropicSettings()
      ..testResult =
          const ConnectionTest(ok: true, modelId: 'claude-haiku-5-5', durationMs: 800, error: null);
    await openSettings(tester, fake);
    expect(enabled(tester, 'test-connection'), isTrue);
    await tester.tap(find.byKey(const Key('test-connection')));
    await tester.pumpAndSettle();
    expect(fake.settingsCalls.last, 'TEST');
    expect(textOf(tester, 'test-result'), contains('claude-haiku-5-5'));
  });

  testWidgets('D15: switching back to the saved server restores its values', (tester) async {
    final fake = FakeEngineClient(mode: 'live')..modelSettingsValue = anthropicSettings();
    await openSettings(tester, fake);
    await tester.tap(find.byKey(const Key('server-openai')));
    await tester.pumpAndSettle();
    expect(fieldText(tester, 'builder-model'), '');
    await tester.tap(find.byKey(const Key('server-anthropic')));
    await tester.pumpAndSettle();
    expect(fieldText(tester, 'builder-model'), 'claude-opus-5-5');
    expect(enabled(tester, 'test-connection'), isTrue, reason: 'nothing unsaved');
  });

  testWidgets('D15: an unknown server kind from a newer engine does not crash', (tester) async {
    const m = ModelSettings(
      mode: 'live',
      server: 'mistral',
      baseUrl: 'https://api.mistral.example/v1',
      builderModel: 'b',
      lightModel: 'l',
      local: false,
      keyPresent: true,
      source: 'settings',
    );
    final fake = FakeEngineClient(mode: 'live')..modelSettingsValue = m;
    await openSettings(tester, fake);
    expect(tester.takeException(), isNull);
    expect(fieldText(tester, 'builder-model'), 'b');
    expect(textOf(tester, 'key-status'), 'Key found in .env');
    await tester.tap(find.byKey(const Key('save-models')));
    await tester.pumpAndSettle();
    expect(fake.savedSettings.single['server'], 'mistral');
    expect(fake.savedSettings.single['base_url'], 'https://api.mistral.example/v1');
  });
}
