// M63 (docs/milestones/M63.criteria.md, Jan, 14 Dec): the desktop's Settings as the phone's.
// W1 one window as Runs; S1 the search in the pane, deep, with synonyms and small typos, its
// matches as cards of the real settings; C1 the drawers, a drawer's page with a back arrow;
// T1 the setup's parts stacked in the pane with the checklist's actions, and Finish the
// setup lands there; G1 no BackdropFilter.
import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/settings_search.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'full_app.dart';
import 'm23_helpers.dart' as m23;
import 'setup_checklist_test.dart' as checklist show setupBody;

final pane = find.byKey(SettingsScreen.paneKey);
final sheet = find.byKey(SettingsScreen.sheetKey);

Finder inPane(Finder f) => find.descendant(of: pane, matching: f);
Finder inSheet(Finder f) => find.descendant(of: sheet, matching: f);
Finder key(String k) => find.byKey(Key(k));

FakeEngineClient liveFake() => FakeEngineClient(mode: 'live')
  ..appList = [appSummary('a-1', title: 'Speedometer', state: 'delivered', cost: 0)]
  ..setupValue = SetupStatus.fromJson(checklist.setupBody);

/// The engine's connection, with a token the search must never find.
const connection = ConnectionSettings(baseUrl: defaultBaseUrl, token: 'sekrit-token-value', tokenSource: 'the test');

/// The real app root in the full view, on Settings.
Future<FakeEngineClient> openSettings(WidgetTester tester, [FakeEngineClient? client]) async {
  final fake = client ?? liveFake();
  await pumpFullApp(tester, fake, connection);
  await tester.tap(key('nav-settings'));
  await tester.pumpAndSettle();
  expect(find.byType(SettingsScreen), findsOneWidget);
  return fake;
}

Future<void> search(WidgetTester tester, String text) async {
  await tester.enterText(find.byKey(SettingsScreen.searchKey), text);
  await tester.pumpAndSettle();
}

