// The HTTP version of [EngineClient]. Request and reconnect logic adapted from Spike B's
// `HttpEngineSource` (spikes/b_flutter/lib/engine_client.dart): bearer token on every
// request, 401 final, resume with `after=<last seq>` and a growing pause.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'details_models.dart';
import 'device_models.dart';
import 'engine_client.dart';
import 'icon_models.dart';
import 'mark_done_models.dart';
import 'models.dart';
import 'sse_parser.dart';

class TransportResponse {
  const TransportResponse(this.statusCode, this.body, {this.abort});
  final int statusCode;
  final Stream<List<int>> body;

  /// Ends the request and its connection at once (review F9: a screenshot past its
  /// deadline); null when the transport cannot.
  final void Function()? abort;
}

/// Sends one HTTP request. The real one uses `dart:io`; tests pass a fake, so no test
/// needs the network.
abstract class Transport {
  Future<TransportResponse> send(String method, Uri url, Map<String, String> headers,
      {String? body});
  void close() {}
}

class IoTransport implements Transport {
  final HttpClient _http = HttpClient()..connectionTimeout = const Duration(seconds: 5);

  @override
  Future<TransportResponse> send(String method, Uri url, Map<String, String> headers,
      {String? body}) async {
    final req = await _http.openUrl(method, url);
    headers.forEach(req.headers.set);
    if (body != null) {
      req.headers.contentType = ContentType.json;
      req.write(body);
    }
    final resp = await req.close();
    return TransportResponse(resp.statusCode, resp, abort: req.abort);
  }

  @override
  void close() => _http.close(force: true);
}

/// Pause before reconnect number [failures] (1, 2, 4 ... up to 10 s).
Duration defaultRetryDelay(int failures) {
  final s = 1 << (failures - 1).clamp(0, 4);
  return Duration(seconds: s > 10 ? 10 : s);
}

class HttpEngineClient implements EngineClient {
  HttpEngineClient(
    this.baseUrl,
    this.token, {
    Transport? transport,
    this.retryDelay = defaultRetryDelay,
    this.onEvent,
    this.requestTimeout = const Duration(seconds: 10),
  }) : _transport = transport ?? IoTransport();

  final Uri baseUrl;
  final String token;
  final Transport _transport;
  final Duration Function(int failures) retryDelay;
  final Duration requestTimeout;

  /// Called for every event yielded (the app logs them to stderr for the smoke test).
  final void Function(EngineEvent)? onEvent;

