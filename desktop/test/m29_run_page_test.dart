// M29 A2/A3 (docs/milestones/M29.criteria.md): the run page's status is a chip in the
// pastel pair runColor gives the run (the same as its card on Runs and the dashboard), and
// no plain "Status: ..." line remains. The document column has no small chart nor its
// heading "The run's chart"; the Stages view beside it keeps its chart.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261212-chip01';
const documentKey = Key('run-document');
const paneKey = Key('run-view-pane');
const chipKey = Key('run-status-chip');

Future<void> pumpRun(
  WidgetTester tester, {
  String status = 'running',
  DesktopView level = DesktopView.full,
  String? stopReason,
}) async {
  tester.view.physicalSize = const Size(1920, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  resetSeq();
  final fake = FakeEngineClient(
    views: {
      runId: RunView(
        summary: summary(runId, status: status, stage: 'build', idea: 'a gym log', stopReason: stopReason),
        stages: const [],
      ),
    },
  );
  await tester.pumpWidget(
    MaterialApp(
      home: ViewLevel(
        level: level,
        child: RunViewScreen(client: fake, runId: runId),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Finder inDoc(Finder f) => find.descendant(of: find.byKey(documentKey), matching: f);

void main() {
  group('A2 the status as a chip', () {
    for (final (status, words) in [
      ('delivered', 'Delivered'),
      ('waiting', 'Waiting for you'),
      ('running', 'Running'),
      ('stopped', 'Stopped'),
      ('interrupted', 'Interrupted'),
    ]) {
      testWidgets('$status: "$words" in runColor\'s pair', (tester) async {
        await pumpRun(tester, status: status);
        expect(inDoc(find.byKey(chipKey)), findsOneWidget);
        expect(find.descendant(of: find.byKey(chipKey), matching: find.text(words)), findsOneWidget);
        // M48 A2 (Jan): no chip any more; the state is a section heading, as Details.
        expect(tester.widget(find.byKey(chipKey)), isA<DocumentHeading>());
        // No plain "Status: ..." line anywhere on the page.
        expect(find.textContaining('Status:'), findsNothing);
        expect(find.textContaining('status:'), findsNothing);
      });
    }

    // M48 A2: the heading names the state; its colour stays on the Runs table's dot.
    testWidgets('Delivered is named as on the Runs table', (tester) async {
      await pumpRun(tester, status: 'delivered');
      expect((tester.widget(find.byKey(chipKey)) as DocumentHeading).text, statusChipWords('delivered'));
    });

    // M48 S1 (Jan): the chip on its own line, then the rows Cost and Stopped under it.
    testWidgets('the chip comes first; the rest stays as rows under it (cost, why it stopped)', (tester) async {
      await pumpRun(tester, status: 'stopped', stopReason: 'cap:steps');
      expect(find.byKey(const Key('status-cost')), findsOneWidget);
      expect(find.byKey(const Key('status-stopped')), findsOneWidget);
      expect(
        tester.getRect(find.byKey(chipKey)).bottom,
        lessThanOrEqualTo(tester.getRect(find.byKey(const Key('status-cost'))).top),
      );
    });
  });

  group('A3 no small chart in the document column', () {
    for (final level in DesktopView.values) {
      testWidgets('${level.name} view: no "The run\'s chart"; Stages keeps its chart', (tester) async {
        await pumpRun(tester, level: level);
        expect(find.text("The run's chart"), findsNothing);
        expect(find.byKey(const Key('run-flow')), findsNothing);
        expect(inDoc(find.byWidgetPredicate((w) => w is CustomPaint && w.painter is DiagramPainter)), findsNothing);
        expect(find.descendant(of: find.byKey(paneKey), matching: find.byKey(const Key('diagram'))), findsOneWidget);
      });
    }
  });
}