List<String> foundIds(WidgetTester tester) => [
  for (final e in tester.elementList(find.byWidgetPredicate(
    (w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.startsWith('setting-') &&
        !(w.key! as ValueKey<String>).value.startsWith('setting-crumb-') &&
        !(w.key! as ValueKey<String>).value.startsWith('setting-name-'),
  )))
    (e.widget.key! as ValueKey<String>).value.substring('setting-'.length),
];

void main() {
  setUp(resetSeq);

  group('W1 one window like Runs', () {
    testWidgets('a glass pane left, a white sheet right, its top at the title bar', (tester) async {
      await openSettings(tester);
      final window = find.byType(GlassWindow);
      expect(window, findsOneWidget);
      expect(find.descendant(of: window, matching: pane), findsOneWidget);
      expect(find.descendant(of: window, matching: sheet), findsOneWidget);
      expect(tester.widget(pane), isA<GlassPanel>());
      expect(tester.widget(sheet), isA<MilkyPanel>());
      final p = tester.getRect(pane), s = tester.getRect(sheet);
      expect(p.right, s.left, reason: 'the pane left, the sheet right, no gap');
      final bar = tester.getRect(find.byType(FactoryTitleBar));
      expect(tester.getRect(window).top, bar.bottom);
    });
  });

  testWidgets('W2 the window is at most New idea\'s width, centred on the page', (tester) async {
    await openSettings(tester);
    final window = tester.getRect(find.byType(GlassWindow));
    expect(window.width, lessThanOrEqualTo(NewIdeaScreen.maxWindowWidth));
    expect(window.width, NewIdeaScreen.maxWindowWidth, reason: 'the 1800 px window has the room');
    final main = tester.getRect(find.byKey(const Key('main-view')));
    expect((window.left - main.left) - (main.right - window.right), moreOrLessEquals(0, epsilon: 1));
  });

  group('C1 the drawers', () {
    testWidgets('This app, Model and Engine connection as pearl rows with an icon, a summary and a chevron',
        (tester) async {
      await openSettings(tester);
      final ids = ['app', 'model', 'connection'];
      double? lastTop;
      for (final id in ids) {
        final drawer = find.byKey(SettingsScreen.drawerKey(id));
        expect(inSheet(drawer), findsOneWidget, reason: id);
        expect(find.ancestor(of: drawer, matching: find.byType(PearlCard)), findsOneWidget, reason: id);
        final tile = tester.widget<ListTile>(drawer);
        expect(tile.leading, isNotNull, reason: '$id icon');
        expect((tile.trailing! as Icon).icon, Icons.chevron_right);
        final summary = tester.widget<Text>(find.byKey(SettingsScreen.summaryKey(id)));
        expect(summary.data, isNotEmpty);
        expect(summary.maxLines, 1);
        final top = tester.getRect(drawer).top;
        if (lastTop != null) expect(top, greaterThan(lastTop));
        lastTop = top;
      }
      expect(tester.widget<Text>(find.byKey(SettingsScreen.summaryKey('model'))).data, contains('OpenRouter'));
      expect(tester.widget<Text>(find.byKey(SettingsScreen.summaryKey('model'))).data, contains('Live'));
      expect(tester.widget<Text>(find.byKey(SettingsScreen.summaryKey('app'))).data, contains('Full view'));
      final engine = tester.widget<Text>(find.byKey(SettingsScreen.summaryKey('connection'))).data!;
      expect(engine, contains(defaultBaseUrl));
      expect(engine, isNot(contains('sekrit')), reason: 'never the token');
    });

    testWidgets('a drawer opens its page with a back arrow and its name; back returns', (tester) async {
      await openSettings(tester);
      await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
      await tester.pumpAndSettle();
      expect(inSheet(find.byKey(SettingsScreen.backKey)), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(SettingsScreen.categoryTitleKey)).data, 'Model');
      expect(find.byKey(SettingsScreen.drawerKey('model')), findsNothing);
      // The back arrow is at the sheet's top, left of the name.
      final back = tester.getRect(find.byKey(SettingsScreen.backKey));
      final title = tester.getRect(find.byKey(SettingsScreen.categoryTitleKey));
      expect(back.right, lessThan(title.left));
      expect(back.top - tester.getRect(sheet).top, lessThan(40));
      await tester.tap(find.byKey(SettingsScreen.backKey));
      await tester.pumpAndSettle();
      expect(find.byKey(SettingsScreen.drawerKey('model')), findsOneWidget);
      expect(find.byKey(SettingsScreen.backKey), findsNothing);
    });

    testWidgets("nothing is lost: every setting of today is on a drawer's page", (tester) async {
      await openSettings(tester);
      const pages = {
        'app': ['view-level', 'system-notifications'],
        'model': [
          'settings-mode', 'server-openrouter', 'server-custom', 'server-anthropic', 'server-openai',
          'builder-model', 'light-model', 'image-model', 'settings-source', 'key-status', 'save-models',
          'reset-models', 'test-connection', 'stage-models',
        ],
        'connection': ['connection-url', 'connection-token', 'connection-connect'],
      };
      for (final MapEntry(key: id, value: keys) in pages.entries) {
        await tester.tap(find.byKey(SettingsScreen.drawerKey(id)));
        await tester.pumpAndSettle();
        for (final k in keys) {
          expect(inSheet(key(k)), findsOneWidget, reason: '$id: $k');
        }
        await tester.tap(find.byKey(SettingsScreen.backKey));
        await tester.pumpAndSettle();
      }
      // The local server's address is there once that server is chosen.
      await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
      await tester.pumpAndSettle();
      await tester.tap(key('server-custom'));
      await tester.pumpAndSettle();
      expect(inSheet(key('base-url')), findsOneWidget);
    });
  });

  group('S1 the search', () {
    testWidgets('the search bar is at the top of the pane', (tester) async {
      await openSettings(tester);
      final field = find.byKey(SettingsScreen.searchKey);
      expect(inPane(field), findsOneWidget);
      expect(tester.getRect(field).top - tester.getRect(pane).top, lessThan(40));
      expect(tester.getRect(field).top, lessThan(tester.getRect(find.byKey(const Key('setup-pane'))).top));
    });

    testWidgets('"openrouter" finds the model server as a working card, labelled with where it lives',
        (tester) async {
      final fake = await openSettings(tester);
      await search(tester, 'openrouter');
      expect(foundIds(tester), containsAll(['server', 'key']));
      expect(tester.widget<Text>(find.byKey(SettingsSearchResults.crumbKey('server'))).data, 'Model › Model server');
      expect(tester.widget<Text>(find.byKey(SettingsSearchResults.countKey)).data, contains('for "openrouter"'));
      // The card is as wide as the sheet's content (full width).
      final card = tester.getRect(find.byKey(SettingsSearchResults.resultKey('server')));
      expect(card.width, greaterThan(tester.getRect(sheet).width - 80));
      // Its control works: choose Anthropic and save.
      await tester.tap(inSheet(key('server-anthropic')));
      await tester.pumpAndSettle();
      expect(tester.widget<ChoiceChip>(key('server-anthropic')).selected, isTrue);
      await tester.tap(key('search-save-server'));
      await tester.pumpAndSettle();
      expect(fake.settingsCalls.where((c) => c == 'PUT'), hasLength(1));
      expect(fake.savedSettings.single['server'], 'anthropic');
      expect(tester.widget<Text>(key('settings-message')).data, contains('Saved'));
    });

    testWidgets('names, values and descriptions one level down', (tester) async {
      await openSettings(tester);
      await search(tester, 'light model');
      expect(foundIds(tester), contains('light'));
      await search(tester, 'sonnet'); // the builder model's current value
      expect(foundIds(tester), contains('builder'));
      await search(tester, 'writes the app'); // the builder model's description
      expect(foundIds(tester), contains('builder'));
      await search(tester, 'balanced'); // the model per stage, inside the Model drawer
      expect(foundIds(tester), contains('stages'));
      await search(tester, 'notifications');
      expect(foundIds(tester), ['notifications']);
      expect(inSheet(key('system-notifications')), findsOneWidget, reason: 'the real switch');
    });

    testWidgets('words that mean the same, and small typos', (tester) async {
      await openSettings(tester);
      await search(tester, 'token');
      expect(foundIds(tester), containsAll(['key', 'connection']), reason: 'token = key');
      await search(tester, 'llm');
      expect(foundIds(tester), containsAll(['builder', 'light']), reason: 'llm = model');
      await search(tester, 'local');
      expect(foundIds(tester), containsAll(['server', 'address']), reason: 'local = server');
      await search(tester, 'opnrouter');
      expect(foundIds(tester), contains('server'), reason: 'one letter missing');
      await search(tester, 'notificatoins');
      expect(foundIds(tester), isEmpty, reason: 'two letters swapped is two edits');
      expect(tester.widget<Text>(find.byKey(SettingsSearchResults.countKey)).data, 'No setting matches "notificatoins"');
    });

    testWidgets('the engine token is never searched: only where it came from', (tester) async {
      await openSettings(tester);
      await search(tester, 'sekrit');
      expect(foundIds(tester), isEmpty);
      await search(tester, 'connection');
      expect(foundIds(tester), contains('connection'));
      expect(inSheet(key('connection-token')), findsOneWidget);
      expect(tester.widget<TextField>(inSheet(key('connection-token'))).obscureText, isTrue);
    });

    testWidgets('clearing the search returns to what was shown', (tester) async {
      await openSettings(tester);
      await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
      await tester.pumpAndSettle();
      await search(tester, 'openrouter');
      expect(find.byKey(SettingsScreen.backKey), findsNothing);
      await tester.tap(find.byKey(SettingsScreen.clearKey));
      await tester.pumpAndSettle();
      expect(find.byKey(SettingsScreen.backKey), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(SettingsScreen.categoryTitleKey)).data, 'Model');
      await tester.tap(find.byKey(SettingsScreen.backKey));
      await tester.pumpAndSettle();
      await search(tester, 'model');
      await search(tester, '');
      expect(find.byKey(SettingsScreen.drawerKey('model')), findsOneWidget);
    });

    test('the matching: prefixes, synonyms, one edit from five letters', () {
      expect(textMatches('OpenRouter key', 'open'), isTrue);
      expect(textMatches('OpenRouter key', 'token'), isTrue);
      expect(textMatches('Builder model', 'llm'), isTrue);
      expect(textMatches('Model server', 'local'), isTrue);
      expect(textMatches('OpenRouter', 'opnrouter'), isTrue);
      expect(textMatches('Mode', 'mdoe'), isFalse, reason: 'short words need the letters');
      expect(textMatches('Light model', 'light builder'), isFalse, reason: 'every word must match');
    });
  });

  group('T1 the setup in the pane', () {
    testWidgets('the parts stacked one under another, a green tick or an amber "!"', (tester) async {
      await openSettings(tester);
      final ids = ['model', 'ideas', 'token', 'browser', 'phone', 'outside', 'flutter'];
      Rect? last;
      for (final id in ids) {
        final row = find.byKey(Key('setup-$id'));
        expect(inPane(row), findsOneWidget, reason: id);
        final rect = tester.getRect(row);
        if (last != null) {
          expect(rect.top, greaterThanOrEqualTo(last.bottom), reason: '$id under the one before');
          expect(rect.left, last.left, reason: '$id stacked');
        }
        last = rect;
      }
      Icon mark(String id) =>
          tester.widget<Icon>(find.descendant(of: find.byKey(Key('setup-$id')), matching: find.byType(Icon)).first);
      expect(mark('ideas').icon, Icons.check_circle);
      expect(mark('ideas').color, SetupChecklistView.ready);
      expect(mark('model').icon, Icons.error);
      expect(mark('model').color, SetupChecklistView.notReady);
      // Each part is one line: its name and its (i) on the mark's line.
      final name = tester.getRect(find.text('The ideas repository can be read'));
      expect((name.center.dy - tester.getRect(find.byKey(const Key('setup-ideas'))).center.dy).abs(), lessThan(2));
      expect(find.descendant(of: find.byKey(const Key('setup-ideas')), matching: find.byIcon(Icons.info_outline)),
          findsOneWidget);
    });

    testWidgets("the checklist's actions: what to do, Open Settings, Check, Refresh, Connection",
        (tester) async {
      final fake = await openSettings(tester);
      expect(inPane(find.text('Install Chromium, then press Refresh.')), findsOneWidget);
      // Open Settings opens the Model drawer.
      await tester.tap(inPane(find.text('Open Settings')));
      await tester.pumpAndSettle();
      expect(tester.widget<Text>(find.byKey(SettingsScreen.categoryTitleKey)).data, 'Model');
      // Connection to the engine opens that drawer.
      await tester.tap(inPane(key('open-connection')));
      await tester.pumpAndSettle();
      expect(tester.widget<Text>(find.byKey(SettingsScreen.categoryTitleKey)).data, 'Engine connection');
      // Refresh reads the checklist again; Check tests the model and reads it again.
      final before = fake.setupCalls;
      await tester.tap(inPane(key('setup-refresh')));
      await tester.pumpAndSettle();
      expect(fake.setupCalls, greaterThan(before));
      await tester.tap(inPane(key('setup-check')));
      await tester.pumpAndSettle();
      expect(inPane(key('setup-test-result')), findsOneWidget);
      expect(find.byType(SetupChecklistScreen), findsNothing, reason: 'no separate page');
    });

    testWidgets("the Dashboard's Finish the setup lands on Settings with the pane's checklist", (tester) async {
      final fake = m23.everyKind()
        ..appList = [appSummary('a-1', title: 'Speedometer', state: 'delivered', cost: 0)];
      // The setup's to-do first, so the Dashboard shows it.
      fake.outstandingList = [
        ...fake.outstandingList.where((i) => i.kind == 'setup'),
        ...fake.outstandingList.where((i) => i.kind != 'setup'),
      ];
      fake.setupValue = SetupStatus.fromJson(checklist.setupBody);
      await m23.pumpShell(tester, fake);
      await m23.tapKey(tester, 'todo-setup:model');
      expect(find.byType(SetupChecklistScreen), findsNothing);
      expect(find.byType(SettingsScreen), findsOneWidget);
      expect(inPane(find.byKey(const Key('setup-model'))), findsOneWidget);
      expect(find.byType(HomeShell), findsOneWidget);
    });
  });

  testWidgets('G1 no BackdropFilter on Settings, on a page or in the search', (tester) async {
    await openSettings(tester);
    expect(find.byType(BackdropFilter), findsNothing);
    await tester.tap(find.byKey(SettingsScreen.drawerKey('model')));
    await tester.pumpAndSettle();
    expect(find.byType(BackdropFilter), findsNothing);
    await search(tester, 'model');
    expect(find.byType(BackdropFilter), findsNothing);
  });
}
