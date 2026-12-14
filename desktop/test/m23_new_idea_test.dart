// M23 S5 (docs/milestones/M23.criteria.md): one "New idea" page with a large text field and
// Start (sends the idea, then opens the new run); a message in place on failure. Reached
// from the rail tab, the dashboard's button and a button at the top of Apps, which replaces
// the field there.
// M53 (docs/milestones/M53.criteria.md): Start became Shape (the run starts and the page
// shows its spec in Brief) and Send (approves it and opens the run); m53_new_idea_test has
// the rest.
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/composer_kit.dart' show GlassCircleButton;
import 'package:app_factory_desktop/ui/new_idea_screen.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm23_helpers.dart';
import 'm53_new_idea_test.dart' show tapShape, waitingView;

int railIndex(WidgetTester tester) =>
    tester.widget<FactoryRail>(find.byType(FactoryRail)).selectedIndex!;

void main() {
  // M34 D1: the Dashboard has no "New idea" button any more; the rail's tab is the way.
  testWidgets('the rail tab reaches the page; the dashboard and Apps have no button', (tester) async {
    await pumpShell(tester, everyKind());
    await tapKey(tester, 'nav-new-idea');
    expect(find.byType(NewIdeaScreen), findsOneWidget);
    expect(railIndex(tester), 2);

    await tapKey(tester, 'nav-dashboard');
    expect(find.byKey(const Key('dashboard-new-idea')), findsNothing);

    await tapKey(tester, 'nav-apps');
    expect(find.byType(AppsScreen), findsOneWidget);
    // M26 P2: Apps has a search field now; the idea field is still not on it.
    expect(find.byKey(const Key('idea-text')), findsNothing, reason: 'the field is not on Apps');
    // M33 (Jan, 12 December): nor its "New idea" button; the rail keeps its tab.
    expect(find.byKey(const Key('apps-new-idea')), findsNothing);
  });

  testWidgets('a document editor; Shape sends the idea, Send opens the new run', (tester) async {
    final fake = everyKind();
    await pumpShell(tester, fake);
    await tapKey(tester, 'nav-new-idea');
    final shape = find.byKey(NewIdeaScreen.shapeKey);
    expect(tester.widget<GlassCircleButton>(shape).onPressed, isNull, reason: 'nothing typed yet');
    final field = tester.widget<TextField>(find.byKey(const Key('idea-text')));
    expect(field.maxLines, isNull, reason: 'a document: the text grows down');
    expect(find.descendant(of: shape, matching: find.text('Shape')), findsOneWidget);

    await tester.enterText(find.byKey(const Key('idea-text')), 'a speedometer\nin km/h');
    await tester.pump();
    await tapShape(tester);
    expect(fake.started, ['a speedometer\nin km/h']);
    final runId = fake.runList.first.runId;
    fake.views[runId] = waitingView(runId);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    await tapKey(tester, 'new-idea-send');
    expect(fake.answers.single.runId, runId);
    expect(find.byType(RunViewScreen), findsOneWidget);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('idea-text'))).controller!.text, isEmpty,
        reason: 'the page is empty again after a send');
  });

  testWidgets('a failure shows a message in place and keeps the text', (tester) async {
    final fake = everyKind()..startError = const EngineUnreachable('http://127.0.0.1:8765');
    await pumpShell(tester, fake);
    await tapKey(tester, 'nav-new-idea');
    await tester.enterText(find.byKey(const Key('idea-text')), 'a speedometer');
    await tester.pump();
    await tapKey(tester, 'new-idea-shape');
    expect(find.byType(RunViewScreen), findsNothing);
    expect(find.byKey(const Key('new-idea-message')), findsOneWidget);
    expect(find.textContaining('Cannot reach the engine'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
    expect(tester.widget<TextField>(find.byKey(const Key('idea-text'))).controller!.text,
        'a speedometer');

    // The message goes when the next try starts.
    fake.startError = null;
    await tester.tap(find.byKey(NewIdeaScreen.shapeKey));
    await tester.pump();
    expect(find.byKey(const Key('new-idea-message')), findsNothing);
  });
}
