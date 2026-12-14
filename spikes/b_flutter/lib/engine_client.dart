// Spike B (throwaway): the engine connection. The screen depends only on
// [EngineSource]; tests pass a fake.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'engine_event.dart';
import 'sse_parser.dart';

class EngineAuthError implements Exception {
  const EngineAuthError();
  @override
  String toString() => 'The engine refused the token (HTTP 401).';
}

abstract class EngineSource {
  Future<GraphSpec> fetchGraph();

  /// Live events with seq > [after]; reconnects on its own.
  Stream<EngineEvent> events({int after = 0});
}

class HttpEngineSource implements EngineSource {
  HttpEngineSource(this.baseUrl, this.token);

  final Uri baseUrl;
  final String token;
  final HttpClient _http = HttpClient()
    ..connectionTimeout = const Duration(seconds: 5);

  Future<HttpClientResponse> _get(String path, Map<String, String> query,
      {Map<String, String> headers = const {}}) async {
    final req = await _http.getUrl(baseUrl.replace(
        path: path, queryParameters: query.isEmpty ? null : query));
    req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    headers.forEach(req.headers.set);
    final resp = await req.close();
    if (resp.statusCode == 401) {
      await resp.drain<void>();
      throw const EngineAuthError(); // not retried: the token is wrong
    }
    if (resp.statusCode != 200) {
      await resp.drain<void>();
      throw HttpException('GET $path: HTTP ${resp.statusCode}');
    }
    return resp;
  }

  @override
  Future<GraphSpec> fetchGraph() async {
    final resp = await _get('/graph', {}).timeout(const Duration(seconds: 10));
    final body = await resp.transform(utf8.decoder).join();
    return GraphSpec.fromJson(jsonDecode(body) as Map<String, dynamic>);
  }

  @override
  Stream<EngineEvent> events({int after = 0}) async* {
    var last = after;
    var delay = const Duration(seconds: 1);
    while (true) {
      try {
        final resp = await _get('/events', {'after': '$last'},
            headers: {'Accept': 'text/event-stream'});
        delay = const Duration(seconds: 1);
        final messages = resp
            .transform(utf8.decoder) // handles UTF-8 split across chunks
            .transform(SseParser.transformer());
        await for (final m in messages) {
          final e = EngineEvent.fromJson(
              jsonDecode(m.data) as Map<String, dynamic>);
          last = e.seq;
          stderr.writeln('spike-b event ${e.seq} ${e.type} ${e.stage}');
          yield e;
        }
        return; // server closed the stream cleanly: the run is over
      } on IOException {
        // Dropped connection or non-200 (HttpException is an IOException):
        // resume from the last seq after a pause.
      }
      await Future<void>.delayed(delay);
      if (delay < const Duration(seconds: 10)) delay *= 2;
    }
  }

  void close() => _http.close(force: true);
}
