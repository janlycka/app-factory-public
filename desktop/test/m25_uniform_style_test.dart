// M25 R4 (docs/milestones/M25.criteria.md): one style. The dashboard, both spec approval
// pages, the result approval, the app page, the pitch viewer's chrome and the run view take
// their title, heading and body sizes from DocumentStyle.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/document_page.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'approve_spec_document_test.dart' show fullSpec;
import 'fake_engine_client.dart';
import 'm23_app_page_test.dart' as app_page show appId, phoneApp;
import 'm23_dashboard_test.dart' show metrics;
import 'm23_helpers.dart';
import 'm25_result_document_test.dart' as m25 show result;

double sizeOf(WidgetTester tester, Finder f) {
  final text = find.descendant(of: f, matching: find.byType(RichText), matchRoot: true).first;
  return tester.widget<RichText>(text).text.style!.fontSize!;
}

Finder text(String s) => find.text(s, findRichText: true);

/// Every heading and title of the kind on the screen has the shared size; each of [body]
/// renders at the body size.
void expectStyle(WidgetTester tester, {required List<Finder> body, List<Finder> headings = const []}) {
  final style = DocumentStyle(Theme.of(tester.element(find.byType(Scaffold).first)));
  final allHeadings = [
    ...find.byType(DocumentHeading).evaluate().map((e) => find.byWidget(e.widget)),
    ...headings,
  ];
  expect(allHeadings, isNotEmpty);
  for (final h in allHeadings) {
    expect(sizeOf(tester, h), DocumentStyle.headingSize, reason: '$h');
  }
  for (final t in find.byType(DocumentTitle).evaluate()) {
    expect(sizeOf(tester, find.byWidget(t.widget)), DocumentStyle.titleSize);
  }
  for (final b in body) {
    expect(sizeOf(tester, b), style.body.fontSize, reason: '$b');
  }
}

void size(WidgetTester tester, double w, double h) {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  testWidgets('the dashboard', (tester) async {
    final fake = everyKind()..metricsValue = metrics;
    fake.appList = [appSummary('a-1', title: 'Speedometer', updatedAt: DateTime.utc(2026, 12, 11, 12))];
    await pumpShell(tester, fake, size: const Size(1920, 1200));
    expectStyle(tester, body: [
      find.descendant(of: find.byKey(const Key('recent-a-1')), matching: text('Speedometer')),
    ]);
  });

  testWidgets('both spec approval pages', (tester) async {
    size(tester, 1920, 2400);
    await tester.pumpWidget(MaterialApp(
      home: ApproveSpecScreen(client: FakeEngineClient(), runId: 'r1', spec: fullSpec()),
    ));
    await tester.pumpAndSettle();
    expectStyle(tester, body: [text('Nothing is built until you approve the spec.')]);
    await tester.ensureVisible(find.byKey(const Key('next')));
    await tester.tap(find.byKey(const Key('next')));
    await tester.pumpAndSettle();
    expectStyle(tester, body: [text('Who builds this run.')]);
  });

  testWidgets('the result approval', (tester) async {
    size(tester, 1920, 1200);
    await tester.pumpWidget(MaterialApp(
      home: ApproveResultScreen(client: FakeEngineClient(), runId: 'r1', result: m25.result(screenshot: false)),
    ));
    await tester.pumpAndSettle();
    expectStyle(tester, body: [
      find.byKey(const Key('cost')),
      text('• Kilograms.'),
      text('It works.'),
    ], headings: [
      text("The builder's assumptions"),
    ]);
  });

  testWidgets('the app page', (tester) async {
    size(tester, 1920, 1200);
    await tester.pumpWidget(MaterialApp(home: AppViewScreen(client: app_page.phoneApp(), appId: app_page.appId)));
    await tester.pumpAndSettle();
    // M29: the state is a chip now (m29_app_page_test); a fact line is body text.
    expectStyle(tester, body: [find.byKey(const Key('app-target'))]);
    expect(sizeOf(tester, find.byKey(const Key('app-title'))), DocumentStyle.titleSize);
  });

  testWidgets("the pitch viewer's chrome", (tester) async {
    size(tester, 1920, 1200);
    final fake = FakeEngineClient();
    const drawing = PitchStatus(state: 'drawing');
    fake.pitches['a-1'] = drawing;
    fake.appViews['a-1'] = appView('a-1', title: 'Tea timer', pitch: drawing);
    await tester.pumpWidget(MaterialApp(home: PitchScreen(client: fake, appId: 'a-1', appTitle: 'Tea timer')));
    for (var i = 0; i < 5; i++) {
      await tester.pump();
    }
    expectStyle(tester, headings: [find.byKey(const Key('pitch-drawing'))], body: [
      text('This takes a minute or two. You can leave this page; the pitch is drawn anyway.'),
    ]);
  });

  testWidgets('the run view', (tester) async {
    size(tester, 1920, 1200);
    final fake = FakeEngineClient(views: {
      'r1': RunView(summary: summary('r1', status: 'running', stage: 'build'), stages: const []),
    });
    await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
    await tester.pumpAndSettle();
    expectStyle(tester, headings: [text('What happened (newest first)')], body: [
      // M48 S1: the status is rows now; a row's value is body text.
      find.byKey(const Key('status-cost')),
      find.byKey(const Key('nothing-happened')),
    ]);
  });
}
