// The model server (M17 C9, ADR-020 section 4): OpenRouter or an own
// server; the key only to its own host; plain http only to a private
// address; only model, messages and response_format in a request.
import 'dart:convert';

import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/llm/model_server.dart';
import 'package:app_factory_phone/new_idea/idea_refiner.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'fake_openrouter.dart';

const orKey = 'sk-or-canary1';
const ownKey = 'own-canary1';
const own = 'http://192.168.1.20:11434/v1';

const idea = Idea(
  id: 'idea-001',
  name: 'Tea Counter',
  slug: 'tea-counter',
  folder: 'throwaway',
  path: 'throwaway/tea-counter.md',
  summary: 'An app that counts cups of tea.',
  status: IdeaStatus.pending,
  loggedOn: '2026-12-09',
  updatedOn: '2026-12-09',
);

const ideaReply = {
  'name': 'Tea Counter',
  'slug': 'tea-counter',
  'folder': 'throwaway',
  'pitch': 'An app that counts cups of tea.',
  'summary': 'The person wants to count cups of tea.',
  'missing': <String>[],
  'related': <Object>[],
};

const bugReply = {
  'title': 'Count resets',
  'description': 'The count goes back to zero.',
  'missing': <String>[],
};

const settings = AppSettings(
  ideasRepo: 'someone/ideas-test',
  checkedRepo: 'someone/ideas-test',
  gitHubToken: 'github_pat_canary1',
  model: 'some/model',
  modelKey: orKey,
);

/// Every byte of [r] that could carry a key: URL, headers, body.
String everything(http.Request r) =>
    '${r.url} ${jsonEncode(r.headers)} ${r.body}';

