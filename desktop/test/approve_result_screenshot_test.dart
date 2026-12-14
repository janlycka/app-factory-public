// M16 D2 (ADR-019 section 12): the result approval fetches the latest checks' screenshot
// from `GET /runs/{id}/screenshot?round=<n>` and shows it: a web run's as it is, a phone
// run's tall in a phone frame captioned "First screen on the Android emulator". A phone
// run's checks show with their seconds; "Criteria tests written by App Factory before the
// build" shows, with "restored N times" only when N > 0; the `feedback` lines are behind
// the Details door. No screenshot means no image and no error. Also the HTTP client's
// `screenshot`: the route, the token, 404 and non-PNG bytes as null.
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

/// A 1x1 PNG (the scripted Flutter kit's screenshot).
final png = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==');

const runId = 'r-20261207-abc123';

Map<String, dynamic> item(String name, bool passed, {String detail = '', double? seconds}) => {
      'name': name,
      'passed': passed,
      'detail': detail,
      'seconds': ?seconds,
    };

ResultPending webResult({String? screenshot = 'artifacts/r/screenshot-r1.png', int? round = 1}) =>
    ResultPending.fromJson({
      'kind': 'result',
      'build': {'summary': 'Built the page.'},
      'checks': {
        'round': ?round,
        'passed': true,
        'items': [item('index-exists', true), item('page-opens', true)],
        'screenshot': screenshot,
      },
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });

ResultPending phoneResult({
  String? screenshot = 'artifacts/r/screenshot-r2.png',
  Object? buildRestored,
  Object? checksRestored,
  List<String> feedback = const [
    'lib/main.dart:12 unused_import Unused import.',
    'c02: Expected: exactly one matching candidate',
  ],
  bool emulatorPassed = false,
  String? target,
}) =>
    ResultPending.fromJson({
      'kind': 'result',
      'target': ?target,
      'build': {'summary': 'Built the app.', 'protected_restored': ?buildRestored},
      'checks': {
        'round': 2,
        'passed': false,
        'items': [
          item('pub-get', true, seconds: 1.0),
          item('flutter-analyze', true, detail: '', seconds: 8.1),
          item('criterion:c01', true, seconds: 0.0),
          item('flutter-test', true, seconds: 6.2),
          item('flutter-build-debug', true, seconds: 21.4),
          item('emulator-run', emulatorPassed, detail: 'crashed', seconds: 42.0),
        ],
        'feedback': feedback,
        'screenshot': screenshot,
        'review_image': screenshot,
        'protected_restored': ?checksRestored,
      },
      'criteria': [
        {'id': 'c01', 'says': 'Adding a set shows it', 'steps': <Object>[], 'expect': <Object>[]},
      ],
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.0, 'unknown_calls': 0},
    });

Future<FakeEngineClient> pumpResult(WidgetTester tester, ResultPending r,
    {Uint8List? shot, int round = 1, Exception? error}) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  if (shot != null) fake.screenshots['$runId/$round'] = shot;
  fake.screenshotError = error;
  await tester.pumpWidget(MaterialApp(
    home: ApproveResultScreen(client: fake, runId: runId, result: r),
  ));
  await tester.pumpAndSettle();
  return fake;
}

/// Lets the image decoder run (it works outside the test's fake time) until the
/// screenshot has a frame or an error (review F8: the frame shows only after decoding).
Future<void> settleImages(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
    await tester.pump();
  }
  await tester.pumpAndSettle();
}

Future<void> openDetails(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(const Key('result-details')));
  await tester.tap(find.text('Details'));
  await tester.pumpAndSettle();
}

