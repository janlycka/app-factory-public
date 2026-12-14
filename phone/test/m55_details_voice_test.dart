// M55 D1, D2: the idea details page records in place. Its glass card is the
// new idea page's composer: the Fix / Feature switcher, the words, then
// Shape, the silver mic and Send on one line. Listening, it grows over the
// white card and shrinks back; Shape and Send work without leaving the page.
import 'dart:async';

import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/new_idea/cards.dart';
import 'package:app_factory_phone/new_idea/composer.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/idea_screen.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// Ideas and bugs in memory; a sent fix or feature is added to [rows].
class _Backend implements IdeasBackend {
  _Backend(this.ideas, this.rows);
  final List<Idea> ideas;
  final List<Bug> rows;
  final sent = <(String, BugKind)>[];

  @override
  Future<List<Idea>?> cached() async => ideas;
  @override
  Future<List<Idea>> pull() async => ideas;
  @override
  Future<List<Bug>> bugs() async => List.of(rows);
  @override
  Future<String> readSpec(Idea idea) async => '# Speedometer\n';
  @override
  Future<(Bug, List<Idea>)> reportBug(
    Idea idea, {
    required String title,
    required String description,
    String? section,
    BugKind kind = BugKind.bug,
  }) async {
    sent.add((title, kind));
    final bug = Bug(
      id: rows.length + 1,
      ideaId: idea.id,
      title: title,
      description: description,
      reportedOn: '2026-12-14',
      status: BugStatus.open,
      kind: kind,
    );
    rows.add(bug);
    return (bug, ideas);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => throw UnimplementedError();
}

Idea _idea(IdeaStatus status) => Idea(
  id: 'i-112',
  name: 'Speedometer',
  slug: 'speedometer',
  folder: 'personal',
  path: 'personal/speedometer.md',
  summary: 'A big, glanceable speed readout for the bike.',
  status: status,
  loggedOn: '2026-12-03',
  updatedOn: '2026-12-12',
);

void main() {
  late _Backend backend;
  late Catalog catalog;
  final shaped = <BugKind>[];

  Future<void> show(
    WidgetTester tester, {
    IdeaStatus status = IdeaStatus.done,
  }) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    shaped.clear();
    backend = _Backend([_idea(status)], []);
    catalog = Catalog(() => backend);
    final settings = SettingsController(
      MemorySettingsStore(const AppSettings()),
    );
    await catalog.start();
    await tester.pumpWidget(
      MaterialApp(
        home: IdeaScreen(
          id: 'i-112',
          catalog: catalog,
          settings: settings,
          speech: SpeechSetup(HeldSpeech()),
          request: (target, {required report, listen = false}) => NewIdeaScreen(
            catalog: catalog,
            target: target,
            report: report,
            refineDelay: const Duration(hours: 1),
            refine: (text, {edits = const {}}) => throw UnimplementedError(),
            refineBug:
                (
                  text, {
                  required idea,
                  required spec,
                  edits = const {},
                  kind = BugKind.bug,
                }) async {
                  shaped.add(kind);
                  return kind == BugKind.feature
                      ? BugDraft(
                          title: 'Average speed per trip',
                          description: 'Show the average at the end.',
                        )
                      : BugDraft(
                          title: 'Speed jumps to 0 in tunnels',
                          description: 'No GPS: it shows 0.',
                        );
                },
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Rect composer(WidgetTester tester) =>
      tester.getRect(find.byKey(IdeaScreen.voiceCardKey));

  testWidgets('D1: the mic dictates on this page; the composer grows over '
      'the white card and shrinks back; the words stay', (tester) async {
    await show(tester);
    final idle = composer(tester);
    final white = tester.getRect(find.byType(WhiteCard));
    expect(white.bottom, lessThan(idle.top));
    expect(idle.height, Composer.idleHeight(headerHeight: 40));

    await tester.tap(find.byKey(IdeaScreen.sendFixKey));
    await tester.pump();
    // No page was opened.
    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(
      Navigator.of(tester.element(find.byType(IdeaScreen))).canPop(),
      isFalse,
    );
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isTrue);
    expect(find.text('Listening 0:00'), findsOneWidget);

    // Growing (about 250 ms): halfway on its way, then over the white card.
    await tester.pump(const Duration(milliseconds: 100));
    expect(composer(tester).top, lessThan(idle.top));
    expect(composer(tester).top, greaterThan(white.top));
    await tester.pump(const Duration(milliseconds: 200));
    final grown = composer(tester);
    expect(grown.top, white.top);
    expect(grown.bottom, idle.bottom);
    expect(tester.getSize(find.byType(WhiteCard)).height, 0);

    // Tap again: it stops, the words are in the field, and it shrinks back.
    await tester.tap(find.byKey(IdeaScreen.sendFixKey));
    await tester.pump();
    await tester.pump();
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isFalse);
    expect(find.byKey(IdeaScreen.listeningKey), findsNothing);
    await tester.pump(const Duration(milliseconds: 300));
    expect(composer(tester), idle);
    expect(
      tester.widget<TextField>(find.byKey(IdeaScreen.textKey)).controller!.text,
      'it shows zero in tunnels',
    );
    await tester.pumpAndSettle();
    expect(find.byType(NewIdeaScreen), findsNothing);
    // What was said is shaped once the dictation ends.
    expect(shaped, [BugKind.bug]);
  });

  testWidgets('D2: the switcher above; Shape, the mic and Send in one row, '
      'their centres on one y', (tester) async {
    await show(tester);
    final card = find.byKey(IdeaScreen.voiceCardKey);
    expect(tester.widget(card), isA<GlassCard>());
    // The circles (each has its label under it).
    Offset centre(Key k) => tester.getCenter(
      find.descendant(of: find.byKey(k), matching: find.byType(InkWell)),
    );
    final shape = centre(IdeaScreen.shapeKey);
    final mic = tester.getCenter(find.byKey(SilverMic.faceKey));
    final send = centre(IdeaScreen.sendKey);
    expect(shape.dy, mic.dy);
    expect(send.dy, mic.dy);
    expect(shape.dx, lessThan(mic.dx));
    expect(send.dx, greaterThan(mic.dx));
    final switcher = tester.getRect(find.byKey(IdeaScreen.switcherKey));
    final field = tester.getRect(find.byKey(IdeaScreen.textKey));
    expect(switcher.height, 40);
    expect(switcher.bottom, lessThanOrEqualTo(field.top));
    expect(field.bottom, lessThan(mic.dy));
    for (final k in [IdeaScreen.switcherKey, IdeaScreen.textKey]) {
      expect(
        find.descendant(of: card, matching: find.byKey(k)),
        findsOneWidget,
      );
    }
  });

  testWidgets('D2: Shape shapes the words for the chosen kind', (tester) async {
    await show(tester);
    await tester.enterText(
      find.byKey(IdeaScreen.textKey),
      'it shows zero in tunnels',
    );
    await tester.pump();
    await tester.tap(find.byKey(IdeaScreen.shapeKey));
    await tester.pumpAndSettle();
    expect(shaped, [BugKind.bug]);
    expect(find.byKey(IdeaScreen.shapedKey), findsOneWidget);
    expect(
      tester.widget<TextField>(find.byKey(BugCard.titleKey)).controller!.text,
      'Speed jumps to 0 in tunnels',
    );

    // Feature: shaped again, as a feature; the words stay.
    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    expect(find.byKey(IdeaScreen.shapedKey), findsNothing);
    expect(find.text('it shows zero in tunnels'), findsOneWidget);
    await tester.tap(find.byKey(IdeaScreen.shapeKey));
    await tester.pumpAndSettle();
    expect(shaped, [BugKind.bug, BugKind.feature]);
    expect(
      tester.widget<TextField>(find.byKey(BugCard.titleKey)).controller!.text,
      'Average speed per trip',
    );
    expect(find.byType(NewIdeaScreen), findsNothing);
  });

  testWidgets('D2: Send sends from this page: the line and the new row', (
    tester,
  ) async {
    await show(tester);
    expect(find.text('Fixes and features'), findsNothing);
    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    await tester.enterText(
      find.byKey(IdeaScreen.textKey),
      'the average speed of a trip',
    );
    await tester.pump();
    await tester.tap(find.byKey(IdeaScreen.shapeKey));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(IdeaScreen.sendKey));
    await tester.pumpAndSettle();

    expect(backend.sent, [('Average speed per trip', BugKind.feature)]);
    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(find.text('Feature sent.'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
    expect(find.text('Fixes and features'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byType(PearlRow),
        matching: find.text('Average speed per trip'),
      ),
      findsOneWidget,
    );
    // The composer is empty again, nothing shaped.
    expect(
      tester.widget<TextField>(find.byKey(IdeaScreen.textKey)).controller!.text,
      '',
    );
    expect(find.byKey(IdeaScreen.shapedKey), findsNothing);
  });

  testWidgets('D2: a merged idea has no composer', (tester) async {
    await show(tester, status: IdeaStatus.merged);
    expect(find.byKey(IdeaScreen.voiceCardKey), findsNothing);
    expect(find.byType(SilverMic), findsNothing);
    expect(find.byKey(IdeaScreen.textKey), findsNothing);
    expect(find.byType(WhiteCard), findsOneWidget);
  });
}

/// Dictation that listens until stopped, then hands over its words.
class HeldSpeech implements SpeechInput {
  @override
  Future<bool> isModelReady() async => true;
  @override
  Future<bool> isModelDownloading() async => false;
  @override
  Future<bool> isMetered() async => false;
  @override
  int get modelBytes => 0;
  @override
  Future<void> downloadModel({void Function(double)? onProgress}) async {}
  @override
  bool get canMoveModel => false;
  @override
  Future<bool> saveModel({void Function(double)? onProgress}) async => false;
  @override
  Future<bool> openModel({void Function(double)? onProgress}) async => false;
  @override
  Future<SpeechSession> start() async => _Session();
}

class _Session implements SpeechSession {
  final _phrases = StreamController<String>();
  @override
  Stream<String> get phrases => _phrases.stream;
  @override
  Future<void> stop() async {
    _phrases.add('it shows zero in tunnels');
    await _phrases.close();
  }

  @override
  Future<void> cancel() => _phrases.close();
}