void main() {
  test('OpenRouter: its fixed address, with the key', () async {
    final fake = FakeOpenRouter([ideaReply]);
    final server = ModelServer.fromSettings(settings, client: fake.client);
    expect(
      server.chatUrl.toString(),
      'https://openrouter.ai/api/v1/chat/completions',
    );
    await IdeaRefiner(model: 'some/model', server: server).refine('tea');
    final r = fake.requests.single;
    expect(r.url.toString(), 'https://openrouter.ai/api/v1/chat/completions');
    expect(r.headers['Authorization'], 'Bearer $orKey');
    expect(r.followRedirects, isFalse);
  });

  test('an own server: its address; the key only when one is set', () async {
    final fake = FakeOpenRouter([ideaReply, ideaReply]);
    final noKey = ModelServer(
      kind: ModelServerKind.own,
      serverUrl: own,
      model: 'llama',
      client: fake.client,
    );
    await IdeaRefiner(model: 'llama', server: noKey).refine('tea');
    final withKey = ModelServer(
      kind: ModelServerKind.own,
      serverUrl: '$own/',
      key: ownKey,
      model: 'llama',
      client: fake.client,
    );
    await IdeaRefiner(model: 'llama', server: withKey).refine('tea');
    expect(fake.requests, hasLength(2));
    for (final r in fake.requests) {
      expect(r.url.toString(), '$own/chat/completions');
    }
    expect(fake.requests[0].headers.containsKey('Authorization'), isFalse);
    expect(fake.requests[1].headers['Authorization'], 'Bearer $ownKey');
  });

  test('plain http to a public address is refused before sending', () async {
    final fake = FakeOpenRouter([ideaReply, ideaReply]);
    for (final url in ['http://example.com/v1', 'http://8.8.8.8/v1']) {
      final s = ModelServer(
        kind: ModelServerKind.own,
        serverUrl: url,
        model: 'llama',
        client: fake.client,
      );
      expect(s.problem, contains('own network'));
      await expectLater(
        IdeaRefiner(model: 'llama', server: s).refine('tea'),
        throwsA(isA<RefineException>()),
      );
      expect(await s.test(), contains('own network'));
    }
    expect(fake.requests, isEmpty);
    for (final ok in [
      'https://models.example.com/v1',
      'http://10.1.2.3/v1',
      'http://172.16.0.1/v1',
      'http://172.31.255.1/v1',
      'http://127.0.0.1:1234/v1',
      'http://localhost:11434/v1',
      'http://box.local:8080/v1',
    ]) {
      expect(ModelServer.urlProblem(ok), isNull, reason: ok);
    }
    for (final bad in [
      'http://172.32.0.1/v1',
      'http://192.169.0.1/v1',
      'http://11.0.0.1/v1',
      'ftp://192.168.1.2/v1',
      'not a url',
      '',
    ]) {
      expect(ModelServer.urlProblem(bad), isNotNull, reason: bad);
    }
  });

  test(
    'switching to an own server: the OpenRouter key never goes there',
    () async {
      final c = SettingsController(MemorySettingsStore(settings));
      await c.load();
      await c.update(
        c.value.copyWith(server: ModelServerKind.own, serverUrl: own),
      );
      expect(c.value.modelKey, isEmpty);
      final fake = FakeOpenRouter([ideaReply]);
      await IdeaRefiner.fromSettings(
        c.value,
        client: fake.client,
      ).refine('tea');
      final r = fake.requests.single;
      expect(r.url.host, '192.168.1.20');
      expect(everything(r), isNot(contains(orKey)));
      expect(r.headers.containsKey('Authorization'), isFalse);
    },
  );

  test('switching to OpenRouter: the own key never goes there', () async {
    final c = SettingsController(
      MemorySettingsStore(
        settings.copyWith(
          server: ModelServerKind.own,
          serverUrl: own,
          modelKey: ownKey,
        ),
      ),
    );
    await c.load();
    expect(c.value.modelKey, ownKey);
    await c.update(c.value.copyWith(server: ModelServerKind.openRouter));
    expect(c.value.modelKey, isEmpty);
    final fake = FakeOpenRouter([ideaReply]);
    await expectLater(
      IdeaRefiner.fromSettings(c.value, client: fake.client).refine('tea'),
      throwsA(
        isA<RefineException>().having(
          (e) => e.message,
          'message',
          RefineException.noKey,
        ),
      ),
    );
    expect(fake.requests, isEmpty);
    // With a new key it goes, and only the new one.
    await c.update(c.value.copyWith(modelKey: orKey));
    await IdeaRefiner.fromSettings(c.value, client: fake.client).refine('tea');
    final r = fake.requests.single;
    expect(r.url.host, 'openrouter.ai');
    expect(everything(r), isNot(contains(ownKey)));
  });

  test('a request carries model, messages and response_format only', () async {
    final fake = FakeOpenRouter([
      ideaReply,
      bugReply,
      bugReply,
      {'name': 'x'},
    ]);
    final server = ModelServer.fromSettings(settings, client: fake.client);
    final refiner = IdeaRefiner(model: 'some/model', server: server);
    await refiner.refine('tea');
    await refiner.refineBug('it resets', idea: idea, spec: '# Tea Counter');
    await refiner.refineBug(
      'add a chart',
      idea: idea,
      spec: '# Tea Counter',
      kind: BugKind.feature,
    );
    expect(await server.test(), isNull);
    expect(fake.bodies, hasLength(4));
    for (final body in fake.bodies) {
      expect(body.keys.toSet(), {'model', 'messages', 'response_format'});
      expect(body['model'], 'some/model');
    }
  });

  test('a 400 shows the server\'s own reason; test() returns it', () async {
    final client = MockClient(
      (r) async => http.Response(
        jsonEncode({
          'error': {'message': 'Invalid schema for response_format'},
        }),
        400,
      ),
    );
    final server = ModelServer.fromSettings(settings, client: client);
    await expectLater(
      IdeaRefiner(model: 'some/model', server: server).refine('tea'),
      throwsA(
        isA<RefineException>().having(
          (e) => e.message,
          'message',
          allOf(
            contains('OpenRouter'),
            contains('400'),
            contains('Invalid schema for response_format'),
          ),
        ),
      ),
    );
    final reason = await server.test();
    expect(reason, contains('Invalid schema for response_format'));
    expect(reason, isNot(contains(orKey)));
    final ownServer = ModelServer(
      kind: ModelServerKind.own,
      serverUrl: own,
      model: 'llama',
      client: client,
    );
    expect(await ownServer.test(), contains('192.168.1.20'));
  });

  test('test() is null on a good answer', () async {
    final fake = FakeOpenRouter([
      {'name': 'Tea Timer'},
    ]);
    final server = ModelServer(
      kind: ModelServerKind.own,
      serverUrl: own,
      model: 'llama',
      client: fake.client,
    );
    expect(await server.test(), isNull);
    expect(fake.requests.single.url.toString(), '$own/chat/completions');
  });

  test('a redirect is an error, not followed', () async {
    final client = MockClient(
      (r) async => http.Response(
        '',
        307,
        headers: {'location': 'https://evil.example/steal'},
      ),
    );
    final server = ModelServer.fromSettings(settings, client: client);
    expect(await server.test(), contains('307'));
  });
}
