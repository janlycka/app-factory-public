// O5, O6 (M22 task 2, ADR-025): the spec's overview is parsed from the payload, and a
// malformed one parses as none without an exception; the overview chart lays the flow out
// top-down (rows by longest path, back edges as loops at the side), draws each kind with
// its own shape, lists only the kinds used, shows labels as plain text, fits 12 nodes and
// 16 edges in a 1000 px sheet without overlapping boxes and scrolls sideways when wider
// (O6); the happy path is one row, left to right, that fits 7 nodes in 760 px (O6b).
import 'dart:math' as math;

import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/ui/spec_overview.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

Map<String, dynamic> node(String id, String label, String kind) => {
  'id': id,
  'label': label,
  'kind': kind,
};

Map<String, dynamic> edge(String from, String to, [String? label]) => {
  'from': from,
  'to': to,
  'label': ?label,
};

Map<String, dynamic> overviewJson({
  List<Map<String, dynamic>>? nodes,
  List<Map<String, dynamic>>? edges,
  String summary = 'A small app that shows the speed.',
  Object? happyPath,
}) => {
  'summary': summary,
  'happy_path': ?happyPath,
  'flow': <String, dynamic>{
    'nodes':
        nodes ??
        [
          node('open', 'Open the app', 'screen'),
          node('gps', 'GPS', 'outside'),
          node('tap', 'Start tracking', 'action'),
          node('log', 'Trip log', 'data'),
        ],
    'edges':
        edges ?? [edge('open', 'gps', 'asks'), edge('gps', 'tap'), edge('tap', 'log', 'saves')],
  },
};

SpecPending pending(Object? overview, {bool include = true}) => SpecPending.fromJson({
  'kind': 'spec',
  'spec': {
    'title': 'Speedometer',
    'said': <String>[],
    'implied': <String>[],
    'gaps': <String>[],
    'text': 'spec',
    'overview': ?(include ? overview : null),
  },
  'questions': <String>[],
});

SpecOverview parse(Map<String, dynamic> j) => SpecOverview.tryParse(j)!;

/// 12 nodes, 16 edges: a busy but legal flow.
SpecOverview busy() {
  const kinds = ['screen', 'action', 'data', 'outside'];
  final nodes = [
    for (var i = 0; i < 12; i++) node('n$i', 'Node number $i with a longer label', kinds[i % 4]),
  ];
  final edges = [
    for (var i = 0; i < 11; i++) edge('n$i', 'n${i + 1}', 'step $i'),
    edge('n0', 'n5', 'skip'),
    edge('n2', 'n7'),
    edge('n9', 'n3', 'again'),
    edge('n11', 'n0', 'restart'),
    edge('n4', 'n10'),
  ];
  return parse(overviewJson(nodes: nodes, edges: edges));
}

Future<void> pumpChart(WidgetTester tester, SpecOverview o, {double width = 1000}) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        // The page's sheets scroll; the chart is drawn at natural height.
        body: SingleChildScrollView(
          child: Align(
            alignment: Alignment.topLeft,
            child: SizedBox(width: width, child: SpecOverviewChart(o)),
          ),
        ),
      ),
    ),
  );
}

/// The flow from the integrated page (Speedometer), where Ride → Speed screen went
/// straight through "Allow location".
SpecOverview speedometer() => parse(
  overviewJson(
    nodes: [
      node('open', 'Open the app', 'screen'),
      node('allow', 'Allow location', 'action'),
      node('ride', 'Ride', 'action'),
      node('gps', 'Phone GPS', 'outside'),
      node('waiting', 'Waiting for GPS', 'screen'),
      node('speed', 'Speed screen', 'screen'),
      node('reset', 'Tap Reset', 'action'),
      node('highest', 'Highest speed', 'data'),
    ],
    edges: [
      edge('open', 'allow', 'asks'),
      edge('ride', 'allow'),
      edge('allow', 'gps'),
      edge('allow', 'waiting'),
      edge('allow', 'speed'),
      edge('ride', 'speed'),
      edge('reset', 'waiting'),
      edge('gps', 'speed', 'every second'),
      edge('waiting', 'speed', 'first fix'),
      edge('speed', 'highest', 'keeps'),
      edge('speed', 'highest'),
      edge('reset', 'highest', 'zeroes'),
    ],
  ),
);

