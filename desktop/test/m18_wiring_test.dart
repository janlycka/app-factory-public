// M18 integration (ADR-021 section 1, criteria T9): the result approval opened from the run
// view carries "Try it on a device" for a phone app, and nothing for a web app.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/try_on_device.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

Future<void> openResult(WidgetTester tester, String? target) async {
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
        'target': ?target,
      },
    ),
  });
  await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('answer')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('T9: a phone app\'s result approval shows Try it on a device', (tester) async {
    await openResult(tester, 'flutter-android');
    expect(find.byType(TryOnDevice), findsOneWidget);
  });

  testWidgets('T9: a web app\'s result approval shows no device section', (tester) async {
    await openResult(tester, 'web-small');
    expect(find.byType(TryOnDevice), findsNothing);
  });
}
