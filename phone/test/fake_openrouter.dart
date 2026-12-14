// Source: Idea to Repo, test/fake_openrouter.dart (commit f6dc56b). Changed for App Factory.
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// An OpenAI-style chat completions server, in memory, at any base URL:
/// each request is answered with the next of [replies] (JSON objects the
/// model "wrote"); every request is kept in [requests].
class FakeOpenRouter {
  FakeOpenRouter([List<Map<String, Object?>> replies = const []])
    : replies = [...replies];

  /// What the model answers next, first in first out.
  final List<Map<String, Object?>> replies;

  /// Every request, in order.
  final requests = <http.Request>[];

  /// The bodies of [requests], decoded.
  List<Map<String, Object?>> get bodies => [
    for (final r in requests) (jsonDecode(r.body) as Map).cast(),
  ];

  late final client = MockClient((r) async {
    requests.add(r);
    if (!r.url.path.endsWith('/chat/completions') || replies.isEmpty) {
      return http.Response(
        jsonEncode({
          'error': {'message': 'Unexpected request'},
        }),
        400,
      );
    }
    final reply = replies.removeAt(0);
    return http.Response(
      jsonEncode({
        'choices': [
          {
            'message': {'content': jsonEncode(reply)},
          },
        ],
      }),
      200,
    );
  });
}