  Future<TransportResponse> _send(String method, String path,
      {Map<String, String>? query, Object? json, Map<String, String> headers = const {}}) async {
    final url = baseUrl.replace(
        path: path, queryParameters: query == null || query.isEmpty ? null : query);
    final TransportResponse resp;
    try {
      resp = await _transport.send(
        method,
        url,
        {...headers, HttpHeaders.authorizationHeader: 'Bearer $token'},
        body: json == null ? null : jsonEncode(json),
      );
    } on SocketException {
      throw EngineUnreachable('$baseUrl');
    }
    if (resp.statusCode == 401) {
      await resp.body.drain<void>().catchError((_) {});
      throw const EngineAuthError(); // not retried: the token is wrong
    }
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      final text = await resp.body.transform(utf8.decoder).join().catchError((_) => '');
      var error = 'HTTP ${resp.statusCode}';
      var fields = <String>[];
      String? reason;
      try {
        final detail = (jsonDecode(text) as Map)['detail'];
        if (detail is String) {
          error = detail; // `{detail: <reason>}` (ADR-013 section 5)
        } else if (detail is Map) {
          error = '${detail['error'] ?? error}';
          if (detail['reason'] case final String r) reason = r;
          final f = detail['fields'];
          if (f is List) {
            fields = [
              for (final x in f) x is Map ? (x['loc'] as List).join('.') : '$x',
            ];
          }
        }
      } on Object {
        // Not JSON: keep the status only.
      }
      throw EngineRefused(resp.statusCode, error, fields, reason);
    }
    return resp;
  }

  Future<Object?> _json(String method, String path,
      {Object? body, Map<String, String>? query, Duration? timeout}) async {
    return Future(() async {
      final resp = await _send(method, path, json: body, query: query);
      final text = await resp.body.transform(utf8.decoder).join();
      return text.isEmpty ? null : jsonDecode(text);
    }).timeout(timeout ?? requestTimeout);
  }

  Map<String, dynamic> _obj(Object? v) => (v as Map).cast<String, dynamic>();

  @override
  Future<EngineInfo> info() async => EngineInfo.fromJson(_obj(await _json('GET', '/info')));

  @override
  Future<SetupStatus?> setup() async {
    try {
      return SetupStatus.fromJson(_obj(await _json('GET', '/setup')));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  @override
  Future<EngineGraph> graph() async =>
      EngineGraph.fromJson(_obj(await _json('GET', '/graph')));

  @override
  Future<List<RunSummary>> runs() async => [
        for (final r in await _json('GET', '/runs') as List<dynamic>)
          RunSummary.fromJson(_obj(r)),
      ];

  @override
  Future<RunView> run(String runId) async =>
      RunView.fromJson(_obj(await _json('GET', '/runs/${Uri.encodeComponent(runId)}')));

  @override
  Future<String> start(String idea) async =>
      _obj(await _json('POST', '/runs', body: {'idea': idea}))['run_id'] as String;

  @override
  Future<void> answer(String runId, String kind, Map<String, dynamic> answer) async {
    await _json('POST', '/runs/${Uri.encodeComponent(runId)}/answer',
        body: {'kind': kind, 'answer': answer});
  }

  @override
  Future<RunView> recheck(String runId) async => RunView.fromJson(
      _obj(await _json('POST', '/runs/${Uri.encodeComponent(runId)}/recheck')));

  @override
  Future<List<Rule>> rules({String? status}) async {
    final body = _obj(await _json('GET', '/rules', query: {'status': ?status}));
    return [for (final r in body['rules'] as List<dynamic>) Rule.fromJson(_obj(r))];
  }

  @override
  Future<SearchResult> searchApps(String q) async =>
      SearchResult.fromJson(await _searchJson('/search/apps', {'q': q}));

  @override
  Future<SearchResult> searchRules(String q, {String? status}) async =>
      SearchResult.fromJson(await _searchJson('/search/rules', {'q': q, 'status': ?status}));

  /// The search's JSON, or null when the body is not JSON (read as an empty result).
  Future<Object?> _searchJson(String path, Map<String, String> query) async {
    try {
      return await _json('GET', path, query: query);
    } on FormatException {
      return null;
    }
  }

  @override
  Future<Rule> rule(String ruleId) async =>
      Rule.fromJson(_obj(await _json('GET', '/rules/${Uri.encodeComponent(ruleId)}')));

  @override
  Future<Rule> decideRule(String ruleId, String decision,
          {String? reason, Map<String, Object?>? fields}) async =>
      Rule.fromJson(_obj(await _json('POST', '/rules/${Uri.encodeComponent(ruleId)}/decision',
          body: {'decision': decision, 'reason': ?reason, 'fields': ?fields})));

  @override
  Future<Rule> createRule({
    required String principle,
    required String reason,
    required String scope,
    String? appliesWhen,
    String? example,
    String? group,
    String? checkableFrom,
  }) async =>
      Rule.fromJson(_obj(await _json('POST', '/rules', body: {
        'principle': principle,
        'reason': reason,
        'scope': scope,
        'applies_when': ?appliesWhen,
        'example': ?example,
        'group': ?group,
        'checkable_from': ?checkableFrom,
      })));

  @override
  Future<ModelSettings> modelSettings() async =>
      ModelSettings.fromJson(_obj(await _json('GET', '/settings/models')));

  @override
  Future<ModelSettings> saveModelSettings({
    required String server,
    required String baseUrl,
    required String builderModel,
    required String lightModel,
  }) async =>
      ModelSettings.fromJson(_obj(await _json('PUT', '/settings/models', body: {
        'server': server,
        'base_url': baseUrl,
        'builder_model': builderModel,
        'light_model': lightModel,
      })));

  @override
  Future<ModelSettings> resetModelSettings() async =>
      ModelSettings.fromJson(_obj(await _json('DELETE', '/settings/models')));

  /// The engine allows the test call 30 s; wait a little longer than that.
  @override
  Future<ConnectionTest> testModelConnection() async => ConnectionTest.fromJson(_obj(
      await _json('POST', '/settings/models/test', timeout: const Duration(seconds: 40))));

  @override
  Future<IdeasStatus?> ideas() async {
    try {
      return IdeasStatus.fromJson(_obj(await _json('GET', '/ideas')));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null; // an engine from before ADR-007
      rethrow;
    }
  }

  @override
  Future<IdeasStatus> pollIdeas() async =>
      IdeasStatus.fromJson(_obj(await _json('POST', '/ideas/poll')));

  @override
  Future<String> startIdea(String ideaId) async =>
      _obj(await _json('POST', '/ideas/${Uri.encodeComponent(ideaId)}/start'))['run_id'] as String;

  @override
  Future<List<AppSummary>> apps() async => [
        for (final a in await _json('GET', '/apps') as List<dynamic>) AppSummary.fromJson(_obj(a)),
      ];

  @override
  Future<AppView> app(String appId) async =>
      AppView.fromJson(_obj(await _json('GET', '/apps/${Uri.encodeComponent(appId)}')));

  @override
  Future<String> startFollowUp(String appId, String request, String kind) async =>
      _obj(await _json('POST', '/apps/${Uri.encodeComponent(appId)}/runs',
          body: {'request': request, 'kind': kind}))['run_id'] as String;

  @override
  Future<String> startRequest(String appId, String requestId) async => _obj(await _json('POST',
          '/apps/${Uri.encodeComponent(appId)}/requests/${Uri.encodeComponent(requestId)}/start'))[
      'run_id'] as String;

  /// Null when [call] answers 404 for a missing route (an engine before M14).
  Future<T?> _orMissing<T>(Future<T> Function() call) async {
    try {
      return await call();
    } on EngineRefused catch (e) {
      if (isMissingRoute(e)) return null;
      rethrow;
    }
  }

  @override
  Future<RunTrace?> trace(String runId) => _orMissing(() async => RunTrace.fromJson(
      _obj(await _json('GET', '/runs/${Uri.encodeComponent(runId)}/trace'))));

  @override
  Future<StageModels?> stageModels() =>
      _orMissing(() async => StageModels.fromJson(_obj(await _json('GET', '/settings/stages'))));

  @override
  Future<StageModels> putStageModels(Map<String, String> tiers) async =>
      StageModels.fromJson(_obj(await _json('PUT', '/settings/stages', body: tiers)));

  @override
  Future<TrustView?> trust() =>
      _orMissing(() async => TrustView.fromJson(_obj(await _json('GET', '/trust'))));

  /// Review F9: past [requestTimeout] the body being read is cancelled and the request
  /// aborted, also when the headers come only after the deadline (then the body is never
  /// read). A plain `Future.timeout` left the read going and the connection open.
  @override
  Future<Uint8List?> screenshot(String runId, int round) async {
    var timedOut = false;
    TransportResponse? resp;
    StreamSubscription<List<int>>? reading;
    void stop() {
      reading?.cancel();
      resp?.abort?.call();
    }

    Future<Uint8List?> fetch() async {
      final r = await _send(
          'GET', '/runs/${Uri.encodeComponent(runId)}/screenshot', query: {'round': '$round'});
      resp = r;
      if (timedOut) {
        stop();
        return null;
      }
      final bytes = BytesBuilder(copy: false);
      final done = Completer<Uint8List?>();
      reading = r.body.listen(
        (chunk) {
          bytes.add(chunk);
          if (bytes.length > screenshotMaxBytes && !done.isCompleted) {
            reading?.cancel(); // larger than the engine sends
            done.complete(null);
          }
        },
        onError: (Object e, StackTrace st) {
          if (!done.isCompleted) done.completeError(e, st);
        },
        onDone: () {
          if (done.isCompleted) return;
          final data = bytes.takeBytes();
          done.complete(isPng(data) ? data : null);
        },
        cancelOnError: true,
      );
      return done.future;
    }

    try {
      return await fetch().timeout(requestTimeout, onTimeout: () {
        timedOut = true;
        stop();
        throw TimeoutException('screenshot', requestTimeout);
      });
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null; // no such file, or an engine before M16
      rethrow;
    }
  }

  @override
  Future<DeviceList?> devices() async {
    try {
      return DeviceList.fromJson(_obj(await _json('GET', '/devices')));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404 || (e.statusCode == 409 && e.error == 'devices off')) return null;
      rethrow;
    }
  }

  @override
  Future<ConnectResult> connectDevice(String host, int port) async {
    try {
      return ConnectResult.fromJson(_obj(await _json('POST', '/devices/connect',
          body: {'host': host, 'port': port}, timeout: const Duration(seconds: 60))));
    } on EngineRefused catch (e) {
      if (e.statusCode == 409) return ConnectResult(ok: false, reason: e.error);
      rethrow;
    }
  }

  /// The engine ends a whole install within 23 minutes (`devices.INSTALL_TOTAL_SECONDS`:
  /// the arm64 build up to 15, the install up to 5, the rest); wait a little longer.
  static const installTimeout = Duration(minutes: 25);

  @override
  Future<InstallResult> install(String runId, String device, {bool replace = false}) async {
    try {
      return InstallResult.fromJson(_obj(await _json(
          'POST', '/runs/${Uri.encodeComponent(runId)}/install',
          body: {'device': device, 'replace': replace}, timeout: installTimeout)));
    } on EngineRefused catch (e) {
      if (e.statusCode == 409) return InstallResult(status: 'refused', reason: e.error);
      rethrow;
    }
  }

  /// The engine's write to the ideas repo has a 60-second deadline; wait a little longer.
  static const markDoneTimeout = Duration(seconds: 90);

  @override
  Future<MarkDoneStatus?> markDone(String runId) async {
    try {
      return MarkDoneStatus.fromJson(
          _obj(await _json('GET', '/runs/${Uri.encodeComponent(runId)}/mark-done')));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  @override
  Future<MarkDoneStatus> answerMarkDone(String runId, {required bool approve}) async =>
      MarkDoneStatus.fromJson(_obj(await _json(
          'POST', '/runs/${Uri.encodeComponent(runId)}/mark-done',
          body: {'decision': approve ? 'approve' : 'decline'}, timeout: markDoneTimeout)));

  /// The engine builds the app once after drawing (up to 15 minutes); wait a little longer.
  static const redrawTimeout = Duration(minutes: 20);

  /// The largest icon the app takes (the engine keeps at most 4 MB).
  static const iconMaxBytes = 4 * 1024 * 1024;

  @override
  Future<Uint8List?> icon(String runId) =>
      _bytes('/runs/${Uri.encodeComponent(runId)}/icon', iconMaxBytes, isPng);

  /// The bytes at [path], or null on any 404, past [maxBytes] and when [accept] says no.
  Future<Uint8List?> _bytes(String path, int maxBytes, bool Function(List<int>) accept) async {
    try {
      final resp = await _send('GET', path).timeout(requestTimeout);
      final bytes = BytesBuilder(copy: false);
      await for (final chunk in resp.body.timeout(requestTimeout)) {
        bytes.add(chunk);
        if (bytes.length > maxBytes) {
          resp.abort?.call();
          return null;
        }
      }
      final data = bytes.takeBytes();
      return accept(data) ? data : null;
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  /// The largest pitch file the app takes (two pages; the engine's are far smaller).
  static const pitchMaxBytes = 32 * 1024 * 1024;

  String _app(String appId) => '/apps/${Uri.encodeComponent(appId)}';

  @override
  Future<void> resume(String runId, {bool raiseCap = false, String? cap, int? stageRows}) async {
    await _json('POST', '/runs/${Uri.encodeComponent(runId)}/resume',
        body: raiseCap ? {'raise_cap': true, 'cap': cap, 'stage_rows': stageRows} : null);
  }

  @override
  Future<RunView> discard(String runId) async =>
      RunView.fromJson(_obj(await _json('POST', '/runs/${Uri.encodeComponent(runId)}/discard')));

  @override
  Future<List<Outstanding>> outstanding() async =>
      Outstanding.listFrom(await _json('GET', '/outstanding'));

  @override
  Future<Metrics?> metrics() =>
      _orMissing(() async => Metrics.fromJson(await _json('GET', '/metrics')));

  @override
  Future<BoardView?> board() async {
    try {
      return BoardView.fromResponse(await _json('GET', '/board'));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  @override
  Future<PitchStatus> appPitch(String appId) async =>
      PitchStatus.tryParse(await _json('GET', '${_app(appId)}/pitch')) ??
      const PitchStatus(state: 'none');

  @override
  Future<void> startPitch(String appId) async {
    await _json('POST', '${_app(appId)}/pitch');
  }

  @override
  Future<Uint8List?> pitchPdf(String appId) =>
      _bytes('${_app(appId)}/pitch.pdf', pitchMaxBytes, isPdf);

  @override
  Future<Uint8List?> pitchPage(String appId, int page) =>
      _bytes('${_app(appId)}/pitch/pages/$page.png', pitchMaxBytes, isPng);

  @override
  Future<void> markPitchOpened(String appId) async {
    await _json('POST', '${_app(appId)}/pitch/opened');
  }

  @override
  Future<IconModels?> iconModels() async {
    try {
      return IconModels.fromJson(_obj(await _json('GET', '/settings/icon-models',
          timeout: const Duration(seconds: 30))));
    } on EngineRefused catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  @override
  Future<IconModels> putIconModel(String model) async => IconModels.fromJson(_obj(await _json(
      'PUT', '/settings/icon-model',
      body: {'model': model}, timeout: const Duration(seconds: 30))));

  @override
  Future<IconInfo> redrawIcon(String runId, {String? model}) async =>
      IconInfo.fromJson(_obj(await _json('POST', '/runs/${Uri.encodeComponent(runId)}/icon',
          body: {'model': ?model}, timeout: redrawTimeout)));

  @override
  Stream<EngineEvent> events({int after = 0, String? runId}) async* {
    var last = after;
    var failures = 0;
    while (true) {
      try {
        final resp = await _send('GET', '/events',
            query: {'after': '$last', 'run_id': ?runId},
            headers: {HttpHeaders.acceptHeader: 'text/event-stream'});
        failures = 0;
        final messages = resp.body
            .transform(utf8.decoder) // handles UTF-8 split across chunks
            .transform(SseParser.transformer());
        await for (final m in messages) {
          final e = EngineEvent.fromJson((jsonDecode(m.data) as Map).cast<String, dynamic>());
          if (e.seq <= last) continue; // a duplicate after a resume
          last = e.seq;
          onEvent?.call(e);
          yield e;
        }
        // The engine keeps the stream open; a clean end means it went away. Resume.
      } on EngineAuthError {
        rethrow; // final
      } on IOException {
        // Dropped connection: resume from the last seq after a pause.
      } on EngineUnreachable {
        // Engine not up (yet): keep trying.
      } on EngineRefused {
        // An unexpected status: try again after a pause.
      } on FormatException {
        // A malformed message: reconnect from the last good seq.
      }
      failures++;
      await Future<void>.delayed(retryDelay(failures));
    }
  }

  @override
  void close() => _transport.close();
}
