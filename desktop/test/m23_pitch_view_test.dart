// M23 Task 4 (docs/milestones/M23.criteria.md A3, A4) and H3 for the pitch viewer: Pitch
// starts a pitch and shows "Drawing the pitch…" until it is ready or failed; the viewer
// shows both pages, Present, Download (never over a file), Share (copy as a file, or the
// file manager) and Draw again; opening it marks the pitch opened once. Messages in place,
// never a SnackBar.
import 'dart:io';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_icon_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const appId = 'a-20261211-abc123';
final pdf = Uint8List.fromList('%PDF-1.7 two pages'.codeUnits);
const ready = PitchStatus(state: 'ready', commit: 'abc1234');

class FakeFiles implements PitchFiles {
  final saved = <(String, Uint8List)>[];
  int n = 0;

  @override
  String get home => '/home/someone';

  @override
  String get folder => '/home/someone/Downloads';

  @override
  Future<String> save(Uint8List bytes, String fileName) async {
    saved.add((fileName, bytes));
    n++;
    return '$folder/${n == 1 ? fileName : fileName.replaceFirst('.pdf', '-$n.pdf')}';
  }

  @override
  Future<bool> exists(String path) async => true;
}

class FakeRunner {
  FakeRunner({this.missing = const {}});
  final Set<String> missing;
  final calls = <(String, List<String>, String?)>[];

  Future<int> call(String exe, List<String> args, {String? input}) async {
    calls.add((exe, args, input));
    if (missing.contains(exe)) throw ProcessException(exe, args, 'not found', 2);
    return 0;
  }
}

FakeEngineClient withPitch(PitchStatus? pitch) {
  final fake = FakeEngineClient()
    ..pitchPdfBytes = pdf
    ..pitchPages[1] = png
    ..pitchPages[2] = png;
  if (pitch != null) fake.pitches[appId] = pitch;
  fake.appViews[appId] = appView(appId, title: 'Tea timer!', pitch: pitch);
  return fake;
}

Future<void> pumpViewer(
  WidgetTester tester,
  FakeEngineClient fake, {
  FakeFiles? files,
  FakeRunner? runner,
  Map<String, String> env = const {},
}) async {
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    home: PitchScreen(
      client: fake,
      appId: appId,
      appTitle: 'Tea timer!',
      files: files ?? FakeFiles(),
      run: (runner ?? FakeRunner()).call,
      env: env,
    ),
  ));
  await tester.pumpAndSettle();
  await settleImages(tester);
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

/// While the pitch is drawing a progress bar moves, so the page never settles.
Future<void> tapAndPump(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  for (var i = 0; i < 5; i++) {
    await tester.pump();
  }
}

String textOf(WidgetTester tester, String key) => tester.widget<Text>(find.byKey(Key(key))).data!;

