// D2: the SSE parser (parser tests copied from spikes/b_flutter/test/sse_parser_test.dart)
// and the event stream's resume with after=<last seq> and duplicate drop.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/sse_parser.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_transport.dart';

List<SseMessage> parseChunks(List<String> chunks) {
  final p = SseParser();
  return [for (final c in chunks) ...p.add(c)];
}

void main() {
  group('parser (from Spike B)', () {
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
        final split = parseChunks([wire.substring(0, cut), wire.substring(cut)]);
        expect(split.map((e) => '${e.event}|${e.data}|${e.id}'),
            whole.map((e) => '${e.event}|${e.data}|${e.id}'),
            reason: 'cut at $cut');
      }
      expect(parseChunks(wire.split('')).length, 2);
    });

    test('CRLF split across chunks is one line end', () {
      final m = parseChunks(['data: a\r', '\n\r', '\n']);
      expect(m.single.data, 'a');
    });

    test('CRLF wire split at every point', () {
      const wire = 'event: a\r\ndata: 1\r\n\r\nevent: b\r\ndata: 2\r\n\r\n';
      for (var cut = 1; cut < wire.length; cut++) {
        final m = parseChunks([wire.substring(0, cut), wire.substring(cut)]);
        expect(m.map((e) => e.data), ['1', '2'], reason: 'cut at $cut');
      }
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

    test('transformer over a stream', () async {
      final s = Stream.fromIterable(['data: 1\n', '\ndata', ': 2\n\n']);
      final out = await s.transform(SseParser.transformer()).toList();
      expect(out.map((e) => e.data), ['1', '2']);
    });
  });

  group('event stream', () {
    test('resumes with after=<last seq> after a drop and drops duplicate seqs', () async {
      final t = FakeTransport((req, n) {
        if (n == 0) {
          // Events 1..3, the third split mid-message, then the connection drops.
          final wire = sse(eventJson(1, 'run_started')) +
              sse(eventJson(2, 'stage_started', stage: 'intake')) +
              sse(eventJson(3, 'stage_finished', stage: 'intake'));
          final ctrl = StreamController<List<int>>();
          ctrl.add(utf8.encode(wire.substring(0, wire.length - 30)));
          ctrl.add(utf8.encode(wire.substring(wire.length - 30)));
          ctrl.addError(const SocketException('connection reset'));
          ctrl.close();
          return TransportResponse(200, ctrl.stream);
        }
        // The engine replays 2 and 3 again (as if the resume point were older), then 4.
        final wire = [
          sse(eventJson(2, 'stage_started', stage: 'intake')),
          ': ping\n\n',
          sse(eventJson(3, 'stage_finished', stage: 'intake')),
          sse(eventJson(4, 'stage_started', stage: 'shape')),
        ].join();
        return TransportResponse(200, Stream.value(utf8.encode(wire)));
      });
      final c = HttpEngineClient(Uri.parse('http://127.0.0.1:8765'), 'tok',
          transport: t, retryDelay: (_) => Duration.zero);

      final got = await c.events(runId: 'r1').take(4).toList();
      expect(got.map((e) => e.seq), [1, 2, 3, 4]);
      expect(t.sent, hasLength(2));
      expect(t.sent[0].url.queryParameters, {'after': '0', 'run_id': 'r1'});
      expect(t.sent[1].url.queryParameters, {'after': '3', 'run_id': 'r1'});
      expect(t.sent[1].headers['accept'], 'text/event-stream');
    });

    test('a stream that ends cleanly is resumed from the last seq', () async {
      final t = FakeTransport((req, n) => TransportResponse(
          200, Stream.value(utf8.encode(sse(eventJson(n + 5, 'model_call'))))));
      final c = HttpEngineClient(Uri.parse('http://127.0.0.1:8765'), 'tok',
          transport: t, retryDelay: (_) => Duration.zero);
      final got = await c.events(after: 4).take(3).toList();
      expect(got.map((e) => e.seq), [5, 6, 7]);
      expect(t.sent.map((r) => r.url.queryParameters['after']), ['4', '5', '6']);
    });
  });
}
