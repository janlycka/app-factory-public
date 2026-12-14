// M23 Task 4 (docs/milestones/M23.criteria.md A1, A2, A5, A6) and H3 for the app page and
// the follow-up pages: the app page in two columns (one when narrow), the follow-up pages
// that start a feature or a fix and open the new run, Run (a web app's page in the
// browser, a phone app on the factory's emulator) and Install on your phone (M18's device
// panel). Messages in place, never a SnackBar.
import 'dart:async';
import 'dart:io';

import 'package:app_factory_desktop/engine/device_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_icon.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/help.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/spec_overview.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_icon_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const appId = 'a-20261211-abc123';
const phoneRun = 'r-20261210-def456';
const emulator = Device(id: 'factory-test', kind: 'emulator', model: '', state: 'device', factory: true);
const pixel = Device(id: 'usb-phone', kind: 'usb', model: 'Pixel 7', state: 'device');

final overview = SpecOverview.tryParse({
  'summary': 'Shows your speed in km/h and keeps a log of your trips.',
  'happy_path': ['open', 'tap', 'log'],
  'flow': {
    'nodes': [
      {'id': 'open', 'label': 'Open the app', 'kind': 'screen'},
      {'id': 'tap', 'label': 'Start tracking', 'kind': 'action'},
      {'id': 'log', 'label': 'Trip log', 'kind': 'data'},
    ],
    'edges': [
      {'from': 'open', 'to': 'tap'},
      {'from': 'tap', 'to': 'log', 'label': 'saves'},
    ],
  },
})!;

/// A delivered phone app with an icon, an overview, one item to do and four runs.
FakeEngineClient phoneApp({String state = 'delivered', AppRun? run = const AppRun.phone(phoneRun)}) {
  final fake = FakeEngineClient()..icons[phoneRun] = png;
  fake.appViews[appId] = appView(
    appId,
    title: 'Speedometer',
    state: state,
    target: 'flutter-android',
    deliveredRun: phoneRun,
    iconRun: phoneRun,
    overview: overview,
    run: run,
    outstanding: [item('resume', runId: 'r-4', appId: appId, detail: 'Speedometer')],
    runs: [
      summary('r-4', status: 'stopped', appId: appId, kind: 'fix', request: 'the speed is wrong',
          cost: 0.05, createdAt: DateTime.utc(2026, 12, 11, 9)),
      summary(phoneRun, status: 'delivered', appId: appId, kind: 'feature', request: 'a trip log',
          cost: 0.2, createdAt: DateTime.utc(2026, 12, 10, 9)),
      summary('r-2', status: 'stopped', appId: appId, idea: 'a speedometer', cost: 0.1,
          createdAt: DateTime.utc(2026, 12, 9, 9)),
      summary('r-1', status: 'delivered', appId: appId, idea: 'a speedometer', cost: 0.25,
          createdAt: DateTime.utc(2026, 12, 8, 9)),
    ],
  );
  for (final id in ['r-1', 'r-2', phoneRun, 'r-4']) {
    fake.views[id] = RunView(summary: summary(id, status: 'delivered', appId: appId), stages: const []);
  }
  return fake;
}

FakeEngineClient webApp({String path = '/home/x/apps/todo/index.html'}) {
  final fake = FakeEngineClient();
  fake.appViews[appId] = appView(appId, target: 'web-small', deliveredRun: 'r-first', run: AppRun.web(path));
  return fake;
}

Future<void> pumpPage(
  WidgetTester tester,
  FakeEngineClient fake, {
  Size size = const Size(1920, 1200),
  Future<String?> Function(String path)? openWeb,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: fake, appId: appId, openWeb: openWeb)));
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Finder inside(String key, Finder f) => find.descendant(of: find.byKey(Key(key)), matching: f);

String textsIn(WidgetTester tester, Finder f) => tester
    .widgetList<Text>(find.descendant(of: f, matching: find.byType(Text), matchRoot: true))
    .map((t) => t.data)
    .join(' ');

