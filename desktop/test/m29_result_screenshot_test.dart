// M29 A4 (docs/milestones/M29.criteria.md): on "Approve the result", clicking the
// screenshot opens a DocumentDialog with the image at the largest size the window allows
// (aspect kept, no upscaling past 2x); Close, Esc or a click outside closes it. The cursor
// is a pointer over the screenshot.
import 'dart:ui' as ui;

import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/document_dialog.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_screenshot_test.dart' show phoneResult, pumpResult, settleImages, webResult;

const openKey = Key('result-screenshot-open');
const largeKey = Key('result-screenshot-large');
const closeKey = Key('result-screenshot-close');

/// A plain PNG of [w] x [h] pixels, drawn with dart:ui (outside fake time).
Future<Uint8List> pngOf(WidgetTester tester, int w, int h) async {
  return (await tester.runAsync(() async {
    final recorder = ui.PictureRecorder();
    Canvas(recorder).drawRect(Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()), Paint()..color = Colors.teal);
    final image = await recorder.endRecording().toImage(w, h);
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    return data!.buffer.asUint8List();
  }))!;
}

Future<void> sized(WidgetTester tester, Size window) async {
  tester.view.physicalSize = window;
  await tester.pumpAndSettle();
}

Future<void> open(WidgetTester tester) async {
  await tester.ensureVisible(find.byKey(openKey));
  await tester.tap(find.byKey(openKey));
  await settleImages(tester);
}

void main() {
  testWidgets('the cursor is a pointer over the screenshot', (tester) async {
    final shot = await pngOf(tester, 400, 800);
    await pumpResult(tester, phoneResult(), shot: shot, round: 2);
    await settleImages(tester);
    // The image as drawn by its frameBuilder (so inside it) is the click target.
    expect(
      find.descendant(of: find.byKey(const Key('result-screenshot')), matching: find.byKey(openKey)),
      findsOneWidget,
    );
    final region = tester.widget<MouseRegion>(
      find.ancestor(of: find.byKey(openKey), matching: find.byType(MouseRegion)).first,
    );
    expect(region.cursor, SystemMouseCursors.click);
  });

  for (final (name, w, h) in [('a phone screenshot', 400, 800), ('a wide web page', 1600, 500)]) {
    testWidgets('$name: a click opens it as large as the window allows, aspect kept', (tester) async {
      final shot = await pngOf(tester, w, h);
      await pumpResult(
        tester,
        name.contains('phone') ? phoneResult() : webResult(),
        shot: shot,
        round: name.contains('phone') ? 2 : 1,
      );
      await sized(tester, const Size(1400, 1000));
      await settleImages(tester);
      await open(tester);
      expect(find.byType(DocumentDialog), findsOneWidget);
      final image = find.descendant(of: find.byType(DocumentDialog), matching: find.byKey(largeKey));
      expect(image, findsOneWidget);
      expect((tester.widget<Image>(image).image as MemoryImage).bytes, shot);
      final r = tester.getRect(image);
      expect(r.width / r.height, closeTo(w / h, 0.01), reason: 'aspect kept');
      // Inside the window, and filling it in the limiting direction (no scrolling).
      expect(r.left, greaterThanOrEqualTo(0));
      expect(r.top, greaterThanOrEqualTo(0));
      expect(r.right, lessThanOrEqualTo(1400));
      expect(r.bottom, lessThanOrEqualTo(1000));
      final scroll = tester.state<ScrollableState>(
        find.descendant(of: find.byKey(DocumentDialog.scrollKey), matching: find.byType(Scrollable)),
      );
      expect(scroll.position.maxScrollExtent, 0, reason: 'the whole image shows, no scrolling');
      if (h > w) {
        expect(r.height, greaterThan(1000 - 250), reason: 'as tall as the window allows');
      } else {
        expect(r.width, greaterThan(1400 - 200), reason: 'as wide as the window allows');
      }
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a small screenshot is not enlarged past 2x', (tester) async {
    final shot = await pngOf(tester, 100, 150);
    await pumpResult(tester, phoneResult(), shot: shot, round: 2);
    await sized(tester, const Size(1400, 1000));
    await settleImages(tester);
    await open(tester);
    final r = tester.getRect(find.byKey(largeKey));
    expect(r.width, closeTo(200, 0.5));
    expect(r.height, closeTo(300, 0.5));
  });

  group('closing', () {
    Future<void> pumpOpen(WidgetTester tester) async {
      final shot = await pngOf(tester, 400, 800);
      await pumpResult(tester, phoneResult(), shot: shot, round: 2);
      await sized(tester, const Size(1400, 1000));
      await settleImages(tester);
      await open(tester);
      expect(find.byType(DocumentDialog), findsOneWidget);
    }

    testWidgets('Close', (tester) async {
      await pumpOpen(tester);
      await tester.tap(find.byKey(closeKey));
      await tester.pumpAndSettle();
      expect(find.byType(DocumentDialog), findsNothing);
      expect(find.byType(ApproveResultScreen), findsOneWidget);
    });

    testWidgets('Esc', (tester) async {
      await pumpOpen(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(DocumentDialog), findsNothing);
    });

    testWidgets('a click outside', (tester) async {
      await pumpOpen(tester);
      await tester.tapAt(const Offset(4, 4));
      await tester.pumpAndSettle();
      expect(find.byType(DocumentDialog), findsNothing);
    });
  });
}
