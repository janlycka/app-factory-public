// D7: a visible "Scripted — no model, no cost" banner when the engine says it runs
// scripted (GET /info); plain words on every screen. M27 (Jan): the banner is now a chip
// in the ribbon; these tests look for its words there.
import 'package:app_factory_desktop/ui/scripted_banner.dart' show ModeChip;
import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'full_app.dart';

const settings = ConnectionSettings(
  baseUrl: defaultBaseUrl,
  token: 't',
  tokenSource: 'test',
);

/// Words that must not reach the screen: the engine's own terms. "kind" is the engine's
/// field; "kind of app" and "Kind not recorded" are ADR-018 section 4.5's own words.
final jargon = RegExp(
  r'\b(interrupt|node|checkpoint|payload|SSE|seq|graph|edge|flow|stage_started|stage_finished|'
  r'waiting_for_approval|approval_given|run_finished|null|kind(?! of app| not recorded)|rule_id|'
  r'edited_text|LLM|agent)\b',
  caseSensitive: false,
);

/// [text] as the mode's words: M37 S1, the tooltip of the cloud icon.
Finder modeChipText(String text) => find.byWidgetPredicate(
  // M49 C1: in the title bar a second line says a click refreshes the connection.
  (w) => w is Tooltip && w.key == const Key('mode-chip') && (w.message == text || w.message == '$text\n${ModeChip.refreshLine}'),
);

List<String> screenTexts(WidgetTester tester) => [
  for (final t in tester.widgetList<Text>(find.byType(Text))) ?t.data,
  for (final t in tester.widgetList<EditableText>(find.byType(EditableText)))
    t.controller.text,
];

void expectPlainWords(WidgetTester tester, String screen) {
  for (final s in screenTexts(tester)) {
    expect(jargon.hasMatch(s), isFalse, reason: '$screen shows "$s"');
  }
}

