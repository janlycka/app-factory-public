// M53 (docs/milestones/M53.criteria.md, Jan, 13 December): the desktop's New idea as the
// phone's. W1: one window right under the title bar, the glass pane left, the white sheet
// right. P1: the pane holds the title, the Raw / Brief switcher, the help and messages, and
// at its bottom the silver mic, Shape and Send stacked and centred. R1: Raw is a borderless
// document editor. B1: Shape starts the run and Brief shows "Shaping…", then the spec as the
// phone's shaped idea, editable. B2: Send answers approve-spec with the edits and opens the
// run; a failure keeps everything. M1: the mic dictates (a scripted speech source here, no
// model download); listening, a blue field covers the sheet; the words land in Raw at the
// cursor. Measured as in the app: 1854 × 1168, the Linux platform, AppTheme.light, the
// whole shell.
import 'dart:async';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/speech/speech_input.dart';
import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/composer_kit.dart';
import 'package:app_factory_desktop/ui/glass.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/title_bar.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm48_runs_test.dart' show expectOneWindow;

const jan = Size(1854, 1168);

/// Speech for tests: a model that is there or not, a download that only counts, and a
/// session whose phrases the test says.
class ScriptedSpeech implements SpeechInput {
  ScriptedSpeech({this.ready = true});

  bool ready;
  int downloads = 0;
  ScriptedSession? session;
  int starts = 0;

  @override
  int get modelBytes => 377292849;

  @override
  Future<bool> isModelReady() async => ready;

  @override
  Future<void> downloadModel({void Function(double progress)? onProgress}) async {
    downloads++;
    onProgress?.call(0.5);
    ready = true;
    onProgress?.call(1);
  }

  @override
  Future<SpeechSession> start() async {
    starts++;
    return session = ScriptedSession();
  }
}

class ScriptedSession implements SpeechSession {
  final _phrases = StreamController<String>();
  bool stopped = false;

  void say(String words) => _phrases.add(words);

  @override
  Stream<String> get phrases => _phrases.stream;

  @override
  Future<void> stop() async {
    stopped = true;
    await _phrases.close();
  }

  @override
  Future<void> cancel() async {
    if (!_phrases.isClosed) await _phrases.close();
  }
}

Future<ScriptedSpeech> openNewIdea(WidgetTester tester, FakeEngineClient fake, {ScriptedSpeech? speech}) async {
  final s = speech ?? ScriptedSpeech();
  debugDefaultTargetPlatformOverride = TargetPlatform.linux;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
  tester.view.physicalSize = jan;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
    home: ViewLevel(level: DesktopView.full, child: HomeShell(client: fake, speech: s)),
  ));
  await tester.pumpAndSettle();
  // M59: a missing model is offered at launch; "Not now" here, so the mic offers it again.
  if (find.byKey(const Key('speech-model-offer')).evaluate().isNotEmpty) {
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
  }
  await tester.tap(find.byKey(const Key('nav-new-idea')));
  await tester.pumpAndSettle();
  return s;
}

const shapedSpec = {
  'kind': 'spec',
  'spec': {
    'title': 'Speedometer',
    'said': ['speed in km/h'],
    'implied': ['a log is kept'],
    'gaps': ['how long the log is kept'],
    'text': 'One screen shows the speed in km/h. Each trip is logged.',
    'overview': {
      'summary': 'Your speed and your trips, on the phone.',
      'flow': {
        'nodes': [
          {'id': 'open', 'label': 'Open the app', 'kind': 'screen'},
          {'id': 'ride', 'label': 'Ride', 'kind': 'action'},
        ],
        'edges': [
          {'from': 'open', 'to': 'ride'},
        ],
      },
    },
    'overrides': [
      {'rule_id': 'demo-001', 'principle': 'Every page has a heading', 'why': 'The speed fills the screen'},
    ],
    'criteria': [
      {
        'id': 'c01',
        'says': 'The speed shows',
        'steps': [
          {'click': 'button.start'},
        ],
        'expect': [
          {'text': '#speed', 'contains': 'km/h'},
        ],
      },
    ],
  },
  'questions': ['Miles too?'],
};

RunView waitingView(String id) => RunView(
      summary: summary(id, status: 'waiting', stage: 'approve_spec'),
      stages: const [],
      waitingFor: 'spec',
      pending: Map<String, dynamic>.from(shapedSpec),
    );

final pane = find.byKey(NewIdeaScreen.paneKey);
final sheet = find.byKey(NewIdeaScreen.sheetKey);
final words = find.byKey(NewIdeaScreen.wordsKey);

