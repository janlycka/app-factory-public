// D4 (M14, ADR-018): the client layer parses the trace, a rule's card, the model per stage
// and the trust number as the ADR's samples have them; a null cost stays null; a missing
// card is null; a 404 from an engine without the route is "not available" (null).
import 'dart:convert';

import 'package:app_factory_desktop/engine/details_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/ui/settings_screen.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_engine_client.dart';
import 'fake_transport.dart';

/// ADR-018 section 1.3's sample, with a known cost added to the totals.
final traceJson = {
  'run_id': 'r-20261207-aaaaaa',
  'items': [
    {
      'kind': 'model', 'start': '2026-12-07T01:02:03.004Z', 'stage': 'build', //
      'round': 0, 'attempt': 0, 'what': 'builder:r0', 'model': 'claude-sonnet',
      'server': 'custom', 'input_tokens': 5120, 'output_tokens': 812,
      'duration_ms': 4210, 'cost_usd': null, 'cost_status': 'unknown',
      'outcome': 'ok', 'error': null,
    },
    {
      'kind': 'tool', 'start': '2026-12-07T01:02:07.300Z', 'stage': 'build', //
      'round': null, 'attempt': null, 'what': 'write_file', 'model': null,
      'server': null, 'input_tokens': null, 'output_tokens': null,
      'duration_ms': 12, 'cost_usd': null, 'cost_status': 'none',
      'outcome': 'ok', 'error': null,
    },
    {
      'kind': 'model', 'start': '2026-12-07T01:03:00.000Z', 'stage': 'review', //
      'round': 1, 'attempt': 2, 'what': 'reviewer:taste', 'model': 'claude-haiku',
      'server': 'openrouter', 'input_tokens': 900, 'output_tokens': 40,
      'duration_ms': 30000, 'cost_usd': 0.0012, 'cost_status': 'reported',
      'outcome': 'deadline', 'error': 'TimeoutError',
    },
  ],
  'totals': {
    'model_calls': 14, 'tool_calls': 31, //
    'input_tokens': 50210, 'output_tokens': 6120, 'tokens_missing': 0,
    'cost': {'known_usd': 0.12, 'unknown_calls': 3},
  },
  'truncated': 7,
};

final stagesJson = {
  'stages': {'shape': 'balanced', 'build': 'cheap', 'review': 'balanced', 'learn': 'best'},
  'models': {
    for (final s in ['shape', 'build', 'review', 'learn'])
      s: {
        'cheap': 'claude-haiku',
        'balanced': s == 'build' ? 'claude-opus' : 'claude-haiku',
        'best': 'claude-opus',
      },
  },
  'source': 'settings',
};

/// ADR-018 section 4.3's sample.
final trustJson = {
  'min_runs': 5,
  'kinds': [
    {
      'kind': 'web-small',
      'layout': {'first': 4, 'picked': 5},
      'accepted': {'without': 7, 'answered': 9},
      'number': 0.78,
    },
    {
      'kind': null,
      'layout': {'first': 1, 'picked': 2},
      'accepted': {'without': 3, 'answered': 4},
      'number': null,
    },
  ],
};

Map<String, dynamic> ruleJson({Map<String, dynamic>? card}) => {
  'id': 'r-learned',
  'principle': 'Put the add button next to the field.',
  'reason': 'I had to look for it',
  'example': {'run_id': 'r-1', 'correction': 'Put the add button next to the field'},
  'status': 'approved',
  'source': {'from': 'run r-1', 'date': '2026-12-05', 'kind': 'recorded', 'run_id': 'r-1'},
  'card': ?card,
};

HttpEngineClient clientWith(FakeTransport t) => HttpEngineClient(
  Uri.parse('http://127.0.0.1:8765'),
  'tok',
  transport: t,
  retryDelay: (_) => Duration.zero,
);

/// A missing route as FastAPI answers it.
TransportResponse missingRoute() => jsonResponse({'detail': 'Not Found'}, status: 404);

