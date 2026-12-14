// W6 (ADR-014 sections 3, 4, 6): the spec approval draws the layouts from their boxes,
// marks an adjusted one, a tap picks one, Approve sends its name; Adjust (shown while
// `adjusts_left > 0`) sends the instruction; with no layouts it says so. The graph view
// draws the `layouts` stage. The result approval shows `wireframe-order` on its own line,
// "for information", and keeps "Checks: all passed" for the gating checks.
import 'dart:ui' as ui;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/approve_result.dart';
import 'package:app_factory_desktop/ui/approve_spec.dart';
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/run_view.dart';
import 'package:app_factory_desktop/ui/wireframe_painter.dart';
import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'banner_test.dart' show expectPlainWords, jargon;
import 'fake_engine_client.dart';
import 'result_details_test.dart' show openDetails;

Map<String, dynamic> box(String id, String role, String label, int col, int span, int row,
        [int rows = 1]) =>
    {'id': id, 'role': role, 'label': label, 'col': col, 'span': span, 'row': row, 'rows': rows};

Map<String, dynamic> layoutJson(String name,
        {bool adjusted = false, int rank = 1, List<Map<String, dynamic>>? boxes}) =>
    {
      'name': name,
      'why': 'Why $name',
      'boxes': boxes ??
          [
            box('b01', 'heading', 'Shopping list', 1, 12, 1),
            box('b02', 'input', 'New item', 1, 9, 2),
            box('b03', 'button', 'Add', 10, 3, 2),
            box('b04', 'list', 'Items', 1, 12, 3, 4),
          ],
      'svg': '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
      'adjusted': adjusted,
      'origin_rank': rank,
    };

SpecPending specWith({List<Map<String, dynamic>>? layouts, int adjustsLeft = 3}) =>
    SpecPending.fromJson({
      'kind': 'spec',
      'spec': {'title': 'Shopping list', 'text': 'A one-page list.'},
      'questions': [],
      'layouts': layouts ??
          [
            layoutJson('Stacked', adjusted: true, rank: 2),
            layoutJson('Top bar', rank: 1),
            layoutJson('Two columns', rank: 3),
          ],
      'adjusts_left': adjustsLeft,
    });

/// Three layouts, none adjusted: nothing comes pre-picked.
List<Map<String, dynamic>> freshLayouts() =>
    [layoutJson('Stacked', rank: 1), layoutJson('Top bar', rank: 2), layoutJson('Two columns', rank: 3)];

Future<FakeEngineClient> pumpSpec(WidgetTester tester, SpecPending spec) async {
  tester.view.physicalSize = const Size(1400, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(home: ApproveSpecScreen(client: fake, runId: 'r1', spec: spec)));
  await tester.pumpAndSettle();
  return fake;
}

/// The engine's graph with ADR-014's `layouts` stage: shape → layouts → approve_spec, and
/// approve_spec → layouts labelled "adjust".
EngineGraph graphWithLayouts() {
  const stages = ['intake', 'shape', 'layouts', 'plan', 'build', 'checks', 'review', 'learn', 'deliver'];
  return EngineGraph(const [
    GraphNode('intake', 'Intake', 'stage'),
    GraphNode('shape', 'Shape', 'stage'),
    GraphNode('layouts', 'Layouts', 'stage'),
    GraphNode('approve_spec', 'Approve spec', 'approval'),
    GraphNode('plan', 'Plan', 'stage'),
    GraphNode('build', 'Build', 'stage'),
    GraphNode('checks', 'Checks', 'stage'),
    GraphNode('review', 'Review', 'stage'),
    GraphNode('approve_result', 'Approve result', 'approval'),
    GraphNode('learn', 'Learn', 'stage'),
    GraphNode('deliver', 'Deliver', 'stage'),
    GraphNode('stopped', 'Stopped', 'end'),
  ], [
    const GraphEdge('intake', 'shape'),
    const GraphEdge('shape', 'layouts'),
    const GraphEdge('layouts', 'approve_spec'),
    const GraphEdge('approve_spec', 'plan', label: 'approve'),
    const GraphEdge('approve_spec', 'layouts', label: 'adjust'),
    const GraphEdge('approve_spec', 'stopped', label: 'reject'),
    const GraphEdge('plan', 'build'),
    const GraphEdge('build', 'checks'),
    const GraphEdge('checks', 'review'),
    const GraphEdge('review', 'build', label: 'fix round'),
    const GraphEdge('review', 'approve_result'),
    const GraphEdge('approve_result', 'deliver', label: 'accept'),
    const GraphEdge('approve_result', 'learn', label: 'correct'),
    const GraphEdge('learn', 'deliver'),
    for (final s in stages) GraphEdge(s, s, label: 'retry', kind: 'retry'),
    for (final s in stages) GraphEdge(s, 'stopped', label: 'cap', kind: 'stop'),
  ]);
}

