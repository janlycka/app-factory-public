import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<void> pumpFullApp(
  WidgetTester tester,
  FakeEngineClient fake,
  ConnectionSettings settings,
) async {
  final directory = Directory.systemTemp.createTempSync('app-factory-full-');
  addTearDown(() => directory.deleteSync(recursive: true));
  final path = '${directory.path}/desktop.json';
  File(path).writeAsStringSync('{"viewLevel":"full"}');

  tester.view.physicalSize = const Size(1800, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    AppFactoryApp(
      initial: settings,
      clientFactory: (_) => fake,
      preferencesPath: path,
    ),
  );
  await tester.pumpAndSettle();
}

/// A preferences path in a fresh temporary folder (no file yet: the easy view), so a test
/// that pumps the app root never reads or writes the real `~/.config/app-factory`.
String tempPreferencesPath() {
  final directory = Directory.systemTemp.createTempSync('app-factory-prefs-');
  addTearDown(() => directory.deleteSync(recursive: true));
  return '${directory.path}/desktop.json';
}
