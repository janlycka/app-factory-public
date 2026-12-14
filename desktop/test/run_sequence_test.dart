import 'dart:ui' show Paragraph, PointerDeviceKind;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/run_progress.dart';
import 'package:app_factory_desktop/ui/run_details.dart' show showStageLog;
import 'package:app_factory_desktop/ui/diagram_painter.dart';
import 'package:app_factory_desktop/ui/document_dialog.dart';

import 'run_pane_host.dart';

import 'package:app_factory_desktop/ui/words.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_engine_client.dart';

final sequence = find.byKey(const Key('sequence'));
final flow = find.byKey(const Key('diagram'));

DateTime at(int seconds) => DateTime.utc(2026, 12, 4, 20, 0, seconds);

EngineGraph graphWithLayouts() {
  final graph = engineGraph();
  return EngineGraph(
    [
      for (final node in graph.nodes) ...[
        if (node.id == 'approve_spec')
          const GraphNode('layouts', 'Layouts', 'stage'),
        node,
      ],
    ],
    [
      for (final edge in graph.edges)
        if (edge.source == 'shape' && edge.target == 'approve_spec') ...[
          const GraphEdge('shape', 'layouts'),
          const GraphEdge('layouts', 'approve_spec'),
        ] else
          edge,
      const GraphEdge('approve_spec', 'layouts', label: 'adjust'),
    ],
  );
}

StageRow row(String stage, int seconds, {int round = 0, int attempt = 1}) =>
    StageRow(
      stage: stage,
      round: round,
      attempt: attempt,
      startedAt: at(seconds),
      endedAt: at(seconds + 1),
      durationMs: 1000,
      cost: const Cost(0, 0),
      outcome: 'ok',
    );

EngineEvent event(
  int seconds,
  String type, {
  String? stage,
  Map<String, dynamic> data = const {},
}) => EngineEvent(
  seq: seconds + 1,
  runId: 'r1',
  at: at(seconds),
  type: type,
  stage: stage,
  data: data,
);

Future<FakeEngineClient> openDetails(
  WidgetTester tester, {
  List<StageRow> stages = const [],
  RunView? view,
  EngineGraph? graph,
  Size window = const Size(1000, 900),
}) async {
  tester.view.physicalSize = window;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final fake = FakeEngineClient(
    graph: graph ?? graphWithLayouts(),
    views: {'r1': view ?? RunView(summary: summary('r1'), stages: stages)},
  );
  await tester.pumpWidget(
    MaterialApp(
      theme: ThemeData(platform: TargetPlatform.linux),
      home: RunPaneHost(client: fake, runId: 'r1'),
    ),
  );
  await tester.pumpAndSettle();
  // M54 S1: the sequence shows when chosen on the Chart / Sequence pill.
  await tester.tap(find.byKey(const Key('show-sequence')));
  await tester.pumpAndSettle();
  return fake;
}

Future<void> send(
  WidgetTester tester,
  FakeEngineClient fake,
  List<EngineEvent> events,
) async {
  for (final event in events) {
    fake.eventsController.add(event);
  }
  await tester.pumpAndSettle();
}

List<Invocation> drawing(
  WidgetTester tester,
  Symbol operation, {
  Finder? target,
}) {
  target ??= sequence;
  final canvas = TestRecordingCanvas();
  tester
      .widget<CustomPaint>(target)
      .painter!
      .paint(canvas, tester.getSize(target));
  return [
    for (final call in canvas.invocations)
      if (call.invocation.memberName == operation) call.invocation,
  ];
}

