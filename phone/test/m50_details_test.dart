// M50 D1, D2: the idea details page in the desktop's look (sketch 4,
// "voice first", docs/milestones/M50/details.png). M55: the voice card is
// the new idea page's composer; the mic dictates in place.
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/new_idea/new_idea_screen.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/speech/speech_setup.dart';
import 'package:app_factory_phone/ui/idea_screen.dart';
import 'package:app_factory_phone/ui/kit.dart';
import 'package:app_factory_phone/ui/status_chip.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'm55_details_voice_test.dart' show HeldSpeech;

/// Ideas and bugs in memory; nothing is written.
class _Backend implements IdeasBackend {
  _Backend(this.ideas, this.rows);
  final List<Idea> ideas;
  final List<Bug> rows;

  @override
  Future<List<Idea>?> cached() async => ideas;
  @override
  Future<List<Idea>> pull() async => ideas;
  @override
  Future<List<Bug>> bugs() async => rows;
  @override
  Future<String> readSpec(Idea idea) async => '';
  @override
  dynamic noSuchMethod(Invocation invocation) => throw UnimplementedError();
}

Idea _idea(String id, IdeaStatus status, {String? repo, String? note}) => Idea(
  id: id,
  name: 'Speedometer',
  slug: 'speedometer',
  folder: 'personal',
  path: 'personal/speedometer.md',
  summary: 'A big, glanceable speed readout for the bike.',
  status: status,
  loggedOn: '2026-12-03',
  updatedOn: '2026-12-12',
  repoUrl: repo,
  note: note,
);

Bug _bug(int id, String title, BugKind kind, String on) => Bug(
  id: id,
  ideaId: 'i-112',
  title: title,
  description: '',
  reportedOn: on,
  status: BugStatus.open,
  kind: kind,
);

