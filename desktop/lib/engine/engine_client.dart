// The one way the app talks to the engine (D1). Screens depend only on [EngineClient];
// tests pass a fake. Shape follows Spike B's `EngineSource`
// (spikes/b_flutter/lib/engine_client.dart), extended to the M1 API's routes.
import 'dart:typed_data';

import 'details_models.dart';
import 'device_models.dart';
import 'icon_models.dart';
import 'mark_done_models.dart';
import 'models.dart';

/// The engine refused the token (HTTP 401). Final: never retried.
class EngineAuthError implements Exception {
  const EngineAuthError();
  @override
  String toString() => 'The engine refused the token. Check the token in the connection '
      'settings.';
}

/// The engine answered with an error (404, 409, 422, ...). [error] is the engine's short
/// reason ("run not waiting", "invalid answer"); [fields] names the rejected fields.
class EngineRefused implements Exception {
  const EngineRefused(this.statusCode, this.error, [this.fields = const [], this.reason]);
  final int statusCode;
  final String error;
  final List<String> fields;

  /// M60: the engine's fixed reason with a "run not resumable" refusal.
  final String? reason;

  /// The engine's errors about rules (ADR-003 section 13.11).
  bool get _aboutRule => error == 'rule not found' || error == 'rule state' || error == 'invalid rule';

  /// The engine's refusals of a follow-up or a request start (ADR-013 sections 2 and 5).
  static const appReasons = {
    'app is busy',
    'app has no delivered run',
    'no delivered commit recorded',
    'kind must be feature or fix',
    'request is empty',
    'request is longer than 4000 characters',
    'request already started',
    // M23 (ADR-026): the pitch.
    'the app is not delivered yet',
    'a pitch is being drawn',
  };

  /// A plain sentence for the screen.
  String get message {
    if (statusCode == 409 && appReasons.contains(error)) return 'Not started: $error.';
    if (statusCode == 404 && (error == 'app not found' || error == 'request not found')) {
      return 'The engine does not know this ${error.split(' ').first}.';
    }
    if (_aboutRule) {
      switch (statusCode) {
        case 404:
          return 'The engine does not know this rule.';
        case 409:
          return 'This rule has already been decided. Reload the list.';
        case 422:
          final which = fields.isEmpty ? '' : ' (${fields.join(', ')})';
          return 'The engine did not accept the rule$which. Check what you typed.';
      }
    }
    if (error == 'run not resumable') return 'Not done: ${reason ?? error}.';
    switch (statusCode) {
      case 404:
        return 'The engine does not know this run.';
      case 409:
        return error == 'run busy'
            ? 'The run is busy right now. Try again in a moment.'
            : 'The run is not waiting for this answer any more. Go back and reload it.';
      case 422:
        final which = fields.isEmpty ? '' : ' (${fields.join(', ')})';
        return 'The engine did not accept the answer$which. Check what you typed.';
      default:
        return 'The engine answered with an error ($statusCode: $error).';
    }
  }

  @override
  String toString() => message;
}

/// The engine could not be reached at all.
class EngineUnreachable implements Exception {
  const EngineUnreachable(this.baseUrl);
  final String baseUrl;
  @override
  String toString() => 'Cannot reach the engine at $baseUrl. Start it with '
      '"cd engine && uv run factory serve".';
}

/// A search's answer (M26, ADR-027 section 2): `mode` "hybrid" or "keyword" (keyword
/// only: no embedding model) and the matching ids, best first. A malformed answer reads as
/// [SearchResult.empty], never a throw.
class SearchResult {
  const SearchResult(this.mode, this.ids);

  static const empty = SearchResult('keyword', <String>[]);

  final String mode;
  final List<String> ids;

  bool get keywordOnly => mode != 'hybrid';

  static SearchResult fromJson(Object? json) {
    if (json is! Map) return empty;
    final mode = json['mode'];
    final ids = json['ids'];
    if (ids is! List) return empty;
    return SearchResult(
      mode == 'hybrid' ? 'hybrid' : 'keyword',
      [for (final i in ids) if (i is String) i],
    );
  }
}

abstract class EngineClient {
  /// `GET /info`: scripted or live, and the engine's version.
  Future<EngineInfo> info();

  /// `GET /setup`: the setup checklist, or null when the engine answers 404.
  Future<SetupStatus?> setup();

  /// `GET /graph`: the engine's own description of its stages.
  Future<EngineGraph> graph();

  /// `GET /runs`: every run, newest first.
  Future<List<RunSummary>> runs();

  /// `GET /runs/{id}`.
  Future<RunView> run(String runId);

  /// `POST /runs` with the idea text; returns the new run's id.
  Future<String> start(String idea);

  /// `POST /runs/{id}/answer` with `kind` "spec" or "result".
  Future<void> answer(String runId, String kind, Map<String, dynamic> answer);

  /// `POST /runs/{id}/recheck` (review F3): the engine asks the Flutter setup and the
  /// outside builders again for the pending spec approval; the view with the fresh
  /// `targets` and `builders`. 409 when no spec approval is pending; 404 from an engine
  /// without the route.
  Future<RunView> recheck(String runId);

