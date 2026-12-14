// D1: one EngineClient interface; the HTTP version sends the bearer token on every
// request, reads the token from the token file or a setting, treats 401 as final, and
// parses the API's JSON into typed models.
import 'dart:async';
import 'dart:convert';

import 'package:app_factory_desktop/engine/connection.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_transport.dart';

const token = 'tok-123';

final runSummaryJson = {
  'run_id': 'r-20261204-1a2b3c',
  'created_at': '2026-12-04T20:00:00Z',
  'updated_at': '2026-12-04T20:01:00Z',
  'status': 'waiting',
  'stop_reason': null,
  'current_stage': 'shape',
  'cost_known_usd': 0.0,
  'unknown_calls': 2,
};

final graphJson = {
  'nodes': [
    {'id': 'review', 'label': 'Review', 'kind': 'stage'},
    {'id': 'build', 'label': 'Build', 'kind': 'stage'},
  ],
  'edges': [
    {'source': 'review', 'target': 'build', 'label': 'fix round', 'kind': 'flow'},
    {'source': 'build', 'target': 'build', 'label': 'retry', 'kind': 'retry'},
  ],
  'mermaid': 'flowchart TD\n',
};

final viewJson = {
  'summary': runSummaryJson,
  'stages': [
    {
      'stage': 'shape',
      'round': 0,
      'attempt': 1,
      'started_at': '2026-12-04T20:00:00Z',
      'ended_at': '2026-12-04T20:00:01Z',
      'outcome': 'ok',
      'error': null,
      'duration_ms': 812,
      'cost_usd': 0.25,
      'unknown_calls': 0,
    },
  ],
  'waiting_for': 'spec',
  'pending': {
    'kind': 'spec',
    'spec': {
      'title': 'Todo',
      'said': ['a list'],
      'implied': ['saving'],
      'gaps': ['who'],
      'text': 'A todo app.',
      'questions': ['Who uses it?'],
    },
    'questions': ['Who uses it?'],
  },
};

HttpEngineClient clientWith(FakeTransport t) => HttpEngineClient(
      Uri.parse('http://127.0.0.1:8765'),
      token,
      transport: t,
      retryDelay: (_) => Duration.zero,
    );

TransportResponse route(SentRequest req, int n) {
  switch ('${req.method} ${req.url.path}') {
    case 'GET /info':
      return jsonResponse({'mode': 'scripted', 'version': '0.1.0'});
    case 'GET /graph':
      return jsonResponse(graphJson);
    case 'GET /runs':
      return jsonResponse([runSummaryJson]);
    case 'POST /runs':
      return jsonResponse({'run_id': 'r-new'}, status: 202);
    case 'GET /runs/r-20261204-1a2b3c':
      return jsonResponse(viewJson);
    case 'POST /runs/r-20261204-1a2b3c/answer':
      return jsonResponse({'run_id': 'r-20261204-1a2b3c'}, status: 202);
    case 'GET /events':
      return TransportResponse(200, Stream.value(sse(eventJson(1, 'run_started')).codeUnits));
  }
  return jsonResponse({'detail': {'error': 'not found'}}, status: 404);
}

