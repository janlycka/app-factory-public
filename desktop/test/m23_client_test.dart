// M23 S7 (docs/milestones/M23.criteria.md, ADR-026): the engine client and models carry the
// whole contract: `GET /outstanding`, `GET /metrics`, the new fields of `GET /apps` and
// `GET /apps/{id}` (outstanding, icon_run, overview, runs newest first, pitch), the pitch
// routes and the run's resume. Malformed fields parse safely (dropped or null, never a throw).
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app_factory_desktop/engine/dashboard_models.dart';
import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/http_engine_client.dart';
import 'package:app_factory_desktop/ui/open_in_browser.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_transport.dart';

HttpEngineClient clientWith(FakeTransport t) => HttpEngineClient(
  Uri.parse('http://127.0.0.1:8765'),
  'tok',
  transport: t,
  retryDelay: (_) => Duration.zero,
);

Map<String, dynamic> itemJson(
  String id,
  String kind, {
  String title = 'Answer the spec',
  String detail = 'Speedometer',
  String? appId = 'a-1',
  String? runId = 'r-1',
  String? ruleId,
  String? requestId,
  String since = '2026-12-11T12:20:00Z',
}) => {
  'id': id,
  'kind': kind,
  'title': title,
  'detail': detail,
  'app_id': appId,
  'run_id': runId,
  'rule_id': ruleId,
  'request_id': requestId,
  'since': since,
};

final metricsJson = {
  'runs_7d': 5,
  'delivered_7d': 3,
  'stopped_7d': 1,
  'delivered_rate_30d': 0.75,
  'cost_today_usd': 0.12,
  'cost_7d_usd': 1.5,
  'cost_30d_usd': 4.49,
  'unknown_cost_calls_30d': 2,
  'model_calls_7d': 40,
  'local_calls_7d': 12,
  'tokens_7d': 1234567,
  'median_run_minutes_30d': 14.5,
  'apps': 3,
  'rules_approved': 9,
};

Map<String, dynamic> runJson(String id, String created) => {
  'run_id': id,
  'created_at': created,
  'updated_at': created,
  'status': 'delivered',
  'stop_reason': null,
  'current_stage': null,
  'cost_known_usd': 0.1,
  'unknown_calls': 0,
};

final overview = {
  'summary': 'Shows the speed.',
  'happy_path': ['open', 'tap'],
  'flow': {
    'nodes': [
      {'id': 'open', 'label': 'Open the app', 'kind': 'screen'},
      {'id': 'tap', 'label': 'Start', 'kind': 'action'},
    ],
    'edges': [
      {'from': 'open', 'to': 'tap'},
    ],
  },
};

TransportResponse bytesResponse(List<int> bytes, {int status = 200}) =>
    TransportResponse(status, Stream.value(bytes));

const png = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3];
final pdf = utf8.encode('%PDF-1.7\n…');