VoidCallback? pressedOf(WidgetTester tester, Key key) =>
    tester.widget<GlassCircleButton>(find.byKey(key)).onPressed;

TextEditingController controllerOf(WidgetTester tester, Key key) =>
    tester.widget<TextField>(find.byKey(key)).controller!;

Future<void> tapKey(WidgetTester tester, Key key) async {
  await tester.tap(find.byKey(key));
  await tester.pumpAndSettle();
}

/// Shape; "Shaping…" spins, so the page never settles: pumped, not settled.
Future<void> tapShape(WidgetTester tester) async {
  await tester.tap(find.byKey(NewIdeaScreen.shapeKey));
  await tester.pump();
  await tester.pump();
}

/// Types, shapes, and lets the poll find the spec.
Future<void> shapeAndWait(WidgetTester tester, FakeEngineClient fake, String idea) async {
  await tester.enterText(words, idea);
  await tester.pump();
  await tapShape(tester);
  fake.views['r-new-1'] = waitingView('r-new-1');
  await tester.pump(const Duration(seconds: 2));
  await tester.pumpAndSettle();
}

void main() {
  setUp(resetSeq);

  testWidgets("W1 one window right under the title bar: the glass pane left, the white sheet right", (tester) async {
    await openNewIdea(tester, FakeEngineClient());
    expectOneWindow(tester, pane, sheet);
    final bar = tester.getRect(find.byType(FactoryTitleBar));
    final window = tester.getRect(find.byType(GlassWindow));
    expect(window.top, bar.bottom, reason: '0 px under the title bar');
    final main = tester.getRect(find.byKey(const Key('main-view')));
    expect(main.bottom - window.bottom, PageSheet.margin);
    // Jan: "the whole aggregate should be narrower than the screen and centered".
    expect(window.width, NewIdeaScreen.maxWindowWidth);
    expect(window.width, lessThan(main.width - 2 * PageSheet.margin), reason: 'narrower than the page');
    expect((window.center.dx - main.center.dx).abs(), lessThan(0.5), reason: 'centred');
    expect(tester.getRect(pane).left, window.left, reason: 'the pane is on the left');
    expect(tester.getRect(sheet).right, window.right, reason: 'the sheet is on the right');
    expect(find.byType(BackdropFilter), findsNothing, reason: 'M47: no blur');
    expect(tester.takeException(), isNull);
  });

  testWidgets('P1 the pane holds the title, the switcher, the help and, at its bottom, the mic, Shape and Send',
      (tester) async {
    await openNewIdea(tester, FakeEngineClient());
    Finder inPane(Finder f) => find.descendant(of: pane, matching: f);
    expect(inPane(find.text('New idea')), findsOneWidget);
    expect(inPane(find.byKey(const Key('help-newIdea'))), findsOneWidget);
    expect(inPane(find.byKey(Switcher.keyFor('Raw'))), findsOneWidget);
    expect(inPane(find.byKey(Switcher.keyFor('Brief'))), findsOneWidget);
    // The segmented pill on glass: an outline track, the chosen pill light.
    expect(tester.widget<Switcher<IdeaMode>>(find.byType(Switcher<IdeaMode>)).onGlass, isTrue);

    final p = tester.getRect(pane);
    final mic = tester.getRect(find.byKey(NewIdeaScreen.micKey));
    // The glass circles themselves (Shape and Send have their captions under them).
    Rect circle(Key key) => tester.getRect(
        find.descendant(of: find.byKey(key), matching: find.byType(Ink)).first);
    final shape = circle(NewIdeaScreen.shapeKey), send = circle(NewIdeaScreen.sendKey);
    // Jan: "keep the button layout as it is on the phone": one row, Shape, the mic, Send.
    expect(shape.right, lessThanOrEqualTo(mic.left));
    expect(mic.right, lessThanOrEqualTo(send.left));
    for (final r in [shape, send]) {
      expect((r.center.dy - mic.center.dy).abs(), lessThan(0.5), reason: 'centres on one line');
      expect(r.width, NewIdeaScreen.sideRadius * 2, reason: 'small glass circles');
    }
    expect((mic.center.dx - p.center.dx).abs(), lessThan(0.5), reason: 'the mic in the middle');
    expect(p.bottom - mic.bottom, closeTo(NewIdeaScreen.panePadding, 0.5), reason: 'at the bottom');
    for (final (key, label) in [(NewIdeaScreen.shapeKey, 'Shape'), (NewIdeaScreen.sendKey, 'Send')]) {
      final caption = tester.getRect(find.descendant(of: find.byKey(key), matching: find.text(label)));
      final c = circle(key);
      expect(caption.top, greaterThanOrEqualTo(c.bottom), reason: '$label: the caption under it');
      expect((caption.center.dx - c.center.dx).abs(), lessThan(0.5));
    }
    // The silver mic, not listening.
    expect(find.descendant(of: find.byKey(NewIdeaScreen.micKey), matching: find.byType(SilverMic)), findsOneWidget);
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isFalse);

    // Shape is off with no words; Send is off until a brief is there.
    expect(pressedOf(tester, NewIdeaScreen.shapeKey), isNull);
    expect(pressedOf(tester, NewIdeaScreen.sendKey), isNull);
    await tester.enterText(words, 'a speedometer');
    await tester.pump();
    expect(pressedOf(tester, NewIdeaScreen.shapeKey), isNotNull);
    expect(pressedOf(tester, NewIdeaScreen.sendKey), isNull, reason: 'no brief yet');
    expect(tester.takeException(), isNull);
  });

  testWidgets('R1 Raw is a borderless document editor; typing, selecting and undo work; the words survive '
      'switching modes', (tester) async {
    await openNewIdea(tester, FakeEngineClient());
    final field = tester.widget<TextField>(words);
    expect(field.decoration!.border, InputBorder.none, reason: 'no field box');
    expect(field.maxLines, isNull, reason: 'the text grows down');
    expect(find.descendant(of: sheet, matching: words), findsOneWidget);
    final s = tester.getRect(sheet), w = tester.getRect(words);
    // Jan: "equal side margins as the top margin".
    expect(w.top - s.top, NewIdeaScreen.margin);
    expect(w.left - s.left, NewIdeaScreen.margin);
    expect(s.right - w.right, NewIdeaScreen.margin);

    // Typing.
    await tester.tap(words);
    await tester.pump();
    tester.testTextInput.enterText('a speedometer');
    await tester.pump(const Duration(seconds: 1));
    tester.testTextInput.enterText('a speedometer in km/h');
    await tester.pump(const Duration(seconds: 1));
    final c = controllerOf(tester, NewIdeaScreen.wordsKey);
    expect(c.text, 'a speedometer in km/h');
    // Selecting: Ctrl+A selects every word.
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyA);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
    expect(c.selection, TextSelection(baseOffset: 0, extentOffset: c.text.length));
    // Undo: Ctrl+Z takes back the last change.
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyZ);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
    expect(c.text, 'a speedometer');

    // Brief and back: the words are kept.
    await tapKey(tester, Switcher.keyFor('Brief'));
    expect(words, findsNothing);
    expect(find.byKey(NewIdeaScreen.briefEmptyKey), findsOneWidget, reason: 'nothing shaped yet');
    await tapKey(tester, Switcher.keyFor('Raw'));
    expect(controllerOf(tester, NewIdeaScreen.wordsKey).text, 'a speedometer');
    expect(tester.takeException(), isNull);
  });

  testWidgets('B1 Shape starts the run and switches to Brief: "Shaping…", then the spec as the shaped idea, '
      'each part editable', (tester) async {
    final fake = FakeEngineClient();
    await openNewIdea(tester, fake);
    await tester.enterText(words, 'a speedometer\nin km/h');
    await tester.pump();
    await tapShape(tester);
    expect(fake.started, ['a speedometer\nin km/h'], reason: 'POST /runs with the words');
    expect(find.byType(RunViewScreen), findsNothing, reason: 'the run is not opened yet');
    expect(find.byKey(NewIdeaScreen.shapingKey), findsOneWidget);
    expect(find.text('Shaping…'), findsOneWidget);
    expect(pressedOf(tester, NewIdeaScreen.shapeKey), isNull, reason: 'the same words are being shaped');
    expect(pressedOf(tester, NewIdeaScreen.sendKey), isNull);

    // The engine writes the spec: an event about the run brings it at once.
    fake.views['r-new-1'] = waitingView('r-new-1');
    fake.eventsController.add(EngineEvent(
        seq: 9, runId: 'r-new-1', at: DateTime.utc(2026, 12, 13), type: 'waiting_for_approval'));
    await tester.pumpAndSettle();
    expect(find.byKey(NewIdeaScreen.shapingKey), findsNothing);
    expect(controllerOf(tester, NewIdeaScreen.nameKey).text, 'Speedometer');
    expect(controllerOf(tester, NewIdeaScreen.pitchKey).text, 'Your speed and your trips, on the phone.');
    expect(find.descendant(of: find.byKey(NewIdeaScreen.stillOpenKey), matching: find.text('• how long the log is kept')),
        findsOneWidget);
    expect(find.byKey(NewIdeaScreen.answerKey(0)), findsOneWidget);
    expect(find.text('Miles too?'), findsOneWidget);
    expect(find.byKey(NewIdeaScreen.overlapKey('demo-001')), findsOneWidget);
    expect(controllerOf(tester, NewIdeaScreen.summaryKey).text, startsWith('One screen shows the speed'));
    // In the phone's order: name, pitch, still open, overlaps, summary.
    final tops = [
      for (final k in [
        NewIdeaScreen.nameKey,
        NewIdeaScreen.pitchKey,
        NewIdeaScreen.stillOpenKey,
        NewIdeaScreen.overlapKey('demo-001'),
        NewIdeaScreen.summaryKey,
      ])
        tester.getRect(find.byKey(k)).top,
    ];
    expect([...tops]..sort(), tops);
    // Each is edited in place.
    for (final k in [NewIdeaScreen.nameKey, NewIdeaScreen.pitchKey, NewIdeaScreen.answerKey(0), NewIdeaScreen.summaryKey]) {
      await tester.enterText(find.byKey(k), 'changed');
      await tester.pump();
      expect(controllerOf(tester, k).text, 'changed');
      expect(tester.widget<TextField>(find.byKey(k)).enabled, isNot(false));
    }
    expect(pressedOf(tester, NewIdeaScreen.sendKey), isNotNull, reason: 'a brief is there');
    expect(tester.takeException(), isNull);
  });

  testWidgets('B1 without an event, the poll finds the spec', (tester) async {
    final fake = FakeEngineClient();
    await openNewIdea(tester, fake);
    await shapeAndWait(tester, fake, 'a speedometer');
    expect(controllerOf(tester, NewIdeaScreen.nameKey).text, 'Speedometer');
    // R1 (Jan): the Brief's side margins equal its top margin too.
    final s = tester.getRect(sheet);
    final label = tester.getRect(find.text('NAME'));
    final summaryRect = tester.getRect(find.byKey(NewIdeaScreen.summaryKey));
    expect(label.top - s.top, NewIdeaScreen.margin);
    expect(summaryRect.left - s.left, NewIdeaScreen.margin);
    expect(s.right - summaryRect.right, NewIdeaScreen.margin);
  });

  testWidgets('B1 a run that stops before its spec says so; Shape can start a new one', (tester) async {
    final fake = FakeEngineClient();
    await openNewIdea(tester, fake);
    await tester.enterText(words, 'a kitchen timer');
    await tester.pump();
    await tapShape(tester);
    fake.views['r-new-1'] = RunView(summary: summary('r-new-1', status: 'stopped'), stages: const []);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(find.byKey(NewIdeaScreen.messageKey), findsOneWidget);
    expect(pressedOf(tester, NewIdeaScreen.shapeKey), isNotNull);
  });

  testWidgets('B1 a failed start shows in the pane and keeps the words', (tester) async {
    final fake = FakeEngineClient()..startError = const EngineUnreachable('http://127.0.0.1:8765');
    await openNewIdea(tester, fake);
    await tester.enterText(words, 'a speedometer');
    await tester.pump();
    await tapKey(tester, NewIdeaScreen.shapeKey);
    expect(find.descendant(of: pane, matching: find.byKey(NewIdeaScreen.messageKey)), findsOneWidget);
    expect(find.textContaining('Cannot reach the engine'), findsOneWidget);
    await tapKey(tester, Switcher.keyFor('Raw'));
    expect(controllerOf(tester, NewIdeaScreen.wordsKey).text, 'a speedometer');
  });

  testWidgets('B2 Send answers approve-spec with the edited spec and opens the run', (tester) async {
    final fake = FakeEngineClient();
    await openNewIdea(tester, fake);
    await shapeAndWait(tester, fake, 'a speedometer');
    await tester.enterText(find.byKey(NewIdeaScreen.summaryKey), 'One screen, the speed in km/h.');
    await tester.enterText(find.byKey(NewIdeaScreen.answerKey(0)), 'No, km/h only');
    await tester.pump();
    await tapKey(tester, NewIdeaScreen.sendKey);
    final call = fake.answers.single;
    expect(call.runId, 'r-new-1');
    expect(call.kind, 'spec');
    expect(call.answer['decision'], 'approve');
    expect(call.answer['edited_text'], 'One screen, the speed in km/h.');
    expect(call.answer['answers'], {'Miles too?': 'No, km/h only'});
    expect(call.answer['overrides'], ['demo-001'], reason: 'kept, as the approve screen does by default');
    expect(call.answer['criteria'], ['c01']);
    expect(call.answer.containsKey('builder'), isFalse, reason: 'the built-in builder');
    expect(find.byType(RunViewScreen), findsOneWidget);
  });

  testWidgets('B2 an edited name or pitch goes on the spec text\'s first lines', (tester) async {
    final fake = FakeEngineClient();
    await openNewIdea(tester, fake);
    await shapeAndWait(tester, fake, 'a speedometer');
    await tester.enterText(find.byKey(NewIdeaScreen.nameKey), 'Bike speed');
    await tester.pump();
    await tapKey(tester, NewIdeaScreen.sendKey);
    expect(fake.answers.single.answer['edited_text'],
        'Name: Bike speed\n\nOne screen shows the speed in km/h. Each trip is logged.');
  });

  testWidgets('B2 a failed Send shows in the pane and keeps everything', (tester) async {
    final fake = FakeEngineClient()..answerError = const EngineRefused(409, 'the run is not waiting');
    await openNewIdea(tester, fake);
    await shapeAndWait(tester, fake, 'a speedometer');
    await tester.enterText(find.byKey(NewIdeaScreen.summaryKey), 'edited');
    await tester.pump();
    await tapKey(tester, NewIdeaScreen.sendKey);
    expect(find.byType(RunViewScreen), findsNothing);
    expect(find.descendant(of: pane, matching: find.byKey(NewIdeaScreen.messageKey)), findsOneWidget);
    expect(controllerOf(tester, NewIdeaScreen.summaryKey).text, 'edited');
    expect(pressedOf(tester, NewIdeaScreen.sendKey), isNotNull, reason: 'it can be sent again');
    await tapKey(tester, Switcher.keyFor('Raw'));
    expect(controllerOf(tester, NewIdeaScreen.wordsKey).text, 'a speedometer');
  });

  testWidgets('M1 listening: the mic red with rings, a blue field over the whole sheet in ~250 ms, the words '
      'appear; stopped, the field goes and the words land in Raw at the cursor', (tester) async {
    final speech = await openNewIdea(tester, FakeEngineClient());
    await tester.enterText(words, 'a speedometer that logs trips');
    await tester.pump();
    // The cursor after "speedometer".
    controllerOf(tester, NewIdeaScreen.wordsKey).selection = const TextSelection.collapsed(offset: 13);
    await tester.pump();

    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pump();
    expect(speech.starts, 1);
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isTrue, reason: 'red');
    expect(find.byKey(SilverMic.ringsKey), findsOneWidget);
    final s = tester.getRect(sheet);
    await tester.pump(const Duration(milliseconds: 100));
    final growing = tester.getRect(find.byKey(NewIdeaScreen.listeningKey));
    expect(growing.height, lessThan(s.height), reason: 'still growing');
    await tester.pump(const Duration(milliseconds: 160));
    expect(tester.getRect(find.byKey(NewIdeaScreen.listeningKey)), s, reason: 'the whole sheet');

    speech.session!.say('in km/h');
    await tester.pump();
    await tester.pump();
    expect(find.descendant(of: find.byKey(NewIdeaScreen.listeningKey), matching: find.text('in km/h')),
        findsOneWidget);

    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pumpAndSettle();
    expect(speech.session!.stopped, isTrue);
    expect(find.byKey(NewIdeaScreen.listeningKey), findsNothing, reason: 'the field goes');
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isFalse);
    final c = controllerOf(tester, NewIdeaScreen.wordsKey);
    expect(c.text, 'a speedometer in km/h that logs trips');
    expect(c.selection, const TextSelection.collapsed(offset: 21), reason: 'the cursor after the words');
    expect(tester.takeException(), isNull);
  });

  testWidgets('M1 without a model, the mic offers the one-time download', (tester) async {
    final speech = await openNewIdea(tester, FakeEngineClient(), speech: ScriptedSpeech(ready: false));
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('speech-model-offer')), findsOneWidget);
    expect(find.textContaining('377 MB'), findsOneWidget);
    expect(speech.starts, 0, reason: 'no listening without the model');
    await tapKey(tester, const Key('speech-model-download'));
    expect(speech.downloads, 1);
    expect(find.text('The speech model is ready.'), findsOneWidget);
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pump();
    expect(speech.starts, 1, reason: 'now it listens');
    await tester.tap(find.byKey(NewIdeaScreen.micKey));
    await tester.pumpAndSettle();
  });
}