void main() {
  ruleTests();
  settingsTests();
  ideasTests();
  appsTests();

  test('every request carries the bearer token, and JSON becomes typed models', () async {
    final t = FakeTransport(route);
    final EngineClient c = clientWith(t);

    final info = await c.info();
    expect(info.isScripted, isTrue);
    expect(info.version, '0.1.0');

    final g = await c.graph();
    expect(g.nodes.map((n) => n.id), ['review', 'build']);
    expect(g.edges, hasLength(2));
    expect(g.flowEdges.single.label, 'fix round');

    final runs = await c.runs();
    expect(runs.single.runId, 'r-20261204-1a2b3c');
    expect(runs.single.status, 'waiting');
    expect(runs.single.currentStage, 'shape');
    expect(runs.single.cost.label, 'unknown'); // 0 known + 2 unknown calls: never "$0.00"

    final view = await c.run('r-20261204-1a2b3c');
    expect(view.waitingFor, 'spec');
    expect(view.stages.single.durationMs, 812);
    expect(view.stages.single.cost.label, '\$0.25');
    final spec = view.specPending!;
    expect(spec.title, 'Todo');
    expect(spec.said, ['a list']);
    expect(spec.questions, ['Who uses it?']);

    expect(await c.start('a todo app'), 'r-new');
    await c.answer('r-20261204-1a2b3c', 'spec', {'decision': 'reject'});
    final e = await c.events().first;
    expect(e.type, 'run_started');

    expect(t.sent, hasLength(7)); // info, graph, runs, run, start, answer, events
    for (final r in t.sent) {
      expect(r.headers['authorization'], 'Bearer $token', reason: '${r.method} ${r.url.path}');
      expect(r.url.host, '127.0.0.1');
    }
    final start = t.sent.firstWhere((r) => r.method == 'POST' && r.url.path == '/runs');
    expect(start.body, '{"idea":"a todo app"}');
    final ans = t.sent.firstWhere((r) => r.url.path.endsWith('/answer'));
    expect(ans.body, '{"kind":"spec","answer":{"decision":"reject"}}');
  });

  test('a 401 is final: no retry on a plain request or on the event stream', () async {
    final t = FakeTransport((_, _) => jsonResponse({'detail': 'missing or wrong token'}, status: 401));
    final c = clientWith(t);
    await expectLater(c.runs(), throwsA(isA<EngineAuthError>()));
    expect(t.sent, hasLength(1));

    t.sent.clear();
    await expectLater(c.events().toList(), throwsA(isA<EngineAuthError>()));
    expect(t.sent, hasLength(1), reason: 'the stream must not reconnect after a 401');
  });

  test('409 and 422 become EngineRefused with the reason and fields', () async {
    var n = 0;
    final t = FakeTransport((_, _) => n++ == 0
        ? jsonResponse({'detail': {'error': 'run not waiting'}}, status: 409)
        : jsonResponse({
            'detail': {'error': 'invalid answer', 'fields': ['decision']},
          }, status: 422));
    final c = clientWith(t);
    Future<Object?> caught(Future<void> f) async {
      try {
        await f;
        return null;
      } on Object catch (e) {
        return e;
      }
    }

    final e409 = await caught(c.answer('r1', 'spec', {}));
    expect(e409, isA<EngineRefused>().having((e) => e.statusCode, 'status', 409));
    final e422 = await caught(c.answer('r1', 'spec', {}));
    expect(e422, isA<EngineRefused>().having((e) => e.fields, 'fields', ['decision']));
    expect((e422 as EngineRefused).message, contains('decision'));
  });

  group('token', () {
    final files = <String, String>{
      '/home/u/app-factory/engine/pyproject.toml': '',
      '/home/u/app-factory/data/api-token': 'from-file\n',
      '/scratch/data/api-token': 'from-data-dir',
    };
    String? read(String p) => files[p];
    bool exists(String p) => files.containsKey(p);

    ConnectionSettings resolve({String? typed, Map<String, String> env = const {}}) =>
        ConnectionSettings.resolve(
          typedToken: typed,
          env: env,
          startDirs: ['/home/u/app-factory/desktop/build/linux/x64/release/bundle'],
          readFile: read,
          exists: exists,
        );

    test('read from <repo>/data/api-token, found above the app', () {
      final s = resolve();
      expect(s.token, 'from-file');
      expect(s.tokenSource, '/home/u/app-factory/data/api-token');
      expect(s.baseUrl, 'http://127.0.0.1:8765');
    });

    test('FACTORY_DATA_DIR, then FACTORY_API_TOKEN, then the settings field win', () {
      expect(resolve(env: {'FACTORY_DATA_DIR': '/scratch/data'}).token, 'from-data-dir');
      expect(resolve(env: {'FACTORY_API_TOKEN': 'from-env', 'FACTORY_DATA_DIR': '/scratch/data'}).token,
          'from-env');
      expect(resolve(typed: 'typed', env: {'FACTORY_API_TOKEN': 'from-env'}).token, 'typed');
    });

    test('no token anywhere gives an empty token, not a crash', () {
      final s = ConnectionSettings.resolve(env: const {}, startDirs: ['/nowhere'], readFile: (_) => null, exists: (_) => false);
      expect(s.token, isEmpty);
    });
  });
}