void main() {
  group('GET /outstanding', () {
    test('parses every kind, newest first, and skips malformed items', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse([
          itemJson('rule:7', 'rule', title: 'Decide on a proposed rule', detail: 'Buttons say what they do',
              appId: null, runId: null, ruleId: '7', since: '2026-12-10T08:00:00Z'),
          'not an item',
          {'kind': 'spec'}, // no id
          itemJson('spec:r-1', 'spec', since: '2026-12-11T12:20:00Z'),
          itemJson('request:a-1:4', 'request', title: 'Start the request', requestId: '4', runId: null,
              since: 'not a time'),
        ]),
      );
      final items = await clientWith(t).outstanding();
      expect(t.sent.single.method, 'GET');
      expect(t.sent.single.url.path, '/outstanding');
      expect(t.sent.single.headers['authorization'], 'Bearer tok');
      expect([for (final i in items) i.id], ['spec:r-1', 'rule:7', 'request:a-1:4']);
      final spec = items.first;
      expect(spec.kind, 'spec');
      expect(spec.title, 'Answer the spec');
      expect(spec.detail, 'Speedometer');
      expect(spec.appId, 'a-1');
      expect(spec.runId, 'r-1');
      expect(spec.since, DateTime.utc(2026, 12, 11, 12, 20));
      expect(items[1].ruleId, '7');
      expect(items[1].appId, isNull);
      expect(items[2].requestId, '4');
      expect(items[2].since, isNull, reason: 'a malformed time is null, not a throw');
    });

    test('a body that is not a list is an empty list', () async {
      final t = FakeTransport((req, _) => jsonResponse({'items': []}));
      expect(await clientWith(t).outstanding(), isEmpty);
    });
  });

  group('GET /metrics', () {
    test('parses every field', () async {
      final t = FakeTransport((req, _) => jsonResponse(metricsJson));
      final m = (await clientWith(t).metrics())!;
      expect(t.sent.single.url.path, '/metrics');
      expect(m.runs7d, 5);
      expect(m.delivered7d, 3);
      expect(m.stopped7d, 1);
      expect(m.deliveredRate30d, 0.75);
      expect(m.costTodayUsd, 0.12);
      expect(m.cost7dUsd, 1.5);
      expect(m.cost30dUsd, 4.49);
      expect(m.unknownCostCalls30d, 2);
      expect(m.modelCalls7d, 40);
      expect(m.localCalls7d, 12);
      expect(m.tokens7d, 1234567);
      expect(m.medianRunMinutes30d, 14.5);
      expect(m.apps, 3);
      expect(m.rulesApproved, 9);
    });

    test('nulls and wrong types stay null; never 0 for an unknown cost', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'runs_7d': 'many',
          'delivered_rate_30d': null,
          'cost_today_usd': null,
          'median_run_minutes_30d': null,
        }),
      );
      final m = (await clientWith(t).metrics())!;
      expect(m.runs7d, isNull);
      expect(m.deliveredRate30d, isNull);
      expect(m.costTodayUsd, isNull);
      expect(m.medianRunMinutes30d, isNull);
      expect(m.unknownCostCalls30d, 0);
    });

    test('an engine without the route gives null', () async {
      final t = FakeTransport((req, _) => jsonResponse({'detail': 'Not Found'}, status: 404));
      expect(await clientWith(t).metrics(), isNull);
    });
  });

  group('GET /apps and /apps/{id}', () {
    test('a row carries its outstanding items and icon run', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse([
          {
            'app_id': 'a-1',
            'title': 'Speedometer',
            'state': 'building',
            'runs': 1,
            'waiting': 0,
            'last_cost_usd': 0.1,
            'unknown_calls': 0,
            'updated_at': '2026-12-11T12:00:00Z',
            'outstanding': [itemJson('spec:r-1', 'spec'), 'junk'],
            'icon_run': 'r-0',
          },
          {
            'app_id': 'a-2',
            'title': 'Old',
            'state': 'delivered',
            'runs': 1,
            'waiting': 0,
            'last_cost_usd': 0.1,
            'unknown_calls': 0,
            'updated_at': '2026-12-01T12:00:00Z',
            'outstanding': 'oops',
            'icon_run': 5,
          },
          {
            // An engine before M23: neither field.
            'app_id': 'a-3',
            'title': 'Older',
            'state': 'delivered',
            'runs': 1,
            'waiting': 0,
            'last_cost_usd': 0.1,
            'unknown_calls': 0,
            'updated_at': '2026-11-01T12:00:00Z',
          },
        ]),
      );
      final apps = await clientWith(t).apps();
      expect([for (final i in apps[0].outstanding) i.id], ['spec:r-1']);
      expect(apps[0].iconRun, 'r-0');
      expect(apps[1].outstanding, isEmpty);
      expect(apps[1].iconRun, isNull);
      expect(apps[2].outstanding, isEmpty);
      expect(apps[2].iconRun, isNull);
    });

    test('one app carries outstanding, icon run, overview, pitch, and runs newest first', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'app_id': 'a-1',
          'title': 'Speedometer',
          'state': 'delivered',
          'head': 'abc',
          'runs': [
            runJson('r-1', '2026-12-09T10:00:00Z'),
            runJson('r-3', '2026-12-11T10:00:00Z'),
            runJson('r-2', '2026-12-10T10:00:00Z'),
          ],
          'waiting': [],
          'outstanding': [itemJson('result:r-3', 'result', title: 'Approve the result', runId: 'r-3')],
          'icon_run': 'r-3',
          'overview': overview,
          'pitch': {
            'state': 'ready',
            'reason': null,
            'pages': 2,
            'updated_at': '2026-12-11T13:00:00Z',
            'commit': 'deadbeef',
            'opened': false,
          },
        }),
      );
      final app = await clientWith(t).app('a-1');
      expect(t.sent.single.url.path, '/apps/a-1');
      expect([for (final r in app.runs) r.runId], ['r-3', 'r-2', 'r-1']);
      expect(app.outstanding.single.kind, 'result');
      expect(app.iconRun, 'r-3');
      expect(app.overview!.summary, 'Shows the speed.');
      expect(app.overview!.happyPath, ['open', 'tap']);
      expect(app.pitch!.state, 'ready');
      expect(app.pitch!.isReady, isTrue);
      expect(app.pitch!.pages, 2);
      expect(app.pitch!.commit, 'deadbeef');
      expect(app.pitch!.opened, isFalse);
      expect(app.pitch!.updatedAt, DateTime.utc(2026, 12, 11, 13));
    });

    test('malformed overview, pitch and outstanding parse to null or empty', () async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'app_id': 'a-1',
          'title': 'Speedometer',
          'state': 'delivered',
          'runs': [runJson('r-1', '2026-12-09T10:00:00Z'), 'junk'],
          'waiting': [],
          'outstanding': {'id': 'x'},
          'icon_run': ['r'],
          'overview': {'summary': 3},
          'pitch': 'ready',
        }),
      );
      final app = await clientWith(t).app('a-1');
      expect([for (final r in app.runs) r.runId], ['r-1']);
      expect(app.outstanding, isEmpty);
      expect(app.iconRun, isNull);
      expect(app.overview, isNull);
      expect(app.pitch, isNull);
    });
  });

  group('the pitch routes', () {
    test('GET /apps/{id}/pitch: every state; an unknown state is none', () async {
      final states = ['none', 'drawing', 'ready', 'failed', 'later'];
      final t = FakeTransport(
        (req, n) => jsonResponse({
          'state': states[n],
          'reason': states[n] == 'failed' ? 'the cost cap was reached' : null,
          'pages': 2,
          'updated_at': null,
          'commit': null,
          'opened': false,
        }),
      );
      final client = clientWith(t);
      final got = [for (final _ in states) await client.appPitch('a 1')];
      expect(t.sent.first.url.path, '/apps/a%201/pitch');
      expect([for (final p in got) p.state], ['none', 'drawing', 'ready', 'failed', 'none']);
      expect(got[1].isDrawing, isTrue);
      expect(got[3].isFailed, isTrue);
      expect(got[3].reason, 'the cost cap was reached');
    });

    test('POST /apps/{id}/pitch starts; a 409 is the engine\'s reason', () async {
      final t = FakeTransport(
        (req, n) => n == 0
            ? jsonResponse({'app_id': 'a-1'}, status: 202)
            : jsonResponse({'detail': 'the app is not delivered yet'}, status: 409),
      );
      final client = clientWith(t);
      await client.startPitch('a-1');
      expect(t.sent.first.method, 'POST');
      expect(t.sent.first.url.path, '/apps/a-1/pitch');
      await expectLater(
        client.startPitch('a-1'),
        throwsA(
          isA<EngineRefused>()
              .having((e) => e.error, 'error', 'the app is not delivered yet')
              .having((e) => e.message, 'message', 'Not started: the app is not delivered yet.'),
        ),
      );
    });

    test('"a pitch is being drawn" reads as a plain refusal', () {
      expect(const EngineRefused(409, 'a pitch is being drawn').message,
          'Not started: a pitch is being drawn.');
    });

    test('GET pitch.pdf: the bytes, or null on 404 or bytes that are not a PDF', () async {
      final t = FakeTransport(
        (req, n) => switch (n) {
          0 => bytesResponse(pdf),
          1 => jsonResponse({'detail': 'no pitch'}, status: 404),
          _ => bytesResponse(utf8.encode('<html>')),
        },
      );
      final client = clientWith(t);
      expect(await client.pitchPdf('a-1'), Uint8List.fromList(pdf));
      expect(t.sent.first.url.path, '/apps/a-1/pitch.pdf');
      expect(await client.pitchPdf('a-1'), isNull);
      expect(await client.pitchPdf('a-1'), isNull);
    });

    test('GET pitch/pages/{n}.png: the PNG, or null on 404', () async {
      final t = FakeTransport(
        (req, n) => n == 0 ? bytesResponse(png) : jsonResponse({'detail': 'no pitch'}, status: 404),
      );
      final client = clientWith(t);
      expect(await client.pitchPage('a-1', 2), Uint8List.fromList(png));
      expect(t.sent.first.url.path, '/apps/a-1/pitch/pages/2.png');
      expect(await client.pitchPage('a-1', 1), isNull);
    });

    test('POST pitch/opened marks it opened', () async {
      final t = FakeTransport((req, _) => jsonResponse({'opened': true}));
      await clientWith(t).markPitchOpened('a-1');
      expect(t.sent.single.method, 'POST');
      expect(t.sent.single.url.path, '/apps/a-1/pitch/opened');
    });
  });

  test('POST /runs/{id}/resume resumes a stopped run', () async {
    final t = FakeTransport((req, _) => jsonResponse({'run_id': 'r-1'}, status: 202));
    await clientWith(t).resume('r-1');
    expect(t.sent.single.method, 'POST');
    expect(t.sent.single.url.path, '/runs/r-1/resume');
  });

  test('Outstanding.tryParse never throws', () {
    for (final v in <Object?>[null, 3, 'x', [], {'id': 1, 'kind': 'spec'}, {'id': 'a'}]) {
      expect(() => Outstanding.tryParse(v), returnsNormally);
    }
    expect(Outstanding.tryParse({'id': 'a', 'kind': 'spec', 'title': 'Answer the spec'})!.detail, '');
  });

  group('GET /apps/{id}: run', () {
    Future<AppRun?> runOf(Object? run) async {
      final t = FakeTransport(
        (req, _) => jsonResponse({
          'app_id': 'a-1',
          'title': 'Speedometer',
          'state': 'delivered',
          'runs': [],
          'waiting': [],
          'run': run,
        }),
      );
      return (await clientWith(t).app('a-1')).run;
    }

    test('web: the index.html path', () async {
      final run = (await runOf({'kind': 'web', 'path': '/home/j/apps/speedo/index.html'}))!;
      expect(run.isWeb, isTrue);
      expect(run.path, '/home/j/apps/speedo/index.html');
      expect(run.runId, isNull);
    });

    test('phone: the delivered run', () async {
      final run = (await runOf({'kind': 'phone', 'run_id': 'r-9'}))!;
      expect(run.isPhone, isTrue);
      expect(run.runId, 'r-9');
      expect(run.path, isNull);
    });

    test('null, missing or malformed: null', () async {
      for (final v in <Object?>[
        null,
        'web',
        {'kind': 'web'},
        {'kind': 'web', 'path': 3},
        {'kind': 'web', 'path': 'relative/index.html'},
        {'kind': 'phone'},
        {'kind': 'phone', 'run_id': ''},
        {'kind': 'desktop', 'path': '/x'},
      ]) {
        expect(await runOf(v), isNull, reason: '$v');
      }
    });
  });

  group('openInBrowser', () {
    test('runs xdg-open with the path', () async {
      final calls = <List<String>>[];
      final message = await openInBrowser('/home/j/apps/speedo/index.html', run: (exe, args) async {
        calls.add([exe, ...args]);
        return ProcessResult(0, 0, '', '');
      });
      expect(message, isNull);
      expect(calls, [
        ['xdg-open', '/home/j/apps/speedo/index.html'],
      ]);
    });

    test('a failure or a missing xdg-open is a sentence', () async {
      expect(
        await openInBrowser('/x/index.html', run: (exe, args) async => ProcessResult(0, 4, '', '')),
        contains('xdg-open ended with 4'),
      );
      expect(
        await openInBrowser('/x/index.html',
            run: (exe, args) async => throw const ProcessException('xdg-open', [])),
        contains('not installed'),
      );
    });
  });
}
