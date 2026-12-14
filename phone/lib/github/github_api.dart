// Source: Idea to Repo, lib/github/github_api.dart (commit f6dc56b). Changed for App Factory.
// The few REST calls the app makes, with errors turned into messages that
// can be shown as they are. A guard lets only those calls leave, and only
// for the configured repository (ADR-020 section 8): everything else is
// refused before a request is made, and redirects are never followed, so
// the token goes nowhere else.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// A GitHub call failed; [message] is safe to show.
class GitHubException implements Exception {
  const GitHubException(this.message, {this.status, this.reason});
  final String message;

  /// The HTTP status, when GitHub answered.
  final int? status;

  /// GitHub's own message, when it gave one.
  final String? reason;

  static const noToken = 'Add a GitHub token in Settings.';

  /// What a read-only token means, the same words on the setup page and
  /// after a refused commit (M17 C7).
  static String cannotWrite(String repo) =>
      'The token cannot write to $repo: give it Contents: Read and write.';

  /// GitHub said the token may not write ("Resource not accessible by
  /// personal access token"): a read-only token.
  bool get readOnly =>
      status == 403 &&
      (reason ?? '').contains('Resource not accessible by personal access');

  @override
  String toString() => 'GitHubException: $message';
}

/// A request the guard does not let leave.
class GitHubRefused extends GitHubException {
  const GitHubRefused(String what)
    : super('Not sent: $what is not a request this app makes.');
}

class GitHubApi {
  GitHubApi({
    required this.token,
    this.repo = '',
    http.Client? client,
    this.timeout = const Duration(seconds: 60),
  }) : _client = client ?? http.Client();

  final String token;

  /// `owner/name` of the only repository requests may go to; '' lets none
  /// leave. [IdeasRepo] binds its API to its repository with [forRepo].
  final String repo;
  final Duration timeout;
  final http.Client _client;

  static const host = 'api.github.com';

  static Uri url(String path) => Uri.parse('https://$host/$path');

  /// The same token and client, for [repository] only.
  GitHubApi forRepo(String repository) => GitHubApi(
    token: token,
    repo: repository,
    client: _client,
    timeout: timeout,
  );

  static final _sha = RegExp(r'^git/(commits|trees|blobs)/[A-Za-z0-9_-]+$');
  static const _queries = {'', 'ref=main', 'recursive=1'};

  /// Why [method] [path] (with [body]) may not leave; null when it is on
  /// the allowlist for [repo].
  String? refusal(String method, String path, Object? body) {
    final what = '$method $path';
    final lower = path.toLowerCase();
    if (path.contains('..') || lower.contains('%2f') || lower.contains('%2e')) {
      return what;
    }
    if (path.contains('\\') || path.contains('//') || path.contains('#')) {
      return what;
    }
    final q = path.indexOf('?');
    final query = q < 0 ? '' : path.substring(q + 1);
    final rest = q < 0 ? path : path.substring(0, q);
    if (!_queries.contains(query)) return what;
    final parts = rest.split('/');
    if (parts.length < 3 || parts[0] != 'repos') return what;
    final wanted = repo.trim().toLowerCase();
    if (wanted.isEmpty || '${parts[1]}/${parts[2]}'.toLowerCase() != wanted) {
      return what;
    }
    final sub = parts.skip(3).join('/');
    final allowed = switch (method) {
      'GET' =>
        sub.isEmpty ||
            sub == 'git/ref/heads/main' ||
            _sha.hasMatch(sub) ||
            (sub.startsWith('contents/') &&
                sub.length > 9 &&
                !sub.endsWith('/')),
      'POST' => const {'git/blobs', 'git/trees', 'git/commits'}.contains(sub),
      'PATCH' =>
        sub == 'git/refs/heads/main' &&
            body is Map &&
            identical(body['force'], false),
      _ => false,
    };
    if (!allowed) return what;
    final uri = url(path);
    if (uri.host != host || uri.scheme != 'https' || uri.path != '/$rest') {
      return what;
    }
    return null;
  }

  Map<String, String> get headers => {
    'Authorization': 'Bearer ${token.trim()}',
    'Accept': 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'app-factory-phone',
  };

  static const noRepo = 'Set the ideas repository in Settings.';

  /// Throws, said plainly, when the token or the repository is not set.
  void requireToken() {
    if (token.trim().isEmpty) {
      throw const GitHubException(GitHubException.noToken);
    }
    final parts = repo.trim().split('/');
    if (parts.length != 2 || parts.any((p) => p.isEmpty)) {
      throw const GitHubException(noRepo);
    }
  }

  /// The parsed JSON of a 2xx answer; throws [GitHubException] otherwise.
  Future<Map<String, Object?>> get(String path) async =>
      (json(check(await send('GET', path))) as Map).cast();

  Future<Map<String, Object?>> post(String path, Object body) async =>
      (json(check(await send('POST', path, body))) as Map).cast();

  /// The raw answer, whatever its status.
  Future<http.Response> send(
    String method,
    String path, [
    Object? body,
    Map<String, String>? extraHeaders,
  ]) async {
    final refused = refusal(method, path, body);
    if (refused != null) throw GitHubRefused(refused);
    final request = http.Request(method, url(path))
      ..followRedirects = false
      ..headers.addAll(headers)
      ..headers.addAll(extraHeaders ?? const {});
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    final r = await _wrap(_client.send(request).then(http.Response.fromStream));
    if (r.statusCode >= 300 && r.statusCode < 400) {
      // The token never follows a redirect.
      throw GitHubException(
        'GitHub answered with a redirect (${r.statusCode}); not followed.',
        status: r.statusCode,
      );
    }
    return r;
  }

  Future<http.Response> _wrap(Future<http.Response> request) async {
    try {
      return await request.timeout(timeout);
    } on TimeoutException {
      throw const GitHubException('GitHub took too long. Try again.');
    } on SocketException catch (e) {
      throw GitHubException('No connection: ${e.message}');
    } on http.ClientException catch (e) {
      throw GitHubException('No connection: ${e.message}');
    }
  }

  /// [r] when it succeeded.
  static http.Response check(http.Response r, {String? hint}) {
    if (r.statusCode >= 200 && r.statusCode < 300) return r;
    final message = switch (json(r)) {
      {
        'message': final String m,
        'errors': [{'message': final String e}, ...],
      } =>
        '$m: $e',
      {'message': final String m} => m,
      _ => 'HTTP ${r.statusCode}',
    };
    throw GitHubException(
      switch (r.statusCode) {
        401 => 'GitHub refused the token: $message',
        403 || 404 => 'GitHub: $message${hint == null ? '' : ' ($hint)'}',
        _ => 'GitHub: $message',
      },
      status: r.statusCode,
      reason: message,
    );
  }

  static Object? json(http.Response r) {
    try {
      return jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      return null;
    }
  }
}