// ADR-003 sections 7 and 13: the rule routes, their JSON and their errors.
final ruleSample = {
  'id': 'learned-001',
  'principle': 'Say what the page is for.',
  'reason': 'I could not tell what it did',
  'example': {'run_id': 'r-1', 'correction': 'add a title'},
  'counter_example': null,
  'applies_when': null,
  'scope': 'wording',
  'group': 'taste',
  'checkable_from': 'diff',
  'check': null,
  'priority_note': null,
  'status': 'proposed',
  'source': {'from': 'run r-1', 'date': '2026-12-04', 'kind': 'recorded', 'run_id': 'r-1'},
  'nearest': [
    {'id': 'demo-001', 'principle': 'A page says what it is for.', 'status': 'approved'},
  ],
};

TransportResponse ruleRoute(SentRequest req, int n) {
  switch ('${req.method} ${req.url.path}') {
    case 'GET /rules':
      return jsonResponse({
        'rules': [ruleSample],
      });
    case 'GET /rules/learned-001':
      return jsonResponse({
        ...ruleSample,
        'history': [
          {
            'at': '2026-12-04T23:10:05.123Z',
            'status': 'proposed',
            'decision': 'propose',
            'by': 'learn',
            'reason': 'proposed from a correction',
          },
        ],
      });
    case 'POST /rules/learned-001/decision':
      return jsonResponse({...ruleSample, 'status': 'approved'});
    case 'POST /rules/gone/decision':
      return jsonResponse({'detail': {'error': 'rule not found'}}, status: 404);
    case 'POST /rules/done/decision':
      return jsonResponse({'detail': {'error': 'rule state'}}, status: 409);
    case 'POST /rules/bad/decision':
      return jsonResponse({
        'detail': {'error': 'invalid rule', 'fields': ['scope']},
      }, status: 422);
  }
  return jsonResponse({'detail': {'error': 'not found'}}, status: 404);
}

Future<Object?> caughtError(Future<void> f) async {
  try {
    await f;
    return null;
  } on Object catch (e) {
    return e;
  }
}

