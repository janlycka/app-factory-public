// M26 D4 (docs/milestones/M26.criteria.md): Settings centred as a document (one
// DocumentSheet), each group a section with a DocumentHeading and its (i) right of it;
// every control keeps its key and behaviour. The engine's address and token, formerly a
// dialog behind a "<·>" ribbon button, are Settings' "Connection to the engine" section
// and work as the dialog did; no page's ribbon has that button any more.
import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:app_factory_desktop/ui/setup_checklist.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' as d7;
import 'fake_engine_client.dart';
import 'setup_checklist_test.dart' show setupBody;

/// The whole app on [fake], in the full view; every client it makes is recorded.
Future<List<ConnectionSettings>> pumpApp(WidgetTester tester, FakeEngineClient fake,
    {Size size = const Size(1920, 1200)}) async {
  final directory = Directory.systemTemp.createTempSync('app-factory-m26-');
  addTearDown(() => directory.deleteSync(recursive: true));
  final path = '${directory.path}/desktop.json';
  File(path).writeAsStringSync('{"viewLevel":"full"}');
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final made = <ConnectionSettings>[];
  await tester.pumpWidget(AppFactoryApp(
    initial: d7.settings,
    preferencesPath: path,
    clientFactory: (s) {
      made.add(s);
      return fake;
    },
  ));
  await tester.pumpAndSettle();
  return made;
}

Future<void> tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Future<void> openSettings(WidgetTester tester) => tap(tester, find.byKey(const Key('nav-settings')));

/// M63 C1: a drawer's page, from the drawers.
Future<void> openDrawer(WidgetTester tester, String id) async {
  if (find.byKey(SettingsScreen.backKey).evaluate().isNotEmpty) await tap(tester, find.byKey(SettingsScreen.backKey));
  await tap(tester, find.byKey(SettingsScreen.drawerKey(id)));
}

void expectNoConnectionButton(WidgetTester tester, String page) {
  expect(find.byKey(const Key('settings')), findsNothing, reason: page);
  expect(find.byTooltip('Connection'), findsNothing, reason: page);
  expect(find.byIcon(Icons.settings_ethernet), findsNothing, reason: page);
}

