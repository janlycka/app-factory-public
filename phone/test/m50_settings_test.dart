// M50 S1–S4: Settings in the kit's look, with a search over every setting
// one level down.
import 'dart:async';

import 'package:app_factory_phone/main.dart';
import 'package:app_factory_phone/settings/first_start_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:app_factory_phone/ui/settings_pages.dart';
import 'package:app_factory_phone/ui/settings_screen.dart';
import 'package:app_factory_phone/ui/settings_search.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

const _complete = AppSettings(
  ideasRepo: 'someone/rocket-ideas',
  checkedRepo: 'someone/rocket-ideas',
  gitHubToken: 'github_pat_canary',
  modelKey: 'sk-or-keycanary',
  model: 'anthropic/claude-haiku-5.5',
);

List<String> _ids(
  String query, {
  AppSettings s = const AppSettings(),
  SpeechSetup? speech,
}) => [for (final e in searchSettings(query, s, speech: speech)) e.id];

void main() {
  group('S4 matching', () {
    test('one edit: insert, delete, change; not two', () {
      expect(withinOneEdit('openrouter', 'openrouter'), isTrue);
      expect(withinOneEdit('opnrouter', 'openrouter'), isTrue);
      expect(withinOneEdit('openrouterr', 'openrouter'), isTrue);
      expect(withinOneEdit('openrauter', 'openrouter'), isTrue);
      expect(withinOneEdit('openrouter', 'openroute'), isTrue);
      expect(withinOneEdit('openruoter', 'openrouter'), isFalse);
      expect(withinOneEdit('opnrouterr', 'openrouter'), isFalse);
      expect(withinOneEdit('abc', 'abcde'), isFalse);
    });

    test('typos are forgiven from five letters only', () {
      expect(wordMatches('opnrouter', 'openrouter'), isTrue);
      expect(wordMatches('whispr', 'whisper'), isTrue);
      expect(wordMatches('tokn', 'token'), isFalse);
      expect(wordMatches('tok', 'token'), isTrue, reason: 'a prefix');
    });

    test('"openrouter" finds the model server, the key and the model', () {
      expect(_ids('openrouter'), ['server', 'key', 'model']);
      expect(_ids('OpenRouter'), ['server', 'key', 'model']);
      expect(_ids('  OPENROUTER '), ['server', 'key', 'model']);
      expect(_ids('opnrouter'), ['server', 'key', 'model']);
      expect(_ids('openroutr'), ['server', 'key', 'model']);
    });

    test('words that mean the same', () {
      expect(_ids('token'), unorderedEquals(['token', 'key']));
      expect(_ids('key'), unorderedEquals(['token', 'key']));
      final speech = SpeechSetup(_Speech());
      addTearDown(speech.dispose);
      for (final q in ['voice', 'whisper', 'dictation', 'speech']) {
        expect(
          _ids(q, speech: speech),
          unorderedEquals(['language', 'speech-model']),
          reason: q,
        );
      }
      for (final q in ['llm', 'gpt']) {
        expect(_ids(q), containsAll(['server', 'model']), reason: q);
        expect(_ids(q), isNot(contains('token')), reason: q);
      }
      for (final q in ['repo', 'repository', 'github']) {
        expect(_ids(q), unorderedEquals(['repo', 'token']), reason: q);
      }
    });

    test('every word must match; values count; secrets never do', () {
      expect(_ids('openrouter key'), ['key']);
      expect(_ids('haiku'), isEmpty);
      expect(_ids('haiku', s: _complete), ['model']);
      expect(_ids('rocket', s: _complete), ['repo']);
      expect(_ids('keycanary', s: _complete), isEmpty);
      expect(_ids('github_pat_canary', s: _complete), isEmpty);
      expect(_ids('czech'), isEmpty);
      expect(_ids('czech', s: const AppSettings(dictationLanguage: 'cs')), [
        'language',
      ]);
      expect(_ids('zzzz'), isEmpty);
      expect(_ids(''), isEmpty);
    });

    test('the speech model is searched only with dictation', () {
      expect(_ids('speech'), ['language'], reason: 'its category is Voice');
      final speech = SpeechSetup(_Speech());
      addTearDown(speech.dispose);
      expect(_ids('speech model', speech: speech), ['speech-model']);
    });

    test('each entry has a crumb "category › name"', () {
      final crumbs = {for (final e in settingEntries) e.id: e.crumb};
      expect(crumbs['server'], 'AI › Model server');
      expect(crumbs['key'], 'AI › OpenRouter key');
      expect(crumbs['language'], 'Voice › Language');
      expect(crumbs.values, everyElement(isNot(contains('Dictation'))));
    });

    test('the match is marked', () {
      const mark = TextStyle(backgroundColor: Color(0xFFFFFF00));
      final spans = highlightSpans('OpenRouter key', 'opnrouter', mark);
      final marked = [
        for (final s in spans.cast<TextSpan>())
          if (s.style == mark) s.text,
      ];
      expect(marked, ['OpenRouter']);
      final viaSynonym = highlightSpans('GitHub token', 'key', mark);
      expect(
        [
          for (final s in viaSynonym.cast<TextSpan>())
            if (s.style == mark) s.text,
        ],
        ['token'],
      );
    });
  });

  group('S1–S3 the screen', () {
    late MemorySettingsStore store;
    late SettingsController settings;

    setUp(() {
      store = MemorySettingsStore();
      settings = SettingsController(store);
      addTearDown(settings.dispose);
    });

    Future<void> show(
      WidgetTester tester, {
      AppSettings value = const AppSettings(),
      SpeechSetup? speech,
    }) async {
      tester.view.physicalSize = const Size(1080, 3000);
      tester.view.devicePixelRatio = 3; // 360 px wide, a phone
      addTearDown(tester.view.reset);
      await settings.update(value);
      await tester.pumpWidget(
        MaterialApp(
          theme: AppFactoryPhone.navyTheme,
          home: Builder(
            builder: (context) => Scaffold(
              body: Center(
                child: TextButton(
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute<void>(
                      builder: (_) =>
                          SettingsScreen(settings: settings, speech: speech),
                    ),
                  ),
                  child: const Text('open settings'),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('open settings'));
      await tester.pumpAndSettle();
    }

    Finder inGlass(Finder f) =>
        find.descendant(of: find.byType(GlassCard), matching: f);
    Finder inWhite(Finder f) =>
        find.descendant(of: find.byType(WhiteCard), matching: f);
    IconData markIcon(WidgetTester tester, String id) => tester
        .widget<Icon>(
          find.descendant(
            of: find.byKey(SettingsScreen.markKey(id)),
            matching: find.byType(Icon),
          ),
        )
        .icon!;

    Future<void> search(WidgetTester tester, String q) async {
      await tester.enterText(find.byKey(SettingsScreen.searchKey), q);
      await tester.pumpAndSettle();
    }

    testWidgets('S1 the bar: back, Settings; one glass card: search, marks', (
      tester,
    ) async {
      await show(tester);
      expect(find.byType(GlassCard), findsOneWidget);
      // M50: the title and back arrow in the foreground, as on New
      // idea; the glass holds only what is under them.
      final bar = find.byType(AppBar);
      expect(bar, findsOneWidget);
      expect(
        find.descendant(of: bar, matching: find.text('Settings')),
        findsOneWidget,
      );
      expect(inGlass(find.text('Settings')), findsNothing);
      expect(inGlass(find.byType(BackButton)), findsNothing);
      expect(inGlass(find.byKey(SettingsScreen.searchKey)), findsOneWidget);
      expect(find.text('Search settings'), findsOneWidget);
      for (final label in ['Repo', 'AI', 'Voice']) {
        expect(inGlass(find.text(label)), findsOneWidget, reason: label);
      }
      expect(find.text('Ready to send ideas'), findsNothing);

      // Spaced around: each mark centred in an equal third.
      final line = tester.getRect(find.byKey(SettingsScreen.marksKey));
      final third = line.width / 3;
      for (final (i, id) in ['repo', 'ai', 'voice'].indexed) {
        final c = tester.getCenter(find.byKey(SettingsScreen.markKey(id)));
        expect(c.dx, closeTo(line.left + third * (i + 0.5), 0.5), reason: id);
        expect(c.dy, closeTo(line.center.dy, 0.5), reason: 'one line');
      }

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.text('open settings'), findsOneWidget, reason: 'back');
    });

    testWidgets('S1 a green tick when set up, an amber "!" when not', (
      tester,
    ) async {
      final input = _Speech();
      final speech = SpeechSetup(input);
      addTearDown(speech.dispose);
      await show(tester, speech: speech);
      expect(markIcon(tester, 'repo'), Icons.error);
      expect(markIcon(tester, 'ai'), Icons.error);
      expect(markIcon(tester, 'voice'), Icons.error, reason: 'no model yet');
      final amber = tester.widget<Icon>(
        find.descendant(
          of: find.byKey(SettingsScreen.markKey('repo')),
          matching: find.byType(Icon),
        ),
      );
      expect(amber.color, SettingsScreen.notReady);

      await settings.update(_complete);
      await tester.pump();
      expect(markIcon(tester, 'repo'), Icons.check_circle);
      expect(markIcon(tester, 'ai'), Icons.check_circle);

      // The repository not yet checked: not set up.
      await settings.update(_complete.copyWith(checkedRepo: ''));
      await tester.pump();
      expect(markIcon(tester, 'repo'), Icons.error);
      // Own server without an address: not set up.
      await settings.update(_complete.copyWith(server: ModelServerKind.own));
      await tester.pump();
      expect(markIcon(tester, 'ai'), Icons.error);

      input.downloaded.complete();
      await speech.check();
      await tester.pump();
      expect(markIcon(tester, 'voice'), Icons.check_circle);
      final green = tester.widget<Icon>(
        find.descendant(
          of: find.byKey(SettingsScreen.markKey('voice')),
          matching: find.byType(Icon),
        ),
      );
      expect(green.color, SettingsScreen.ready);
    });

    testWidgets('S1 "Dictation" reads "Voice" on every settings screen', (
      tester,
    ) async {
      final speech = SpeechSetup(_Speech());
      addTearDown(speech.dispose);
      await show(tester, speech: speech);
      expect(find.textContaining('Dictation'), findsNothing);
      expect(find.textContaining('dictation'), findsNothing);
      expect(find.text('Voice'), findsNWidgets(2), reason: 'mark and row');
      await tester.tap(find.byKey(SettingsScreen.changeKey('voice')));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(AppBar, 'Voice'), findsOneWidget);
      expect(find.textContaining('Dictation'), findsNothing);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await search(tester, 'whisper');
      expect(find.textContaining('Dictation'), findsNothing);
      expect(find.text('Voice › Language'), findsOneWidget);
    });

    testWidgets('S2 a white card with a pearl row per category', (
      tester,
    ) async {
      await show(tester, value: _complete);
      expect(find.byType(WhiteCard), findsOneWidget);
      expect(inWhite(find.byType(PearlRow)), findsNWidgets(3));
      for (final (id, title) in [
        ('repo', 'Ideas repository'),
        ('ai', 'AI'),
        ('voice', 'Voice'),
      ]) {
        final row = find.byKey(SettingsScreen.categoryKey(id));
        expect(inWhite(row), findsOneWidget);
        expect(row, isA<Finder>());
        expect(tester.widget(row), isA<PearlRow>());
        expect(
          find.descendant(of: row, matching: find.text(title)),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: row,
            matching: find.byKey(SettingsScreen.summaryKey(id)),
          ),
          findsOneWidget,
        );
        final change = find.byKey(SettingsScreen.changeKey(id));
        expect(find.descendant(of: row, matching: change), findsOneWidget);
        expect(tester.widget(change), isA<NavyButton>());
      }
      final summary = tester.widget<Text>(
        find.byKey(SettingsScreen.summaryKey('ai')),
      );
      expect(summary.data, contains('anthropic/claude-haiku-5.5'));
    });

    testWidgets('S2 Change and the row open the same page, in the kit look', (
      tester,
    ) async {
      await show(tester);
      for (final (id, title) in [
        ('repo', 'Ideas repository'),
        ('ai', 'AI'),
        ('voice', 'Voice'),
      ]) {
        for (final tap in [
          find.byKey(SettingsScreen.changeKey(id)),
          find.byKey(SettingsScreen.categoryKey(id)),
        ]) {
          await tester.tap(tap);
          await tester.pumpAndSettle();
          expect(find.widgetWithText(AppBar, title), findsOneWidget);
          expect(find.byType(WhiteCard), findsOneWidget);
          expect(
            find.descendant(
              of: find.byType(WhiteCard),
              matching: find.byType(PearlRow),
            ),
            findsWidgets,
          );
          await tester.pageBack();
          await tester.pumpAndSettle();
        }
      }
    });

    testWidgets('S2 the AI page chooses the server with the Switcher', (
      tester,
    ) async {
      await show(tester);
      await tester.tap(find.byKey(SettingsScreen.changeKey('ai')));
      await tester.pumpAndSettle();
      final switcher = find.byKey(ModelFields.serverKey);
      expect(inWhite(switcher), findsOneWidget);
      expect(
        tester.widget<Switcher<ModelServerKind>>(switcher).onGlass,
        isFalse,
      );
      expect(find.byKey(ModelFields.addressKey), findsNothing);
      await tester.tap(find.byKey(Switcher.keyFor('Own server')));
      await tester.pumpAndSettle();
      expect(find.byKey(ModelFields.addressKey), findsOneWidget);
    });

    testWidgets('S3 "openrouter": three cards with working controls', (
      tester,
    ) async {
      await show(tester, value: _complete);
      await search(tester, 'openrouter');
      expect(find.text('3 settings for "openrouter"'), findsOneWidget);
      expect(find.byType(PearlRow), findsNWidgets(3));
      expect(find.byKey(SettingsScreen.categoryKey('ai')), findsNothing);
      for (final crumb in [
        'AI › Model server',
        'AI › OpenRouter key',
        'AI › Model',
      ]) {
        expect(find.text(crumb), findsOneWidget, reason: crumb);
      }
      // Full width: each card as wide as the white card's inside.
      final white = tester.getRect(find.byType(WhiteCard));
      for (final id in ['server', 'key', 'model']) {
        final card = tester.getRect(
          find.byKey(SettingsSearchResults.resultKey(id)),
        );
        expect(card.width, closeTo(white.width - 24, 0.5), reason: id);
      }
      // The match is marked in the key card's name.
      final name = tester.widget<Text>(
        find.byKey(SettingsSearchResults.nameKey('key')),
      );
      expect(name.textSpan!.toPlainText(), 'OpenRouter key');
      final marked = [
        for (final s in (name.textSpan! as TextSpan).children!.cast<TextSpan>())
          if (s.style == SettingsSearchResults.markStyle) s.text,
      ];
      expect(marked, ['OpenRouter']);

      // The switcher really changes the setting.
      final server = find.descendant(
        of: find.byKey(SettingsSearchResults.resultKey('server')),
        matching: find.byType(Switcher<ModelServerKind>),
      );
      expect(server, findsOneWidget);
      expect(find.byKey(Switcher.keyFor('OpenRouter')), findsOneWidget);
      await tester.tap(find.byKey(Switcher.keyFor('Own server')));
      await tester.pumpAndSettle();
      expect(settings.value.server, ModelServerKind.own);
      expect(store.saved.server, ModelServerKind.own);
      expect(store.saved.modelKey, isEmpty, reason: 'a key never moves');
      expect(find.textContaining("the server's address"), findsOneWidget);
      await tester.tap(find.byKey(Switcher.keyFor('OpenRouter')));
      await tester.pumpAndSettle();
      expect(store.saved.server, ModelServerKind.openRouter);

      // The key and the model fields save.
      final key = find.descendant(
        of: find.byKey(SettingsSearchResults.resultKey('key')),
        matching: find.byType(TextField),
      );
      await tester.enterText(key, 'sk-or-new');
      await tester.tap(
        find.descendant(
          of: find.byKey(SettingsSearchResults.resultKey('key')),
          matching: find.text('Save'),
        ),
      );
      await tester.pumpAndSettle();
      expect(store.saved.modelKey, 'sk-or-new');
      expect(find.textContaining('sk-or-new'), findsNothing);
      final model = find.descendant(
        of: find.byKey(SettingsSearchResults.resultKey('model')),
        matching: find.byType(TextField),
      );
      expect(tester.widget<TextField>(model).controller!.text, _complete.model);
      await tester.enterText(model, 'some/other-model');
      await tester.tap(
        find.descendant(
          of: find.byKey(SettingsSearchResults.resultKey('model')),
          matching: find.text('Save'),
        ),
      );
      await tester.pumpAndSettle();
      expect(store.saved.model, 'some/other-model');

      // Clearing shows the categories again.
      await tester.tap(find.byKey(SettingsScreen.clearKey));
      await tester.pumpAndSettle();
      expect(find.byKey(SettingsScreen.categoryKey('ai')), findsOneWidget);
      expect(find.text('AI › Model server'), findsNothing);
      expect(find.byKey(SettingsScreen.clearKey), findsNothing);
    });

    testWidgets('S3 a typo finds the same cards', (tester) async {
      await show(tester);
      await search(tester, 'opnrouter');
      expect(find.text('3 settings for "opnrouter"'), findsOneWidget);
      expect(find.text('AI › Model server'), findsOneWidget);
    });

    testWidgets('S3 "token": the GitHub token and the AI key', (tester) async {
      await show(tester);
      await search(tester, 'token');
      expect(find.text('2 settings for "token"'), findsOneWidget);
      expect(find.text('Ideas repository › GitHub token'), findsOneWidget);
      expect(find.text('AI › OpenRouter key'), findsOneWidget);
      expect(find.byType(TokenField), findsOneWidget);
      await tester.enterText(
        find.byKey(TokenField.fieldKey),
        'github_pat_fromsearch',
      );
      await tester.tap(find.byKey(TokenField.saveKey));
      await tester.pumpAndSettle();
      expect(store.saved.gitHubToken, 'github_pat_fromsearch');
    });

    testWidgets('S3 "repo": the repository field works', (tester) async {
      await show(tester);
      await search(tester, 'repo');
      expect(find.byType(RepoField), findsOneWidget);
      await tester.enterText(find.byKey(RepoField.fieldKey), 'me/ideas');
      await tester.tap(find.byKey(RepoField.saveKey));
      await tester.pumpAndSettle();
      expect(store.saved.ideasRepo, 'me/ideas');
    });

    testWidgets('S3 "whisper": the language and the speech model', (
      tester,
    ) async {
      final speech = SpeechSetup(_Speech());
      addTearDown(speech.dispose);
      await show(tester, speech: speech);
      await search(tester, 'whisper');
      expect(find.text('2 settings for "whisper"'), findsOneWidget);
      expect(find.text('Voice › Speech model'), findsOneWidget);
      expect(find.byType(SpeechModelRow), findsOneWidget);
      await tester.tap(find.byKey(SettingsScreen.languageKey));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Czech').last);
      await tester.pumpAndSettle();
      expect(store.saved.dictationLanguage, 'cs');
    });

    testWidgets('S4 no match says so', (tester) async {
      await show(tester);
      await search(tester, 'zzzz');
      expect(find.text('No setting matches "zzzz"'), findsOneWidget);
      expect(find.byType(PearlRow), findsNothing);
      await search(tester, '');
      expect(find.byType(PearlRow), findsNWidgets(3));
    });
  });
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