/// M54 C1: the flow's stages are dots (filled circles), no longer boxes.
List<Rect> flowBoxes(WidgetTester tester) => [
  for (final call in drawing(tester, #drawCircle, target: flow))
    if ((call.positionalArguments[2] as Paint).style == PaintingStyle.fill)
      Rect.fromCircle(
        center: call.positionalArguments.first as Offset,
        radius: call.positionalArguments[1] as double,
      ),
];

List<Paragraph> paragraphs(WidgetTester tester) => [
  for (final call in drawing(tester, #drawParagraph))
    call.positionalArguments.first as Paragraph,
];

class _ParagraphMetricsCanvas extends TestRecordingCanvas {
  final ellipsised = <bool>[];

  @override
  void drawParagraph(Paragraph paragraph, Offset offset) {
    ellipsised.add(paragraph.didExceedMaxLines);
  }
}

List<(Offset, Offset)> lines(WidgetTester tester) => [
  for (final call in drawing(tester, #drawLine))
    (
      call.positionalArguments[0] as Offset,
      call.positionalArguments[1] as Offset,
    ),
];

List<(Offset, Offset)> arrows(WidgetTester tester) =>
    lines(tester).where((line) => line.$1.dy == line.$2.dy).toList();

List<CustomPainterSemantics> labels(WidgetTester tester) => tester
    .widget<CustomPaint>(sequence)
    .painter!
    .semanticsBuilder!(tester.getSize(sequence));

ScrollPosition scrollPosition(WidgetTester tester, Axis axis) {
  final scrolls = find.ancestor(
    of: sequence,
    matching: find.byType(Scrollable),
  );
  return tester
      .stateList<ScrollableState>(scrolls)
      .firstWhere((s) => axisDirectionToAxis(s.axisDirection) == axis)
      .position;
}

/// Where S1 puts a node's lifeline: the centre x of its box; a side-row node (row 1 or
/// more, Stopped) 12 px to the right of it, so it never lies on the line of the node above
/// it (M18 close-out item 7).
double expectedX(DiagramLayout layout, String id) =>
    layout.rectOf(id).center.dx + (layout.row[id]! >= 1 ? 12 : 0);

double x(FakeEngineClient fake, String stage) =>
    expectedX(DiagramLayout.of(fake.graphValue), stage);

/// The vertical lines of the sequence, by x: one segment for a solid lifeline, several
/// for a dashed one.
Map<double, int> verticalSegments(WidgetTester tester) {
  final out = <double, int>{};
  for (final line in lines(tester)) {
    if (line.$1.dx == line.$2.dx) out[line.$1.dx] = (out[line.$1.dx] ?? 0) + 1;
  }
  return out;
}

List<double> lifelineXs(WidgetTester tester) =>
    verticalSegments(tester).keys.toList();

Future<void> tapPaint(WidgetTester tester, Offset point) async {
  final box = tester.renderObject<RenderBox>(sequence);
  await tester.tapAt(box.localToGlobal(point));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'S1 lifelines align with every box and share the horizontal scroll',
    (tester) async {
      final fake = await openDetails(
        tester,
        stages: [
          row('intake', 0),
          for (var i = 1; i <= 30; i++)
            row(i.isOdd ? 'build' : 'review', i * 2, round: i),
        ],
      );
      final flowPainter =
          tester.widget<CustomPaint>(flow).painter! as DiagramPainter;
      final boxes = flowBoxes(tester);
      expect(boxes, [
        for (final node in fake.graphValue.nodes)
          flowPainter.layout.rectOf(node.id),
      ]);
      expect(
        lifelineXs(tester),
        unorderedEquals([
          for (final node in fake.graphValue.nodes)
            closeTo(expectedX(flowPainter.layout, node.id), 0.5),
        ]),
      );
      final horizontal = scrollPosition(tester, Axis.horizontal);
      final flowOrigin = tester.getTopLeft(flow);
      final sequenceOrigin = tester.getTopLeft(sequence);
      expect(
        sequenceOrigin.dy,
        greaterThanOrEqualTo(tester.getBottomLeft(flow).dy),
      );
      expect(sequenceOrigin.dx, closeTo(flowOrigin.dx, 0.5));
      // M54 C1: the dots are narrower than the boxes were; 60 px of scroll is left.
      horizontal.jumpTo(60);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(flow).dx, flowOrigin.dx - 60);
      expect(tester.getTopLeft(sequence).dx, sequenceOrigin.dx - 60);
      final mouse = TestPointer(1, PointerDeviceKind.mouse);
      await tester.sendEventToBinding(
        mouse.hover(sequenceOrigin + const Offset(300, 100)),
      );
      await tester.sendEventToBinding(mouse.scroll(const Offset(0, 100)));
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(flow).dy, flowOrigin.dy);
      expect(tester.getTopLeft(sequence).dy, sequenceOrigin.dy - 100);
      expect(horizontal.pixels, 60);
    },
  );

  testWidgets(
    'the sequence thumb is painted at the visible right edge at 800 px',
    (tester) async {
      await openDetails(
        tester,
        window: const Size(800, 900),
        stages: [for (var i = 0; i < 40; i++) row('build', i, round: i)],
      );
      final vertical = scrollPosition(tester, Axis.vertical);
      expect(vertical.maxScrollExtent, greaterThan(100));
      vertical.jumpTo(100);
      scrollPosition(tester, Axis.horizontal).jumpTo(200);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      final thumbs = <Rect>[];
      final painters = find.byWidgetPredicate(
        (w) => w is CustomPaint && w.foregroundPainter is ScrollbarPainter,
      );
      for (final element in painters.evaluate()) {
        final box = element.renderObject! as RenderBox;
        final canvas = TestRecordingCanvas();
        (element.widget as CustomPaint).foregroundPainter!.paint(
          canvas,
          box.size,
        );
        for (final call in canvas.invocations) {
          final invocation = call.invocation;
          final rect = switch (invocation.memberName) {
            #drawRect => invocation.positionalArguments.first as Rect,
            #drawRRect =>
              (invocation.positionalArguments.first as RRect).outerRect,
            _ => null,
          };
          if (rect != null &&
              rect.height > rect.width &&
              (invocation.positionalArguments[1] as Paint).color.a > 0) {
            thumbs.add(rect.shift(box.localToGlobal(Offset.zero)));
          }
        }
      }
      expect(thumbs, hasLength(1));
      final thumb = thumbs.single;
      expect(thumb.left, greaterThan(780));
      expect(thumb.right, lessThanOrEqualTo(800));
      expect(thumb.top, greaterThan(tester.getBottomLeft(flow).dy));
      final mouse = TestPointer(1, PointerDeviceKind.mouse);
      await tester.sendEventToBinding(mouse.hover(thumb.center));
      await tester.sendEventToBinding(mouse.down(thumb.center));
      await tester.sendEventToBinding(
        mouse.move(thumb.center + const Offset(0, 25)),
      );
      await tester.sendEventToBinding(
        mouse.move(thumb.center + const Offset(0, 50)),
      );
      await tester.sendEventToBinding(mouse.up());
      await tester.pumpAndSettle();
      expect(vertical.pixels, greaterThan(100));
    },
  );

  testWidgets('every flow box is reachable in a 400 px high window', (
    tester,
  ) async {
    final graph = graphWithLayouts();
    await openDetails(
      tester,
      window: const Size(800, 400),
      graph: EngineGraph(
        [...graph.nodes, const GraphNode('another_end', 'Another end', 'end')],
        [...graph.edges, const GraphEdge('approve_spec', 'another_end')],
      ),
      stages: [row('intake', 0)],
    );
    final boxes = flowBoxes(tester);
    expect(boxes.last.shift(tester.getTopLeft(flow)).bottom, greaterThan(400));
    for (final box in boxes) {
      expect(box.bottom, lessThanOrEqualTo(tester.getSize(flow).height));
    }
    expect(
      scrollPosition(tester, Axis.vertical).viewportDimension,
      greaterThanOrEqualTo(160),
    );
    final scrolls = find.ancestor(
      of: sequence,
      matching: find.byType(Scrollable),
    );
    final vertical = tester
        .stateList<ScrollableState>(scrolls)
        .where((s) => axisDirectionToAxis(s.axisDirection) == Axis.vertical)
        .last
        .position;
    expect(vertical.maxScrollExtent, greaterThan(0));
    final horizontal = scrollPosition(tester, Axis.horizontal);
    final bodyTop = tester
        .getTopLeft(find.byKey(const Key('run-pane')))
        .dy; // M27 N3: the view's own top
    for (final box in boxes) {
      horizontal.jumpTo(
        (box.center.dx - 400).clamp(0, horizontal.maxScrollExtent),
      );
      final bottom = tester.getTopLeft(flow).dy + vertical.pixels + box.bottom;
      vertical.jumpTo((bottom - 390).clamp(0, vertical.maxScrollExtent));
      await tester.pumpAndSettle();
      final visible = box.shift(tester.getTopLeft(flow));
      expect(visible.top, greaterThanOrEqualTo(bodyTop));
      expect(visible.bottom, lessThanOrEqualTo(400));
      expect(visible.left, greaterThanOrEqualTo(0));
      expect(visible.right, lessThanOrEqualTo(800));
    }
  });

  testWidgets(
    'S2 one step per start, in order, with fix and adjust pointing left',
    (tester) async {
      final fake = await openDetails(
        tester,
        stages: [
          row('review', 50),
          row('intake', 0),
          row('layouts', 30, attempt: 2),
          row('shape', 10),
          row('layouts', 20),
          row('approve_spec', 25),
          row('build', 40),
          row('build', 60, round: 1),
        ],
      );
      await send(tester, fake, [
        event(0, 'stage_started', stage: 'intake'),
        event(60, 'stage_started', stage: 'build', data: {'round': 1}),
      ]);
      final dots = drawing(tester, #drawCircle);
      expect(dots, hasLength(1));
      expect(
        (dots.single.positionalArguments.first as Offset).dx,
        x(fake, 'intake'),
      );
      final shafts = arrows(tester);
      expect(shafts.map((line) => (line.$1.dx, line.$2.dx)), [
        (x(fake, 'intake'), x(fake, 'shape')),
        (x(fake, 'shape'), x(fake, 'layouts')),
        (x(fake, 'layouts'), x(fake, 'approve_spec')),
        (x(fake, 'approve_spec'), x(fake, 'layouts')),
        (x(fake, 'layouts'), x(fake, 'build')),
        (x(fake, 'build'), x(fake, 'review')),
        (x(fake, 'review'), x(fake, 'build')),
      ]);
      for (final shaft in shafts) {
        final head = lines(tester)
            .where((line) => line.$1 == shaft.$2 && line.$1.dy != line.$2.dy);
        expect(head, hasLength(2));
        expect(
          head.every(
            (line) =>
                (line.$2.dx - shaft.$2.dx).sign ==
                (shaft.$1.dx - shaft.$2.dx).sign,
          ),
          isTrue,
        );
      }
      expect(
        shafts.map((line) => line.$1.dy),
        orderedEquals(shafts.map((line) => line.$1.dy).toList()..sort()),
      );
    },
  );

  testWidgets(
    'S3 time, edge words, duration and outcome fit on separate rows',
    (tester) async {
      await openDetails(
        tester,
        stages: [
          row('intake', 0),
          row('shape', 5),
          row('layouts', 10),
          row('approve_spec', 15),
          row('layouts', 20, attempt: 2),
          row('approve_spec', 25, attempt: 2),
          row('plan', 30),
          row('review', 35),
          row('build', 40, round: 1),
          row('approve_result', 45),
          row('learn', 50),
          row('approve_result', 55, attempt: 2),
          row('deliver', 60),
        ],
      );
      final painted = labels(tester);
      const words = [
        'Intake',
        'Shape',
        'Layouts',
        'Approve spec',
        'adjust',
        'Approve spec',
        'approve',
        'Review',
        'fix round',
        'Approve result',
        'correct',
        'Approve result',
        'accept',
      ];
      expect(painted, hasLength(words.length));
      expect(drawing(tester, #drawParagraph), hasLength(words.length));
      for (var i = 0; i < words.length; i++) {
        final label = painted[i];
        expect(
          label.properties.label,
          '${clockWords(at(i * 5))}  ${words[i]} · 1.0 s · ok',
        );
        if (i > 0) {
          expect(
            label.rect.top - painted[i - 1].rect.top,
            greaterThanOrEqualTo(28),
          );
          expect(label.rect.overlaps(painted[i - 1].rect), isFalse);
        }
      }
    },
  );

  testWidgets(
    'S3 a wait caption and an ellipsised edge label occupy separate rows',
    (tester) async {
      final base = graphWithLayouts();
      final longLabel = List.filled(80, 'approve').join(' ');
      final fake = await openDetails(
        tester,
        graph: EngineGraph(base.nodes, [
          for (final edge in base.edges)
            if (edge.source == 'approve_spec' && edge.target == 'plan')
              GraphEdge('approve_spec', 'plan', label: longLabel)
            else
              edge,
        ]),
        stages: [row('intake', 0), row('approve_spec', 15), row('plan', 25)],
      );
      await send(tester, fake, [
        event(
          10,
          'waiting_for_approval',
          stage: 'approve_spec',
          data: {'kind': 'spec'},
        ),
        event(
          14,
          'approval_given',
          data: {'kind': 'spec', 'decision': 'approve'},
        ),
      ]);
      final captions = labels(tester);
      expect(captions, hasLength(4));
      expect(captions[1].properties.label, endsWith('waiting for you'));
      expect(captions.last.properties.label, contains(longLabel));
      final canvas = _ParagraphMetricsCanvas();
      tester
          .widget<CustomPaint>(sequence)
          .painter!
          .paint(canvas, tester.getSize(sequence));
      expect(canvas.ellipsised, [false, false, false, true]);
      final width = tester.getSize(sequence).width;
      for (var i = 0; i < captions.length; i++) {
        final rect = captions[i].rect;
        expect(rect.left, greaterThanOrEqualTo(0));
        expect(rect.right, lessThanOrEqualTo(width));
        if (i == 0) continue;
        final previous = captions[i - 1].rect;
        expect(rect.top - previous.top, greaterThanOrEqualTo(28));
        expect(rect.overlaps(previous), isFalse);
      }
    },
  );

  testWidgets(
    'S4 approval waits stay on their line and a stopped run ends at Stopped',
    (tester) async {
      final fake = await openDetails(
        tester,
        stages: [row('intake', 0), row('shape', 5)],
      );
      await send(tester, fake, [
        event(
          10,
          'waiting_for_approval',
          stage: 'approve_spec',
          data: {'kind': 'spec'},
        ),
      ]);
      Rect waitBar() =>
          (drawing(tester, #drawRRect).single.positionalArguments.first
                  as RRect)
              .outerRect;
      final open = waitBar();
      expect(open.center.dx, x(fake, 'approve_spec'));
      expect(labels(tester).last.properties.label, contains('waiting for you'));
      expect(labels(tester).last.properties.label, contains('now'));
      await send(tester, fake, [
        event(
          25,
          'approval_given',
          data: {'kind': 'spec', 'decision': 'reject'},
        ),
        event(26, 'stage_started', stage: 'approve_spec'),
        event(27, 'stage_finished', stage: 'approve_spec'),
        event(30, 'run_stopped', data: {'reason': 'Spec rejected'}),
        event(31, 'run_finished', data: {'outcome': 'stopped'}),
      ]);
      final closed = waitBar();
      expect(closed.center.dx, open.center.dx);
      expect(closed.top, open.top);
      expect(closed.bottom, lessThan(arrows(tester)[1].$1.dy));
      final caption = labels(tester)
          .singleWhere((s) => s.properties.label!.contains('waiting for you'));
      expect(caption.properties.label, contains(clockWords(at(10))));
      expect(caption.properties.label, contains(clockWords(at(25))));
      expect(arrows(tester).last.$1.dx, x(fake, 'approve_spec'));
      expect(arrows(tester).last.$2.dx, x(fake, 'stopped'));
      expect(arrows(tester), hasLength(3));
    },
  );

  testWidgets(
    'S4 a snapshot wait ends on answer even without a replayed wait',
    (tester) async {
      final snapshot = summary('r1', status: 'waiting');
      final fake = await openDetails(
        tester,
        view: RunView(
          summary: snapshot,
          stages: [row('intake', 0), row('shape', 5)],
          waitingFor: 'spec',
        ),
      );
      String? waitCaption() => labels(tester)
          .singleWhere((s) => s.properties.label!.contains('waiting for you'))
          .properties
          .label;

      expect(waitCaption(), contains('${clockWords(snapshot.updatedAt)}–now'));
      await send(tester, fake, [
        event(
          65,
          'approval_given',
          data: {'kind': 'spec', 'decision': 'reject'},
        ),
        event(66, 'stage_started', stage: 'approve_spec'),
        event(67, 'run_finished', data: {'outcome': 'stopped'}),
      ]);
      expect(
        waitCaption(),
        contains('${clockWords(snapshot.updatedAt)}–${clockWords(at(65))}'),
      );
      expect(arrows(tester).last.$2.dx, x(fake, 'stopped'));
    },
  );

  testWidgets('a resumed run delivers from the last real stage', (
    tester,
  ) async {
    final fake = await openDetails(
      tester,
      stages: [row('intake', 0), row('shape', 5)],
    );
    await send(tester, fake, [
      event(10, 'run_stopped', data: {'reason': 'Paused by request'}),
      event(15, 'run_resumed'),
      event(20, 'stage_started', stage: 'deliver'),
      event(21, 'stage_finished', stage: 'deliver'),
      event(22, 'run_finished', data: {'outcome': 'delivered'}),
    ]);
    expect(arrows(tester).map((shaft) => (shaft.$1.dx, shaft.$2.dx)), [
      (x(fake, 'intake'), x(fake, 'shape')),
      (x(fake, 'shape'), x(fake, 'stopped')),
      (x(fake, 'shape'), x(fake, 'deliver')),
    ]);
    await tapPaint(
      tester,
      labels(tester)
          .singleWhere((s) => s.properties.label!.endsWith('Stopped'))
          .rect
          .center,
    );
    expect(find.byType(DocumentDialog), findsOneWidget);
    expect(find.text('Run resumed'), findsOneWidget);
    expect(find.textContaining('Run finished'), findsNothing);
  });

  testWidgets(
    'stop, resume and stop keeps both stops and their own log lines',
    (tester) async {
      final fake = await openDetails(
        tester,
        stages: [row('intake', 0), row('shape', 5)],
      );
      await send(tester, fake, [
        event(10, 'run_stopped', data: {'reason': 'First reason'}),
        event(11, 'run_finished', data: {'outcome': 'stopped'}),
        event(15, 'run_resumed'),
        event(20, 'run_stopped', data: {'reason': 'Second reason'}),
        event(21, 'run_finished', data: {'outcome': 'stopped'}),
      ]);
      final stops = labels(tester)
          .where((s) => s.properties.label!.endsWith('Stopped'))
          .toList();
      expect(stops, hasLength(2));
      expect(
        arrows(tester).skip(1).map((shaft) => (shaft.$1.dx, shaft.$2.dx)),
        [
          (x(fake, 'shape'), x(fake, 'stopped')),
          (x(fake, 'shape'), x(fake, 'stopped')),
        ],
      );
      await tapPaint(tester, stops.first.rect.center);
      expect(find.text('Run stopped: First reason'), findsOneWidget);
      expect(find.text('Run finished: stopped'), findsOneWidget);
      expect(find.text('Run resumed'), findsOneWidget);
      expect(find.text('Run stopped: Second reason'), findsNothing);
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();
      await tapPaint(tester, stops.last.rect.center);
      expect(find.text('Run stopped: Second reason'), findsOneWidget);
      expect(find.text('Run finished: stopped'), findsOneWidget);
      expect(find.text('Run resumed'), findsNothing);
    },
  );

  testWidgets(
    'S5 arrow and label open the attempt details and its own log lines',
    (tester) async {
      final fake = await openDetails(
        tester,
        stages: [row('intake', 0), row('review', 5)],
      );
      await send(tester, fake, [
        event(
          10,
          'stage_started',
          stage: 'build',
          data: {'round': 1, 'attempt': 1},
        ),
        event(
          11,
          'done_refused',
          stage: 'build',
          data: {
            'failing': ['old'],
          },
        ),
        event(
          12,
          'stage_finished',
          stage: 'build',
          data: {'round': 1, 'attempt': 1},
        ),
        event(
          14,
          'stage_started',
          stage: 'build',
          data: {'round': 1, 'attempt': 2},
        ),
        event(
          15,
          'done_refused',
          stage: 'build',
          data: {
            'failing': ['c2'],
          },
        ),
        event(
          16,
          'stage_finished',
          stage: 'build',
          data: {
            'round': 1,
            'attempt': 2,
            'duration_ms': 2000,
            'cost_usd': 0.25,
            'outcome': 'failed',
            'error': 'Build failed to finish',
          },
        ),
        event(17, 'guard_stop', stage: 'build', data: {'kind': 'stall'}),
        event(
          18,
          'waiting_for_approval',
          stage: 'approve_result',
          data: {'kind': 'result'},
        ),
        event(
          20,
          'approval_given',
          data: {'kind': 'result', 'decision': 'accept'},
        ),
        event(21, 'stage_started', stage: 'approve_result'),
      ]);
      final horizontal = scrollPosition(tester, Axis.horizontal);
      horizontal.jumpTo(150);
      await tester.pumpAndSettle();
      final shaft = arrows(tester)[1];
      await tapPaint(tester, Offset.lerp(shaft.$1, shaft.$2, 0.5)!);
      final dialog = find.byType(DocumentDialog);
      expect(dialog, findsOneWidget);
      expect(
        find.descendant(of: dialog, matching: find.text('1')),
        findsNWidgets(2),
      );
      expect(
        find.text('Build said it was done; criteria still failing: old'),
        findsOneWidget,
      );
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(dialog, findsNothing);

      await tapPaint(
        tester,
        labels(tester)
            .singleWhere(
              (s) => s.properties.label!.startsWith(clockWords(at(14))),
            )
            .rect
            .center,
      );
      for (final value in [
        'Stage',
        'Build',
        'Round',
        '1',
        'Attempt',
        '2',
        'Started',
        clockWords(at(14)),
        'Finished',
        clockWords(at(16)),
        'Duration',
        '2.0 s',
        'Cost',
        '\$0.25',
        'Outcome',
        'failed',
        'Error',
        'Build failed to finish',
        'Build said it was done; criteria still failing: c2',
        'Build stopped: no new criterion passed for a while',
      ]) {
        expect(
          find.descendant(of: dialog, matching: find.text(value)),
          findsOneWidget,
          reason: value,
        );
      }
      expect(
        find.text('Build said it was done; criteria still failing: old'),
        findsNothing,
      );
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();
      expect(dialog, findsNothing);

      horizontal.jumpTo(horizontal.maxScrollExtent);
      await tester.pumpAndSettle();
      await tapPaint(tester, labels(tester).last.rect.center);
      expect(
        find.descendant(of: dialog, matching: find.text('Result accepted')),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: dialog,
          matching: find.text('Waiting for your answer on the result'),
        ),
        findsOneWidget,
      );
    },
  );

  testWidgets('S6 Stage log opens the same lines newest first', (tester) async {
    final fake = await openDetails(tester);
    final history = [
      event(0, 'run_started'),
      event(1, 'stage_started', stage: 'shape'),
      event(2, 'model_call', stage: 'shape'),
      event(
        3,
        'stage_finished',
        stage: 'shape',
        data: {'duration_ms': 2000, 'cost_usd': 0.25},
      ),
    ];
    await send(tester, fake, history);
    final log = find.byKey(const Key('log'));
    expect(log, findsNothing);
    // M62: the Stage log button moved to the glass pane (m62_run_pane_test.dart taps it);
    // here the same dialog, opened over this pane with the same progress.
    var progress = const RunProgress();
    for (final e in history) {
      progress = progress.apply(e);
    }
    showStageLog(
      tester.element(find.byType(RunPaneHost)),
      ValueNotifier(progress),
      fake.graphValue,
    );
    await tester.pumpAndSettle();
    expect(find.byType(DocumentDialog), findsOneWidget);
    final tiles = tester.widgetList<ListTile>(
      find.descendant(of: log, matching: find.byType(ListTile)),
    );
    expect(tiles.map((tile) => (tile.title! as Text).data), [
      for (final e in [history[3], history[1], history[0]])
        eventLine(e, fake.graphValue),
    ]);
    expect(tiles.map((tile) => (tile.leading! as Text).data), [
      for (final e in [history[3], history[1], history[0]]) clockWords(e.at),
    ]);
  });

  testWidgets(
    'S5 a tap after a vertical jump opens the step at the scrolled position',
    (tester) async {
      await openDetails(
        tester,
        stages: [
          row('intake', 0),
          for (var i = 1; i <= 30; i++) row('shape', i * 2, attempt: i),
        ],
      );
      scrollPosition(tester, Axis.vertical).jumpTo(100);
      await tester.pumpAndSettle();
      final start = clockWords(at(12));
      final target = labels(tester)
          .singleWhere((s) => s.properties.label!.startsWith(start));
      await tapPaint(tester, target.rect.center);
      final dialog = find.byType(DocumentDialog);
      expect(dialog, findsOneWidget);
      expect(
        find.descendant(of: dialog, matching: find.text(start)),
        findsOneWidget,
      );
      expect(
        find.descendant(of: dialog, matching: find.text('6')),
        findsOneWidget,
      );
    },
  );

  testWidgets('empty fields in a step dialog use a hyphen', (tester) async {
    final fake = await openDetails(tester);
    await send(tester, fake, [event(0, 'stage_started', stage: 'intake')]);
    await tapPaint(tester, labels(tester).single.rect.center);
    final dialog = find.byType(DocumentDialog);
    expect(dialog, findsOneWidget);
    expect(
      find.descendant(of: dialog, matching: find.text('-')),
      findsNWidgets(4),
    );
  });

  testWidgets('a running label ends with running until the stage finishes', (
    tester,
  ) async {
    final fake = await openDetails(tester);
    await send(tester, fake, [event(0, 'stage_started', stage: 'intake')]);
    expect(
      labels(tester).single.properties.label,
      endsWith('Intake · running'),
    );
    await send(tester, fake, [
      event(
        1,
        'stage_finished',
        stage: 'intake',
        data: {'duration_ms': 1000, 'outcome': 'ok'},
      ),
    ]);
    expect(
      labels(tester).single.properties.label,
      endsWith('Intake · 1.0 s · ok'),
    );
  });

  testWidgets('unchanged entries reuse laid-out captions and skip repainting', (
    tester,
  ) async {
    final fake = await openDetails(tester);
    final start = event(0, 'stage_started', stage: 'intake');
    await send(tester, fake, [start]);
    CustomPainter painter() => tester.widget<CustomPaint>(sequence).painter!;
    final before = painter();
    final caption = paragraphs(tester).single;
    await send(tester, fake, [start]);
    expect(painter().shouldRepaint(before), isFalse);
    await send(tester, fake, [event(1, 'layout_picked')]);
    expect(painter().shouldRepaint(before), isFalse);
    expect(paragraphs(tester).single, same(caption));
    expect(paragraphs(tester).single, same(caption));
    final unchanged = painter();
    await send(tester, fake, [event(2, 'stage_finished', stage: 'intake')]);
    expect(painter().shouldRepaint(unchanged), isTrue);
    expect(paragraphs(tester).single, isNot(same(caption)));
  });

  testWidgets('S7 new events keep the scroll position or follow the bottom', (
    tester,
  ) async {
    final fake = await openDetails(
      tester,
      stages: [
        row('intake', 0),
        for (var i = 1; i <= 30; i++)
          row(i.isOdd ? 'build' : 'review', i * 2, round: i),
      ],
    );
    fake.views.clear();
    final vertical = scrollPosition(tester, Axis.vertical);
    final horizontal = scrollPosition(tester, Axis.horizontal);
    horizontal.jumpTo(60); // M54 C1: the narrower chart leaves less to scroll
    vertical.jumpTo(100);
    await tester.pumpAndSettle();
    final count = labels(tester).length;
    final live = event(70, 'stage_started', stage: 'checks');
    await send(tester, fake, [live, live]);
    expect(labels(tester), hasLength(count + 1));
    expect(labels(tester).last.properties.label, contains('Checks'));
    expect(vertical.pixels, 100);
    expect(horizontal.pixels, 60);
    vertical.jumpTo(vertical.maxScrollExtent);
    await tester.pumpAndSettle();
    final previousBottom = vertical.pixels;
    await send(tester, fake, [
      event(71, 'stage_started', stage: 'review', data: {'round': 31}),
    ]);
    expect(labels(tester), hasLength(count + 2));
    expect(vertical.pixels, greaterThan(previousBottom));
    expect(vertical.pixels, vertical.maxScrollExtent);
    expect(horizontal.pixels, 60);
    expect(fake.eventsRequests, ['after=0 run_id=r1']);
  });

  testWidgets(
    'S1 with the real graph: every lifeline at its box, Icon included, and no two at one x',
    (tester) async {
      final fake = await openDetails(
        tester,
        graph: realGraph(),
        window: const Size(1400, 900),
        stages: [row('intake', 0), row('shape', 2), row('icon', 4)],
      );
      final layout =
          (tester.widget<CustomPaint>(flow).painter! as DiagramPainter).layout;
      final nodes = [for (final node in fake.graphValue.nodes) node.id];
      expect(nodes, [
        'intake',
        'shape',
        'layouts',
        'approve_spec',
        'plan',
        'criteria_tests',
        'build',
        'checks',
        'icon',
        'review',
        'approve_result',
        'learn',
        'deliver',
        'stopped',
      ]);
      // Stopped sits in Plan's column, one row down: the case that drew one line on the other
      expect(layout.column['stopped'], layout.column['plan']);
      expect(layout.row['stopped'], 1);
      final segments = verticalSegments(tester);
      expect(segments.length, nodes.length); // no two lifelines share an x
      for (final id in nodes) {
        final want = expectedX(layout, id);
        final found = segments.keys.where((x) => (x - want).abs() <= 0.5);
        expect(found, hasLength(1), reason: id);
        if (layout.row[id]! >= 1) {
          expect(
            segments[found.single],
            greaterThan(1),
            reason: '$id is dashed',
          );
        } else {
          expect(
            found.single,
            closeTo(layout.rectOf(id).center.dx, 0.5),
            reason: id,
          );
          expect(segments[found.single], 1, reason: '$id is solid');
        }
      }
      expect(expectedX(layout, 'icon'), layout.rectOf('icon').center.dx);
    },
  );
}
