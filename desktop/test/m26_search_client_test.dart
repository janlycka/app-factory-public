// M26 Task 2 (docs/milestones/M26.criteria.md, ADR-027 section 2): the engine client's
// search calls. `searchApps` and `searchRules` send the query (and the status) and read
// `{mode, ids}`; a malformed answer is an empty result, never a throw.
import 'dart:convert';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

HttpEngineClient clientWith(FakeTransport t) => HttpEngineClient(
  Uri.parse('http://127.0.0.1:8765'),
  'tok',
  transport: t,
  retryDelay: (_) => Duration.zero,
);

void main() {
  group('searchApps', () {
    test('sends the query and reads mode and ids in order', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'mode': 'hybrid',
          'ids': ['a-2', 'a-1'],
        }),
      );
      final got = await clientWith(t).searchApps('banana "stand"*');
      expect(t.sent.single.method, 'GET');
      expect(t.sent.single.url.path, '/search/apps');
      expect(t.sent.single.url.queryParameters['q'], 'banana "stand"*');
      expect(got.mode, 'hybrid');
      expect(got.keywordOnly, isFalse);
      expect(got.ids, ['a-2', 'a-1']);
    });

    test('keyword mode says so', () async {
      final t = FakeTransport((req, _) => jsonResponse({'mode': 'keyword', 'ids': []}));
      final got = await clientWith(t).searchApps('');
      expect(got.keywordOnly, isTrue);
      expect(got.ids, isEmpty);
    });

    test('a malformed answer is an empty result', () async {
      final bodies = <Object?>[
        null,
        'junk',
        [1, 2],
        {'mode': 'hybrid'},
        {'mode': 'hybrid', 'ids': 'a-1'},
      ];
      for (final body in bodies) {
        final t = FakeTransport((req, _) => jsonResponse(body));
        final got = await clientWith(t).searchApps('x');
        expect(got.ids, isEmpty, reason: '$body');
        expect(got.keywordOnly, isTrue);
      }
      final mixed = FakeTransport(
        (req, _) => jsonResponse({
          'mode': 'odd',
          'ids': ['a-1', 3, null, 'a-2'],
        }),
      );
      final got = await clientWith(mixed).searchApps('x');
      expect(got.ids, ['a-1', 'a-2']);
      expect(got.mode, 'keyword');
    });

    test('a body that is not JSON is an empty result', () async {
      final t = FakeTransport(
        (req, _) => TransportResponse(200, Stream.value(utf8.encode('not json {'))),
      );
      final got = await clientWith(t).searchApps('x');
      expect(got.ids, isEmpty);
    });
  });

  group('searchRules', () {
    test('sends the query and the status', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'mode': 'keyword',
          'ids': ['r-1'],
        }),
      );
      final got = await clientWith(t).searchRules('plate', status: 'proposed');
      final url = t.sent.single.url;
      expect(url.path, '/search/rules');
      expect(url.queryParameters, {'q': 'plate', 'status': 'proposed'});
      expect(got.ids, ['r-1']);
    });

    test('without a status none is sent', () async {
      final t = FakeTransport((req, _) => jsonResponse({'mode': 'hybrid', 'ids': []}));
      await clientWith(t).searchRules('');
      expect(t.sent.single.url.queryParameters, {'q': ''});
    });

    test('a malformed answer is an empty result', () async {
      final t = FakeTransport((req, _) => jsonResponse({'ids': 5}));
      expect((await clientWith(t).searchRules('x')).ids, isEmpty);
    });
  });

  test('the fake records the queries and answers what it is given', () async {
    final fake = FakeEngineClient();
    expect((await fake.searchApps('a')).ids, isEmpty);
    fake.searchRulesResult = const SearchResult('hybrid', ['r-2']);
    expect((await fake.searchRules('b', status: 'approved')).ids, ['r-2']);
    expect(fake.searchAppsRequests, ['a']);
    expect(fake.searchRulesRequests, [('b', 'approved')]);
  });
}
