// M27 N3/N4 (docs/milestones/M27.criteria.md Part 2, ADR-028 section 6): the run page in
// two panes. Left, the document column (at most 560 px): status, What happened (M29 A3: the
// chart that sat between them is gone),
// "Details" with Stages and Trace. Right, the chosen view, Stages by default, scrolling
// inside itself; scrolling never navigates. One column when narrow. No Details button.
// The easy view shows all of it too.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/run_details.dart' show RunPaneView;
import 'package:app_factory_desktop/ui/segmented_pill.dart';
import 'package:app_factory_desktop/ui/sequence_view.dart';
import 'package:app_factory_desktop/ui/trace_view.dart';
import 'package:app_factory_desktop/ui/view_level.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

const runId = 'r-20261211-pane01';
const documentKey = Key('run-document');
const paneKey = Key('run-view-pane');

StageRow row(String stage, int round) => StageRow(
  stage: stage,
  round: round,
  attempt: 1,
  startedAt: DateTime.utc(2026, 12, 11, 9, round),
  endedAt: DateTime.utc(2026, 12, 11, 9, round, 1),
  outcome: 'ok',
  durationMs: 1000,
  cost: const Cost(0.01, 0),
);

Future<FakeEngineClient> pumpPage(
  WidgetTester tester, {
  double width = 1920,
  DesktopView level = DesktopView.full,
  List<StageRow> stages = const [],
}) async {
  tester.view.physicalSize = Size(width, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  resetSeq();
  final fake = FakeEngineClient(
    views: {
      runId: RunView(
        summary: summary(runId, status: 'running', stage: 'build', idea: 'a gym log'),
        stages: stages,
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
  return fake;
}

Rect rect(WidgetTester tester, Key k) => tester.getRect(find.byKey(k));

void main() {
  testWidgets('1920: the document left (at most 560), the view filling the rest', (tester) async {
    await pumpPage(tester);
    final doc = rect(tester, documentKey), pane = rect(tester, paneKey);
    expect(doc.width, lessThanOrEqualTo(560));
    // M48 V1: the glass and the view are one window, 0 px between them.
    expect(doc.right, pane.left);
    expect(pane.right, greaterThan(1850));
    expect(pane.width, greaterThan(1200));
    // The document column, top to bottom: status, What happened, Details, buttons (M29 A3:
    // no chart between status and What happened any more).
    double top(Finder f) => tester.getTopLeft(f).dy;
    Finder inDoc(Finder f) => find.descendant(of: find.byKey(documentKey), matching: f);
    expect(
      top(inDoc(find.byKey(const Key('status')))),
      lessThan(top(inDoc(find.text('What happened (newest first)')))),
    );
    // M48 V4: Details and its buttons above What happened.
    expect(top(inDoc(find.text('Details'))), lessThan(top(inDoc(find.text('What happened (newest first)')))));
    expect(top(inDoc(find.text('Details'))), lessThan(top(inDoc(find.byKey(const Key('show-stages'))))));
    expect(
      top(inDoc(find.byKey(const Key('show-stages')))),
      lessThan(top(inDoc(find.text('What happened (newest first)')))),
    );
    expect(inDoc(find.byKey(const Key('show-trace'))), findsOneWidget);
  });

  testWidgets('Stages by default; Trace on click; Stages again', (tester) async {
    await pumpPage(tester);
    Finder inPane(Finder f) => find.descendant(of: find.byKey(paneKey), matching: f);
    expect(inPane(find.byKey(const Key('diagram'))), findsOneWidget);
    // M54 S1: the sequence shows under the chart at first, as before (Jan).
    expect(inPane(find.byType(SequenceView)), findsOneWidget);
    // M62: the Stage log is on the glass pane now, not on the sheet.
    expect(inPane(find.text('Stage log')), findsNothing);
    expect(
      find.descendant(of: find.byKey(const Key('run-document')), matching: find.text('Stage log')),
      findsOneWidget,
    );
    expect(inPane(find.byType(TraceView)), findsNothing, reason: 'offstage until chosen');
    // M54 S1: a segmented pill, the chosen part filled (was a filled and an outlined button).
    RunPaneView chosen() => tester.widget<SegmentedPill<RunPaneView>>(find.byKey(const Key('details-switch'))).selected;
    expect(chosen(), RunPaneView.stages);

    await tester.tap(find.byKey(const Key('show-trace')));
    await tester.pumpAndSettle();
    expect(inPane(find.byType(TraceView)), findsOneWidget);
    expect(inPane(find.byKey(const Key('diagram'))), findsNothing);
    expect(chosen(), RunPaneView.trace);
    expect(find.byType(RunViewScreen), findsOneWidget, reason: 'still the same page');

    await tester.tap(find.byKey(const Key('show-stages')));
    await tester.pumpAndSettle();
    expect(inPane(find.byKey(const Key('diagram'))), findsOneWidget);
  });

  testWidgets('scrolling inside the view keeps the page and the document in place', (tester) async {
    await pumpPage(tester, stages: [for (var i = 0; i < 40; i++) row('build', i)]);
    await tester.tap(find.byKey(const Key('show-sequence'))); // M54 S1
    await tester.pumpAndSettle();
    expect(find.byType(PageView), findsNothing);
    expect(find.byType(TabBarView), findsNothing);
    final doc = rect(tester, documentKey);
    final pane = rect(tester, paneKey);
    final diagram = tester.getTopLeft(find.byKey(const Key('diagram')));
    final mouse = TestPointer(1, PointerDeviceKind.mouse);
    // Down over the sequence, then sideways.
    await tester.sendEventToBinding(mouse.hover(tester.getCenter(find.byType(SequenceView))));
    await tester.sendEventToBinding(mouse.scroll(const Offset(0, 300)));
    await tester.pumpAndSettle();
    await tester.sendEventToBinding(mouse.scroll(const Offset(300, 0)));
    await tester.pumpAndSettle();
    // A drag over the diagram either way.
    await tester.drag(find.byKey(const Key('diagram')), const Offset(-400, 0));
    await tester.pumpAndSettle();
    await tester.drag(find.byKey(const Key('diagram')), const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(rect(tester, documentKey), doc);
    expect(rect(tester, paneKey), pane);
    expect(find.byType(RunViewScreen), findsOneWidget);
    expect(find.byKey(const Key('diagram')), findsOneWidget, reason: 'still the Stages view');
    // M54 C1: the chart fits the sheet's width now; the sequence scrolled down instead.
    expect(tester.getTopLeft(find.byKey(const Key('diagram'))).dy, lessThanOrEqualTo(diagram.dy));
    final seqScroll = tester.state<ScrollableState>(
      find.descendant(of: find.byType(SequenceView), matching: find.byType(Scrollable)).first,
    );
    expect(seqScroll.position.pixels, greaterThan(0), reason: 'it did scroll');
  });

  testWidgets('1000: one column, the view under the document at a fixed height', (tester) async {
    await pumpPage(tester, width: 1000);
    final doc = rect(tester, documentKey);
    await tester.scrollUntilVisible(
      find.byKey(paneKey),
      300,
      scrollable: find
          .descendant(of: find.byKey(const Key('run-document-scroll')), matching: find.byType(Scrollable))
          .first,
    );
    final pane = rect(tester, paneKey);
    expect(pane.top, greaterThan(doc.top));
    expect(pane.left, closeTo(doc.left, 1));
    expect(pane.height, 640);
    expect(tester.takeException(), isNull);
  });

  testWidgets('no Details button, in either view', (tester) async {
    for (final level in DesktopView.values) {
      await pumpPage(tester, level: level);
      expect(find.byKey(const Key('details')), findsNothing);
    }
  });

  testWidgets('N4: the easy view shows the buttons and the view too', (tester) async {
    await pumpPage(tester, level: DesktopView.easy);
    expect(find.byKey(const Key('show-stages')), findsOneWidget);
    expect(find.byKey(const Key('show-trace')), findsOneWidget);
    expect(find.byKey(paneKey), findsOneWidget);
    expect(find.byKey(const Key('diagram')), findsOneWidget);
    await tester.tap(find.byKey(const Key('show-trace')));
    await tester.pumpAndSettle();
    expect(find.byType(TraceView), findsOneWidget);
  });
}
