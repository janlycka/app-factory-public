// Review F8 (M16 task 4): a screenshot whose bytes start like a PNG but do not decode (a
// truncated file) shows nothing: no empty phone frame, no caption. A good one shows its
// frame and caption once decoded.
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_result_screenshot_test.dart' show phoneResult, png, pumpResult, settleImages, webResult;

void main() {
  final truncated = Uint8List.fromList([...png.sublist(0, 8), ...List.filled(40, 7)]);

  testWidgets('a phone screenshot that does not decode: no frame, no caption', (tester) async {
    await pumpResult(tester, phoneResult(), shot: truncated, round: 2);
    await settleImages(tester);
    expect(find.byKey(const Key('phone-frame')), findsNothing);
    expect(find.text('First screen on the Android emulator'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a web screenshot that does not decode: no border box', (tester) async {
    await pumpResult(tester, webResult(), shot: truncated, round: 1);
    await settleImages(tester);
    expect(find.byKey(const Key('web-frame')), findsNothing);
  });

  testWidgets('a good phone screenshot: the frame and caption once decoded', (tester) async {
    await pumpResult(tester, phoneResult(), shot: png, round: 2);
    await settleImages(tester);
    expect(find.byKey(const Key('phone-frame')), findsOneWidget);
    expect(find.text('First screen on the Android emulator'), findsOneWidget);
  });
}