void main() {
  // M63 W1 replaces "one sheet, centred in the page": one window as Runs, the white sheet
  // right of the glass pane; a drawer's page keeps the text width of a document.
  testWidgets('D4 Settings is one sheet, beside the glass pane (M63 W1)', (tester) async {
    await pumpApp(tester, FakeEngineClient());
    await openSettings(tester);
    final pane = tester.getRect(find.byKey(SettingsScreen.paneKey));
    final sheet = tester.getRect(find.byKey(const Key('settings-sheet')));
    expect(sheet.left, pane.right);
    expect(find.byType(GlassWindow), findsOneWidget);
    await openDrawer(tester, 'model');
    expect(tester.getRect(find.byKey(const Key('builder-model'))).width, lessThanOrEqualTo(DocumentStyle.textSheet));
  });

  testWidgets('D4 each group is a section: a DocumentHeading with its (i) right of it',
      (tester) async {
    await pumpApp(tester, FakeEngineClient());
    await openSettings(tester);
    // M63: This app and Engine connection are drawers; their (i) is right of the page's name.
    for (final (id, topic) in [('app', HelpTopic.settingsApp), ('connection', HelpTopic.settingsConnection)]) {
      await openDrawer(tester, id);
      final title = find.byKey(SettingsScreen.categoryTitleKey);
      final tip = find.descendant(
        of: find.byKey(const Key('settings-sheet')),
        matching: find.byWidgetPredicate((w) => w is HelpTip && w.topic == topic),
      );
      expect(tip, findsOneWidget, reason: id);
      final t = tester.getRect(title), i = tester.getRect(tip);
      expect(i.left, greaterThanOrEqualTo(t.right), reason: '$id: the (i) right of it');
      expect(i.center.dy, moreOrLessEquals(t.center.dy, epsilon: 6), reason: '$id: same line');
    }
    await openDrawer(tester, 'model');
    for (final (title, topic) in [
      ('Mode', HelpTopic.settingsMode),
      ('Model server', HelpTopic.modelServer),
      ('Model per stage', HelpTopic.stageModels),
    ]) {
      final heading = find.byWidgetPredicate((w) => w is DocumentHeading && w.text == title);
      expect(heading, findsOneWidget, reason: title);
      final text = find.descendant(of: heading, matching: find.text(title));
      final tip = find.descendant(of: heading, matching: find.byType(HelpTip));
      expect(tester.widget<HelpTip>(tip).topic, topic, reason: title);
      final t = tester.getRect(text), i = tester.getRect(tip);
      expect(i.left, greaterThanOrEqualTo(t.right), reason: '$title: the (i) right of it');
      expect(i.center.dy, moreOrLessEquals(t.center.dy, epsilon: 6), reason: '$title: same line');
    }
  });

  testWidgets('D4 the controls keep their keys', (tester) async {
    await pumpApp(tester, FakeEngineClient());
    await openSettings(tester);
    // M63 C1: each behind its drawer.
    for (final (id, keys) in [
      ('app', ['system-notifications']),
      ('model', [
        'settings-mode', 'server-openrouter', 'server-custom',
        'server-anthropic', 'server-openai', 'builder-model', 'light-model', 'settings-source',
        'key-status', 'save-models', 'reset-models', 'test-connection', 'stage-models',
        'save-stages',
      ]),
      ('connection', ['connection-url', 'connection-token', 'connection-connect']),
    ]) {
      await openDrawer(tester, id);
      for (final key in keys) {
        expect(find.byKey(Key(key)), findsOneWidget, reason: key);
      }
    }
  });

  testWidgets('D4 Connection: a new address and token make a new client, as the dialog did',
      (tester) async {
    final made = await pumpApp(tester, FakeEngineClient());
    expect(made, hasLength(1));
    await openSettings(tester);
    await openDrawer(tester, 'connection');
    final url = find.byKey(const Key('connection-url'));
    final token = find.byKey(const Key('connection-token'));
    await tester.ensureVisible(token);
    expect(find.descendant(of: url, matching: find.text(defaultBaseUrl)), findsOneWidget);
    expect(find.text('Now from: test'), findsOneWidget);
    expect(tester.widget<EditableText>(find.descendant(of: token, matching: find.byType(EditableText))).obscureText,
        isTrue, reason: 'the token is hidden');

    await tester.enterText(url, ' http://127.0.0.1:9000 ');
    await tester.enterText(token, 'new-token');
    await tap(tester, find.byKey(const Key('connection-connect')));
    expect(made, hasLength(2));
    expect(made.last.baseUrl, 'http://127.0.0.1:9000');
    expect(made.last.token, 'new-token');
    expect(made.last.tokenSource, 'the settings field');

    // The app comes back at Settings' Connection section, with the new values.
    expect(find.byType(SettingsScreen), findsOneWidget);
    expect(find.byKey(const Key('connection-section')).hitTestable(), findsOneWidget);
    expect(find.text('Now from: the settings field'), findsOneWidget);

    // An empty address means the default; a token left as it was keeps its source.
    await tester.enterText(find.byKey(const Key('connection-url')), '');
    await tap(tester, find.byKey(const Key('connection-connect')));
    expect(made, hasLength(3));
    expect(made.last.baseUrl, defaultBaseUrl);
    expect(made.last.token, 'new-token');
    expect(made.last.tokenSource, 'the settings field');
  });

  testWidgets('D4 Connection shows when the engine does not answer', (tester) async {
    final fake = FakeEngineClient()..appsError = const EngineUnreachable(defaultBaseUrl);
    await pumpApp(tester, fake);
    await openSettings(tester);
    await openDrawer(tester, 'connection');
    expect(find.byKey(const Key('connection-section')), findsOneWidget);
  });

  testWidgets('no "<·>" connection button in the ribbon on Dashboard, New idea and Runs',
      (tester) async {
    await pumpApp(tester, FakeEngineClient());
    expectNoConnectionButton(tester, 'Dashboard');
    await tap(tester, find.byKey(const Key('nav-new-idea')));
    expectNoConnectionButton(tester, 'New idea');
    await tap(tester, find.byKey(const Key('nav-runs')));
    expectNoConnectionButton(tester, 'Runs');
  });

  testWidgets('the start-up checklist has no "<·>" button but a way to the Connection section',
      (tester) async {
    await pumpApp(tester, FakeEngineClient()..setupValue = SetupStatus.fromJson(setupBody),
        size: const Size(1200, 700));
    expect(find.byType(SetupChecklistScreen), findsOneWidget);
    expectNoConnectionButton(tester, 'setup checklist');
    await tap(tester, find.byKey(const Key('open-connection')));
    expect(find.byType(SettingsScreen), findsOneWidget);
    expect(find.byKey(const Key('connection-url')).hitTestable(), findsOneWidget,
        reason: 'scrolled to the Connection section');
  });
}
