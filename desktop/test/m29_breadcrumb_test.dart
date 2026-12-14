// M29 (Jan, 12 December): a screen for one app names the app in the ribbon, as a
// breadcrumb: "App Factory | Speedometer > Approve the result". The app's title, then
// ">", then the page's name, in the page name's text style; the title is cut with an
// ellipsis when too long, never overflowing. The app page itself: "App Factory | <app>".
// M36 R1: "App Factory" left the ribbon; the crumb comes first.
// And on Runs, the phone ideas' status line and Check now sit in the ribbon, as on Apps;
// no separate line stays on the page.
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/follow_up_page.dart';
import 'package:app_factory_desktop/ui/pitch_view.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';
import 'm23_helpers.dart';
import 'm26_ribbon_test.dart' show inRibbon, push;

FakeEngineClient named(String title) => everyKind()
  ..appViews['a-1'] = appView('a-1', title: title)
  ..appViews['a-2'] = appView('a-2', title: title)
  ..appViews['a-3'] = appView('a-3', title: title);

String? textOf(WidgetTester tester, String key) {
  final f = inRibbon(find.byKey(Key(key)));
  return f.evaluate().isEmpty ? null : tester.widget<Text>(f).data;
}

/// [app], ">", [page] left to right in the ribbon, all in one style (M36: no "App Factory").
void expectCrumb(WidgetTester tester, String? app, String page, {Key titleKey = const Key('ribbon-title')}) {
  final pageFinder = inRibbon(find.byKey(titleKey));
  expect(tester.widget<Text>(pageFinder).data, page);
  if (app == null) {
    expect(inRibbon(find.byKey(const Key('ribbon-crumb'))), findsNothing, reason: page);
    return;
  }
  expect(textOf(tester, 'ribbon-crumb'), app);
  if (titleKey == const Key('run-title')) {
    // M54 T1: the run page puts the app on the first line and "› " + the run under it.
    expect(textOf(tester, 'ribbon-crumb-sep'), '› ');
    final crumb = tester.getRect(inRibbon(find.byKey(const Key('ribbon-crumb'))));
    final sep = tester.getRect(inRibbon(find.byKey(const Key('ribbon-crumb-sep'))));
    final title = tester.getRect(pageFinder);
    expect(sep.top, greaterThanOrEqualTo(crumb.bottom - 0.5));
    expect(title.left, greaterThanOrEqualTo(sep.right));
    expect(title.top, moreOrLessEquals(sep.top, epsilon: 0.5));
    return;
  }
  expect(textOf(tester, 'ribbon-crumb-sep'), '>');
  final crumb = tester.getRect(inRibbon(find.byKey(const Key('ribbon-crumb'))));
  final sep = tester.getRect(inRibbon(find.byKey(const Key('ribbon-crumb-sep'))));
  final title = tester.getRect(pageFinder);
  expect(inRibbon(find.byKey(const Key('ribbon-app'))), findsNothing);
  expect(sep.left, greaterThanOrEqualTo(crumb.right));
  expect(title.left, greaterThanOrEqualTo(sep.right));
  double? size(Finder f) => tester.renderObject<RenderParagraph>(f).text.style?.fontSize;
  final pageSize = size(pageFinder);
  expect(pageSize, isNotNull);
  expect(size(inRibbon(find.byKey(const Key('ribbon-crumb')))), pageSize);
  expect(size(inRibbon(find.byKey(const Key('ribbon-crumb-sep')))), pageSize);
}