void main() {
  group('O5 parsing', () {
    test('a valid overview parses', () {
      final o = pending(overviewJson(happyPath: ['open', 'gps', 'tap'])).overview!;
      expect(o.summary, 'A small app that shows the speed.');
      expect([for (final n in o.nodes) n.id], ['open', 'gps', 'tap', 'log']);
      expect(
        [for (final n in o.nodes) n.kind],
        [OverviewKind.screen, OverviewKind.outside, OverviewKind.action, OverviewKind.data],
      );
      expect(o.nodes.first.label, 'Open the app');
      expect(o.edges.first.from, 'open');
      expect(o.edges.first.to, 'gps');
      expect(o.edges.first.label, 'asks');
      expect(o.edges[1].label, '');
      expect(o.happyPath, ['open', 'gps', 'tap']);
    });

    test('a missing or null happy path is empty', () {
      expect(parse(overviewJson()).happyPath, isEmpty);
      expect(parse(overviewJson()..['happy_path'] = null).happyPath, isEmpty);
    });

    test('missing or null is none', () {
      expect(pending(null, include: false).overview, isNull);
      expect(pending(null).overview, isNull);
    });

    final bad = <String, Object?>{
      'not a map': 'garbage',
      'a list': [1, 2],
      'summary not a string': {...overviewJson(), 'summary': 3},
      'summary missing': {'flow': overviewJson()['flow']},
      'flow not a map': {...overviewJson(), 'flow': []},
      'flow missing': {'summary': 'x'},
      'nodes not a list': overviewJson()..['flow'] = {'nodes': {}, 'edges': []},
      'a node not a map': overviewJson(edges: [])
        ..['flow'] = {
          'nodes': [node('a', 'A', 'screen'), 'b'],
          'edges': [],
        },
      'id not a string': overviewJson(
        nodes: [
          {'id': 1, 'label': 'A', 'kind': 'screen'},
        ],
        edges: [],
      ),
      'label not a string': overviewJson(
        nodes: [
          {'id': 'a', 'label': 2, 'kind': 'screen'},
        ],
        edges: [],
      ),
      'kind not a string': overviewJson(
        nodes: [
          {'id': 'a', 'label': 'A', 'kind': 3},
        ],
        edges: [],
      ),
      'edges not a list': overviewJson()..['flow']['edges'] = 'x',
      'edge from not a string': overviewJson(
        edges: [
          {'from': 1, 'to': 'gps'},
        ],
      ),
      'edge label not a string': overviewJson(
        edges: [
          {'from': 'open', 'to': 'gps', 'label': 4},
        ],
      ),
      'unknown kind': overviewJson(
        nodes: [node('a', 'A', 'screen'), node('b', 'B', 'robot')],
        edges: [],
      ),
      'dangling edge': overviewJson(edges: [edge('open', 'nowhere')]),
      'duplicate id': overviewJson(
        nodes: [node('a', 'A', 'screen'), node('a', 'B', 'action')],
        edges: [],
      ),
      'no nodes': overviewJson(nodes: [], edges: []),
      'too many nodes': overviewJson(
        nodes: [for (var i = 0; i < 13; i++) node('n$i', 'N$i', 'screen')],
        edges: [],
      ),
      'too many edges': overviewJson(
        nodes: [node('a', 'A', 'screen'), node('b', 'B', 'action')],
        edges: [for (var i = 0; i < 17; i++) edge('a', 'b')],
      ),
      'happy path not a list': overviewJson(happyPath: 'open'),
      'happy path id not a string': overviewJson(happyPath: ['open', 3]),
      'happy path names an unknown node': overviewJson(happyPath: ['open', 'nowhere']),
      'happy path repeats a node': overviewJson(happyPath: ['open', 'gps', 'open']),
      'happy path too long': overviewJson(
        nodes: [for (var i = 0; i < 8; i++) node('n$i', 'N$i', 'screen')],
        edges: [],
        happyPath: [for (var i = 0; i < 8; i++) 'n$i'],
      ),
    };
    for (final MapEntry(:key, :value) in bad.entries) {
      test('malformed ($key) is none, without an exception', () {
        expect(SpecOverview.tryParse(value), isNull);
        expect(pending(value).overview, isNull);
      });
    }
  });

  group('O6 layout', () {
    test('rows by longest path; the edge closing a cycle is a back edge and does not count', () {
      final o = parse(
        overviewJson(
          nodes: [
            node('a', 'A', 'screen'),
            node('b', 'B', 'screen'),
            node('c', 'C', 'action'),
            node('d', 'D', 'data'),
            node('e', 'E', 'outside'),
          ],
          edges: [
            edge('a', 'b'),
            edge('b', 'c'),
            edge('c', 'd'),
            edge('d', 'b', 'again'),
            edge('a', 'e'),
            edge('e', 'd'),
            edge('c', 'c', 'self'),
          ],
        ),
      );
      final l = overviewRows(o);
      expect(l.row, {'a': 0, 'b': 1, 'c': 2, 'd': 3, 'e': 1});
      expect(l.backEdges, {3, 6});
      // Row 1 has b and e side by side.
      expect({l.column['b'], l.column['e']}, {0, 1});
    });

    test('a pure cycle with no start still gets rows from the first node', () {
      final o = parse(
        overviewJson(
          nodes: [node('x', 'X', 'screen'), node('y', 'Y', 'action')],
          edges: [edge('x', 'y'), edge('y', 'x')],
        ),
      );
      final l = overviewRows(o);
      expect(l.row, {'x': 0, 'y': 1});
      expect(l.backEdges, {1});
    });

    test('a row is centred and its boxes do not overlap (12 nodes, 16 edges)', () {
      final l = overviewRows(busy());
      final rects = [for (final n in busy().nodes) l.rectOf(n.id)];
      for (var i = 0; i < rects.length; i++) {
        for (var j = i + 1; j < rects.length; j++) {
          expect(rects[i].overlaps(rects[j]), isFalse, reason: '$i and $j overlap');
        }
      }
      final o2 = parse(
        overviewJson(
          nodes: [node('a', 'A', 'screen'), node('b', 'B', 'action'), node('c', 'C', 'data')],
          edges: [edge('a', 'b'), edge('a', 'c')],
        ),
      );
      final l2 = overviewRows(o2);
      final mid = (l2.rectOf('b').center.dx + l2.rectOf('c').center.dx) / 2;
      expect(l2.rectOf('a').center.dx, closeTo(mid, 0.01));
    });
  });

  test('a loop goes round the right side and crosses no box', () {
    final o = busy();
    final l = overviewRows(o);
    expect(l.backEdges, isNotEmpty);
    for (final i in l.backEdges) {
      final pts = l.loopPoints(i);
      for (var s = 0; s < pts.length - 1; s++) {
        final seg = Rect.fromPoints(pts[s], pts[s + 1]).inflate(0.5);
        for (final n in o.nodes) {
          final box = l.rectOf(n.id).deflate(1);
          expect(seg.overlaps(box), isFalse, reason: 'edge $i segment $s crosses ${n.id}');
        }
      }
    }
  });

  /// Every edge's path, sampled, stays out of every box but its own two ends' insides.
  void expectNoEdgeCrossesABox(SpecOverview o) {
    final l = overviewRows(o);
    for (var i = 0; i < o.edges.length; i++) {
      final pts = l.edgePoints(i);
      for (var s = 0; s < pts.length - 1; s++) {
        for (var t = 0; t <= 40; t++) {
          final p = Offset.lerp(pts[s], pts[s + 1], t / 40)!;
          for (final n in o.nodes) {
            expect(
              l.rectOf(n.id).deflate(1).contains(p),
              isFalse,
              reason: 'edge $i (${o.edges[i].from} → ${o.edges[i].to}) crosses ${n.id}',
            );
          }
        }
      }
    }
  }

  test('no edge crosses a box: an edge that skips rows passes through waypoints', () {
    expectNoEdgeCrossesABox(speedometer());
    expectNoEdgeCrossesABox(busy());
    final l = overviewRows(speedometer());
    // ride → speed skips rows: it has waypoints between its ends.
    final i = speedometer().edges.indexWhere((e) => e.from == 'ride' && e.to == 'speed');
    expect(l.edgePoints(i).length, greaterThan(2));
  });

  test('a source other than the first node sits one row above its highest child', () {
    final o = speedometer();
    final l = overviewRows(o);
    expect(l.row['open'], 0);
    for (final id in ['ride', 'reset']) {
      final childRows = [
        for (final e in o.edges)
          if (e.from == id) l.row[e.to]!,
      ];
      expect(l.row[id], childRows.reduce(math.min) - 1, reason: id);
    }
    expect(l.row['reset'], greaterThan(0));
    // Boxes in a row still do not overlap.
    final rects = [for (final n in o.nodes) l.rectOf(n.id)];
    for (var a = 0; a < rects.length; a++) {
      for (var b = a + 1; b < rects.length; b++) {
        expect(rects[a].overlaps(rects[b]), isFalse);
      }
    }
  });

  group('O6 widget', () {
    testWidgets('12 nodes and 16 edges fit a 1000 px sheet without overlapping boxes', (
      tester,
    ) async {
      final o = busy();
      await pumpChart(tester, o);
      final chart = tester.getRect(find.byKey(const Key('overview-chart')));
      expect(chart.width, lessThanOrEqualTo(1000));
      final boxes = [
        for (final n in o.nodes) tester.getRect(find.byKey(Key('overview-node-${n.id}'))),
      ];
      for (var i = 0; i < boxes.length; i++) {
        expect(boxes[i].left, greaterThanOrEqualTo(chart.left - 0.01));
        expect(boxes[i].right, lessThanOrEqualTo(chart.right + 0.01));
        // Natural size, not scaled down.
        expect(boxes[i].width, closeTo(OverviewLayout.boxW, 0.5));
        for (var j = i + 1; j < boxes.length; j++) {
          expect(boxes[i].overlaps(boxes[j]), isFalse);
        }
      }
      final scroll = tester.state<ScrollableState>(
        find.descendant(
          of: find.byKey(const Key('overview-chart')),
          matching: find.byType(Scrollable),
        ),
      );
      expect(scroll.position.maxScrollExtent, 0);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a wider flow scrolls sideways inside the sheet', (tester) async {
      // One start pointing at 11 others: a row of 11 boxes, wider than 1000 px.
      final o = parse(
        overviewJson(
          nodes: [for (var i = 0; i < 12; i++) node('n$i', 'N$i', 'screen')],
          edges: [for (var i = 1; i < 12; i++) edge('n0', 'n$i')],
        ),
      );
      await pumpChart(tester, o);
      final chart = tester.getRect(find.byKey(const Key('overview-chart')));
      expect(chart.width, lessThanOrEqualTo(1000));
      final scroll = tester.state<ScrollableState>(
        find.descendant(
          of: find.byKey(const Key('overview-chart')),
          matching: find.byType(Scrollable),
        ),
      );
      expect(scroll.position.maxScrollExtent, greaterThan(0));
      expect(tester.takeException(), isNull);
    });

    testWidgets('the legend lists only the kinds used', (tester) async {
      await pumpChart(
        tester,
        parse(
          overviewJson(
            nodes: [node('a', 'A', 'screen'), node('b', 'B', 'action')],
            edges: [edge('a', 'b')],
          ),
        ),
      );
      expect(find.byKey(const Key('legend-screen')), findsOneWidget);
      expect(find.byKey(const Key('legend-action')), findsOneWidget);
      expect(find.byKey(const Key('legend-data')), findsNothing);
      expect(find.byKey(const Key('legend-outside')), findsNothing);
    });

    testWidgets('labels are drawn as text, never interpreted', (tester) async {
      await pumpChart(
        tester,
        parse(
          overviewJson(
            nodes: [
              node('a', 'Open the app', 'screen'),
              node('b', '<b>**not bold**</b>', 'action'),
            ],
            edges: [edge('a', 'b', '[link](x)')],
          ),
        ),
      );
      expect(find.text('Open the app'), findsOneWidget);
      expect(find.text('<b>**not bold**</b>'), findsOneWidget);
      expect(find.text('[link](x)'), findsOneWidget);
    });
  });

  group('O6b happy path', () {
    Future<void> pumpStrip(WidgetTester tester, SpecOverview o, {VoidCallback? onTap}) async {
      tester.view.physicalSize = const Size(1000, 600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Align(
              alignment: Alignment.topLeft,
              child: SizedBox(width: 760, child: HappyPathStrip(o, onTap: onTap)),
            ),
          ),
        ),
      );
    }

    testWidgets('seven nodes in order, left to right, fit 760 px and 160 px', (tester) async {
      final o = busy();
      final seven = SpecOverview(
        summary: o.summary,
        nodes: o.nodes,
        edges: o.edges,
        happyPath: [for (var i = 0; i < 7; i++) 'n$i'],
      );
      var taps = 0;
      await pumpStrip(tester, seven, onTap: () => taps++);
      final strip = tester.getRect(find.byKey(const Key('happy-path')));
      expect(strip.width, lessThanOrEqualTo(760.01));
      expect(strip.height, lessThanOrEqualTo(160));
      final boxes = [for (var i = 0; i < 7; i++) tester.getRect(find.byKey(Key('happy-node-n$i')))];
      for (var i = 0; i < 7; i++) {
        expect(boxes[i].left, greaterThanOrEqualTo(strip.left - 0.01));
        expect(boxes[i].right, lessThanOrEqualTo(strip.right + 0.01));
        if (i > 0) {
          expect(boxes[i].left, greaterThan(boxes[i - 1].right), reason: 'in order, apart');
          expect(boxes[i].top, boxes[0].top, reason: 'one row');
        }
      }
      // Labels wrap to at most 2 lines.
      final t = tester.widget<Text>(find.text('Node number 0 with a longer label'));
      expect(t.maxLines, 2);
      // The flow's edge labels between consecutive nodes; none where the flow has none.
      expect(find.text('step 0'), findsOneWidget);
      expect(find.text('step 5'), findsOneWidget);
      expect(find.text('step 6'), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.tap(find.byKey(const Key('happy-path')));
      expect(taps, 1);
    });

    testWidgets('only the path, in its order; nothing for a path under 2', (tester) async {
      final o = parse(overviewJson(happyPath: ['tap', 'open']));
      await pumpStrip(tester, o);
      expect(find.text('GPS'), findsNothing);
      expect(
        tester.getRect(find.text('Start tracking')).left,
        lessThan(tester.getRect(find.text('Open the app')).left),
      );
      await pumpStrip(tester, parse(overviewJson(happyPath: ['open'])));
      expect(find.byKey(const Key('happy-path')), findsNothing);
    });
  });
}
