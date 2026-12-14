// Review F9 (M16 task 4): when the screenshot request runs past its deadline, the client
// cancels the body it was reading and aborts the request, so a stalled engine does not
// keep a connection open per reopened approval. Also when the headers come after the
// deadline: the late body is never read and the request is aborted.
import 'dart:async';

import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_transport.dart';

const runId = 'r-20261207-abc123';

HttpEngineClient clientOn(FakeTransport t) => HttpEngineClient(
    Uri.parse('http://127.0.0.1:9999'), 'tok',
    transport: t, requestTimeout: const Duration(milliseconds: 50));

void main() {
  test('a stalled body: cancelled and the request aborted at the deadline', () async {
    var cancelled = false;
    var aborted = 0;
    final body = StreamController<List<int>>(onCancel: () => cancelled = true);
    addTearDown(() => unawaited(body.close())); // no listener: close never completes
    final t = FakeTransport((_, _) => TransportResponse(200, body.stream, abort: () => aborted++));
    final c = clientOn(t);
    body.add([0x89, 0x50]); // some bytes, then nothing
    await expectLater(c.screenshot(runId, 0), throwsA(isA<TimeoutException>()));
    expect(cancelled, isTrue);
    expect(body.hasListener, isFalse);
    expect(aborted, 1);
  });

  test('headers after the deadline: the body is never read, the request aborted', () async {
    var listened = false;
    var aborted = 0;
    final body = StreamController<List<int>>(onListen: () => listened = true);
    addTearDown(() => unawaited(body.close())); // no listener: close never completes
    final late = Completer<TransportResponse>();
    final t = SlowTransport(late.future);
    final c = HttpEngineClient(Uri.parse('http://127.0.0.1:9999'), 'tok',
        transport: t, requestTimeout: const Duration(milliseconds: 50));
    await expectLater(c.screenshot(runId, 0), throwsA(isA<TimeoutException>()));
    late.complete(TransportResponse(200, body.stream, abort: () => aborted++));
    await Future<void>.delayed(const Duration(milliseconds: 20));
    expect(aborted, 1);
    expect(listened, isFalse);
  });

  test('a body that finishes in time is not aborted', () async {
    var aborted = 0;
    final t = FakeTransport((_, _) => TransportResponse(
        200, Stream.value([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1]),
        abort: () => aborted++));
    expect(await clientOn(t).screenshot(runId, 0), isNotNull);
    expect(aborted, 0);
  });
}

/// A transport whose response comes when [response] completes.
class SlowTransport implements Transport {
  SlowTransport(this.response);
  final Future<TransportResponse> response;

  @override
  Future<TransportResponse> send(String method, Uri url, Map<String, String> headers,
          {String? body}) =>
      response;

  @override
  void close() {}
}