void ruleTests() {
  group('rules', () {
    test('GET /rules?status= parses rules, example, source date and nearest', () async {
      final t = FakeTransport(ruleRoute);
      final c = clientWith(t);
      final rules = await c.rules(status: 'proposed');
      expect(t.sent.single.url.queryParameters, {'status': 'proposed'});
      expect(t.sent.single.headers['authorization'], 'Bearer $token');
      final r = rules.single;
      expect(r.id, 'learned-001');
      expect(r.principle, 'Say what the page is for.');
      expect(r.reason, 'I could not tell what it did');
      expect(r.exampleLines, ['run_id: r-1', 'correction: add a title']);
      expect(r.appliesWhen, isNull);
      expect(r.scope, 'wording');
      expect(r.group, 'taste');
      expect(r.checkableFrom, 'diff');
      expect(r.status, 'proposed');
      expect(r.source.from, 'run r-1');
      expect(r.source.date, '2026-12-04');
      expect(r.source.runId, 'r-1');
      expect(r.nearest.single.id, 'demo-001');
      expect(r.nearest.single.status, 'approved');
      expect(r.history, isEmpty);

      await c.rules();
      expect(t.sent.last.url.query, isEmpty, reason: 'no status means every rule');
    });

    test('example may be a string or null', () {
      expect(Rule.fromJson({...ruleSample, 'example': 'a bare form'}).exampleLines, ['a bare form']);
      expect(Rule.fromJson({...ruleSample, 'example': null}).exampleLines, isEmpty);
    });

    test('GET /rules/{id} adds history', () async {
      final c = clientWith(FakeTransport(ruleRoute));
      final r = await c.rule('learned-001');
      expect(r.history.single.decision, 'propose');
      expect(r.history.single.by, 'learn');
      expect(r.history.single.reason, 'proposed from a correction');
      expect(r.history.single.at, '2026-12-04T23:10:05.123Z');
    });

    test('POST /rules/{id}/decision sends only what is given and returns the rule', () async {
      final t = FakeTransport(ruleRoute);
      final c = clientWith(t);
      final r = await c.decideRule('learned-001', 'approve');
      expect(r.status, 'approved');
      expect(t.sent.last.body, '{"decision":"approve"}');
      await c.decideRule('learned-001', 'edit',
          reason: 'clearer', fields: {'principle': 'Name the page.', 'scope': 'layout'});
      expect(t.sent.last.body,
          '{"decision":"edit","reason":"clearer","fields":{"principle":"Name the page.","scope":"layout"}}');
    });

    test('404, 409 and 422 become plain messages about the rule', () async {
      final c = clientWith(FakeTransport(ruleRoute));
      final e404 = await caughtError(c.decideRule('gone', 'approve')) as EngineRefused;
      expect(e404.statusCode, 404);
      expect(e404.message, contains('rule'));
      expect(e404.message, isNot(contains('run')));
      final e409 = await caughtError(c.decideRule('done', 'approve')) as EngineRefused;
      expect(e409.statusCode, 409);
      expect(e409.message, contains('already been decided'));
      final e422 = await caughtError(c.decideRule('bad', 'approve')) as EngineRefused;
      expect(e422.fields, ['scope']);
      expect(e422.message, contains('scope'));
      expect(e422.message, contains('rule'));
    });
  });
}

final modelSettingsJson = {
  'mode': 'live',
  'server': 'custom',
  'base_url': 'http://127.0.0.1:11434/v1',
  'builder_model': 'qwen3-coder:30b',
  'light_model': 'qwen3:8b',
  'local': true,
  'key_present': false,
  'source': 'settings',
};

