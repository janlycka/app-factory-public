import 'dart:async';

import 'package:app_factory_phone/settings/first_start_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:app_factory_phone/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

// M50: the rows are PearlRows found by key; "Dictation" reads "Voice".
const _ids = {'Ideas repository': 'repo', 'AI': 'ai', 'Voice': 'voice'};

Finder _row(String title) =>
    find.byKey(SettingsScreen.categoryKey(_ids[title]!));

String _summary(WidgetTester tester, String title) => tester
    .widget<Text>(find.byKey(SettingsScreen.summaryKey(_ids[title]!)))
    .data!;

Future<void> _open(WidgetTester tester, String title) async {
  await tester.tap(_row(title));
  await tester.pumpAndSettle();
  expect(find.widgetWithText(AppBar, title), findsOneWidget);
}

Future<void> _back(WidgetTester tester) async {
  await tester.pageBack();
  await tester.pumpAndSettle();
  expect(find.byKey(SettingsScreen.searchKey), findsOneWidget);
}

void main() {
  late MemorySettingsStore store;
  late SettingsController settings;

  setUp(() {
    store = MemorySettingsStore();
    settings = SettingsController(store);
    addTearDown(settings.dispose);
  });

  Future<void> showSettings(WidgetTester tester, {SpeechSetup? speech}) async {
    await tester.pumpWidget(
      MaterialApp(
        home: SettingsScreen(settings: settings, speech: speech),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('S1 Settings has three rows with icons, summaries and Change', (
    tester,
  ) async {
    await showSettings(tester);

    final rows = find.byType(PearlRow);
    expect(rows, findsNWidgets(3));
    final tops = [for (final t in _ids.keys) tester.getTopLeft(_row(t)).dy];
    expect(tops, orderedEquals([...tops]..sort()), reason: 'in this order');
    for (final title in _ids.keys) {
      expect(
        find.descendant(of: _row(title), matching: find.text(title)),
        findsOneWidget,
      );
      expect(
        find.descendant(of: _row(title), matching: find.byType(Icon)),
        findsOneWidget,
      );
      expect(
        find.descendant(of: _row(title), matching: find.text('Change')),
        findsOneWidget,
      );
      final summary = tester.widget<Text>(
        find.byKey(SettingsScreen.summaryKey(_ids[title]!)),
      );
      expect(summary.data, isNotEmpty);
      expect(summary.maxLines, 1);
    }
    expect(find.byType(TextField), findsOneWidget, reason: 'only the search');
    expect(find.byKey(SettingsScreen.languageKey), findsNothing);
  });

  testWidgets('S2 summaries show the repository, model, server and readiness', (
    tester,
  ) async {
    await showSettings(tester);
    expect(_summary(tester, 'Ideas repository'), 'Not set');
    expect(_summary(tester, 'AI'), contains('OpenRouter'));
    expect(_summary(tester, 'AI'), contains('no model'));
    expect(_summary(tester, 'AI'), contains('no key'));
    expect(_summary(tester, 'Voice'), 'English');

    await settings.update(
      settings.value.copyWith(
        ideasRepo: 'somebody/my-ideas',
        model: 'some/model',
      ),
    );
    await tester.pump();
    expect(_summary(tester, 'Ideas repository'), 'my-ideas');
    expect(_summary(tester, 'AI'), contains('some/model'));
    expect(_summary(tester, 'AI'), contains('no key'));

    await settings.update(settings.value.copyWith(modelKey: 'key-canary'));
    await tester.pump();
    expect(_summary(tester, 'AI'), contains('ready'));
    expect(_summary(tester, 'AI'), isNot(contains('key-canary')));

    await settings.update(settings.value.copyWith(server: ModelServerKind.own));
    await tester.pump();
    expect(_summary(tester, 'AI'), contains('no address'));

    await settings.update(settings.value.copyWith(serverUrl: 'http://own/v1'));
    await tester.pump();
    final own = _summary(tester, 'AI');
    expect(own, contains('Own server'));
    expect(own, contains('some/model'));
    expect(own, contains('ready'));
    expect(own, isNot(contains('no key')));
  });

  testWidgets('S2 voice summary updates when the download finishes', (
    tester,
  ) async {
    final input = _Speech();
    final speech = SpeechSetup(input);
    addTearDown(speech.dispose);
    await settings.update(settings.value.copyWith(dictationLanguage: 'de'));
    await showSettings(tester, speech: speech);
    expect(_summary(tester, 'Voice'), contains('German'));
    expect(_summary(tester, 'Voice'), contains('not downloaded'));

    final download = speech.download();
    await tester.pump();
    expect(_summary(tester, 'Voice'), isNot(contains('on the phone')));

    input.downloaded.complete();
    await download;
    await tester.pump();
    expect(_summary(tester, 'Voice'), contains('German'));
    expect(_summary(tester, 'Voice'), contains('on the phone'));
  });

  testWidgets(
    'S3 category pages keep the controls and save before going back',
    (tester) async {
      final speech = SpeechSetup(_Speech());
      addTearDown(speech.dispose);
      await showSettings(tester, speech: speech);

      await _open(tester, 'Ideas repository');
      expect(find.byType(RepoField), findsOneWidget);
      expect(find.byType(TokenField), findsOneWidget);
      expect(find.byType(ModelFields), findsNothing);
      expect(find.byKey(SettingsScreen.languageKey), findsNothing);
      await tester.enterText(
        find.byKey(RepoField.fieldKey),
        'somebody/my-ideas',
      );
      await tester.tap(find.byKey(RepoField.saveKey));
      await tester.pumpAndSettle();
      expect(store.saved.ideasRepo, 'somebody/my-ideas');
      await _back(tester);
      expect(_summary(tester, 'Ideas repository'), 'my-ideas');

      await _open(tester, 'AI');
      expect(find.byType(ModelFields), findsOneWidget);
      expect(find.byType(RepoField), findsNothing);
      expect(find.byKey(SettingsScreen.languageKey), findsNothing);
      await tester.enterText(
        find.byKey(ModelFields.modelKey),
        'some/new-model',
      );
      await tester.tap(find.byKey(ModelFields.saveKey));
      await tester.pumpAndSettle();
      expect(store.saved.model, 'some/new-model');
      await _back(tester);
      expect(_summary(tester, 'AI'), contains('some/new-model'));

      await _open(tester, 'Voice');
      expect(find.byType(RepoField), findsNothing);
      expect(find.byType(ModelFields), findsNothing);
      expect(find.text('Speech model'), findsOneWidget);
      expect(find.byTooltip('Speech model'), findsOneWidget);
      await tester.tap(find.byKey(SettingsScreen.languageKey));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Czech').last);
      await tester.pumpAndSettle();
      expect(store.saved.dictationLanguage, 'cs');
      await _back(tester);
      expect(_summary(tester, 'Voice'), contains('Czech'));
    },
  );
}

class _Speech extends Fake implements SpeechInput {
  final downloaded = Completer<void>();

  @override
  int get modelBytes => 1000000;

  @override
  bool get canMoveModel => false;

  @override
  Future<bool> isModelReady() async => downloaded.isCompleted;

  @override
  Future<bool> isModelDownloading() async => false;

  @override
  Future<void> downloadModel({void Function(double)? onProgress}) =>
      downloaded.future;
}
