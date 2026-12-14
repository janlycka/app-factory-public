// M14 D7 (ADR-018 section 4.5): the Apps screen shows "Trust, per kind of app": one line
// per kind with the number and both signals, or "not enough runs" with the counts (M27 A2:
// a table instead, one column per kind, its name in row 1, its value in row 2); "Kind
// not recorded (earlier runs)" for a null kind; "No answered runs yet." for none; the
// "Shown only…" sentence (dropped in M31); no switch, checkbox, toggle or button inside the trust section;
// hidden when the engine has no such route.
import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/ui/apps_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'apps_screen_test.dart' show pumpApps, threeApps;
import 'fake_engine_client.dart';

/// The section's texts (M31: no footnote any more).
List<String> trustTexts(WidgetTester tester) => [
      for (final t in tester.widgetList<Text>(
          find.descendant(of: find.byKey(const Key('trust')), matching: find.byType(Text))))
        t.data ?? '',
    ];

void main() {
  setUp(resetSeq);

  testWidgets('one line per kind: the number and both signals, or not enough runs',
      (tester) async {
    await pumpApps(
        tester,
        threeApps()
          ..trustValue = TrustView(minRuns: 5, kinds: [
            trustKind('web-small'),
            trustKind('flutter-android', first: 1, picked: 1, without: 3, answered: 6, number: null),
            trustKind(null, first: 1, picked: 2, without: 3, answered: 4, number: null),
          ]));
    // M27 A2 changed the lines into a table; M29: one row per kind, its name then its value.
    expect(trustTexts(tester), [
      'Trust, per kind of app',
      'Small web apps',
      '0.78: first layout 4 of 5, accepted as is 7 of 9',
      'Android apps (Flutter)',
      'not enough runs: 1 of 5 layout picks, 6 answers',
      'Kind not recorded (earlier runs)',
      'not enough runs: 2 of 5 layout picks, 4 of 5 answers',
    ]);
    // M37 P1: in the control panel, left of the list of apps (above it, narrow).
    expect(find.descendant(of: find.byKey(const Key('control-panel')), matching: find.byKey(const Key('trust'))),
        findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('control-panel')), matching: find.byKey(const Key('app-a-new'))),
        findsNothing);
  });

  testWidgets('a number is shown with two places; another kind as it is', (tester) async {
    await pumpApps(
        tester,
        FakeEngineClient()
          ..trustValue = TrustView(minRuns: 5, kinds: [
            trustKind('web-small', first: 5, picked: 5, without: 5, answered: 5, number: 1.0),
            trustKind('cli-tool', number: 0.5),
          ]));
    final texts = trustTexts(tester);
    // M27 A2: the kind's name and its value in separate cells.
    expect(texts, containsAllInOrder(['Small web apps', 'cli-tool']));
    expect(texts, contains(startsWith('1.00: ')));
    expect(texts, contains(startsWith('0.50: ')));
    expect(texts.where((t) => t.contains('not enough runs')), isEmpty);
  });

  testWidgets('no kinds: "No answered runs yet." and the shown-only sentence', (tester) async {
    await pumpApps(tester, FakeEngineClient()..trustValue = const TrustView(minRuns: 5, kinds: []));
    expect(trustTexts(tester), ['Trust, per kind of app', 'No answered runs yet.']);
  });

  testWidgets('no switch, checkbox, toggle or button inside the trust section', (tester) async {
    await pumpApps(
        tester,
        threeApps()
          ..trustValue = TrustView(minRuns: 5, kinds: [
            trustKind('web-small'),
            trustKind(null, number: null),
          ]));
    final section = find.byKey(const Key('trust'));
    expect(section, findsOneWidget);
    for (final type in [
      Switch,
      SwitchListTile,
      Checkbox,
      CheckboxListTile,
      ToggleButtons,
      Radio<Object?>,
      ButtonStyleButton,
      IconButton,
      InkWell,
      GestureDetector,
      SegmentedButton<Object?>,
    ]) {
      expect(find.descendant(of: section, matching: find.byType(type)), findsNothing,
          reason: '$type in the trust section');
    }
  });

  testWidgets('hidden when the engine has no such route', (tester) async {
    await pumpApps(tester, threeApps()..trustValue = null);
    expect(find.byKey(const Key('trust')), findsNothing);
    expect(find.text('Trust, per kind of app'), findsNothing);
    expect(find.byKey(const Key('app-a-new')), findsOneWidget);
  });

  testWidgets('a failed read hides the section and keeps the list', (tester) async {
    await pumpApps(tester, threeApps()..trustError = const EngineRefused(500, 'server error'));
    expect(find.byKey(const Key('trust')), findsNothing);
    expect(find.byKey(const Key('app-a-new')), findsOneWidget);
  });

  testWidgets('reloads with the list after a run event', (tester) async {
    final fake = await pumpApps(tester, threeApps());
    final before = fake.trustCalls;
    fake.trustValue = TrustView(minRuns: 5, kinds: [trustKind('web-small')]);
    fake.eventsController.add(ev('run_finished', runId: 'r9'));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(fake.trustCalls, greaterThan(before));
    expect(trustTexts(tester), containsAll(['Small web apps', startsWith('0.78: ')]));
  });

  test('kind words', () {
    expect(kindWords(null), 'Kind not recorded (earlier runs)');
    expect(kindWords('web-small'), 'Small web apps');
    expect(kindWords('flutter-android'), 'Android apps (Flutter)');
    expect(kindWords('other'), 'other');
  });
}
