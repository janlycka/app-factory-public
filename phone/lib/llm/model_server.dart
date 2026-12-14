// The server that runs the model shaping ideas (ADR-020 section 4):
// OpenRouter, or an own server behind an OpenAI-style API (Ollama, LM
// Studio, llama.cpp). The key goes only to the configured server's host;
// plain http only to a private address. A request carries the model, the
// messages and the response format, nothing else.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../settings/settings.dart';

/// The model server could not be used or answered with an error; [message]
/// is safe to show (it never holds the key).
class ModelServerException implements Exception {
  const ModelServerException(this.message);
  final String message;

  @override
  String toString() => 'ModelServerException: $message';
}

class ModelServer {
  ModelServer({
    required this.kind,
    this.serverUrl = '',
    this.key = '',
    this.model = '',
    http.Client? client,
    this.timeout = const Duration(seconds: 45),
  }) : client = client ?? http.Client();

  /// The server, key and model as set.
  factory ModelServer.fromSettings(AppSettings s, {http.Client? client}) =>
      ModelServer(
        kind: s.server,
        serverUrl: s.serverUrl,
        key: s.modelKey,
        model: s.model,
        client: client,
      );

  static const openRouterBase = 'https://openrouter.ai/api/v1';

  /// Shown when OpenRouter is chosen and no key is saved.
  static const noKey = 'Add an OpenRouter API key in Settings.';

  final ModelServerKind kind;

  /// An own server's base URL; ignored for OpenRouter.
  final String serverUrl;

  /// The key for this server; optional for an own server.
  final String key;

  /// The model id.
  final String model;

  final http.Client client;
  final Duration timeout;

  String get _base => switch (kind) {
    ModelServerKind.openRouter => openRouterBase,
    ModelServerKind.own => serverUrl.trim().replaceFirst(RegExp(r'/+$'), ''),
  };

  /// `<base>/chat/completions`.
  Uri get chatUrl => Uri.parse('$_base/chat/completions');

  /// "OpenRouter", or the own server's host, for messages.
  String get name => switch (kind) {
    ModelServerKind.openRouter => 'OpenRouter',
    ModelServerKind.own => 'The server at ${Uri.tryParse(_base)?.host ?? ''}',
  };

  /// The request headers, with the key only for this server.
  Map<String, String> headers() => {
    'Content-Type': 'application/json',
    if (key.trim().isNotEmpty) 'Authorization': 'Bearer ${key.trim()}',
    if (kind == ModelServerKind.openRouter) 'X-Title': 'App Factory',
  };

  /// Why nothing can be sent yet, in plain words; null when it can.
  String? get problem {
    if (model.trim().isEmpty) return 'Set the model in Settings.';
    switch (kind) {
      case ModelServerKind.openRouter:
        if (key.trim().isEmpty) return noKey;
        return null;
      case ModelServerKind.own:
        return urlProblem(serverUrl);
    }
  }

  /// Why [url] cannot be an own server's address; null when it can:
  /// `https://`, or `http://` only to a private address (10/8, 172.16/12,
  /// 192.168/16, 127/8, localhost, *.local).
  static String? urlProblem(String url) {
    final text = url.trim();
    if (text.isEmpty) return "Add the server's address in Settings.";
    final uri = Uri.tryParse(text);
    if (uri == null || uri.host.isEmpty) {
      return 'The server address is not a web address '
          '(like http://192.168.1.20:11434/v1).';
    }
    if (uri.scheme == 'https') return null;
    if (uri.scheme != 'http') {
      return 'The server address must start with https:// or http://.';
    }
    if (isPrivateHost(uri.host)) return null;
    return 'Plain http only to an address on your own network; '
        'use https for ${uri.host}.';
  }

  /// [host] is on the own network: a private IPv4 address, localhost or a
  /// `.local` name.
  static bool isPrivateHost(String host) {
    final h = host.toLowerCase();
    if (h == 'localhost' || h.endsWith('.local')) return true;
    final parts = h.split('.');
    if (parts.length != 4) return false;
    final n = [for (final p in parts) int.tryParse(p)];
    if (n.any((x) => x == null || x < 0 || x > 255)) return false;
    final a = n[0]!, b = n[1]!;
    return a == 10 ||
        a == 127 ||
        (a == 172 && b >= 16 && b <= 31) ||
        (a == 192 && b == 168);
  }

  /// Sends [body] (`model`, `messages`, `response_format`, nothing else)
  /// and returns the answer's message text. Throws [ModelServerException],
  /// before sending when [problem] is set.
  Future<String> complete(Map<String, Object?> body) async {
    final refused = problem;
    if (refused != null) throw ModelServerException(refused);
    final request = http.Request('POST', chatUrl)
      ..followRedirects = false
      ..headers.addAll(headers())
      ..body = jsonEncode(body);
    final http.Response response;
    try {
      response = await client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(timeout);
    } on TimeoutException {
      throw ModelServerException('$name took too long to answer.');
    } on SocketException catch (e) {
      throw ModelServerException('No connection to $name: ${e.message}');
    } on http.ClientException catch (e) {
      throw ModelServerException('No connection to $name: ${e.message}');
    }
    if (response.statusCode != 200) {
      throw ModelServerException(
        '$name answered ${response.statusCode}: ${_errorMessage(response)}',
      );
    }
    try {
      final json = jsonDecode(utf8.decode(response.bodyBytes));
      final content = json['choices'][0]['message']['content'];
      if (content is String && content.trim().isNotEmpty) return content;
    } catch (_) {
      // Said below.
    }
    throw ModelServerException('$name sent back an empty answer.');
  }

  static const _testSchema = {
    'type': 'object',
    'additionalProperties': false,
    'required': ['name'],
    'properties': {
      'name': {'type': 'string'},
    },
  };

  /// Null when one tiny shaping request is answered; else the server's
  /// reason.
  Future<String?> test() async {
    try {
      await complete({
        'model': model.trim(),
        'messages': [
          {
            'role': 'system',
            'content': 'Give the idea below a short product name.',
          },
          {'role': 'user', 'content': 'A timer for tea.'},
        ],
        'response_format': {
          'type': 'json_schema',
          'json_schema': {
            'name': 'test',
            'strict': true,
            'schema': _testSchema,
          },
        },
      });
      return null;
    } on ModelServerException catch (e) {
      return e.message;
    }
  }

  static String _errorMessage(http.Response response) {
    try {
      final message = jsonDecode(
        utf8.decode(response.bodyBytes, allowMalformed: true),
      )['error']['message'];
      if (message is String) return message;
    } catch (_) {}
    return response.reasonPhrase ?? 'unknown error';
  }
}