void main() {
  setUp(resetSeq);

  final screens = <(String, String, Widget Function(FakeEngineClient))>[
    ('the result approval', 'Approve the result', (f) => approvalScreen(f, f.views['r-result']!)!),
    ('the spec approval', 'Approve the spec', (f) => approvalScreen(f, f.views['r-spec']!)!),
    // M59: a run whose name is only the app's (or none) is named by its id.
    ('the run page', 'Run r-stopped', (f) => RunViewScreen(client: f, runId: 'r-stopped')),
    ('Add a feature', 'Add a feature',
        (f) => FollowUpPage(client: f, appId: 'a-1', appTitle: 'Speedometer', kind: 'feature')),
    ('Report a bug', 'Report a bug',
        (f) => FollowUpPage(client: f, appId: 'a-1', appTitle: 'Speedometer', kind: 'fix')),
    ('the pitch', 'Pitch', (f) => PitchScreen(client: f, appId: 'a-1', appTitle: 'Speedometer')),
  ];
  for (final (what, page, build) in screens) {
    testWidgets('$what: Speedometer > $page', (tester) async {
      final fake = named('Speedometer');
      await pumpShell(tester, fake);
      await push(tester, build(fake));
      expectCrumb(tester, 'Speedometer', page,
          titleKey: what == 'the run page' ? const Key('run-title') : const Key('ribbon-title'));
    });
  }

  testWidgets('the app page: Speedometer, no crumb', (tester) async {
    final fake = named('Speedometer');
    await pumpShell(tester, fake);
    await push(tester, AppViewScreen(client: fake, appId: 'a-1'));
    expectCrumb(tester, null, 'Speedometer');
  });

  testWidgets('a follow-up run: the crumb, then its request', (tester) async {
    final fake = named('Speedometer');
    fake.views['r-fix'] = RunView(
        summary: summary('r-fix', status: 'running', stage: 'build', appId: 'a-1', kind: 'fix', request: 'add a due date'),
        stages: const []);
    await pumpShell(tester, fake);
    await push(tester, RunViewScreen(client: fake, runId: 'r-fix'));
    expectCrumb(tester, 'Speedometer', 'add a due date', titleKey: const Key('run-title'));
  });

  testWidgets('the app unknown to the engine: the page name alone, as before', (tester) async {
    final fake = everyKind()..appViews.remove('a-2');
    await pumpShell(tester, fake);
    await push(tester, approvalScreen(fake, fake.views['r-result']!)!);
    expectCrumb(tester, null, 'Approve the result');
  });

  // M37 S1: the name is in the larger title style at the top of the content (1000 → 1200).
  for (final width in [640.0, 1200.0]) {
    testWidgets('$width px: a long app title is cut with an ellipsis, nothing overflows', (tester) async {
      final fake = named('A very long app title that goes on and on about speed, distance and trips ' * 3);
      await pumpShell(tester, fake, size: Size(width, 900));
      await push(tester, approvalScreen(fake, fake.views['r-result']!)!);
      expect(tester.takeException(), isNull);
      final crumb = inRibbon(find.byKey(const Key('ribbon-crumb')));
      expect(tester.widget<Text>(crumb).overflow, TextOverflow.ellipsis);
      expect(tester.renderObject<RenderParagraph>(crumb).didExceedMaxLines, isTrue);
      // M58 A1: the header is at the top of the approval's glass pane (360 px at most), where
      // the page's name gives way too; it stays inside the pane.
      final page = inRibbon(find.byKey(const Key('ribbon-title')));
      expect(tester.getRect(page).right, lessThanOrEqualTo(tester.getRect(find.byKey(const Key('result-actions'))).right));
    });
  }

  // M41 L1 contradicts this test's ribbon: the line and Check now are in Runs' glass column.
  testWidgets('Runs: the phone ideas line and Check now in the glass column, one of each', (tester) async {
    final fake = everyKind()..ideasValue = ideasStatus(lastPollAt: DateTime.utc(2026, 12, 12, 9));
    await pumpShell(tester, fake);
    await tapKey(tester, 'nav-runs');
    final panel = find.byKey(const Key('runs-panel'));
    expect(inRibbon(find.byKey(const Key('ideas-line'))), findsNothing);
    expect(find.descendant(of: panel, matching: find.byKey(const Key('ideas-line'))), findsOneWidget);
    expect(find.descendant(of: panel, matching: find.byKey(const Key('check-now'))), findsOneWidget);
    expect(find.byKey(const Key('ideas-line')), findsOneWidget, reason: 'no second line on the page');
    expect(find.byKey(const Key('check-now')), findsOneWidget);
  });
}