Future<FakeEngineClient> pumpApp(
  WidgetTester tester,
  FakeEngineClient fake,
) async {
  tester.view.physicalSize = const Size(1800, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: tempPreferencesPath(),
    ),
  );
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  setUp(resetSeq);

  testWidgets('the banner shows when the engine runs scripted', (tester) async {
    await pumpApp(tester, FakeEngineClient(mode: 'scripted'));
    expect(modeChipText('Scripted — no model, no cost'), findsOneWidget);
  });

  testWidgets('no banner when the engine runs live', (tester) async {
    await pumpApp(tester, FakeEngineClient(mode: 'live'));
    expect(find.text('Scripted — no model, no cost'), findsNothing);
  });

  testWidgets('a live banner names the server (ADR-004 10.10)', (tester) async {
    await pumpApp(tester, FakeEngineClient(mode: 'live'));
    expect(modeChipText('Live — OpenRouter'), findsOneWidget);
  });

  testWidgets('a live banner says local server for a local one', (
    tester,
  ) async {
    await pumpApp(
      tester,
      FakeEngineClient(mode: 'live')..modelSettingsValue = localSettings(),
    );
    expect(modeChipText('Live — local server'), findsOneWidget);
  });

  testWidgets('a live banner says custom server for a remote one', (
    tester,
  ) async {
    final remote = localSettings();
    final fake = FakeEngineClient(mode: 'live')
      ..modelSettingsValue = ModelSettings(
        mode: 'live',
        server: 'custom',
        baseUrl: 'https://models.example.com/v1',
        builderModel: remote.builderModel,
        lightModel: remote.lightModel,
        local: false,
        keyPresent: true,
        source: 'settings',
      );
    await pumpApp(tester, fake);
    expect(modeChipText('Live — custom server'), findsOneWidget);
  });

  testWidgets('D15: a live banner names Anthropic or OpenAI', (tester) async {
    await pumpApp(
      tester,
      FakeEngineClient(mode: 'live')..modelSettingsValue = anthropicSettings(),
    );
    expect(modeChipText('Live — Anthropic'), findsOneWidget);
    await tester.pumpWidget(Container());
    await pumpApp(
      tester,
      FakeEngineClient(mode: 'live')..modelSettingsValue = openaiSettings(),
    );
    expect(modeChipText('Live — OpenAI'), findsOneWidget);
  });

  testWidgets(
    'D15: a server kind from a newer engine does not crash the banner',
    (tester) async {
      const info = EngineInfo(
        mode: 'live',
        version: '9.0.0',
        server: 'mistral',
      );
      expect(info.bannerText, 'Live — other server');
      final m = ModelSettings.fromJson(const {
        'mode': 'live',
        'server': 'mistral',
        'base_url': 'https://api.mistral.example/v1',
        'builder_model': 'b',
        'light_model': 'l',
        'key_present': true,
      });
      await pumpApp(
        tester,
        FakeEngineClient(mode: 'live')..modelSettingsValue = m,
      );
      expect(modeChipText('Live — other server'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'an older engine without server in /info: scripted still shows, live shows no server',
    (tester) async {
      await pumpApp(tester, FakeEngineClient(mode: 'scripted')..oldInfo = true);
      expect(modeChipText('Scripted — no model, no cost'), findsOneWidget);
      await tester.pumpWidget(Container());
      await pumpApp(tester, FakeEngineClient(mode: 'live')..oldInfo = true);
      expect(find.textContaining('Live'), findsNothing);
    },
  );

  testWidgets(
    'the banner stays on every screen, and every screen uses plain words',
    (tester) async {
      final spec = {
        'kind': 'spec',
        'spec': {
          'title': 'Todo',
          'said': ['a list'],
          'implied': [],
          'gaps': [],
          'text': 'A todo app.',
        },
        'questions': ['Who uses it?'],
      };
      final fake = FakeEngineClient(
        runList: [summary('r1', status: 'waiting', stage: 'shape', unknown: 1)],
        views: {
          'r1': RunView(
            summary: summary('r1', status: 'waiting', stage: 'shape'),
            stages: const [],
            waitingFor: 'spec',
            pending: spec,
          ),
        },
      );
      await pumpFullApp(tester, fake, settings);
      expectPlainWords(tester, 'Apps');
      await tester.tap(
        find.byKey(const Key('nav-runs')),
      ); // Apps is the start screen (M7)
      await tester.pumpAndSettle();
      expectPlainWords(tester, 'Runs');

      await tester.tap(find.byKey(const Key('run-r1')));
      await tester.pumpAndSettle();
      expect(find.byType(RunViewScreen), findsOneWidget);
      for (final e in [
        ev('run_started'),
        ev('stage_started', stage: 'shape'),
        ev(
          'stage_finished',
          stage: 'shape',
          data: {
            'duration_ms': 5,
            'outcome': 'ok',
            'cost_usd': 0.0,
            'unknown_calls': 0,
          },
        ),
        ev(
          'waiting_for_approval',
          stage: 'approve_spec',
          data: {'kind': 'spec'},
        ),
        ev(
          'approval_given',
          stage: 'approve_spec',
          data: {'kind': 'spec', 'decision': 'approve', 'by': 'api'},
        ),
        ev('run_stopped', data: {'reason': 'spec-rejected'}),
        ev('run_finished', data: {'outcome': 'stopped'}),
      ]) {
        fake.eventsController.add(e);
      }
      await tester.pumpAndSettle();
      expect(modeChipText('Scripted — no model, no cost'), findsOneWidget);
      expectPlainWords(tester, 'Run view');

      await tester.tap(find.byKey(const Key('answer')));
      await tester.pumpAndSettle();
      expect(find.byType(ApproveSpecScreen), findsOneWidget);
      expect(modeChipText('Scripted — no model, no cost'), findsOneWidget);
      expectPlainWords(tester, 'Approve spec');
      expect(screenTexts(tester).join(' '), contains('spec'));

      await tester.pumpWidget(Container());
      await tester.pumpWidget(
        AppFactoryApp(
          initial: settings,
          clientFactory: (_) => fake,
          preferencesPath: tempPreferencesPath(),
        ),
      );
      await tester.pumpAndSettle();
      final nav = tester.state<NavigatorState>(find.byType(Navigator).first);
      nav.push(
        MaterialPageRoute<void>(
          builder: (_) => ApproveResultScreen(
            client: fake,
            runId: 'r1',
            result: ResultPending.fromJson(const {
              'kind': 'result',
              'build': {'summary': 'wrote index.html'},
              'checks': {'passed': true, 'items': []},
              'findings': [
                {
                  'rule_id': 'R-1',
                  'what': 'No heading',
                  'reason': 'Needs a title',
                },
              ],
              'assumptions': ['one page'],
              'cost': {'known_usd': 0.0, 'unknown_calls': 0},
            }),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(modeChipText('Scripted — no model, no cost'), findsOneWidget);
      expectPlainWords(tester, 'Approve result');
      expect(screenTexts(tester).join(' '), contains('rule'));
    },
  );
}