void main() {
  group('the screenshot', () {
    testWidgets('a web run: fetched for the latest round and shown as it is', (tester) async {
      final fake = await pumpResult(tester, webResult(), shot: png, round: 1);
      await settleImages(tester);
      expect(fake.screenshotCalls, [(runId, 1)]);
      expect(find.byKey(const Key('result-screenshot')), findsOneWidget);
      expect(find.byKey(const Key('web-frame')), findsOneWidget);
      final image = tester.widget<Image>(find.byKey(const Key('result-screenshot')));
      expect((image.image as MemoryImage).bytes, png);
      expect(find.byKey(const Key('phone-frame')), findsNothing);
      expect(find.text('First screen on the Android emulator'), findsNothing);
      expect(find.textContaining('Criteria tests written'), findsNothing);
    });

    testWidgets('a phone run: tall, in a phone frame, with its caption', (tester) async {
      final fake = await pumpResult(tester, phoneResult(), shot: png, round: 2);
      await settleImages(tester);
      expect(fake.screenshotCalls, [(runId, 2)]);
      final frame = find.byKey(const Key('phone-frame'));
      expect(frame, findsOneWidget);
      // The picture is drawn inside the frame; the frame is the image's frame builder's.
      expect(find.descendant(of: frame, matching: find.byType(RawImage)), findsOneWidget);
      expect(
          find.descendant(of: find.byKey(const Key('result-screenshot')), matching: frame),
          findsOneWidget);
      final size = tester.getSize(frame);
      expect(size.height, greaterThan(size.width * 1.6));
      expect(find.text('First screen on the Android emulator'), findsOneWidget);
      final caption = tester.getTopLeft(find.text('First screen on the Android emulator')).dy;
      expect(caption, greaterThan(tester.getTopLeft(frame).dy));
    });

    testWidgets('the target from the engine makes it a phone run too', (tester) async {
      final r = ResultPending.fromJson({
        'kind': 'result',
        'target': flutterTarget,
        'checks': {'round': 0, 'passed': true, 'items': <Object>[], 'screenshot': 'a/b.png'},
        'cost': {'known_usd': 0.0, 'unknown_calls': 0},
      });
      expect(r.isPhone, isTrue);
      await pumpResult(tester, r, shot: png, round: 0);
      await settleImages(tester);
      expect(find.byKey(const Key('phone-frame')), findsOneWidget);
    });

    testWidgets('no screenshot in the checks: no request, no image, no error', (tester) async {
      final fake = await pumpResult(tester, phoneResult(screenshot: null), shot: png, round: 2);
      expect(fake.screenshotCalls, isEmpty);
      expect(find.byKey(const Key('result-screenshot')), findsNothing);
      expect(find.byKey(const Key('phone-frame')), findsNothing);
      expect(find.byKey(const Key('message')), findsNothing);
      expect(find.text('First screen on the Android emulator'), findsNothing);
    });

    testWidgets('no round from an older engine: no request', (tester) async {
      final fake = await pumpResult(tester, webResult(round: null), shot: png);
      expect(fake.screenshotCalls, isEmpty);
      expect(find.byKey(const Key('result-screenshot')), findsNothing);
    });

    testWidgets('the route has none (404): no image, no error', (tester) async {
      final fake = await pumpResult(tester, webResult());
      expect(fake.screenshotCalls, [(runId, 1)]);
      expect(find.byKey(const Key('result-screenshot')), findsNothing);
      expect(find.byKey(const Key('message')), findsNothing);
      expect(find.textContaining('rror'), findsNothing);
    });

    testWidgets('the fetch fails: no image, no error', (tester) async {
      await pumpResult(tester, phoneResult(),
          round: 2, error: const EngineRefused(500, 'HTTP 500'));
      expect(find.byKey(const Key('result-screenshot')), findsNothing);
      expect(find.byKey(const Key('phone-frame')), findsNothing);
      expect(find.byKey(const Key('message')), findsNothing);
      expect(find.textContaining('500'), findsNothing);
    });
  });

  group('a phone run', () {
    testWidgets('its checks show with their seconds', (tester) async {
      await pumpResult(tester, phoneResult());
      // a failing item on the screen, with its seconds
      expect(find.text('✗ emulator-run: crashed (42.0 s)'), findsOneWidget);
      expect(find.text('✓ flutter-build-debug (21.4 s)'), findsNothing); // behind Details
      await openDetails(tester);
      expect(find.text('✓ pub-get (1.0 s)'), findsOneWidget);
      expect(find.text('✓ flutter-analyze (8.1 s)'), findsOneWidget);
      expect(find.text('✓ flutter-test (6.2 s)'), findsOneWidget);
      expect(find.text('✓ flutter-build-debug (21.4 s)'), findsOneWidget);
    });

    testWidgets('the criteria tests line, without "restored" when nothing was restored',
        (tester) async {
      await pumpResult(tester, phoneResult());
      expect(find.text('Criteria tests written by App Factory before the build'), findsOneWidget);
      expect(find.textContaining('restored'), findsNothing);
    });

    testWidgets('"restored N times" when N > 0', (tester) async {
      await pumpResult(tester, phoneResult(buildRestored: 1));
      expect(
          find.text('Criteria tests written by App Factory before the build, restored 1 time'),
          findsOneWidget);
    });

    testWidgets('a build restore and a checks restore count twice', (tester) async {
      await pumpResult(tester,
          phoneResult(buildRestored: ['test/factory_criteria_test.dart'], checksRestored: ['pubspec.yaml']));
      expect(
          find.text('Criteria tests written by App Factory before the build, restored 2 times'),
          findsOneWidget);
    });

    testWidgets("the engine's run-wide count wins when it is sent", (tester) async {
      final r = ResultPending.fromJson({
        'kind': 'result',
        'target': flutterTarget,
        'protected_changes': 3,
        'checks': {'round': 0, 'passed': true, 'items': <Object>[]},
        'cost': {'known_usd': 0.0, 'unknown_calls': 0},
      });
      expect(r.testsRestored, 3);
    });

    testWidgets('the feedback lines are behind the Details door', (tester) async {
      await pumpResult(tester, phoneResult());
      expect(find.text('lib/main.dart:12 unused_import Unused import.'), findsNothing);
      await openDetails(tester);
      expect(find.text('lib/main.dart:12 unused_import Unused import.'), findsOneWidget);
      expect(find.text('c02: Expected: exactly one matching candidate'), findsOneWidget);
    });
  });

  group('the HTTP client', () {
    HttpEngineClient client(FakeTransport t) =>
        HttpEngineClient(Uri.parse('http://127.0.0.1:9999'), 'tok', transport: t);

    test('asks the route with the round and the token, and returns the PNG bytes', () async {
      final t = FakeTransport((_, _) => TransportResponse(200, Stream.value(png)));
      final bytes = await client(t).screenshot(runId, 3);
      expect(bytes, png);
      final sent = t.sent.single;
      expect(sent.method, 'GET');
      expect(sent.url.path, '/runs/$runId/screenshot');
      expect(sent.url.queryParameters, {'round': '3'});
      expect(sent.headers['authorization'], 'Bearer tok');
    });

    test('a 404 (no file, or an engine without the route) is null', () async {
      for (final body in [
        {'detail': {'error': 'screenshot not found'}},
        {'detail': 'Not Found'},
      ]) {
        final t = FakeTransport((_, _) => jsonResponse(body, status: 404));
        expect(await client(t).screenshot(runId, 0), isNull);
      }
    });

    test('bytes that are not a PNG are null', () async {
      final t = FakeTransport(
          (_, _) => TransportResponse(200, Stream.value(utf8.encode('<html>not a png</html>'))));
      expect(await client(t).screenshot(runId, 0), isNull);
    });

    test('more than 10 MB is null', () async {
      final big = Uint8List(screenshotMaxBytes + 1)..setAll(0, png);
      final t = FakeTransport((_, _) => TransportResponse(200, Stream.value(big)));
      expect(await client(t).screenshot(runId, 0), isNull);
    });

    test('another error is thrown, as for every route', () async {
      final t = FakeTransport((_, _) => jsonResponse({'detail': 'x'}, status: 500));
      expect(client(t).screenshot(runId, 0), throwsA(isA<EngineRefused>()));
      final t401 = FakeTransport((_, _) => jsonResponse({}, status: 401));
      expect(client(t401).screenshot(runId, 0), throwsA(isA<EngineAuthError>()));
    });

    test('a stalled body ends at the request timeout', () async {
      final never = StreamController<List<int>>();
      addTearDown(never.close);
      final t = FakeTransport((_, _) => TransportResponse(200, never.stream));
      final c = HttpEngineClient(Uri.parse('http://127.0.0.1:9999'), 'tok',
          transport: t, requestTimeout: const Duration(milliseconds: 50));
      expect(c.screenshot(runId, 0), throwsA(isA<TimeoutException>()));
    });
  });
}