void settingsTests() {
  group('model settings (ADR-004 10.10)', () {
    test('/info parses server and local, and tolerates an older engine without them', () async {
      var n = 0;
      final t = FakeTransport((_, _) => n++ == 0
          ? jsonResponse({'mode': 'live', 'version': '0.2.0', 'server': 'custom', 'local': true})
          : jsonResponse({'mode': 'live', 'version': '0.1.0'}));
      final c = clientWith(t);
      final now = await c.info();
      expect(now.server, 'custom');
      expect(now.local, isTrue);
      expect(now.bannerText, 'Live — local server');
      final old = await c.info();
      expect(old.server, isNull);
      expect(old.local, isFalse);
      expect(old.bannerText, isNull);
      expect(const EngineInfo(mode: 'scripted', version: '0').bannerText,
          'Scripted — no model, no cost');
      expect(const EngineInfo(mode: 'live', version: '0', server: 'openrouter').bannerText,
          'Live — OpenRouter');
      expect(const EngineInfo(mode: 'live', version: '0', server: 'custom').bannerText,
          'Live — custom server');
    });

    test('GET, PUT with the four fields, DELETE and POST test', () async {
      final t = FakeTransport((req, _) {
        switch ('${req.method} ${req.url.path}') {
          case 'GET /settings/models':
          case 'PUT /settings/models':
            return jsonResponse(modelSettingsJson);
          case 'DELETE /settings/models':
            return jsonResponse({...modelSettingsJson, 'server': 'openrouter', 'local': false, 'source': 'env'});
          case 'POST /settings/models/test':
            return jsonResponse({'ok': true, 'model_id': 'qwen3:8b', 'duration_ms': 812, 'error': null});
        }
        return jsonResponse({'detail': {'error': 'not found'}}, status: 404);
      });
      final c = clientWith(t);
      final m = await c.modelSettings();
      expect(m.mode, 'live');
      expect(m.server, 'custom');
      expect(m.baseUrl, 'http://127.0.0.1:11434/v1');
      expect(m.builderModel, 'qwen3-coder:30b');
      expect(m.lightModel, 'qwen3:8b');
      expect(m.local, isTrue);
      expect(m.keyPresent, isFalse);
      expect(m.fromSettingsFile, isTrue);

      await c.saveModelSettings(
          server: 'custom',
          baseUrl: 'http://127.0.0.1:11434/v1',
          builderModel: 'qwen3-coder:30b',
          lightModel: 'qwen3:8b');
      final put = t.sent.last;
      expect(put.method, 'PUT');
      expect(jsonDecode(put.body!), {
        'server': 'custom',
        'base_url': 'http://127.0.0.1:11434/v1',
        'builder_model': 'qwen3-coder:30b',
        'light_model': 'qwen3:8b',
      });

      final back = await c.resetModelSettings();
      expect(t.sent.last.method, 'DELETE');
      expect(back.fromSettingsFile, isFalse);

      final r = await c.testModelConnection();
      expect(t.sent.last.method, 'POST');
      expect(t.sent.last.url.path, '/settings/models/test');
      expect(r.ok, isTrue);
      expect(r.modelId, 'qwen3:8b');
      expect(r.durationMs, 812);
      expect(r.error, isNull);
      for (final s in t.sent) {
        expect(s.headers['authorization'], 'Bearer $token');
      }
    });

    test('409, 422 and 429 from the settings routes become EngineRefused', () async {
      var n = 0;
      final t = FakeTransport((_, _) => switch (n++) {
            0 => jsonResponse({'detail': {'error': 'scripted mode'}}, status: 409),
            1 => jsonResponse({'detail': {'error': 'too soon'}}, status: 429),
            _ => jsonResponse({
                'detail': {'error': 'invalid settings', 'fields': ['base_url']},
              }, status: 422),
          });
      final c = clientWith(t);
      await expectLater(c.testModelConnection(),
          throwsA(isA<EngineRefused>().having((e) => e.statusCode, 'status', 409)));
      await expectLater(c.testModelConnection(),
          throwsA(isA<EngineRefused>().having((e) => e.error, 'error', 'too soon')));
      await expectLater(
          c.saveModelSettings(server: 'custom', baseUrl: 'x', builderModel: 'a', lightModel: 'b'),
          throwsA(isA<EngineRefused>().having((e) => e.fields, 'fields', ['base_url'])));
    });
  });
}

// D14 (ADR-007 section 4): GET /ideas, POST /ideas/poll, POST /ideas/{id}/start, and a
// run's source.
final ideasJson = {
  'enabled': true,
  'autostart': false,
  'source': 'github:someone/ideas',
  'last_poll_at': '2026-12-04T12:04:00Z',
  'last_error': null,
  'baseline': '2026-12-04T10:00:00Z',
  'ideas': [
    {
      'idea_id': 'idea-007',
      'title': 'a todo app',
      'state': 'pulled',
      'run_id': null,
      'skipped_reason': null,
      'received_at': '2026-12-04T12:03:00Z',
    },
    {
      'idea_id': 'idea-006',
      'title': 'old',
      'state': 'skipped',
      'run_id': null,
      'skipped_reason': 'before baseline',
      'received_at': '2026-12-04T12:02:00Z',
    },
  ],
};

TransportResponse ideasRoute(SentRequest req, int n) {
  switch ('${req.method} ${req.url.path}') {
    case 'GET /ideas':
      return jsonResponse(ideasJson);
    case 'POST /ideas/poll':
      return jsonResponse({...ideasJson, 'last_error': '401 bad credentials'});
    case 'POST /ideas/idea%207/start':
      return jsonResponse({'run_id': 'r-phone-1'}, status: 202);
    case 'POST /ideas/started/start':
      return jsonResponse({'detail': {'error': 'idea started'}}, status: 409);
    case 'GET /runs':
      return jsonResponse([
        {
          ...runSummaryJson,
          'source': {'kind': 'phone', 'idea_id': 'idea-007', 'title': 'a todo app'},
        },
        {...runSummaryJson, 'run_id': 'r-typed', 'source': {'kind': 'typed'}},
        {...runSummaryJson, 'run_id': 'r-old'},
      ]);
  }
  return jsonResponse({'detail': 'Not Found'}, status: 404);
}

