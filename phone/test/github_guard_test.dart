// The GitHub guard (M17 C5, ADR-020 section 8): only the allowlist leaves,
// only for the configured repository, only to api.github.com; redirects are
// never followed; the token goes nowhere else.
import 'dart:convert';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const canary = 'github_pat_canary1';

void main() {
  late List<http.BaseRequest> sent;
  late http.Response Function(http.Request r) answer;
  late GitHubApi api;

  setUp(() {
    sent = [];
    answer = (_) => http.Response(jsonEncode({'sha': 'x'}), 200);
    api = GitHubApi(
      token: canary,
      repo: 'someone/ideas-test',
      client: MockClient((r) async {
        sent.add(r);
        return answer(r);
      }),
    );
  });

  Future<void> refused(String method, String path, [Object? body]) async {
    await expectLater(
      api.send(method, path, body),
      throwsA(isA<GitHubRefused>()),
      reason: '$method $path',
    );
  }

  test('the allowlist leaves, to api.github.com, with the token', () async {
    const base = 'repos/someone/ideas-test';
    final allowed = [
      ('GET', base, null),
      ('GET', '$base/git/ref/heads/main', null),
      ('GET', '$base/git/commits/c0ffee', null),
      ('GET', '$base/git/trees/abc123', null),
      ('GET', '$base/git/trees/abc123?recursive=1', null),
      ('GET', '$base/git/blobs/b-db', null),
      ('GET', '$base/contents/throwaway/tea-counter.md?ref=main', null),
      ('POST', '$base/git/blobs', {'content': ''}),
      ('POST', '$base/git/trees', {'tree': []}),
      ('POST', '$base/git/commits', {'message': 'x'}),
      ('PATCH', '$base/git/refs/heads/main', {'sha': 'c1', 'force': false}),
    ];
    for (final (method, path, body) in allowed) {
      await api.send(method, path, body);
    }
    expect(sent, hasLength(allowed.length));
    for (final r in sent) {
      expect(r.url.scheme, 'https');
      expect(r.url.host, 'api.github.com');
      expect(r.headers['Authorization'], 'Bearer $canary');
      expect(r.followRedirects, isFalse);
    }
  });

  test('owner/name is compared without case', () async {
    await api.send('GET', 'repos/Someone/Ideas-Test');
    await api.send('GET', 'repos/SOMEONE/ideas-TEST/git/ref/heads/main');
    expect(sent, hasLength(2));
  });

  test('everything else is refused before a request leaves', () async {
    const base = 'repos/someone/ideas-test';
    await refused('DELETE', base);
    await refused('PATCH', base, {'name': 'renamed'}); // a rename
    await refused('PUT', '$base/contents/ideas.db', {'content': ''});
    await refused('PUT', base);
    await refused('PATCH', '$base/git/refs/heads/main', {
      'sha': 'c1',
      'force': true,
    });
    await refused('PATCH', '$base/git/refs/heads/main', {'sha': 'c1'});
    await refused('PATCH', '$base/git/refs/heads/main');
    await refused('PATCH', '$base/git/refs/heads/other', {
      'sha': 'c1',
      'force': false,
    });
    await refused('POST', '$base/git/refs', {'ref': 'refs/heads/x'});
    await refused('GET', '$base/git/ref/heads/other');
    await refused('GET', 'repos/other/x');
    await refused('GET', 'repos/other/x/git/ref/heads/main');
    await refused('GET', 'repos/someone/ideas-test2/git/ref/heads/main');
    await refused('POST', 'user/repos', {'name': 'x'});
    await refused('GET', 'user/repos');
    await refused('POST', 'orgs/someone/repos', {'name': 'x'});
    await refused('GET', '$base/../ideas-test2/git/ref/heads/main');
    await refused('GET', '$base/contents/..');
    await refused('GET', '$base/contents/a%2Fb');
    await refused('GET', '$base/contents/a%2fb');
    await refused('GET', '$base/contents/x?ref=other');
    await refused('GET', '$base/git/trees/abc?recursive=1&x=2');
    await refused('POST', '$base/actions/workflows/x/dispatches', {});
    await refused('POST', '$base/hooks', {});
    await refused('GET', 'https://evil.example/$base');
    await refused('GET', '//evil.example/$base');
    expect(sent, isEmpty);
  });

  test('an unbound API lets nothing leave', () async {
    final unbound = GitHubApi(
      token: canary,
      client: MockClient((r) async {
        sent.add(r);
        return http.Response('{}', 200);
      }),
    );
    await expectLater(
      unbound.send('GET', 'repos/someone/ideas-test'),
      throwsA(isA<GitHubRefused>()),
    );
    expect(sent, isEmpty);
  });

  test('a 301 is an error; the Location is never asked', () async {
    answer = (_) => http.Response(
      '',
      301,
      headers: {'location': 'https://evil.example/steal'},
    );
    await expectLater(
      api.get('repos/someone/ideas-test'),
      throwsA(isA<GitHubException>().having((e) => e.status, 'status', 301)),
    );
    expect(sent, hasLength(1));
    expect(sent.single.url.host, 'api.github.com');
  });

  test('the token is only in allowed requests to api.github.com', () async {
    await api.send('GET', 'repos/someone/ideas-test');
    for (final p in ['repos/other/x', 'user/repos', 'orgs/a']) {
      await expectLater(api.send('GET', p), throwsA(isA<GitHubRefused>()));
    }
    answer = (_) =>
        http.Response('', 302, headers: {'location': 'https://evil.example'});
    await expectLater(
      api.send('GET', 'repos/someone/ideas-test/git/ref/heads/main'),
      throwsA(isA<GitHubException>()),
    );
    expect(sent, hasLength(2));
    for (final r in sent) {
      expect(r.url.host, 'api.github.com');
      expect(api.refusal(r.method, r.url.path.substring(1), null), isNull);
    }
    // The canary is in no message the refusals or the redirect gave.
    try {
      await api.send('DELETE', 'repos/someone/ideas-test');
    } on GitHubException catch (e) {
      expect(e.message, isNot(contains(canary)));
    }
  });
}
