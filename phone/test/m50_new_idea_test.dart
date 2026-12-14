// M50 N1-N3: the new idea page on navy: the shaped idea in a white card,
// the words in a glass composer with Shape, the silver mic and Send on one
// line; listening, the composer grows to the top bar and shrinks back.
import 'dart:async';

import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/speech/speech_input.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

const _draft = IdeaDraft(
  name: 'Gym Log',
  slug: 'gym-log',
  folder: 'personal',
  pitch: 'Log sets and weights by voice, between sets.',
  summary: 'Between sets you say what you did.',
  missing: ['Which exercises it should know'],
  related: [RelatedIdea(id: 'idea-007', why: 'also tracks sport')],
);

const _target = Idea(
  id: 'idea-001',
  name: 'Rocket Garden',
  slug: 'rocket-garden',
  folder: 'personal',
  path: 'personal/rocket-garden.md',
  summary: 'Rockets.',
  status: IdeaStatus.pending,
  loggedOn: '2026-01-01',
  updatedOn: '2026-01-01',
);

void main() {
  late Catalog catalog;
  setUp(() => catalog = Catalog(_IdeaRepo.new));

  Future<void> phone(WidgetTester tester) async {
    tester.view.physicalSize = const Size(412, 892);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
  }

  Future<void> show(
    WidgetTester tester, {
    SpeechInput? speech,
    void Function(BuildContext, String)? openIdea,
    BugKind? report,
    RefineBug? refineBug,
  }) async {
    await phone(tester);
    await tester.pumpWidget(
      MaterialApp(
        home: NewIdeaScreen(
          catalog: catalog,
          speech: speech,
          openIdea: openIdea,
          target: report == null ? null : _target,
          report: report,
          refineBug: refineBug,
          refineDelay: const Duration(hours: 1),
          refine: (text, {edits = const {}}) async => _draft,
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Finder inWhite(Finder f) =>
      find.descendant(of: find.byKey(NewIdeaScreen.whiteCardKey), matching: f);
  Finder inComposer(Finder f) =>
      find.descendant(of: find.byKey(NewIdeaScreen.composerKey), matching: f);

  Future<void> shape(WidgetTester tester) async {
    await tester.enterText(find.byKey(NewIdeaScreen.textKey), 'a gym log');
    await tester.pump();
    await tester.tap(find.byKey(NewIdeaScreen.shapeKey));
    await tester.pumpAndSettle();
  }

  group('N1 the top bar and the white card', () {
    testWidgets('on navy: back, "New idea", save draft; the hint in white', (
      tester,
    ) async {
      await show(tester);
      expect(
        tester.widget<Scaffold>(find.byType(Scaffold)).backgroundColor,
        navy,
      );
      expect(tester.widget<AppBar>(find.byType(AppBar)).backgroundColor, navy);
      expect(find.widgetWithText(AppBar, 'New idea'), findsOneWidget);
      expect(find.byType(WhiteCard), findsOneWidget);
      expect(inWhite(find.byKey(NewIdeaScreen.hintKey)), findsOneWidget);
      // The white card sits right under the top bar.
      final barBottom = tester.getRect(find.byType(AppBar)).bottom;
      final card = tester.getRect(find.byKey(NewIdeaScreen.whiteCardKey));
      expect(card.top - barBottom, NewIdeaScreen.pageTop);
    });

    testWidgets('the shaped idea: name, switcher, pitch, still open, '
        'overlaps with Open, summary at 16.5 px', (tester) async {
      final opened = <String>[];
      await show(tester, openIdea: (_, id) => opened.add(id));
      await shape(tester);

      expect(inWhite(find.byKey(NewIdeaScreen.nameKey)), findsOneWidget);
      expect(find.byType(SegmentedButton<String>), findsNothing);
      final folder = tester.widget<Switcher<String>>(
        inWhite(find.byKey(NewIdeaScreen.folderKey)),
      );
      expect(folder.onGlass, isFalse);
      expect(folder.selected, 'personal');
      await tester.tap(find.byKey(Switcher.keyFor('portfolio')));
      await tester.pump();
      expect(
        tester
            .widget<Switcher<String>>(find.byKey(NewIdeaScreen.folderKey))
            .selected,
        'portfolio',
      );

      // The pitch on a pearl row, still editable.
      expect(
        find.ancestor(
          of: find.byKey(NewIdeaScreen.pitchKey),
          matching: find.byType(PearlRow),
        ),
        findsOneWidget,
      );
      await tester.enterText(find.byKey(NewIdeaScreen.pitchKey), 'Sets, said.');
      expect(
        tester
            .widget<TextField>(find.byKey(NewIdeaScreen.pitchKey))
            .controller!
            .text,
        'Sets, said.',
      );

      expect(inWhite(find.text('Still open')), findsOneWidget);
      expect(
        inWhite(find.text('• Which exercises it should know')),
        findsOneWidget,
      );

      final overlap = find.byKey(NewIdeaScreen.overlapKey('idea-007'));
      expect(tester.widget(overlap), isA<PearlRow>());
      expect(
        find.descendant(of: overlap, matching: find.text('OVERLAPS WITH')),
        findsOneWidget,
      );
      final open = find.descendant(
        of: overlap,
        matching: find.widgetWithText(NavyButton, 'Open'),
      );
      await tester.ensureVisible(open);
      await tester.pumpAndSettle();
      await tester.tap(open);
      expect(opened, ['idea-007']);

      final summary = tester.widget<Text>(
        inWhite(find.byKey(NewIdeaScreen.summaryKey)),
      );
      expect(summary.style!.fontSize, 16.5);
      expect(NewIdeaScreen.summaryFontSize, 16.5);
    });

    testWidgets('no way to open an idea: the overlap without Open', (
      tester,
    ) async {
      await show(tester);
      await shape(tester);
      expect(find.byKey(NewIdeaScreen.overlapKey('idea-007')), findsOneWidget);
      expect(find.widgetWithText(NavyButton, 'Open'), findsNothing);
    });

    testWidgets('a fix: "Fix for X", its fields in the white card', (
      tester,
    ) async {
      await show(
        tester,
        report: BugKind.bug,
        refineBug:
            (
              text, {
              required idea,
              required spec,
              edits = const {},
              kind = BugKind.bug,
            }) async => const BugDraft(
              title: 'Pasted text has no confirm',
              description: 'No button after a paste.',
            ),
      );
      expect(
        find.widgetWithText(AppBar, 'Fix for Rocket Garden'),
        findsOneWidget,
      );
      expect(find.byKey(NewIdeaScreen.saveDraftKey), findsNothing);
      await shape(tester);
      expect(inWhite(find.byKey(NewIdeaScreen.bugTitleKey)), findsOneWidget);
      expect(
        inWhite(find.byKey(NewIdeaScreen.bugDescriptionKey)),
        findsOneWidget,
      );
    });
  });

  group('N2 the composer', () {
    testWidgets('a glass card: the words, then Shape, the mic and Send on '
        'one line', (tester) async {
      await show(tester, speech: _HeldSpeech());
      expect(inComposer(find.byKey(NewIdeaScreen.textKey)), findsOneWidget);
      expect(
        tester.widget(find.byKey(NewIdeaScreen.composerKey)),
        isA<GlassCard>(),
      );
      expect(
        tester.widget(find.byKey(NewIdeaScreen.shapeKey)),
        isA<GlassCircleButton>(),
      );
      expect(
        tester.widget(find.byKey(NewIdeaScreen.saveKey)),
        isA<GlassCircleButton>(),
      );
      expect(inComposer(find.byType(SilverMic)), findsOneWidget);

      Offset circle(Key key) => tester.getCenter(
        find.descendant(of: find.byKey(key), matching: find.byType(InkWell)),
      );
      final shapeAt = circle(NewIdeaScreen.shapeKey);
      final sendAt = circle(NewIdeaScreen.saveKey);
      final micAt = tester.getCenter(find.byKey(SilverMic.faceKey));
      expect(shapeAt.dy, micAt.dy);
      expect(sendAt.dy, micAt.dy);
      expect(shapeAt.dx, lessThan(micAt.dx));
      expect(sendAt.dx, greaterThan(micAt.dx));
      // The field above them.
      final field = tester.getRect(find.byKey(NewIdeaScreen.textKey));
      expect(field.bottom, lessThan(micAt.dy));
    });
  });

  group('N3 listening', () {
    testWidgets('red mic, the composer grows to the top bar and back; the '
        "field's bottom stays 12 px above the outer ring", (tester) async {
      final speech = _HeldSpeech();
      await show(tester, speech: speech);
      final barBottom = tester.getRect(find.byType(AppBar)).bottom;
      final idleComposer = tester.getRect(
        find.byKey(NewIdeaScreen.composerKey),
      );
      final idleField = tester.getRect(find.byKey(NewIdeaScreen.textKey));
      final micAt = tester.getCenter(find.byKey(SilverMic.faceKey));
      final outer = SilverMic.outerRing(NewIdeaScreen.micRadius);
      expect(outer, 72);
      expect(idleComposer.height, NewIdeaScreen.composerIdleHeight);
      expect(micAt.dy - outer - idleField.bottom, NewIdeaScreen.fieldToRing);
      expect(NewIdeaScreen.fieldToRing, greaterThanOrEqualTo(12));
      expect(
        tester.widget<SilverMic>(find.byType(SilverMic)).listening,
        isFalse,
      );
      expect(find.byKey(NewIdeaScreen.listeningKey), findsNothing);
      expect(_fontSize(tester), NewIdeaScreen.wordsFontSize);

      // Tap: listening.
      await tester.tap(find.byKey(NewIdeaScreen.micKey));
      await tester.pump();
      expect(
        tester.widget<SilverMic>(find.byType(SilverMic)).listening,
        isTrue,
      );
      expect(find.byKey(SilverMic.ringsKey), findsOneWidget);
      final face = tester.widget<Container>(find.byKey(SilverMic.faceKey));
      final gradient =
          (face.decoration! as BoxDecoration).gradient! as LinearGradient;
      expect(gradient.colors, SilverMic.redFace);
      expect(find.text('Listening 0:00'), findsOneWidget);
      expect(_fontSize(tester), NewIdeaScreen.listeningFontSize);
      expect(NewIdeaScreen.listeningFontSize, 19);

      // About 250 ms, easing out: halfway it is on its way.
      expect(NewIdeaScreen.growDuration, const Duration(milliseconds: 250));
      expect(NewIdeaScreen.growCurve, Curves.easeOut);
      await tester.pump(const Duration(milliseconds: 100));
      final midway = tester.getRect(find.byKey(NewIdeaScreen.composerKey));
      expect(midway.top, lessThan(idleComposer.top));
      expect(midway.top, greaterThan(barBottom + NewIdeaScreen.pageTop));
      await tester.pump(const Duration(milliseconds: 200));
      final grown = tester.getRect(find.byKey(NewIdeaScreen.composerKey));
      expect(grown.top, barBottom + NewIdeaScreen.pageTop);
      expect(grown.bottom, idleComposer.bottom);
      final grownField = tester.getRect(find.byKey(NewIdeaScreen.textKey));
      expect(grownField.height, greaterThan(idleField.height * 3));
      expect(grownField.bottom, idleField.bottom);
      expect(
        grownField.top,
        greaterThan(
          tester.getRect(find.byKey(NewIdeaScreen.listeningKey)).bottom,
        ),
      );
      expect(tester.getSize(find.byKey(NewIdeaScreen.whiteCardKey)).height, 0);

      // The time ticks each second.
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 1));
      expect(find.text('Listening 0:02'), findsOneWidget);

      // Tap again: it stops and shrinks back in about 250 ms.
      await tester.tap(find.byKey(NewIdeaScreen.micKey));
      await tester.pump();
      await tester.pump();
      expect(
        tester.widget<SilverMic>(find.byType(SilverMic)).listening,
        isFalse,
      );
      expect(find.byKey(NewIdeaScreen.listeningKey), findsNothing);
      await tester.pump(const Duration(milliseconds: 300));
      final back = tester.getRect(find.byKey(NewIdeaScreen.composerKey));
      expect(back, idleComposer);
      expect(
        tester.getRect(find.byKey(NewIdeaScreen.textKey)).bottom,
        idleField.bottom,
      );
      expect(_fontSize(tester), NewIdeaScreen.wordsFontSize);
      expect(
        tester
            .widget<TextField>(find.byKey(NewIdeaScreen.textKey))
            .controller!
            .text,
        'three sets of eight',
      );
      await tester.pumpAndSettle();
    });
  });
}

double? _fontSize(WidgetTester tester) =>
    tester.widget<TextField>(find.byKey(NewIdeaScreen.textKey)).style!.fontSize;

class _IdeaRepo implements IdeasBackend {
  @override
  Future<List<Idea>?> cached() async => [];
  @override
  Future<List<Idea>> pull() async => [];
  @override
  Future<List<Bug>> bugs() async => [];
  @override
  Future<String> readSpec(Idea idea) async => '# Rocket Garden\n';
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Dictation that listens until stopped, then hands over its words.
class _HeldSpeech implements SpeechInput {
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
    _phrases.add('three sets of eight');
    await _phrases.close();
  }

  @override
  Future<void> cancel() => _phrases.close();
}
