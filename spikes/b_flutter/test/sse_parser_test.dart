import 'dart:async';

import 'package:b_live_events/sse_parser.dart';
import 'package:flutter_test/flutter_test.dart';

List<SseMessage> parseChunks(List<String> chunks) {
  final p = SseParser();
  return [for (final c in chunks) ...p.add(c)];
}

void main() {
  test('one event, whole', () {
    final m = parseChunks(['event: stage_started\ndata: {"seq":1}\nid: 1\n\n']);
    expect(m, hasLength(1));
    expect(m.single.event, 'stage_started');
    expect(m.single.data, '{"seq":1}');
    expect(m.single.id, '1');
  });

  test('chunks split mid-line and mid-field-name give the same result', () {
    const wire = 'event: a\ndata: {"seq":1}\nid: 1\n\nevent: b\ndata: x\nid: 2\n\n';
    final whole = parseChunks([wire]);
    for (var cut = 1; cut < wire.length; cut++) {
      final split =
          parseChunks([wire.substring(0, cut), wire.substring(cut)]);
      expect(split.map((e) => '${e.event}|${e.data}|${e.id}'),
          whole.map((e) => '${e.event}|${e.data}|${e.id}'),
          reason: 'cut at $cut');
    }
    // One character at a time.
    expect(parseChunks(wire.split('')).length, 2);
  });

  test('CRLF split across chunks is one line end', () {
    final m = parseChunks(['data: a\r', '\n\r', '\n']);
    expect(m.single.data, 'a');
  });

  test('bare CR line ends', () {
    final m = parseChunks(['data: a\rdata: b\r\r']);
    expect(m.single.data, 'a\nb');
  });

  test('multi-line data joins with newline', () {
    final m = parseChunks(['data: line one\ndata: line two\ndata:\n\n']);
    expect(m.single.data, 'line one\nline two\n');
    expect(m.single.event, 'message');
  });

  test('comments and keep-alives are ignored', () {
    final m = parseChunks([': ping\n\n', ':\n', 'data: x\n', ': mid\n', '\n']);
    expect(m, hasLength(1));
    expect(m.single.data, 'x');
  });

  test('event without data is dropped; id persists; event type resets', () {
    final m = parseChunks(['event: a\nid: 7\n\n', 'data: y\n\n']);
    expect(m.single.event, 'message');
    expect(m.single.id, '7');
  });

  test('no space after colon, and unknown fields', () {
    final m = parseChunks(['data:x\nfoo: bar\nretry: 3000\n\n']);
    expect(m.single.data, 'x');
  });

  test('transformer over a stream', () async {
    final s = Stream.fromIterable(['data: 1\n', '\ndata', ': 2\n\n']);
    final out = await s.transform(SseParser.transformer()).toList();
    expect(out.map((e) => e.data), ['1', '2']);
  });
}