void ideasTests() {
  group('ideas from the phone (ADR-007)', () {
    test('GET /ideas parses the status and the ideas', () async {
      final t = FakeTransport(ideasRoute);
      final s = (await clientWith(t).ideas())!;
      expect(t.sent.single.headers['authorization'], 'Bearer $token');
      expect(s.enabled, isTrue);
      expect(s.autostart, isFalse);
      expect(s.lastPollAt, DateTime.utc(2026, 12, 4, 12, 4));
      expect(s.lastError, isNull);
      expect(s.ideas, hasLength(2));
      final i = s.ideas.first;
      expect(i.ideaId, 'idea-007');
      expect(i.title, 'a todo app');
      expect(i.state, 'pulled');
      expect(i.runId, isNull);
      expect(i.receivedAt, DateTime.utc(2026, 12, 4, 12, 3));
      expect(s.ideas.last.skippedReason, 'before baseline');
      expect(s.newIdeas.map((i) => i.ideaId), ['idea-007']);
    });

    test('an engine without /ideas (404) gives null, not an error', () async {
      final c = clientWith(FakeTransport((_, _) => jsonResponse({'detail': 'Not Found'}, status: 404)));
      expect(await c.ideas(), isNull);
    });

    test('POST /ideas/poll returns the status; start sends the encoded id', () async {
      final t = FakeTransport(ideasRoute);
      final c = clientWith(t);
      final s = await c.pollIdeas();
      expect(s.lastError, '401 bad credentials');
      expect(t.sent.last.method, 'POST');
      expect(t.sent.last.url.path, '/ideas/poll');
      expect(await c.startIdea('idea 7'), 'r-phone-1');
      expect(t.sent.last.url.toString(), contains('/ideas/idea%207/start'));
      final e = await caughtError(c.startIdea('started')) as EngineRefused;
      expect(e.statusCode, 409);
    });

    test("a run's source: phone with idea id and title; typed or missing is typed", () async {
      final runs = await clientWith(FakeTransport(ideasRoute)).runs();
      expect(runs[0].source.isPhone, isTrue);
      expect(runs[0].source.ideaId, 'idea-007');
      expect(runs[0].source.title, 'a todo app');
      expect(runs[1].source.isPhone, isFalse);
      expect(runs[2].source.isPhone, isFalse);
      expect(runs[2].source.kind, 'typed');
    });
  });
}

TransportResponse appsRoute(SentRequest req, int n) {
  switch ('${req.method} ${req.url.path}') {
    case 'GET /apps':
      return jsonResponse([
        {
          'app_id': 'a-20261205-abc123',
          'title': 'Todo',
          'state': 'delivered',
          'runs': 2,
          'waiting': 1,
          'last_cost_usd': 0.12,
          'unknown_calls': 0,
          'updated_at': '2026-12-05T10:00:00Z',
        },
        {
          'app_id': 'a-20261205-def456',
          'title': 'Notes',
          'state': 'building',
          'runs': 1,
          'waiting': 0,
          'last_cost_usd': null,
          'unknown_calls': 1,
          'updated_at': '2026-12-05T09:00:00Z',
        },
      ]);
    case 'GET /apps/a-20261205-abc123':
      return jsonResponse({
        'app_id': 'a-20261205-abc123',
        'title': 'Todo',
        'state': 'delivered',
        'head': '0123456789abcdef',
        'runs': [
          {...runSummaryJson, 'status': 'delivered', 'app_id': 'a-20261205-abc123', 'kind': 'feature'},
          {...runSummaryJson, 'run_id': 'r-old'},
        ],
        'waiting': [
          {'request_id': 7, 'kind': 'fix', 'title': 'the button does nothing', 'reported_on': '2026-12-05'},
        ],
      });
    case 'GET /apps/nope':
      return jsonResponse({'detail': 'app not found'}, status: 404);
    case 'POST /apps/a-20261205-abc123/runs':
      final body = jsonDecode(req.body!) as Map;
      if (body['kind'] == 'feature') return jsonResponse({'run_id': 'r-follow'}, status: 202);
      return jsonResponse({'detail': 'app is busy'}, status: 409);
    case 'POST /apps/a-20261205-abc123/requests/7/start':
      return jsonResponse({'run_id': 'r-req'}, status: 202);
    case 'POST /apps/a-20261205-abc123/requests/8/start':
      return jsonResponse({'detail': {'error': 'request already started'}}, status: 409);
  }
  return jsonResponse({'detail': 'Not Found'}, status: 404);
}