  /// `GET /events`: live events with seq > [after], optionally of one run. Resumes after a
  /// dropped connection and never yields a seq twice. Ends with [EngineAuthError] on 401.
  Stream<EngineEvent> events({int after = 0, String? runId});

  /// `GET /rules?status=`: every rule, or those with [status] (ADR-003 section 7).
  Future<List<Rule>> rules({String? status});

  /// `GET /search/apps?q=` (M26): app ids best first; an empty [q] gives every app in
  /// today's order. A malformed answer gives [SearchResult.empty].
  Future<SearchResult> searchApps(String q);

  /// `GET /search/rules?q=&status=` (M26): rule ids best first, only of [status] when
  /// given. A malformed answer gives [SearchResult.empty].
  Future<SearchResult> searchRules(String q, {String? status});

  /// `GET /rules/{id}`: the rule with its status history and nearest rules.
  Future<Rule> rule(String ruleId);

  /// `POST /rules/{id}/decision`: approve, edit, reject or retire; returns the rule after
  /// the change. [fields] only with "edit".
  Future<Rule> decideRule(String ruleId, String decision,
      {String? reason, Map<String, Object?>? fields});

  /// `POST /rules` (M37 B3): a rule written by hand. The engine stores it `proposed` with
  /// `source: hand` under an id it makes (`hand-NNN`) and answers it; only a person's
  /// approval in To-dos makes it approved. A bad field is [EngineRefused] 422 naming it.
  Future<Rule> createRule({
    required String principle,
    required String reason,
    required String scope,
    String? appliesWhen,
    String? example,
    String? group,
    String? checkableFrom,
  });

  /// `GET /settings/models`: the model server, model ids, where they come from, and
  /// whether a key is set (never the key).
  Future<ModelSettings> modelSettings();

  /// `PUT /settings/models` with all four fields; returns the new settings.
  Future<ModelSettings> saveModelSettings({
    required String server,
    required String baseUrl,
    required String builderModel,
    required String lightModel,
  });

  /// `DELETE /settings/models`: back to `.env`; returns the settings now in force.
  Future<ModelSettings> resetModelSettings();

  /// `POST /settings/models/test`: one tiny model call. 409 in scripted mode, 429 when
  /// tested less than 10 s ago.
  Future<ConnectionTest> testModelConnection();

  /// `GET /ideas`: ideas from the phone (ADR-007). Null when the engine has no `/ideas`
  /// (404): the screen then shows the feature as off.
  Future<IdeasStatus?> ideas();

  /// `POST /ideas/poll`: one check now; 409 when a check is already running.
  Future<IdeasStatus> pollIdeas();

  /// `POST /ideas/{id}/start`: returns the new run's id; 409 when it already started.
  Future<String> startIdea(String ideaId);

  /// `GET /apps`: every app (ADR-013 section 5).
  Future<List<AppSummary>> apps();

  /// `GET /apps/{id}`: the app with its runs and waiting requests; 404 when unknown.
  Future<AppView> app(String appId);

  /// `POST /apps/{id}/runs` with `{request, kind}` (kind "feature" or "fix"): returns the
  /// new run's id. 409 is an [EngineRefused] whose [EngineRefused.error] is the reason.
  Future<String> startFollowUp(String appId, String request, String kind);

  /// `POST /apps/{id}/requests/{request_id}/start`: returns the new run's id; 409 with a
  /// reason, 404 when unknown.
  Future<String> startRequest(String appId, String requestId);

  /// `GET /runs/{id}/trace`: every model call and tool call of the run (ADR-018 section
  /// 1.3). Null when the engine has no trace route (an engine before M14: "not
  /// available", the screen hides the tab's table); an unknown run is an
  /// [EngineRefused] 404 "run not found".
  Future<RunTrace?> trace(String runId);

  /// `GET /settings/stages`: the tier per stage and the model each tier means. Null when
  /// the engine has no such route (the screen hides the section).
  Future<StageModels?> stageModels();

  /// `PUT /settings/stages` with exactly the four stages; returns the settings now in
  /// force. A 422 is an [EngineRefused] whose [EngineRefused.fields] names the stages.
  Future<StageModels> putStageModels(Map<String, String> tiers);

  /// `GET /trust`: the trust number per kind of app, shown only. Null when the engine has
  /// no such route (the screen hides the section).
  Future<TrustView?> trust();

  /// `GET /runs/{id}/screenshot?round=<round>` (ADR-019 section 12): the checks'
  /// screenshot as PNG bytes. Null on any 404 (no such file, run or round, or an engine
  /// without the route) and when the bytes are not a PNG.
  Future<Uint8List?> screenshot(String runId, int round);

  /// `GET /devices` (ADR-021 section 1): the devices that can take a phone app now. Null
  /// from an engine without the route or without devices (404).
  Future<DeviceList?> devices();

  /// `POST /devices/connect` with `{host, port}`: `adb connect` for a private IPv4
  /// address. The engine's refusal (409) is a [ConnectResult] with its reason.
  Future<ConnectResult> connectDevice(String host, int port);