void main() {
  late Catalog catalog;
  late SettingsController settings;
  final opened = <BugKind>[];
  final listens = <bool>[];

  Future<void> show(
    WidgetTester tester, {
    IdeaStatus status = IdeaStatus.done,
    bool request = true,
    String? repo = 'https://github.com/me/speedometer',
  }) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    opened.clear();
    listens.clear();
    catalog = Catalog(
      () => _Backend(
        [_idea('i-112', status, repo: repo, note: 'Parked once.')],
        [
          _bug(
            1,
            'Keep the screen on while riding',
            BugKind.feature,
            '2026-12-10',
          ),
          _bug(2, 'Average speed per trip', BugKind.feature, '2026-12-11'),
          _bug(3, 'Speed jumps to 0 in tunnels', BugKind.bug, '2026-12-12'),
        ],
      ),
    );
    settings = SettingsController(MemorySettingsStore(const AppSettings()));
    await catalog.start();
    await tester.pumpWidget(
      MaterialApp(
        home: IdeaScreen(
          id: 'i-112',
          catalog: catalog,
          settings: settings,
          speech: SpeechSetup(HeldSpeech()),
          request: request
              ? (target, {required report, listen = false}) {
                  opened.add(report);
                  listens.add(listen);
                  return NewIdeaScreen(
                    catalog: catalog,
                    target: target,
                    report: report,
                    refine: (text, {edits = const {}}) =>
                        throw UnimplementedError(),
                  );
                }
              : null,
        ),
      ),
    );
    await tester.pump();
  }

  testWidgets('D1: the bar: back, the title, the repo icon', (tester) async {
    await show(tester);
    expect(find.byKey(IdeaScreen.backKey), findsOneWidget);
    expect(
      tester.widget<Text>(find.byKey(IdeaScreen.titleKey)).data,
      'Speedometer',
    );
    expect(find.byType(NavyPage), findsOneWidget);
    // The white card starts right under the bar.
    final bar = tester.getBottomLeft(find.byKey(IdeaScreen.titleKey));
    final card = tester.getTopLeft(find.byType(WhiteCard));
    expect(card.dy - bar.dy, lessThan(40));
    expect(card.dy, lessThan(80));
  });

  testWidgets('D1: no repo, no repo icon', (tester) async {
    await show(tester, repo: null);
    expect(find.byKey(IdeaScreen.repoKey), findsNothing);
  });

  testWidgets('D1: the repo icon copies the link and says so in the title', (
    tester,
  ) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String?;
        }
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    await show(tester);
    await tester.tap(find.byKey(IdeaScreen.repoKey));
    await tester.pump();
    expect(copied, 'https://github.com/me/speedometer');
    expect(find.text('Repo link copied'), findsOneWidget);
    expect(find.byType(SnackBar), findsNothing);
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('Repo link copied'), findsNothing);
    expect(find.text('Speedometer'), findsOneWidget);
  });

  testWidgets('D1: chip, id, folder and date spaced around', (tester) async {
    await show(tester);
    final row = find.byKey(IdeaScreen.factsKey);
    final parts = [
      find.descendant(of: row, matching: find.byType(StatusChip)),
      find.descendant(of: row, matching: find.text('i-112')),
      find.descendant(of: row, matching: find.text('personal')),
      find.descendant(of: row, matching: find.text('logged 03.12.26')),
    ];
    // Space around: equal gaps between parts, half a gap at each end.
    final rs = [for (final p in parts) tester.getRect(p)];
    final r = tester.getRect(row);
    final gaps = [for (var i = 1; i < 4; i++) rs[i].left - rs[i - 1].right];
    for (final g in gaps) {
      expect(g, moreOrLessEquals(gaps.first, epsilon: 1));
    }
    expect(
      rs.first.left - r.left,
      moreOrLessEquals(gaps.first / 2, epsilon: 1),
    );
    expect(
      r.right - rs.last.right,
      moreOrLessEquals(gaps.first / 2, epsilon: 1),
    );
  });

  testWidgets('D1: the summary at 16.5 px, selectable; the note', (
    tester,
  ) async {
    await show(tester);
    final summary = tester.widget<SelectableText>(
      find.byKey(IdeaScreen.summaryKey),
    );
    expect(summary.style?.fontSize, 16.5);
    final note = find.descendant(
      of: find.byKey(IdeaScreen.noteKey),
      matching: find.text('Parked once.'),
    );
    expect(tester.widget<Text>(note).style?.fontStyle, FontStyle.italic);
  });

  testWidgets('D1: fixes and features as pearl rows, newest first', (
    tester,
  ) async {
    await show(tester);
    expect(find.text('Fixes and features'), findsOneWidget);
    expect(find.text('3 sent'), findsOneWidget);
    final rows = find.byType(PearlRow);
    expect(rows, findsNWidgets(3));
    final first = rows.first;
    expect(
      find.descendant(
        of: first,
        matching: find.text('Speed jumps to 0 in tunnels'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: first,
        matching: find.byIcon(Icons.bug_report_outlined),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(of: first, matching: find.text('Sent · 12.12.26')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: rows.last, matching: find.byIcon(Icons.add_task)),
      findsOneWidget,
    );
  });

  testWidgets('D2: the voice card: a 40 px switcher, the line, the mic', (
    tester,
  ) async {
    await show(tester);
    final card = find.byKey(IdeaScreen.voiceCardKey);
    expect(tester.widget(card), isA<GlassCard>());
    expect(tester.getSize(find.byKey(IdeaScreen.switcherKey)).height, 40);
    expect(find.text('Say what goes wrong'), findsOneWidget);
    expect(
      find.descendant(of: card, matching: find.byType(SilverMic)),
      findsOneWidget,
    );
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).radius, 48);
    // The card sits at the bottom, under the white card.
    expect(
      tester.getTopLeft(card).dy,
      greaterThan(tester.getBottomLeft(find.byType(WhiteCard)).dy),
    );
    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    expect(find.text('Say what to add'), findsOneWidget);
    expect(find.text('Say what goes wrong'), findsNothing);
    // The old buttons are gone.
    expect(find.text('Send a fix'), findsNothing);
    expect(find.text('Ask for a feature'), findsNothing);
  });

  // M55 D1 replaced "the mic opens the fix page, or the feature page": the
  // mic now dictates here (m55_details_voice_test.dart has the rest).
  testWidgets('D2: the mic listens on this page, for a fix or a feature', (
    tester,
  ) async {
    await show(tester);
    await tester.tap(find.byKey(IdeaScreen.sendFixKey));
    await tester.pump();
    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isTrue);
    await tester.tap(find.byKey(IdeaScreen.sendFixKey));
    await tester.pumpAndSettle();
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isFalse);

    await tester.tap(find.byKey(Switcher.keyFor('Feature')));
    await tester.pump();
    await tester.tap(find.byKey(IdeaScreen.askFeatureKey));
    await tester.pump();
    expect(find.byType(NewIdeaScreen), findsNothing);
    expect(tester.widget<SilverMic>(find.byType(SilverMic)).listening, isTrue);
    await tester.tap(find.byKey(IdeaScreen.askFeatureKey));
    await tester.pumpAndSettle();
    // The fix or feature page is never opened, only asked for its settings.
    expect(listens, everyElement(isFalse));
  });

  testWidgets('D2: no voice card for a merged idea', (tester) async {
    await show(tester, status: IdeaStatus.merged);
    expect(find.byKey(IdeaScreen.voiceCardKey), findsNothing);
    expect(find.byType(SilverMic), findsNothing);
    expect(find.byType(WhiteCard), findsOneWidget);
  });

  testWidgets('D2: no voice card without a request page', (tester) async {
    await show(tester, request: false);
    expect(find.byKey(IdeaScreen.voiceCardKey), findsNothing);
  });
}
