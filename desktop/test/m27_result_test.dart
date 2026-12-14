// M27 R1 (docs/milestones/M27.criteria.md): on the result approval the icon editor (the
// app icon, Redraw, the image model) sits in the left pane, in the screenshot's sheet above
// the screenshot; the left pane shows even without a screenshot; the ribbon no longer
// holds it. Narrow: the icon editor first, then the screenshot, the document, the actions.
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_screenshot_test.dart' show png, settleImages;
import 'fake_engine_client.dart';

const runId = 'r-20261211-icon01';

Map<String, dynamic> phonePending({bool screenshot = true}) => {
      'kind': 'result',
      'target': 'flutter-android',
      'build': {'summary': 'Built the app.'},
      'checks': {
        'round': 2,
        'passed': true,
        'items': [
          {'name': 'flutter-analyze', 'passed': true, 'detail': ''},
          {'name': 'emulator-run', 'passed': true, 'detail': ''},
        ],
        if (screenshot) 'screenshot': 'artifacts/r/screenshot-r2.png',
      },
      'findings': <Object>[],
      'assumptions': <String>[],
      'cost': {'known_usd': 0.1, 'unknown_calls': 0},
      'icon': {'drawn': true, 'model': 'flux-small', 'cost_usd': 0.01},
    };

Future<void> pumpApproval(WidgetTester tester, {double width = 1920, bool screenshot = true}) async {
  tester.view.physicalSize = Size(width, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  if (screenshot) fake.screenshots['$runId/2'] = png;
  fake.icons[runId] = Uint8List.fromList(png);
  final view = RunView(
    summary: summary(runId, status: 'waiting', stage: 'approve_result', idea: 'a gym log'),
    stages: const [],
    waitingFor: 'result',
    pending: phonePending(screenshot: screenshot),
  );
  await tester.pumpWidget(MaterialApp(home: approvalScreen(fake, view)!));
  await tester.pumpAndSettle();
  await settleImages(tester);
}

Finder inShotSheet(Finder f) => find.descendant(of: find.byKey(shotSheetKey), matching: f);

void main() {
  const editor = Key('app-icon');

  // M58 A1: the screenshot's column is right of the document now (the glass pane is left).
  testWidgets('wide: the icon editor is in the screenshot\'s column, above the screenshot', (tester) async {
    await pumpApproval(tester);
    expect(inShotSheet(find.byKey(editor)), findsOneWidget);
    expect(inShotSheet(find.byKey(const Key('draw-new-icon'))), findsOneWidget);
    expect(inShotSheet(find.byKey(const Key('app-icon-model'))), findsOneWidget);
    expect(inShotSheet(find.byKey(const Key('phone-frame'))), findsOneWidget);
    expect(tester.getRect(find.byKey(editor)).bottom,
        lessThanOrEqualTo(tester.getRect(find.byKey(const Key('phone-frame'))).top));
    // Right of the document.
    expect(tester.getRect(find.byKey(shotSheetKey)).left,
        greaterThan(tester.getRect(find.byKey(documentKey)).right));
  });

  testWidgets('the ribbon no longer holds the icon editor', (tester) async {
    await pumpApproval(tester);
    expect(find.descendant(of: find.byKey(const Key('page-header')), matching: find.byKey(editor)), findsNothing);
    expect(find.byKey(editor), findsOneWidget);
  });

  testWidgets('without a screenshot its column still shows the icon editor', (tester) async {
    await pumpApproval(tester, screenshot: false);
    expect(find.byKey(const Key('phone-frame')), findsNothing);
    expect(inShotSheet(find.byKey(editor)), findsOneWidget);
    expect(tester.getRect(find.byKey(shotSheetKey)).left,
        greaterThan(tester.getRect(find.byKey(documentKey)).right));
  });

  // M58 A1: narrow, the actions on the glass pane left; in the sheet the document, then the
  // icon editor and the screenshot.
  testWidgets('narrow: the actions left; document, icon editor, screenshot, top to bottom', (tester) async {
    await pumpApproval(tester, width: 900);
    double top(Key k) => tester.getRect(find.byKey(k)).top;
    expect(inShotSheet(find.byKey(editor)), findsOneWidget);
    expect(tester.getRect(find.byKey(actionsKey)).right, lessThanOrEqualTo(tester.getRect(find.byKey(documentKey)).left));
    expect(top(documentKey), lessThan(top(editor)));
    expect(top(editor), lessThan(top(const Key('phone-frame'))));
  });

  testWidgets('a web result has no icon editor and no empty left sheet', (tester) async {
    tester.view.physicalSize = const Size(1920, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final pending = phonePending(screenshot: false)
      ..remove('target')
      ..remove('icon')
      ..['checks'] = {
        'passed': true,
        'items': [
          {'name': 'page-opens', 'passed': true, 'detail': ''},
        ],
      };
    final view = RunView(
      summary: summary(runId, status: 'waiting', stage: 'approve_result'),
      stages: const [],
      waitingFor: 'result',
      pending: pending,
    );
    await tester.pumpWidget(MaterialApp(home: approvalScreen(FakeEngineClient(), view)!));
    await tester.pumpAndSettle();
    expect(find.byKey(editor), findsNothing);
    expect(find.byKey(shotSheetKey), findsNothing);
  });
}
