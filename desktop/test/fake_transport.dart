// A fake HTTP transport: records every request and answers from a queue. No network.
import 'dart:async';
import 'dart:convert';

import 'package:app_factory_desktop/engine/http_engine_client.dart';

class SentRequest {
  SentRequest(this.method, this.url, this.headers, this.body);
  final String method;
  final Uri url;
  final Map<String, String> headers;
  final String? body;
}

class FakeTransport implements Transport {
  FakeTransport(this.responder);

  /// Builds the response for request number n (0-based).
  final TransportResponse Function(SentRequest req, int n) responder;
  final List<SentRequest> sent = [];

  @override
  Future<TransportResponse> send(String method, Uri url, Map<String, String> headers,
      {String? body}) async {
    final req = SentRequest(method, url, Map.of(headers), body);
    sent.add(req);
    return responder(req, sent.length - 1);
  }

  @override
  void close() {}
}

TransportResponse jsonResponse(Object? body, {int status = 200}) =>
    TransportResponse(status, Stream.value(utf8.encode(jsonEncode(body))));

/// An SSE wire message for one event record.
String sse(Map<String, dynamic> event) =>
    'id: ${event['seq']}\nevent: ${event['type']}\ndata: ${jsonEncode(event)}\n\n';

Map<String, dynamic> eventJson(int seq, String type, {String? stage}) => {
      'seq': seq,
      'run_id': 'r1',
      'at': '2026-12-04T20:00:0${seq % 10}Z',
      'type': type,
      'stage': stage,
      'data': <String, dynamic>{},
    };
