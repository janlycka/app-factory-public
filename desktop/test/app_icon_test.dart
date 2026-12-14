// I9 (ADR-021 section 4, M18 task 4): on a phone app's result approval the app's icon
// sits at 96 px in the title's leading slot, with the model that drew it and its cost;
// "Draw a new icon" opens the image-model picker and asks the engine for a new one.
// Settings shows the image model with the server's list. Also the HTTP client's icon
// routes. No network: the fake engine and the fake transport.
import 'dart:async';
import 'dart:convert';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/icon_models.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_icon.dart';
import 'package:app_factory_desktop/ui/approve_result.dart' show shotSheetKey;
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

/// A 1x1 PNG.
final png = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==');
const gpt = 'openai/gpt-image-2';
const grok = 'x-ai/grok-imagine-image';

const models = IconModels(
  models: [ImageModel(grok, jpeg: true), ImageModel(gpt)],
  model: gpt,
  defaultModel: gpt,
);

Future<FakeEngineClient> openResult(
  WidgetTester tester, {
  String target = 'flutter-android',
  Map<String, dynamic>? icon,
}) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(views: {
    'r1': RunView(
      summary: summary('r1', status: 'waiting', stage: 'approve_result'),
      stages: const [],
      waitingFor: 'result',
      pending: {
        'kind': 'result',
        'findings': [],
        'assumptions': [],
        'target': target,
        'icon': ?icon,
      },
    ),
  });
  fake.icons['r1'] = png;
  fake.iconModelsValue = models;
  await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('answer')));
  await tester.pumpAndSettle();
  await settleImages(tester);
  return fake;
}

/// Lets the image decoder run (it works outside the test's fake time).
Future<void> settleImages(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
    await tester.pump();
  }
  await tester.pumpAndSettle();
}

const drawn = {
  'drawn': true,
  'model': gpt,
  'cost_usd': 0.04,
  'cost_status': 'reported',
  'line': null,
  'sha256': 'ab',
};

