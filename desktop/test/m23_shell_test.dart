// M23 S1 and S2 (docs/milestones/M23.criteria.md): no animation when screens change, and the
// rail Dashboard, New idea, Apps, Runs (full view only), Inbox, Rulebook, Settings, opening
// on the Dashboard.
import 'dart:io';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/main.dart';
import 'package:app_factory_desktop/ui/app_view.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/dashboard_screen.dart';
import 'package:app_factory_desktop/ui/inbox_screen.dart';
import 'package:app_factory_desktop/ui/routes.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'full_app.dart';
import 'm23_helpers.dart';

const settings = ConnectionSettings(baseUrl: defaultBaseUrl, token: 't', tokenSource: 'test');

List<String> railLabels(WidgetTester tester) => [
  for (final d in tester.widget<FactoryRail>(find.byType(FactoryRail)).destinations)
    (d.label as Text).data!,
];

/// The route that shows [finder] has finished coming in.
void routeSettled(WidgetTester tester, Finder finder) {
  final route = ModalRoute.of(tester.element(finder))!;
  expect(route.animation!.status, AnimationStatus.completed, reason: 'no page transition');
}

void main() {
  testWidgets('S2 the rail in order, opening on the Dashboard (full view)', (tester) async {
    await pumpFullApp(tester, everyKind(), settings);
    expect(railLabels(tester),
        ['Dashboard', 'Production', 'New idea', 'Apps', 'Runs', 'To-dos', 'Rulebook', 'Settings']); // M36 T1: Inbox is To-dos
    expect(find.byType(DashboardScreen), findsOneWidget);
    final rail = tester.widget<FactoryRail>(find.byType(FactoryRail));
    expect(rail.selectedIndex, 0);
  });

  testWidgets('S2 the easy view has no Runs and also opens on the Dashboard', (tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(AppFactoryApp(
      initial: settings,
      clientFactory: (_) => everyKind(),
      preferencesPath: tempPreferencesPath(),
    ));
    await tester.pumpAndSettle();
    expect(railLabels(tester), ['Dashboard', 'Production', 'New idea', 'Apps', 'To-dos', 'Rulebook', 'Settings']);
    expect(find.byType(DashboardScreen), findsOneWidget);
  });

  testWidgets('S1 a rail tab shows its screen in the next frame', (tester) async {
    await pumpFullApp(tester, everyKind(), settings);
    await tester.tap(find.byKey(const Key('nav-apps')));
    await tester.pump();
    expect(find.byType(AppsScreen), findsOneWidget);
    expect(find.byType(DashboardScreen), findsNothing);
    await tester.tap(find.byKey(const Key('nav-inbox')));
    await tester.pump();
    expect(find.byType(InboxScreen), findsOneWidget);
    expect(find.byType(AppsScreen), findsNothing);
  });

  testWidgets('S1 opening and closing a screen takes one frame', (tester) async {
    await pumpFullApp(tester, everyKind(), settings);
    await tester.tap(find.byKey(const Key('nav-apps')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('app-a-2')));
    await tester.pump();
    expect(find.byType(AppViewScreen), findsOneWidget);
    routeSettled(tester, find.byType(AppViewScreen));
    await tester.pumpAndSettle();

    await tester.pageBack();
    await tester.pump();
    await tester.pump(); // the pop's own frame
    expect(find.byType(AppViewScreen), findsNothing, reason: 'gone without a reverse animation');

    await tester.tap(find.byKey(const Key('nav-dashboard')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('todo-spec:r-spec')));
    await tester.pump();
    await tester.pump(); // the run's view is read first
    expect(find.byType(ApproveSpecScreen), findsOneWidget);
    routeSettled(tester, find.byType(ApproveSpecScreen));
  });

  testWidgets('S1 the theme has no page transition on any platform', (tester) async {
    await pumpFullApp(tester, everyKind(), settings);
    final theme = Theme.of(tester.element(find.byType(DashboardScreen)));
    for (final platform in TargetPlatform.values) {
      expect(theme.pageTransitionsTheme.builders[platform], isA<NoPageTransitionsBuilder>(),
          reason: '$platform');
    }
    const child = SizedBox(key: Key('child'));
    final built = const NoPageTransitionsBuilder().buildTransitions<void>(
      instantRoute<void>((_) => child),
      tester.element(find.byType(DashboardScreen)),
      const AlwaysStoppedAnimation(0.5),
      const AlwaysStoppedAnimation(0.5),
      child,
    );
    expect(identical(built, child), isTrue, reason: 'the child unchanged');
  });

  test('S1 no screen pushes a MaterialPageRoute and the shell has no AnimatedSwitcher', () {
    final offenders = <String>[];
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
      if (!f.path.endsWith('.dart')) continue;
      final lines = f.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        final line = lines[i].trimLeft();
        if (line.startsWith('//')) continue;
        if (line.contains('MaterialPageRoute') || line.contains('AnimatedSwitcher')) {
          offenders.add('${f.path}:${i + 1}');
        }
      }
    }
    expect(offenders, isEmpty);
  });
}
