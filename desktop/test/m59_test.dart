// M59 (docs/milestones/M59.criteria.md, Jan, 14 December): New idea's buttons have
// shortcuts; Enter in its document starts a paragraph with a visible gap; the speech model is
// checked and offered at launch, and its download goes on while you move around the app.
// (The Dashboard's Processes gap is in m51_sidebar_test.dart, P1.)
import 'dart:async';

import 'package:app_factory_desktop/ui/app_theme.dart';
import 'package:app_factory_desktop/ui/composer_kit.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/home_shell.dart';
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/paragraph_text.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm51_sidebar_test.dart' show pumpShell, withBoard;
import 'm37_dashboard_test.dart' show work;
import 'm53_new_idea_test.dart' show ScriptedSpeech, openNewIdea, words, jan;

/// A model download that waits until the test lets it finish.
class HeldDownload extends ScriptedSpeech {
  HeldDownload() : super(ready: false);
  final release = Completer<void>();

  @override
  Future<void> downloadModel({void Function(double progress)? onProgress}) async {
    downloads++;
    onProgress?.call(0.3);
    await release.future;
    ready = true;
    onProgress?.call(1);
  }
}

String tooltipOf(WidgetTester tester, Key key) {
  final tip = find.ancestor(of: find.byKey(key), matching: find.byType(Tooltip));
  final inside = find.descendant(of: find.byKey(key), matching: find.byType(Tooltip));
  final t = tester.widget<Tooltip>(inside.evaluate().isNotEmpty ? inside.first : tip.first);
  return t.message ?? '';
}

void main() {
  group('K1 shortcuts', () {
    testWidgets('Ctrl+M starts and stops the mic, Ctrl+Enter shapes; the tooltips name them', (tester) async {
      final fake = FakeEngineClient();
      final speech = await openNewIdea(tester, fake);
      expect(tooltipOf(tester, NewIdeaScreen.shapeKey), contains('Ctrl+Enter'));
      expect(tooltipOf(tester, NewIdeaScreen.sendKey), contains('Ctrl+Shift+Enter'));
      expect(tooltipOf(tester, NewIdeaScreen.micKey), contains('Ctrl+M'));

      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(speech.starts, 1);
      expect(tester.widget<ComposerMic>(find.byKey(NewIdeaScreen.micKey)).state, MicState.listening);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyM);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
      expect(speech.session!.stopped, isTrue);

      await tester.enterText(words, 'a speedometer');
      await tester.pump();
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pump();
      await tester.pump();
      expect(fake.started, ['a speedometer'], reason: 'Shape started the run');
    });
  });

  group('P1 paragraphs', () {
    testWidgets('Enter writes a blank line, Shift+Enter a plain break; the blank line is drawn at half size',
        (tester) async {
      await openNewIdea(tester, FakeEngineClient());
      await tester.tap(words);
      await tester.enterText(words, 'First paragraph.');
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      final c = tester.widget<TextField>(words).controller! as ParagraphController;
      expect(c.text, 'First paragraph.\n\n');
      expect(c.selection, const TextSelection.collapsed(offset: 18));
      // A second Enter adds no second blank line.
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(c.text, 'First paragraph.\n\n');

      c.value = const TextEditingValue(text: 'One\n\nTwo', selection: TextSelection.collapsed(offset: 8));
      await tester.pump();
      await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await tester.pump();
      // Not taken by the paragraph handler: the text field writes its own plain line break
      // (a test's key events type no text, so the text stays as it was here).
      expect(c.text, 'One\n\nTwo', reason: 'Shift+Enter is left to the field');

      const base = TextStyle(fontSize: 18);
      final span = c.buildTextSpan(context: tester.element(words), style: base, withComposing: false);
      final parts = <(String, double?)>[];
      span.visitChildren((s) {
        if (s is TextSpan && s.text != null) parts.add((s.text!, s.style?.fontSize));
        return true;
      });
      expect(parts.map((p) => p.$1).join(), c.text, reason: 'the text is unchanged, only drawn');
      expect(parts, contains(('\n', 18 * ParagraphController.gapFactor)));
      expect(parts.where((p) => p.$2 != null).length, 1, reason: 'only the blank line is small');
    });
  });

  group('V1 the speech model', () {
    Future<void> launch(WidgetTester tester, ScriptedSpeech speech) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.linux;
      addTearDown(() => debugDefaultTargetPlatformOverride = null);
      tester.view.physicalSize = jan;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
        theme: AppTheme.light(pageTransitionsTheme: noPageTransitions),
        home: ViewLevel(level: DesktopView.full, child: HomeShell(client: FakeEngineClient(), speech: speech)),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('missing at launch: offered once; the download goes on while you move around', (tester) async {
      final speech = HeldDownload();
      await launch(tester, speech);
      expect(find.byKey(const Key('speech-model-offer')), findsOneWidget, reason: 'offered at launch');
      await tester.tap(find.byKey(const Key('speech-model-download')));
      await tester.pump();
      expect(speech.downloads, 1);

      // Around the app while it downloads: nothing blocks, nothing restarts it.
      for (final tab in ['nav-new-idea', 'nav-apps', 'nav-runs', 'nav-new-idea', 'nav-dashboard']) {
        await tester.tap(find.byKey(Key(tab)));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
      }
      expect(find.byKey(const Key('speech-model-offer')), findsNothing);
      expect(speech.downloads, 1, reason: 'the same download, not a new one');
      // Back on New idea, the mic still shows the same download's progress.
      await tester.tap(find.byKey(const Key('nav-new-idea')));
      await tester.pump();
      expect(tester.widget<ComposerMic>(find.byKey(NewIdeaScreen.micKey)).download, 0.3);

      speech.release.complete();
      await tester.pumpAndSettle();
      final mic = tester.widget<ComposerMic>(find.byKey(NewIdeaScreen.micKey));
      expect(mic.download, isNull);
      expect(mic.greyed, isFalse, reason: 'the model is there now');
    });

    testWidgets('there at launch: nothing is offered', (tester) async {
      await launch(tester, ScriptedSpeech());
      expect(find.byKey(const Key('speech-model-offer')), findsNothing);
    });
  });

  group('H1, H2 a running process', () {
    testWidgets("H1: its (i) card stays inside the window and says what it is doing", (tester) async {
      await pumpShell(tester, withBoard(running: [work(0)]));
      final tip = find.byKey(Key('help-${HelpTopic.dashboardRunning.name}')).first;
      await tester.tap(tip);
      await tester.pumpAndSettle();
      final card = tester.getRect(find.byKey(const Key('help-card')));
      expect(card.top, greaterThanOrEqualTo(0));
      expect(card.bottom, lessThanOrEqualTo(jan.height), reason: 'not below the window');
      expect(card.right, lessThanOrEqualTo(jan.width));
      final about = tester.widget<Padding>(find.byKey(const Key('help-about')));
      final text = (about.child! as Text).data!;
      expect(text, contains('claude is working on project-0, branch branch-0, for'));
      expect(text, contains('Last output: last line 0'));
      debugDefaultTargetPlatformOverride = null;
    });

    testWidgets('H2: its tooltip is white on navy', (tester) async {
      await pumpShell(tester, withBoard(running: [work(0)]));
      final t = tester.widget<Tooltip>(find.byWidgetPredicate((w) => w is Tooltip && w.message == 'last line 0'));
      expect((t.decoration as BoxDecoration?)?.color, AppTheme.navy);
      expect(t.textStyle?.color, Colors.white);
      debugDefaultTargetPlatformOverride = null;
    });
  });
}