void main() {
  testWidgets('I9: the icon at 96 px in the title, with its model and cost', (tester) async {
    final fake = await openResult(tester, icon: drawn);
    final appBar = find.byKey(const Key('page-header')); // M37 S1: the title is in the page's header
    // M27 R1: the icon editor moved from the ribbon to the left sheet.
    final icon = find.byKey(const Key('app-icon'));
    expect(find.descendant(of: find.byKey(shotSheetKey), matching: icon), findsOneWidget);
    final image = find.byKey(const Key('app-icon-image'));
    expect(image, findsOneWidget);
    expect(tester.getSize(image), const Size(96, 96));
    expect(fake.iconCalls, ['r1']);
    expect(find.text('Drawn by $gpt · \$0.04'), findsOneWidget);
    // the title is still there beside it
    expect(find.descendant(of: appBar, matching: find.text('Approve the result')), findsOneWidget);
  });

  testWidgets('I9: a local model costs nothing, an unknown cost says what it counts',
      (tester) async {
    expect(costWords(0, 'local'), r'$0 (local)');
    expect(costWords(null, 'unknown'), r'cost unknown (counted as $0.50)');
    expect(costWords(0.004, 'reported'), r'$0.0040');
  });

  testWidgets('I9: no icon shows the engine\'s line, and no picture is asked for',
      (tester) async {
    const line = "Your model server offers no image model; the app keeps Flutter's icon.";
    final fake = await openResult(tester, icon: {'drawn': false, 'line': line});
    expect(find.text(line), findsOneWidget);
    expect(find.byKey(const Key('app-icon-empty')), findsOneWidget);
    expect(fake.iconCalls, isEmpty);
  });

  testWidgets('I9: a web app has no icon in its title', (tester) async {
    await openResult(tester, target: 'web-small', icon: drawn);
    expect(find.byType(AppIcon), findsNothing);
  });

  testWidgets('I9: Draw a new icon opens the picker and asks for the model picked',
      (tester) async {
    final fake = await openResult(tester, icon: drawn);
    fake.redrawResult = const IconInfo(
        drawn: true, model: grok, costUsd: 0.07, costStatus: 'reported', sha256: 'cd');
    await tester.tap(find.byKey(const Key('draw-new-icon')));
    await tester.pumpAndSettle();
    expect(find.byType(ImageModelPicker), findsOneWidget);
    // the server's list, the default marked, the JPEG note beside the one that sent one
    expect(find.textContaining('$gpt (default)'), findsOneWidget);
    expect(find.textContaining('sent a JPEG before'), findsOneWidget);
    await tester.tap(find.byKey(const Key('image-model-$grok')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('picker-draw')));
    await tester.pumpAndSettle();
    await settleImages(tester);
    expect(fake.redrawCalls, [('r1', grok)]);
    expect(find.text('Drawn by $grok · \$0.07'), findsOneWidget);
    expect(fake.iconCalls, ['r1', 'r1']); // the new picture fetched
  });

  testWidgets('I9: while it draws a line says so; Cancel asks for nothing', (tester) async {
    final fake = await openResult(tester, icon: drawn);
    await tester.tap(find.byKey(const Key('draw-new-icon')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('picker-cancel')));
    await tester.pumpAndSettle();
    expect(fake.redrawCalls, isEmpty);
    fake.redrawGate = Completer<void>();
    await tester.tap(find.byKey(const Key('draw-new-icon')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('picker-draw')));
    await tester.pump();
    expect(find.text(drawingWords), findsOneWidget);
    fake.redrawGate!.complete();
    await tester.pumpAndSettle();
    expect(find.text(drawingWords), findsNothing);
  });

  testWidgets('I9: a refusal shows the engine\'s reason in place', (tester) async {
    final fake = await openResult(tester, icon: drawn);
    fake.redrawError = const EngineRefused(409, 'cap:cost');
    await tester.tap(find.byKey(const Key('draw-new-icon')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('picker-draw')));
    await tester.pumpAndSettle();
    expect(find.text('cap:cost'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
  });

  testWidgets('I9 fix 5: a new icon from the parent replaces the shown one', (tester) async {
    final fake = FakeEngineClient()..icons['r1'] = png;
    Widget at(IconInfo info) =>
        MaterialApp(home: Scaffold(body: AppIcon(client: fake, runId: 'r1', info: info)));
    await tester.pumpWidget(at(const IconInfo(
        drawn: true, model: gpt, costUsd: 0.04, costStatus: 'reported', sha256: 'ab')));
    await settleImages(tester);
    expect(find.text('Drawn by $gpt · \$0.04'), findsOneWidget);
    await tester.pumpWidget(at(const IconInfo(
        drawn: true, model: grok, costUsd: 0.07, costStatus: 'reported', sha256: 'cd')));
    await settleImages(tester);
    expect(find.text('Drawn by $grok · \$0.07'), findsOneWidget);
    expect(fake.iconCalls, ['r1', 'r1']); // the new picture fetched
    // the same icon again asks for nothing
    await tester.pumpWidget(at(const IconInfo(
        drawn: true, model: grok, costUsd: 0.07, costStatus: 'reported', sha256: 'cd')));
    await settleImages(tester);
    expect(fake.iconCalls, ['r1', 'r1']);
  });

  group('Settings', () {
    Future<FakeEngineClient> openSettings(WidgetTester tester, IconModels? value) async {
      tester.view.physicalSize = const Size(1400, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final fake = FakeEngineClient(mode: 'live')..iconModelsValue = value;
      await tester.pumpWidget(MaterialApp(home: SettingsScreen(client: fake, openAtModel: true)));
      await tester.pumpAndSettle();
      return fake;
    }

    testWidgets('I9: the image model with the server\'s list, saved at once', (tester) async {
      final fake = await openSettings(tester, models);
      final section = find.byKey(const Key('image-model'));
      expect(section, findsOneWidget);
      // beside the builder and light models
      expect(tester.getTopLeft(section).dy,
          greaterThan(tester.getTopLeft(find.byKey(const Key('light-model'))).dy));
      expect(find.textContaining('$gpt (default)'), findsOneWidget);
      await tester.tap(find.byKey(const Key('image-model-choice')));
      await tester.pumpAndSettle();
      await tester.tap(find.textContaining(grok).last);
      await tester.pumpAndSettle();
      expect(fake.putIconModelCalls, [grok]);
      expect(find.byKey(const Key('image-model-message')), findsOneWidget);
      // the default again is stored as "the default" (empty)
      await tester.tap(find.byKey(const Key('image-model-choice')));
      await tester.pumpAndSettle();
      await tester.tap(find.textContaining('$gpt (default)').last);
      await tester.pumpAndSettle();
      expect(fake.putIconModelCalls, [grok, '']);
    });

    testWidgets('I9: no image model shows the engine\'s line', (tester) async {
      await openSettings(
          tester,
          const IconModels(
              models: [], answered: false, line: 'Your model server offers no image model; '
                  "the app keeps Flutter's icon."));
      expect(find.byKey(const Key('image-model-none')), findsOneWidget);
    });

    testWidgets('I9: an engine without the route shows nothing', (tester) async {
      await openSettings(tester, null);
      expect(find.byKey(const Key('image-model')), findsNothing);
    });
  });

  group('the HTTP client', () {
    TransportResponse answer(SentRequest req) {
      final path = req.url.path;
      if (req.method == 'GET' && path == '/runs/r1/icon') {
        return TransportResponse(200, Stream.value(png));
      }
      if (req.method == 'GET' && path == '/settings/icon-models') {
        return jsonResponse({
          'models': [
            {'id': gpt, 'jpeg': false},
          ],
          'model': gpt,
          'default': gpt,
          'source': 'default',
          'answered': true,
          'line': null,
        });
      }
      if (req.method == 'PUT' && path == '/settings/icon-model') {
        return jsonResponse({'models': [], 'model': null, 'answered': true});
      }
      if (req.method == 'POST' && path == '/runs/r1/icon') return jsonResponse(drawn);
      return jsonResponse({'detail': 'Not Found'}, status: 404);
    }

    test('I9: icon, icon models, the choice and a new icon go to their routes', () async {
      final t = FakeTransport((req, _) => answer(req));
      final c = HttpEngineClient(Uri.parse('http://127.0.0.1:8765'), 'tok', transport: t);
      expect(await c.icon('r1'), png);
      final m = (await c.iconModels())!;
      expect(m.models.single.id, gpt);
      expect(m.model, gpt);
      await c.putIconModel(grok);
      final info = await c.redrawIcon('r1', model: grok);
      expect(info.model, gpt);
      final put = t.sent.firstWhere((r) => r.method == 'PUT');
      expect(jsonDecode(put.body!), {'model': grok});
      final post = t.sent.firstWhere((r) => r.method == 'POST');
      expect(jsonDecode(post.body!), {'model': grok});
      expect(post.headers['authorization'], 'Bearer tok');
    });

    test('I9: a 404 is no icon and no route; bytes that are not a PNG are no icon',
        () async {
      final t = FakeTransport((req, _) => req.url.path == '/runs/r2/icon'
          ? TransportResponse(200, Stream.value(utf8.encode('not a png')))
          : jsonResponse({'detail': 'Not Found'}, status: 404));
      final c = HttpEngineClient(Uri.parse('http://127.0.0.1:8765'), 'tok', transport: t);
      expect(await c.icon('r1'), isNull);
      expect(await c.icon('r2'), isNull);
      expect(await c.iconModels(), isNull);
    });
  });
}