  /// `POST /runs/{id}/install` with `{device, replace}`. A refusal (409) is an
  /// [InstallResult] with status `refused` and the engine's reason. Waits up to 20
  /// minutes: a phone gets its own build first.
  Future<InstallResult> install(String runId, String device, {bool replace = false});

  /// `GET /runs/{id}/mark-done` (ADR-033): the question "Mark the idea done in the ideas
  /// repo" and its result. Null from an engine without the route (404).
  Future<MarkDoneStatus?> markDone(String runId);

  /// `POST /runs/{id}/mark-done` with `{decision: approve | decline}`. Approve writes to the
  /// ideas repo (one commit) and waits for it; a failed write comes back as state `failed`.
  /// A refusal (409: already answered, not from the ideas repo) is an [EngineRefused].
  Future<MarkDoneStatus> answerMarkDone(String runId, {required bool approve});

  /// `GET /runs/{id}/icon` (ADR-021 section 4): the app's icon as PNG bytes. Null on any
  /// 404 (no icon, or an engine without the route) and when the bytes are not a PNG.
  Future<Uint8List?> icon(String runId);

  /// `GET /settings/icon-models`: the model server's image models and the choice. Null
  /// from an engine without the route.
  Future<IconModels?> iconModels();

  /// `PUT /settings/icon-model` with `{model}` (empty: the default). A refusal is an
  /// [EngineRefused]: 422 (not in the list) or 409 (the server did not answer).
  Future<IconModels> putIconModel(String model);

  /// `POST /runs/{id}/icon` with an optional model: a new icon while the run waits at the
  /// result approval. Waits up to 20 minutes (it builds the app once). A refusal (409) is
  /// an [EngineRefused] whose [EngineRefused.error] is the engine's reason.
  Future<IconInfo> redrawIcon(String runId, {String? model});

  /// `POST /runs/{id}/resume`: a stopped run that can be resumed goes on in the
  /// background (202). A refusal is an [EngineRefused]. M60 B1: a stopped run restarts at
  /// the stage that stopped it; [raiseCap] first raises the cap that stopped it. Review F5:
  /// with [raiseCap], [cap] is the stop reason the person saw and [stageRows] the run's
  /// stage count then, so the engine refuses a confirmation of an older stop.
  Future<void> resume(String runId, {bool raiseCap = false, String? cap, int? stageRows});

  /// M60 B1: `POST /runs/{id}/discard`: a stopped, interrupted or waiting run is deleted
  /// (status `discarded`, kept on disk, off `GET /runs`); the run's view after it.
  Future<RunView> discard(String runId);

  /// `GET /outstanding` (M23, ADR-026): every item waiting for the person, newest first.
  Future<List<Outstanding>> outstanding();

  /// `GET /metrics` (M23): the usage numbers. Null from an engine without the route.
  Future<Metrics?> metrics();

  /// `GET /board` (M34 D5, ADR-031): Jan's live board as the engine read it. Null when the
  /// engine answers 404 (the board is not set up, or an engine before M34). Any other
  /// failure (502: the script failed) is thrown.
  Future<BoardView?> board();

  /// `GET /apps/{id}/pitch`: the pitch's state.
  Future<PitchStatus> appPitch(String appId);

  /// `POST /apps/{id}/pitch`: starts drawing (202). A 409 is an [EngineRefused] whose
  /// [EngineRefused.error] is "the app is not delivered yet" or "a pitch is being drawn".
  Future<void> startPitch(String appId);

  /// `GET /apps/{id}/pitch.pdf`: the PDF, or null on a 404 (not ready) and when the bytes
  /// are not a PDF.
  Future<Uint8List?> pitchPdf(String appId);

  /// `GET /apps/{id}/pitch/pages/{n}.png`, [page] 1 or 2: the page's preview, or null on a
  /// 404 and when the bytes are not a PNG.
  Future<Uint8List?> pitchPage(String appId, int page);

  /// `POST /apps/{id}/pitch/opened`: the pitch was looked at (its item goes away).
  Future<void> markPitchOpened(String appId);

  void close() {}
}

/// The first eight bytes of every PNG file.
const pngSignature = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A];

/// True when [bytes] start with the PNG signature.
bool isPng(List<int> bytes) {
  if (bytes.length < pngSignature.length) return false;
  for (var i = 0; i < pngSignature.length; i++) {
    if (bytes[i] != pngSignature[i]) return false;
  }
  return true;
}

/// True when [bytes] start like a PDF file (`%PDF-`).
bool isPdf(List<int> bytes) {
  const signature = [0x25, 0x50, 0x44, 0x46, 0x2D];
  if (bytes.length < signature.length) return false;
  for (var i = 0; i < signature.length; i++) {
    if (bytes[i] != signature[i]) return false;
  }
  return true;
}

/// The largest screenshot the app takes (the engine serves at most 10 MB).
const screenshotMaxBytes = 10 * 1024 * 1024;

/// A 404 that means "this engine has no such route" (FastAPI's own `Not Found`), not "no
/// such run": an engine from before the route was added.
bool isMissingRoute(Object err) =>
    err is EngineRefused && err.statusCode == 404 && err.error == 'Not Found';