void main() {
  group('A3 from the app page', () {
    Future<void> pumpApp(WidgetTester tester, FakeEngineClient fake) async {
      tester.view.physicalSize = const Size(1920, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: fake, appId: appId)));
      await tester.pumpAndSettle();
    }

    testWidgets('no pitch: Pitch starts one, "Drawing the pitch…" until ready, then the viewer',
        (tester) async {
      final fake = withPitch(null);
      await pumpApp(tester, fake);
      await tapAndPump(tester, 'pitch');
      expect(fake.pitchStarts, [appId]);
      expect(find.text('Drawing the pitch…'), findsOneWidget);
      expect(fake.pitchOpened, isEmpty);
      await tester.pump(const Duration(seconds: 3));
      await tester.pump();
      expect(find.text('Drawing the pitch…'), findsOneWidget, reason: 'still drawing');
      fake.pitches[appId] = ready;
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      await settleImages(tester);
      expect(find.byKey(const Key('pitch-page-1')), findsOneWidget);
      expect(find.byKey(const Key('pitch-page-2')), findsOneWidget);
      expect(find.text('Drawing the pitch…'), findsNothing);
      await tester.pump(const Duration(seconds: 10));
      expect(fake.pitchOpened, [appId], reason: 'once');
      expect(fake.pitchStarts, [appId], reason: 'polling never starts another');
    });

    testWidgets('a failed pitch shows its reason in place; Draw again starts a new one', (tester) async {
      final fake = withPitch(null);
      await pumpApp(tester, fake);
      await tapAndPump(tester, 'pitch');
      fake.pitches[appId] = const PitchStatus(state: 'failed', reason: 'cost cap reached');
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(textOf(tester, 'pitch-failed'), contains('cost cap reached'));
      expect(fake.pitchOpened, isEmpty);
      await tapAndPump(tester, 'pitch-draw-again');
      expect(fake.pitchStarts, [appId, appId]);
      expect(find.text('Drawing the pitch…'), findsOneWidget);
    });

    testWidgets('a ready pitch opens the viewer at once and draws nothing', (tester) async {
      final fake = withPitch(ready);
      await pumpApp(tester, fake);
      await tapKey(tester, 'pitch');
      await settleImages(tester);
      expect(find.byType(PitchScreen), findsOneWidget);
      expect(find.byKey(const Key('pitch-page-1')), findsOneWidget);
      expect(fake.pitchStarts, isEmpty);
      expect(fake.pitchOpened, [appId]);
    });
  });

  group('A3 the viewer', () {
    testWidgets('Present: one page at a time, arrows, space and clicks move, Esc leaves', (tester) async {
      await pumpViewer(tester, withPitch(ready));
      await tapKey(tester, 'pitch-present');
      expect(find.byType(PitchPresentScreen), findsOneWidget);
      expect(textOf(tester, 'present-number'), '1 / 2');
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '2 / 2');
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '2 / 2', reason: 'the last page stays');
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowLeft);
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '1 / 2');
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '2 / 2');
      await tester.tapAt(const Offset(200, 600));
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '1 / 2', reason: 'a click on the left half goes back');
      await tester.tapAt(const Offset(1700, 600));
      await tester.pumpAndSettle();
      expect(textOf(tester, 'present-number'), '2 / 2');
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(PitchPresentScreen), findsNothing);
      expect(find.byType(PitchScreen), findsOneWidget);
    });

    testWidgets('Download saves the PDF as <app>-pitch.pdf and says where', (tester) async {
      final files = FakeFiles();
      await pumpViewer(tester, withPitch(ready), files: files);
      await tapKey(tester, 'pitch-download');
      expect(files.saved.single.$1, 'tea-timer-pitch.pdf');
      expect(files.saved.single.$2, pdf);
      expect(textOf(tester, 'pitch-message'), 'Saved to /home/someone/Downloads/tea-timer-pitch.pdf.');
      await tapKey(tester, 'pitch-download');
      expect(textOf(tester, 'pitch-message'), 'Saved to /home/someone/Downloads/tea-timer-pitch-2.pdf.');
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('Share → Copy the file: wl-copy on Wayland, the file as a text/uri-list', (tester) async {
      final runner = FakeRunner();
      await pumpViewer(tester, withPitch(ready), runner: runner, env: const {'WAYLAND_DISPLAY': 'wayland-0'});
      await tapKey(tester, 'pitch-share');
      await tapKey(tester, 'pitch-share-copy');
      final call = runner.calls.single;
      expect(call.$1, 'wl-copy');
      expect(call.$2, ['--type', 'text/uri-list']);
      expect(call.$3, 'file:///home/someone/Downloads/tea-timer-pitch.pdf\r\n');
      expect(textOf(tester, 'pitch-message'), contains('clipboard'));
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('Share → Copy the file: xclip without Wayland', (tester) async {
      final runner = FakeRunner();
      await pumpViewer(tester, withPitch(ready), runner: runner);
      await tapKey(tester, 'pitch-share');
      await tapKey(tester, 'pitch-share-copy');
      expect(runner.calls.single.$1, 'xclip');
      expect(runner.calls.single.$2, ['-selection', 'clipboard', '-t', 'text/uri-list']);
    });

    testWidgets('Share → Copy the file: neither tool installed says so', (tester) async {
      final runner = FakeRunner(missing: {'wl-copy', 'xclip'});
      await pumpViewer(tester, withPitch(ready), runner: runner);
      await tapKey(tester, 'pitch-share');
      await tapKey(tester, 'pitch-share-copy');
      expect(textOf(tester, 'pitch-message'), contains('neither wl-copy nor xclip'));
      expect(textOf(tester, 'pitch-message'), contains('/home/someone/Downloads/tea-timer-pitch.pdf'));
    });

    testWidgets('Share → Show in the file manager opens the folder; the PDF is saved once', (tester) async {
      final runner = FakeRunner();
      final files = FakeFiles();
      await pumpViewer(tester, withPitch(ready), runner: runner, files: files);
      await tapKey(tester, 'pitch-share');
      await tapKey(tester, 'pitch-share-folder');
      expect(runner.calls.single.$1, 'xdg-open');
      expect(runner.calls.single.$2, ['/home/someone/Downloads']);
      await tapKey(tester, 'pitch-share');
      await tapKey(tester, 'pitch-share-copy');
      expect(files.saved, hasLength(1), reason: 'the saved file is shared again');
    });

    testWidgets('Draw again starts a new pitch; a refusal shows in place', (tester) async {
      final fake = withPitch(ready)..pitchStartError = const EngineRefused(409, 'a pitch is being drawn');
      await pumpViewer(tester, fake);
      await tapKey(tester, 'pitch-draw-again');
      expect(fake.pitchStarts, [appId]);
      expect(textOf(tester, 'pitch-message'), 'Not started: a pitch is being drawn.');
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('H3: an (i) on each button', (tester) async {
      await pumpViewer(tester, withPitch(ready));
      for (final t in [
        HelpTopic.pitchPresent,
        HelpTopic.pitchDownload,
        HelpTopic.pitchShare,
        HelpTopic.pitchDrawAgain,
      ]) {
        expect(find.byKey(Key('help-${t.name}')), findsOneWidget, reason: t.name);
      }
    });
  });

  group('the files', () {
    late Directory home;
    setUp(() => home = Directory.systemTemp.createTempSync('m23-home-'));
    tearDown(() => home.deleteSync(recursive: true));

    test('Downloads is made when missing; never over a file: -2, -3', () async {
      final files = PitchFiles(home: home.path);
      final a = await files.save(pdf, 'todo-pitch.pdf');
      final b = await files.save(pdf, 'todo-pitch.pdf');
      final c = await files.save(pdf, 'todo-pitch.pdf');
      expect(a, '${home.path}/Downloads/todo-pitch.pdf');
      expect(b, '${home.path}/Downloads/todo-pitch-2.pdf');
      expect(c, '${home.path}/Downloads/todo-pitch-3.pdf');
      expect(File(a).readAsBytesSync(), pdf);
    });

    test('the file name comes from the app title', () {
      expect(pitchFileName('Tea timer!', 'a-1'), 'tea-timer-pitch.pdf');
      expect(pitchFileName('  ', 'a-1'), 'a-1-pitch.pdf');
      expect(pitchFileName('Čaj & Kafe', 'a-1'), 'aj-kafe-pitch.pdf');
    });
  });
}