ResultPending resultWithInfo({required bool passed, String detail = '', bool gatesPass = true}) =>
    ResultPending.fromJson({
      'kind': 'result',
      'build': {'summary': 'round 1: wrote index.html'},
      'checks': {
        'passed': gatesPass,
        'items': [
          {'name': 'index-exists', 'passed': true, 'detail': ''},
          {'name': 'html-valid', 'passed': gatesPass, 'detail': gatesPass ? '' : 'missing title'},
        ],
        'info': [
          {'name': 'wireframe-order', 'passed': passed, 'detail': detail},
        ],
      },
      'findings': [],
      'assumptions': [],
      'cost': {'known_usd': 0.1, 'unknown_calls': 0},
    });

Future<FakeEngineClient> pumpResult(WidgetTester tester, ResultPending r) async {
  tester.view.physicalSize = const Size(1200, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient();
  await tester.pumpWidget(MaterialApp(home: ApproveResultScreen(client: fake, runId: 'r1', result: r)));
  await tester.pumpAndSettle();
  return fake;
}

List<WireframePainter> painters(WidgetTester tester) => [
      for (final c in tester.widgetList<CustomPaint>(find.byType(CustomPaint)))
        if (c.painter is WireframePainter) c.painter! as WireframePainter,
    ];

void main() {
  group('models', () {
    test('the spec payload carries layouts and adjusts left', () {
      final s = specWith();
      expect(s.layouts.map((l) => l.name), ['Stacked', 'Top bar', 'Two columns']);
      expect(s.adjustsLeft, 3);
      final first = s.layouts.first;
      expect(first.adjusted, isTrue);
      expect(first.originRank, 2);
      expect(first.why, 'Why Stacked');
      expect(first.svg, startsWith('<svg'));
      expect(first.boxes, hasLength(4));
      final b = first.boxes[2];
      expect([b.id, b.role, b.label, b.col, b.span, b.row, b.rows], ['b03', 'button', 'Add', 10, 3, 2, 1]);
      expect(first.boxes.last.rows, 4);
    });

    test('an engine before ADR-014 sends no layouts: none, and no adjusts left', () {
      final s = SpecPending.fromJson(const {
        'kind': 'spec',
        'spec': {'title': 'Todo', 'text': 'x'},
        'questions': [],
      });
      expect(s.layouts, isEmpty);
      expect(s.adjustsLeft, 0);
    });

    test('the result payload carries info items beside the gating ones', () {
      final r = resultWithInfo(passed: false, detail: 'missing Add');
      expect(r.checks.map((c) => c.name), ['index-exists', 'html-valid']);
      expect(r.info.single.name, 'wireframe-order');
      expect(r.info.single.passed, isFalse);
      expect(r.info.single.detail, 'missing Add');
    });
  });

  group('wireframe painter', () {
    test('boxes sit on a 12-column grid', () {
      final l = specWith().layouts.first;
      final p = WireframePainter(layout: l, colors: const ColorScheme.light());
      const width = 240.0;
      expect(p.heightFor(width), WireframePainter.rowHeight * 6); // rows 1..6
      final add = p.rectOf(l.boxes[2], width);
      final item = p.rectOf(l.boxes[1], width);
      // col 10, span 3 starts at 9/12 of the width and ends at the right edge.
      expect(add.left, closeTo(width * 9 / 12 + WireframePainter.gap, 0.01));
      expect(add.right, closeTo(width - WireframePainter.gap, 0.01));
      expect(add.top, item.top);
      expect(item.right, lessThan(add.left));
      final list = p.rectOf(l.boxes[3], width);
      expect(list.height, closeTo(4 * WireframePainter.rowHeight - 2 * WireframePainter.gap, 0.01));
    });

    test('it paints every box without error', () {
      final l = specWith().layouts.first;
      final p = WireframePainter(layout: l, colors: const ColorScheme.light());
      final recorder = ui.PictureRecorder();
      p.paint(ui.Canvas(recorder), Size(240, p.heightFor(240)));
      recorder.endRecording().dispose();
    });
  });

  group('spec approval', () {
    testWidgets('draws each layout from its boxes, side by side', (tester) async {
      await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      final ps = painters(tester);
      expect(ps.map((p) => p.layout.name), ['Stacked', 'Top bar', 'Two columns']);
      expect(find.text('Top bar'), findsOneWidget);
      expect(find.text('Why Top bar'), findsOneWidget);
      final a = tester.getTopLeft(find.byKey(const Key('layout-Stacked')));
      final b = tester.getTopLeft(find.byKey(const Key('layout-Top bar')));
      expect(a.dy, b.dy, reason: 'side by side');
      expect(b.dx, greaterThan(a.dx));
      expect(find.text('No layouts this time'), findsNothing);
      expectPlainWords(tester, 'spec approval with layouts');
    });

    testWidgets('an adjusted layout is marked, the others are not', (tester) async {
      await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.descendant(of: find.byKey(const Key('layout-Stacked')), matching: find.text('Adjusted')),
          findsOneWidget);
      expect(find.text('Adjusted'), findsOneWidget);
    });

    testWidgets('a tap picks one; the pick is visible and moves', (tester) async {
      await pumpSpec(tester, specWith(layouts: freshLayouts()));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('Picked'), findsNothing);
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.pump();
      expect(find.descendant(of: find.byKey(const Key('layout-Top bar')), matching: find.text('Picked')),
          findsOneWidget);
      expect(painters(tester).where((p) => p.picked).map((p) => p.layout.name), ['Top bar']);
      await tester.tap(find.byKey(const Key('layout-Two columns')));
      await tester.pump();
      expect(find.text('Picked'), findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('layout-Two columns')), matching: find.text('Picked')),
          findsOneWidget);
    });

    testWidgets('Approve sends the picked layout name', (tester) async {
      final fake = await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      final answer = fake.answers.single.answer;
      expect(answer['decision'], 'approve');
      expect(answer['layout'], 'Top bar');
      expect(answer.containsKey('adjust'), isFalse);
    });

    testWidgets('Approve without a pick sends no layout', (tester) async {
      final fake = await pumpSpec(tester, specWith(layouts: freshLayouts()));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      final answer = fake.answers.single.answer;
      expect(answer['decision'], 'approve');
      expect(answer.containsKey('layout'), isFalse);
    });

    testWidgets('an adjusted layout comes pre-picked; Approve sends it without a tap',
        (tester) async {
      final fake = await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.descendant(of: find.byKey(const Key('layout-Stacked')), matching: find.text('Picked')),
          findsOneWidget);
      expect(find.text('Picked'), findsOneWidget);
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.answer['layout'], 'Stacked');
    });

    testWidgets('no adjusted layout, nothing pre-picked', (tester) async {
      await pumpSpec(tester, specWith(layouts: freshLayouts()));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('Picked'), findsNothing);
    });

    testWidgets('Adjust says plainly that spec changes are not kept', (tester) async {
      await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      const note = 'Adjust redraws the picked layout. Changes to the spec above are not kept; '
          'make them after.';
      expect(find.text(note), findsOneWidget);
      // Near the Adjust field: just above it.
      final noteAt = tester.getRect(find.text(note));
      final fieldAt = tester.getRect(find.byKey(const Key('adjust-text')));
      expect(noteAt.bottom, lessThanOrEqualTo(fieldAt.top));
      expect(fieldAt.top - noteAt.bottom, lessThan(40));
      expectPlainWords(tester, 'spec approval with the adjust note');
    });

    testWidgets('no adjusts left, no adjust note', (tester) async {
      await pumpSpec(tester, specWith(adjustsLeft: 0));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Adjust redraws'), findsNothing);
    });

    testWidgets('Adjust sends only decision, layout and adjust, even after spec edits',
        (tester) async {
      final fake = await pumpSpec(tester, specWith());
      await tester.enterText(find.byKey(const Key('spec-text')), 'An edited spec.');
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.enterText(find.byKey(const Key('adjust-text')), 'Bigger list');
      await tester.pump();
      await tester.tap(find.byKey(const Key('adjust')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.answer, {'decision': 'adjust', 'layout': 'Top bar', 'adjust': 'Bigger list'});
    });

    testWidgets('Reject sends neither layout nor adjust', (tester) async {
      final fake = await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('reject')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.answer, {'decision': 'reject'});
    });

    testWidgets('Adjust sends the picked layout and the instruction', (tester) async {
      final fake = await pumpSpec(tester, specWith(layouts: freshLayouts(), adjustsLeft: 2));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('2 adjusts left'), findsOneWidget);
      bool adjustOn() => tester.widget<ButtonStyleButton>(find.byKey(const Key('adjust'))).onPressed != null;
      expect(adjustOn(), isFalse, reason: 'no layout picked, no instruction');
      await tester.enterText(find.byKey(const Key('adjust-text')), '  Put the button under the field  ');
      await tester.pump();
      expect(adjustOn(), isFalse, reason: 'no layout picked');
      await tester.tap(find.byKey(const Key('layout-Two columns')));
      await tester.pump();
      expect(adjustOn(), isTrue);
      await tester.tap(find.byKey(const Key('adjust')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.kind, 'spec');
      expect(fake.answers.single.answer, {
        'decision': 'adjust',
        'layout': 'Two columns',
        'adjust': 'Put the button under the field',
      });
    });

    testWidgets('a blank instruction cannot be sent', (tester) async {
      await pumpSpec(tester, specWith());
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.enterText(find.byKey(const Key('adjust-text')), '   ');
      await tester.pump();
      expect(tester.widget<ButtonStyleButton>(find.byKey(const Key('adjust'))).onPressed, isNull);
    });

    testWidgets('one adjust left says so', (tester) async {
      await pumpSpec(tester, specWith(adjustsLeft: 1));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('1 adjust left'), findsOneWidget);
      expect(find.byKey(const Key('adjust')), findsOneWidget);
    });

    testWidgets('Adjust is not shown when no adjusts are left', (tester) async {
      await pumpSpec(tester, specWith(adjustsLeft: 0));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('adjust')), findsNothing);
      expect(find.byKey(const Key('adjust-text')), findsNothing);
      expect(painters(tester), hasLength(3));
      // A pick still works.
      await tester.tap(find.byKey(const Key('layout-Stacked')));
      await tester.pump();
      expect(find.text('Picked'), findsOneWidget);
    });

    testWidgets('with no layouts it says "No layouts this time" and offers no Adjust', (tester) async {
      final fake = await pumpSpec(tester, specWith(layouts: [], adjustsLeft: 3));
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      expect(find.text('No layouts this time'), findsOneWidget);
      expect(painters(tester), isEmpty);
      expect(find.byKey(const Key('adjust')), findsNothing);
      await tester.tap(find.byKey(const Key('approve')));
      await tester.pumpAndSettle();
      expect(fake.answers.single.answer.containsKey('layout'), isFalse);
    });

    testWidgets('a refused adjust is shown and the screen stays', (tester) async {
      final fake = await pumpSpec(tester, specWith(adjustsLeft: 1));
      fake.answerError = Exception('adjust limit reached');
      await tester.tap(find.byKey(const Key('next')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('layout-Top bar')));
      await tester.enterText(find.byKey(const Key('adjust-text')), 'Bigger list');
      await tester.pump();
      await tester.tap(find.byKey(const Key('adjust')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('message')), findsOneWidget);
      expect(find.byType(ApproveSpecScreen), findsOneWidget);
    });
  });

  group('stage log words', () {
    setUp(resetSeq);

    test('the adjust approval reads as a redraw, not "Spec adjust"', () {
      final line = eventLine(ev('approval_given',
          stage: 'approve_spec', data: {'kind': 'spec', 'decision': 'adjust', 'by': 'api'}));
      expect(line, 'Layout redrawn on request');
    });

    test('layouts_failed reads "No layouts this time" with its reason', () {
      expect(eventLine(ev('layouts_failed', stage: 'layouts', data: {'reason': 'no valid layout'})),
          'No layouts this time: no valid layout');
      expect(eventLine(ev('layouts_failed', stage: 'layouts', data: {'reason': 'EngineError'})),
          'No layouts this time: EngineError');
      expect(eventLine(ev('layouts_failed', stage: 'layouts')), 'No layouts this time');
    });

    test('layout_picked reads "Layout picked: <name>"', () {
      expect(
          eventLine(ev('layout_picked', stage: 'approve_spec', data: {
            'name': 'Top bar', 'origin_rank': 1, 'adjusted': false, 'adjusts': 0,
          })),
          'Layout picked: Top bar');
    });

    test('the lines use plain words', () {
      for (final e in [
        ev('approval_given', stage: 'approve_spec', data: {'kind': 'spec', 'decision': 'adjust'}),
        ev('layouts_failed', stage: 'layouts', data: {'reason': 'no valid layout'}),
        ev('layout_picked', stage: 'approve_spec', data: {'name': 'Top bar'}),
      ]) {
        final line = eventLine(e);
        expect(jargon.hasMatch(line), isFalse, reason: line);
        expect(line, isNot(contains('_')), reason: line);
      }
    });
  });

  group('graph view', () {
    setUp(resetSeq);

    testWidgets('draws the layouts stage between shape and the spec approval', (tester) async {
      tester.view.physicalSize = const Size(2000, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final graph = graphWithLayouts();
      final fake = FakeEngineClient(graph: graph, views: {
        'r1': RunView(summary: summary('r1', stage: 'layouts'), stages: const []),
      });
      // M14: the diagram is on the run's Details screen.
      await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
      await tester.pumpAndSettle();
      fake.eventsController.add(ev('stage_started', stage: 'shape', data: {'round': 0, 'attempt': 1}));
      fake.eventsController.add(ev('stage_finished', stage: 'shape', data: {
        'round': 0, 'attempt': 1, 'duration_ms': 900, 'outcome': 'ok', 'cost_usd': 0.01, 'unknown_calls': 0,
      }));
      fake.eventsController.add(ev('stage_started', stage: 'layouts', data: {'round': 0, 'attempt': 1}));
      await tester.pumpAndSettle();
      final p = tester.widget<CustomPaint>(find.byKey(const Key('diagram'))).painter! as DiagramPainter;
      expect(p.graph.nodes.map((n) => n.id), contains('layouts'));
      expect(p.current, 'layouts');
      final layout = p.layout;
      expect(layout.column['layouts'], layout.column['shape']! + 1);
      expect(layout.column['approve_spec'], layout.column['layouts']! + 1);
      // "adjust" goes back from the spec approval to layouts: drawn as a loop.
      expect(layout.backEdges.map((e) => '${e.source}->${e.target}'),
          containsAll(['approve_spec->layouts', 'review->build']));
      final rects = [for (final n in graph.nodes) layout.rectOf(n.id)];
      for (var i = 0; i < rects.length; i++) {
        for (var j = i + 1; j < rects.length; j++) {
          expect(rects[i].overlaps(rects[j]), isFalse, reason: 'boxes $i and $j overlap');
        }
      }
      await tester.pumpWidget(MaterialApp(home: RunViewScreen(client: fake, runId: 'r1')));
      await tester.pumpAndSettle();
      fake.eventsController.add(ev('stage_started', stage: 'layouts', data: {'round': 0, 'attempt': 1}));
      await tester.pumpAndSettle();
      // M48 S1: the Now row.
      expect(tester.widget<Text>(find.byKey(const Key('status-now'))).data, 'Layouts');
    });
  });

  group('result approval', () {
    testWidgets('keeps "Checks: all passed" and shows wireframe-order on its own line, passed',
        (tester) async {
      await pumpResult(tester, resultWithInfo(passed: true));
      expect(find.text('Checks: all passed'), findsOneWidget);
      await openDetails(tester); // M14: passing and information-only checks are in Details
      expect(find.byKey(const Key('info-wireframe-order')), findsOneWidget);
      expect(find.text('✓ wireframe-order (for information)'), findsOneWidget);
      // Under the gating checks.
      final gate = tester.getTopLeft(find.text('✓ html-valid'));
      final info = tester.getTopLeft(find.byKey(const Key('info-wireframe-order')));
      expect(info.dy, greaterThan(gate.dy));
      expectPlainWords(tester, 'result approval');
    });

    testWidgets('a failed wireframe-order shows its detail and does not fail the checks',
        (tester) async {
      await pumpResult(tester, resultWithInfo(passed: false, detail: 'missing Add'));
      expect(find.text('Checks: all passed'), findsOneWidget);
      await openDetails(tester);
      expect(find.text('– wireframe-order (for information): missing Add'), findsOneWidget);
      expect(find.textContaining('✗ wireframe-order'), findsNothing);
    });

    testWidgets('no info items, no info line', (tester) async {
      await pumpResult(
          tester,
          ResultPending.fromJson(const {
            'kind': 'result',
            'build': {'summary': 's'},
            'checks': {
              'passed': true,
              'items': [
                {'name': 'index-exists', 'passed': true, 'detail': ''},
              ],
            },
            'cost': {'known_usd': 0.1, 'unknown_calls': 0},
          }));
      expect(find.textContaining('for information'), findsNothing);
    });
  });
}