void main() {
  setUp(resetSeq);

  group('A1 the app page', () {
    // M57 P1-P3 (was: two columns, the app left, To do and Runs right): the glass pane
    // holds the state, To do and every button; the white sheet the app (Details) or its
    // runs (Runs).
    testWidgets('the pane holds the actions; the sheet the app, then its runs', (tester) async {
      await pumpPage(tester, phoneApp());
      await settleImages(tester);
      const left = 'app-pane', right = 'app-sheet';
      expect(find.byKey(const Key(left)), findsOneWidget);
      expect(find.byKey(const Key(right)), findsOneWidget);

      expect(inside(right, find.byKey(const Key('app-icon-image'))), findsOneWidget);
      expect(tester.getSize(find.byKey(const Key('app-icon-image'))), const Size(96, 96));
      expect(inside(right, find.text('Speedometer')), findsOneWidget);
      expect(textsIn(tester, find.byKey(const Key('app-state'))), contains('Delivered'));
      expect(inside(right, find.text(overview.summary)), findsOneWidget);
      expect(inside(right, find.byType(HappyPathStrip)), findsOneWidget);
      expect(textsIn(tester, find.byKey(const Key('app-target'))), contains('Phone app'));
      expect(textsIn(tester, find.byKey(const Key('app-delivered-at'))), contains('10.12.26'));
      expect(textsIn(tester, find.byKey(const Key('app-total-cost'))), contains(r'$0.60'));
      expect(textsIn(tester, find.byKey(const Key('app-head'))), contains('0123456'));
      for (final b in ['feature', 'fix', 'pitch', 'run', 'install-phone']) {
        expect(inside(left, find.byKey(Key(b))), findsOneWidget, reason: b);
      }
      expect(inside(left, find.text('Add a feature')), findsOneWidget);
      expect(inside(left, find.text('Report a bug')), findsOneWidget);
      // Run and Install at the end of the pane, below the other buttons.
      final pitchY = tester.getTopLeft(find.byKey(const Key('pitch'))).dy;
      expect(tester.getTopLeft(find.byKey(const Key('run'))).dy, greaterThan(pitchY));
      expect(inside('run', find.byIcon(Icons.play_arrow)), findsOneWidget);

      expect(inside(left, find.text('To do')), findsOneWidget);
      expect(inside(left, find.byKey(const Key('app-todo-resume:r-4'))), findsOneWidget);
      await tapKey(tester, 'show-runs');
      final tops = [
        for (final id in ['r-4', phoneRun, 'r-2', 'r-1'])
          tester.getTopLeft(inside(right, find.byKey(Key('app-run-$id')))).dy,
      ];
      expect(tops, orderedEquals([...tops]..sort()), reason: 'newest first');
    });

    // M57 P1 (was: one column when narrow): a narrow window keeps the pane beside the sheet.
    testWidgets('a narrow window: the pane beside the sheet, nothing overflows', (tester) async {
      await pumpPage(tester, phoneApp(), size: const Size(900, 1200));
      final pane = tester.getRect(find.byKey(const Key('app-pane')));
      expect(tester.getRect(find.byKey(const Key('app-sheet'))).left, pane.right);
      await tapKey(tester, 'show-runs');
      expect(inside('app-sheet', find.byKey(const Key('app-run-r-2'))), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a To do item opens its page in one click', (tester) async {
      final fake = phoneApp();
      await pumpPage(tester, fake);
      await tapKey(tester, 'app-todo-resume:r-4');
      expect(fake.resumed, ['r-4']);
      expect(find.byType(RunViewScreen), findsOneWidget);
    });

    testWidgets('a run opens the run', (tester) async {
      await pumpPage(tester, phoneApp());
      await tapKey(tester, 'show-runs'); // M57 P3: the runs are the Runs view
      await tapKey(tester, 'app-run-r-2');
      expect(find.byType(RunViewScreen), findsOneWidget);
    });

    testWidgets('an app not delivered: no Pitch, no Run, no Install; the buttons disabled', (tester) async {
      await pumpPage(tester, phoneApp(state: 'building', run: null));
      expect(find.byKey(const Key('pitch')), findsNothing);
      expect(find.byKey(const Key('run')), findsNothing);
      expect(tester.widget<ButtonStyleButton>(find.byKey(const Key('feature'))).onPressed, isNull);
      expect(tester.widget<ButtonStyleButton>(find.byKey(const Key('fix'))).onPressed, isNull);
    });

    testWidgets('H3: an (i) on each section and button', (tester) async {
      await pumpPage(tester, phoneApp());
      for (final topic in [
        HelpTopic.appOverview,
        HelpTopic.appFacts,
        HelpTopic.appFollowUp,
        HelpTopic.addFeature,
        HelpTopic.reportBug,
        HelpTopic.pitch,
        HelpTopic.runApp,
        HelpTopic.installOnPhone,
        HelpTopic.appTodo,
        HelpTopic.appRuns,
      ]) {
        expect(find.byKey(Key('help-${topic.name}')), findsOneWidget, reason: topic.name);
      }
    });
  });

  group('A2 follow-up pages', () {
    for (final (kind, button, title) in [
      ('feature', 'feature', 'Add a feature to Speedometer'),
      ('fix', 'fix', 'Report a bug in Speedometer'),
    ]) {
      testWidgets('$button opens "$title"; Send starts a $kind and opens the new run', (tester) async {
        final fake = phoneApp();
        await pumpPage(tester, fake);
        await tapKey(tester, button);
        expect(find.byType(FollowUpPage), findsOneWidget);
        expect(find.text(title), findsOneWidget);
        expect(tester.widget<ButtonStyleButton>(find.byKey(const Key('send'))).onPressed, isNull,
            reason: 'nothing to send yet');
        await tester.enterText(find.byKey(const Key('follow-up-text')), 'show the speed in mph');
        await tester.pump();
        await tapKey(tester, 'send');
        expect(fake.followUps.single.kind, kind);
        expect(fake.followUps.single.request, 'show the speed in mph');
        expect(fake.followUps.single.appId, appId);
        expect(find.byType(RunViewScreen), findsOneWidget);
        await tester.pageBack();
        await tester.pumpAndSettle();
        expect(find.byType(FollowUpPage), findsNothing, reason: 'the run replaced the page');
        expect(find.byType(AppViewScreen), findsOneWidget);
      });
    }

    testWidgets('Cancel goes back and starts nothing', (tester) async {
      final fake = phoneApp();
      await pumpPage(tester, fake);
      await tapKey(tester, 'feature');
      await tester.enterText(find.byKey(const Key('follow-up-text')), 'x');
      await tapKey(tester, 'cancel');
      expect(find.byType(FollowUpPage), findsNothing);
      expect(fake.followUps, isEmpty);
    });

    testWidgets("a refusal shows the engine's reason in place and keeps the text", (tester) async {
      final fake = phoneApp()..followUpError = const EngineRefused(409, 'app is busy');
      await pumpPage(tester, fake);
      await tapKey(tester, 'fix');
      await tester.enterText(find.byKey(const Key('follow-up-text')), 'the speed is wrong');
      await tester.pump();
      await tapKey(tester, 'send');
      expect(textsIn(tester, find.byKey(const Key('app-message'))), 'Not started: app is busy.');
      expect(find.byType(FollowUpPage), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
      expect(tester.widget<TextField>(find.byKey(const Key('follow-up-text'))).controller!.text,
          'the speed is wrong');
    });

    testWidgets('H3: an (i) on the page', (tester) async {
      await pumpPage(tester, phoneApp());
      await tapKey(tester, 'feature');
      expect(find.byKey(const Key('help-addFeature')), findsOneWidget);
    });
  });

  group('A5 Run', () {
    testWidgets('a web app: nothing runs until Run; Run opens the delivered page', (tester) async {
      final opened = <String>[];
      await pumpPage(tester, webApp(), openWeb: (path) async {
        opened.add(path);
        return null;
      });
      expect(opened, isEmpty);
      expect(find.byKey(const Key('install-phone')), findsNothing, reason: 'not a phone app');
      await tapKey(tester, 'run');
      expect(opened, ['/home/x/apps/todo/index.html']);
      expect(find.byKey(const Key('run-message')), findsNothing);
    });

    testWidgets('a web app: a refusal shows in place', (tester) async {
      await pumpPage(tester, webApp(), openWeb: (path) async => 'Could not open $path.');
      await tapKey(tester, 'run');
      expect(textsIn(tester, find.byKey(const Key('run-message'))), contains('Could not open'));
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('a phone app installs on the factory emulator, with progress, then says so', (tester) async {
      final fake = phoneApp()
        ..devicesValue = const DeviceList(devices: [pixel, emulator], adb: true)
        ..installGate = Completer<void>();
      await pumpPage(tester, fake);
      expect(fake.installCalls, isEmpty);
      await tester.tap(find.byKey(const Key('run')));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const Key('run-progress')), findsOneWidget);
      // Jan, 12 December: Run replaces whatever is on the factory's own emulator, without
      // asking (it holds no data of his).
      expect(fake.installCalls, [(phoneRun, 'factory-test', true)]);
      fake.installGate!.complete();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('run-progress')), findsNothing);
      expect(textsIn(tester, find.byKey(const Key('run-message'))),
          'Installed on the App Factory emulator. The app is starting.');
    });

    testWidgets('a phone app with no emulator listed says so and points to Install on your phone',
        (tester) async {
      final fake = phoneApp()..devicesValue = const DeviceList(devices: [pixel], adb: true);
      await pumpPage(tester, fake);
      await tapKey(tester, 'run');
      expect(fake.installCalls, isEmpty);
      expect(textsIn(tester, find.byKey(const Key('run-message'))), contains('Install on your phone'));
    });

    testWidgets("a refused install shows the engine's reason in place", (tester) async {
      final fake = phoneApp()
        ..devicesValue = const DeviceList(devices: [emulator], adb: false)
        ..installResults = [const InstallResult(status: 'failed', reason: 'the emulator did not start')];
      await pumpPage(tester, fake);
      await tapKey(tester, 'run');
      expect(textsIn(tester, find.byKey(const Key('run-message'))), contains('the emulator did not start'));
      expect(find.byType(SnackBar), findsNothing);
    });

    group('the delivered page is checked before it opens', () {
      late Directory dir;
      setUp(() => dir = Directory.systemTemp.createTempSync('m23-run-'));
      tearDown(() => dir.deleteSync(recursive: true));

      test('a real index.html opens', () async {
        final page = File('${dir.path}/app/index.html')..createSync(recursive: true);
        final calls = <List<String>>[];
        final r = await openDeliveredPage(page.path, run: (exe, args) async {
          calls.add([exe, ...args]);
          return ProcessResult(0, 0, '', '');
        });
        expect(r, isNull);
        expect(calls.single.first, 'xdg-open');
        expect(calls.single.last, page.resolveSymbolicLinksSync());
      });

      test('a link out of its folder, or a missing file, is refused', () async {
        final outside = File('${dir.path}/secret.html')..createSync();
        Directory('${dir.path}/app').createSync();
        final link = Link('${dir.path}/app/index.html')..createSync(outside.path);
        final calls = <String>[];
        Future<ProcessResult> run(String exe, List<String> args) async {
          calls.add(exe);
          return ProcessResult(0, 0, '', '');
        }

        expect(await openDeliveredPage(link.path, run: run), contains('outside'));
        expect(await openDeliveredPage('${dir.path}/none/index.html', run: run), contains('not there'));
        expect(calls, isEmpty);
      });
    });
  });

  group('A6 Install on your phone', () {
    testWidgets("opens M18's device panel for the delivered run; nothing installs unasked", (tester) async {
      final fake = phoneApp()..devicesValue = const DeviceList(devices: [pixel, emulator], adb: true);
      await pumpPage(tester, fake);
      expect(find.byType(TryOnDevice), findsNothing);
      await tapKey(tester, 'install-phone');
      expect(tester.widget<TryOnDevice>(find.byType(TryOnDevice)).runId, phoneRun);
      expect(find.byKey(const Key('install-usb-phone')), findsOneWidget);
      expect(fake.installCalls, isEmpty);
      await tapKey(tester, 'install-usb-phone');
      expect(fake.installCalls, [(phoneRun, 'usb-phone', false)]);
    });

    testWidgets('the icon is the app page one, 96 px', (tester) async {
      await pumpPage(tester, phoneApp());
      await settleImages(tester);
      expect(find.byType(AppIcon), findsOneWidget);
    });
  });
}