void main() {
  test('the trace parses, with a null cost kept null and totals as a Cost', () async {
    final t = FakeTransport(
      (req, _) => '${req.method} ${req.url.path}' == 'GET /runs/r-20261207-aaaaaa/trace'
          ? jsonResponse(traceJson)
          : missingRoute(),
    );
    final trace = (await clientWith(t).trace('r-20261207-aaaaaa'))!;
    expect(t.sent.single.headers['authorization'], 'Bearer tok');
    expect(trace.runId, 'r-20261207-aaaaaa');
    expect(trace.truncated, 7);
    expect(trace.items, hasLength(3));

    final model = trace.items[0];
    expect(model.kind, 'model');
    expect(model.isTool, isFalse);
    expect(model.start, DateTime.utc(2026, 12, 7, 1, 2, 3, 4));
    expect((model.stage, model.round, model.attempt), ('build', 0, 0));
    expect((model.what, model.model, model.server), ('builder:r0', 'claude-sonnet', 'custom'));
    expect((model.inputTokens, model.outputTokens, model.durationMs), (5120, 812, 4210));
    expect(model.costUsd, isNull, reason: 'an unknown cost is never read as 0');
    expect(model.costStatus, 'unknown');
    expect((model.outcome, model.error), ('ok', null));

    final tool = trace.items[1];
    expect(tool.isTool, isTrue);
    expect((tool.round, tool.attempt, tool.model, tool.inputTokens), (null, null, null, null));
    expect((tool.costUsd, tool.costStatus, tool.durationMs), (null, 'none', 12));

    final late = trace.items[2];
    expect((late.costUsd, late.costStatus), (0.0012, 'reported'));
    expect((late.outcome, late.error), ('deadline', 'TimeoutError'));

    final totals = trace.totals;
    expect((totals.modelCalls, totals.toolCalls), (14, 31));
    expect((totals.inputTokens, totals.outputTokens, totals.tokensMissing), (50210, 6120, 0));
    expect(totals.cost.label, '\$0.12 + unknown');
  });

  test('a trace whose costs are all unknown totals "unknown", never \$0', () {
    final trace = RunTrace.fromJson({
      ...traceJson,
      'totals': {
        ...(traceJson['totals']! as Map<String, dynamic>),
        'cost': {'known_usd': 0.0, 'unknown_calls': 3},
      },
    });
    expect(trace.totals.cost.label, 'unknown');
    final none = RunTrace.fromJson({
      ...traceJson,
      'totals': {
        ...(traceJson['totals']! as Map<String, dynamic>),
        'cost': {'known_usd': null, 'unknown_calls': 0},
      },
    });
    expect(none.totals.cost.label, 'unknown');
  });

  test('an unknown run is an error; an engine without the route is "not available"', () async {
    final unknown = FakeTransport(
      (_, _) => jsonResponse({
        'detail': {'error': 'run not found'},
      }, status: 404),
    );
    await expectLater(
      clientWith(unknown).trace('r-x'),
      throwsA(isA<EngineRefused>().having((e) => e.statusCode, 'status', 404)),
    );

    final old = FakeTransport((_, _) => missingRoute());
    final c = clientWith(old);
    expect(await c.trace('r-x'), isNull);
    expect(await c.stageModels(), isNull);
    expect(await c.trust(), isNull);
    expect(old.sent.map((r) => '${r.method} ${r.url.path}'), [
      'GET /runs/r-x/trace',
      'GET /settings/stages',
      'GET /trust',
    ]);
  });

  test('a rule carries its card; a rule from an older engine has none', () {
    final card = RuleCard.fromJson(ruleCardJson());
    expect(card.source.from, 'run');
    expect(card.source.runId, 'r-1');
    expect(card.source.appId, 'a-20261205-abcdef');
    expect(card.source.appTitle, 'Shopping list');
    expect(card.source.correction, 'Put the add button next to the field');
    expect(card.source.date, '2026-12-05');
    expect((card.appliedApps, card.overriddenApps, card.notRecordedApps), (3, 1, 5));
    expect(card.since, DateTime.utc(2026, 12, 7, 0, 10));

    final withCard = makeRule(
      'r-learned',
      card: ruleCardJson(appId: null, appTitle: null, since: null),
    );
    expect(withCard.card!.source.appId, isNull, reason: 'app not recorded');
    expect(withCard.card!.since, isNull);
    final demo = makeRule(
      'r-demo',
      from: 'demo',
      card: ruleCardJson(from: 'demo'),
    );
    expect(demo.card!.source.from, 'demo');
    expect(demo.card!.source.correction, isNull);

    expect(makeRule('r-old').card, isNull);
  });

  test('GET /rules and GET /rules/{id} parse the card', () async {
    final t = FakeTransport(
      (req, _) => switch (req.url.path) {
        '/rules' => jsonResponse({
          'rules': [ruleJson(card: ruleCardJson()), ruleJson()],
        }),
        _ => jsonResponse(ruleJson(card: ruleCardJson(applied: 1))),
      },
    );
    final c = clientWith(t);
    final rules = await c.rules();
    expect(rules[0].card!.appliedApps, 3);
    expect(rules[1].card, isNull);
    expect((await c.rule('r-learned')).card!.appliedApps, 1);
  });

  test('the model per stage parses, and PUT sends exactly the four stages', () async {
    final t = FakeTransport(
      (req, _) => jsonResponse(
        req.method == 'PUT' ? {...stagesJson, 'stages': jsonDecode(req.body!)} : stagesJson,
      ),
    );
    final c = clientWith(t);
    final got = (await c.stageModels())!;
    expect(got.stages, {
      'shape': 'balanced',
      'build': 'cheap',
      'review': 'balanced',
      'learn': 'best',
    });
    expect(got.models['build'], {
      'cheap': 'claude-haiku',
      'balanced': 'claude-opus',
      'best': 'claude-opus',
    });
    expect(got.models['shape']!['balanced'], 'claude-haiku');
    expect(got.source, 'settings');

    final tiers = {'shape': 'best', 'build': 'balanced', 'review': 'cheap', 'learn': 'balanced'};
    final saved = await c.putStageModels(tiers);
    final put = t.sent.last;
    expect('${put.method} ${put.url.path}', 'PUT /settings/stages');
    expect(jsonDecode(put.body!), tiers);
    expect(saved.stages, tiers);
  });

  test('a refused PUT names the fields', () async {
    final t = FakeTransport(
      (_, _) => jsonResponse({
        'detail': {
          'error': 'invalid request',
          'fields': [
            {
              'loc': ['body', 'build'],
              'msg': 'bad tier',
            },
          ],
        },
      }, status: 422),
    );
    await expectLater(
      clientWith(t).putStageModels({'build': 'fastest'}),
      throwsA(
        isA<EngineRefused>().having((e) => e.statusCode, 'status', 422).having(
          (e) => e.fields,
          'fields',
          ['body.build'],
        ),
      ),
    );
  });

  test('the trust view parses; a kind of null is the runs from before', () async {
    final t = FakeTransport((_, _) => jsonResponse(trustJson));
    final trust = (await clientWith(t).trust())!;
    expect(trust.minRuns, 5);
    expect(trust.kinds, hasLength(2));
    final web = trust.kinds[0];
    expect(web.kind, 'web-small');
    expect((web.layoutFirst, web.layoutPicked), (4, 5));
    expect((web.acceptedWithout, web.acceptedAnswered), (7, 9));
    expect(web.number, 0.78);
    final before = trust.kinds[1];
    expect(before.kind, isNull);
    expect(before.number, isNull, reason: 'not enough runs: no number');
    expect(TrustView.fromJson({'min_runs': 5, 'kinds': <Object>[]}).kinds, isEmpty);
  });

  test('the fake engine answers like the engine', () async {
    final fake = FakeEngineClient();
    await expectLater(fake.trace('r-nope'), throwsA(isA<EngineRefused>()));
    fake.traces['r1'] = runTrace('r1', [traceModel(), traceTool()]);
    final t = (await fake.trace('r1'))!;
    expect((t.totals.modelCalls, t.totals.toolCalls), (1, 1));
    expect(t.totals.cost.label, 'unknown');
    fake.traceMissing = true;
    expect(await fake.trace('r1'), isNull);

    expect((await fake.stageModels())!.stages.values.toSet(), {'balanced'});
    await expectLater(
      fake.putStageModels({'build': 'cheap'}),
      throwsA(
        isA<EngineRefused>().having(
          (e) => e.fields,
          'fields',
          containsAll(['shape', 'review', 'learn']),
        ),
      ),
    );
    final saved = await fake.putStageModels({
      'shape': 'cheap',
      'build': 'best',
      'review': 'balanced',
      'learn': 'balanced',
    });
    expect(saved.source, 'settings');
    expect(fake.stageCalls, ['GET', 'PUT', 'PUT']);
    fake.stageModelsValue = null;
    expect(await fake.stageModels(), isNull);

    fake.ruleList = [makeRule('r-a', card: ruleCardJson(applied: 2))];
    final decided = await fake.decideRule('r-a', 'approve');
    expect(decided.card!.appliedApps, 2, reason: 'a decision keeps the card');

    expect((await fake.trust())!.kinds, isEmpty);
    fake.trustValue = null;
    expect(await fake.trust(), isNull);
  });

  test('a tier without a model (null) is left out, never read as "null"', () async {
    final j = {
      ...stagesJson,
      'models': {
        for (final s in ['shape', 'build', 'review', 'learn'])
          s: {'cheap': null, 'balanced': 'scripted-light', 'best': 'scripted-builder'},
      },
    };
    final got = StageModels.fromJson(j);
    expect(got.models['shape'], {'balanced': 'scripted-light', 'best': 'scripted-builder'});
    expect(tierModelsWords(got.models['shape']!), isNot(contains('null')));
    expect(
      tierModelsWords(got.models['shape']!),
      'balanced: scripted-light · best: scripted-builder',
    );
  });
}