void appsTests() {
  group('apps and follow-up runs (ADR-013)', () {
    test('GET /apps parses each row; an unknown cost stays unknown', () async {
      final t = FakeTransport(appsRoute);
      final apps = await clientWith(t).apps();
      expect(t.sent.single.headers['authorization'], 'Bearer $token');
      expect(apps.map((a) => a.appId), ['a-20261205-abc123', 'a-20261205-def456']);
      final a = apps.first;
      expect(a.title, 'Todo');
      expect(a.state, 'delivered');
      expect(a.runs, 2);
      expect(a.waiting, 1);
      expect(a.lastCost.label, r'$0.12');
      expect(a.updatedAt, DateTime.utc(2026, 12, 5, 10));
      expect(apps.last.lastCost.isUnknown, isTrue);
    });

    test('GET /apps/{id} parses head, runs with app id and kind, and waiting requests', () async {
      final v = await clientWith(FakeTransport(appsRoute)).app('a-20261205-abc123');
      expect(v.head, '0123456789abcdef');
      expect(v.isDelivered, isTrue);
      expect(v.runs.first.appId, 'a-20261205-abc123');
      expect(v.runs.first.kind, 'feature');
      expect(v.runs.last.appId, isNull, reason: 'an older engine sends no app id');
      expect(v.runs.last.kind, 'new');
      expect(v.waiting.single.requestId, '7');
      expect(v.waiting.single.kind, 'fix');
      expect(v.waiting.single.title, 'the button does nothing');
    });

    test('an unknown app is a 404 with its reason', () async {
      final e = await caughtError(clientWith(FakeTransport(appsRoute)).app('nope')) as EngineRefused;
      expect(e.statusCode, 404);
      expect(e.error, 'app not found');
    });

    test('a follow-up sends request and kind; a 409 carries the reason as a string detail', () async {
      final t = FakeTransport(appsRoute);
      final c = clientWith(t);
      expect(await c.startFollowUp('a-20261205-abc123', 'add a due date', 'feature'), 'r-follow');
      expect(t.sent.last.method, 'POST');
      expect(jsonDecode(t.sent.last.body!), {'request': 'add a due date', 'kind': 'feature'});
      final e = await caughtError(c.startFollowUp('a-20261205-abc123', 'x', 'fix')) as EngineRefused;
      expect(e.statusCode, 409);
      expect(e.error, 'app is busy');
      expect(e.message, contains('app is busy'));
    });

    test('a waiting request starts by its id; a 409 as a map detail carries its reason too', () async {
      final t = FakeTransport(appsRoute);
      final c = clientWith(t);
      expect(await c.startRequest('a-20261205-abc123', '7'), 'r-req');
      expect(t.sent.last.url.path, '/apps/a-20261205-abc123/requests/7/start');
      final e = await caughtError(c.startRequest('a-20261205-abc123', '8')) as EngineRefused;
      expect(e.message, contains('request already started'));
    });

    test('app_changed events come with the sentinel run id', () {
      final e = EngineEvent.fromJson({
        'seq': 3,
        'run_id': appsRunId,
        'at': '2026-12-05T10:00:00Z',
        'type': 'app_changed',
        'stage': null,
        'data': {'app_id': 'a-1'},
      });
      expect(e.runId, 'apps');
      expect(e.data['app_id'], 'a-1');
    });
  });
}
