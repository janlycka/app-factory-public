// The app page (M7 D1, ADR-013 section 3; rebuilt for M23 Task 4, A1, A5, A6): a document
// page in two columns (one when narrow). Left: the icon, the title and state, the TL;DR and
// the happy path (from the overview), the facts (kind, delivered when, total cost, the
// delivered commit), "Ask for a feature or a fix" (Add a feature, Report a bug: each opens
// [FollowUpPage]) and Pitch (a delivered app: [PitchScreen]); at its end Run (a delivered
// app that can run here) and Install on your phone (M18's [TryOnDevice]). Right: To do (the
// app's outstanding items and the requests waiting from the phone, one click each) and Runs,
// newest first, each opening the run. Messages show in place, never a SnackBar.
// M9 L5 (ADR-015 section 5): under each run, "Built on: …" with its precedents.
// M14 D3 (ADR-018 section 1.1): a run row shows status, cost and time; no run id.
// M57 P1-P3 (Jan, 14 December; docs/milestones/M57.criteria.md): one window like a run's
// view: a glass pane on the left with the back arrow and the app's name, the state, the
// Details / Runs switch and everything you can do (To do, the follow-ups, Pitch, Run,
// Install on your phone); the single white sheet on the right shows Details (the title,
// the icon, the description, the facts, up to three screenshots) or Runs (the Runs tab's
// sortable table, each run's precedents after its title; a row opens the run).
import 'dart:async';
import 'dart:io';
import 'dart:math' show min;
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show listEquals;
import 'package:material_ui/material_ui.dart';

import '../engine/device_models.dart';
import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'app_icon.dart';
import 'app_thumb.dart';
import 'apps_screen.dart';
import 'dates.dart';
import 'document_page.dart';
import 'follow_up_page.dart';
import 'glass.dart';
import 'help.dart';
import 'open_in_browser.dart';
import 'outstanding_actions.dart';
import 'pitch_view.dart';
import 'ribbon.dart';
import 'routes.dart';
import 'run_view.dart';
import 'runs_screen.dart' show RunColumn, RunsTable, sortRuns;
import 'segmented_pill.dart';
import 'spec_overview.dart';
import 'status_colors.dart';
import 'try_on_device.dart';
import 'words.dart';

/// A run's kind in plain words.
String runKindWords(String kind) => switch (kind) {
  'new' => 'New idea',
  'feature' => 'Feature',
  'fix' => 'Fix',
  _ => kind,
};

/// The build target in plain words, for one app.
String targetWords(String? target) => switch (target) {
  null => 'not recorded',
  'web-small' => 'Web app',
  'flutter-android' => 'Phone app (Android, Flutter)',
  _ => target,
};

/// What all [runs] cost together: the known parts added, the unknown calls counted.
Cost totalCost(List<RunSummary> runs) {
  var known = 0.0;
  var unknown = 0;
  for (final r in runs) {
    final k = r.cost.knownUsd;
    if (k == null) {
      unknown += r.cost.unknownCalls > 0 ? r.cost.unknownCalls : 1;
    } else {
      known += k;
      unknown += r.cost.unknownCalls;
    }
  }
  return Cost(known, unknown);
}

/// A5: opens a delivered web app's `index.html` in the default browser, after checking it:
/// the file is there and, after resolving symlinks, still inside its own folder. Returns
/// null when it opened, else a sentence to show in place.
Future<String?> openDeliveredPage(String path, {ProcessRunner? run}) async {
  final file = File(path);
  if (!await file.exists()) return 'The delivered page is not there any more: $path.';
  final String real, folder;
  try {
    real = await file.resolveSymbolicLinks();
    folder = await file.parent.resolveSymbolicLinks();
  } on FileSystemException catch (e) {
    return 'Could not read $path: ${e.message}.';
  }
  if (!real.startsWith('$folder/')) {
    return 'Not opened: $path points outside the app\'s folder.';
  }
  return openInBrowser(real, run: run);
}

const noEmulatorWords =
    'The App Factory emulator is not available on this computer. Use '
    'Install on your phone to try the app on a phone.';

class AppViewScreen extends StatefulWidget {
  const AppViewScreen({super.key, required this.client, required this.appId, this.openWeb});

  final EngineClient client;
  final String appId;

  /// A5: opens a web app's page; [openDeliveredPage] when null (tests pass a fake).
  final Future<String?> Function(String path)? openWeb;

  @override
  State<AppViewScreen> createState() => _AppViewScreenState();
}

class _AppViewScreenState extends State<AppViewScreen> {
  AppView? _app;

  /// The page could not be loaded (connection, unknown app).
  String? _error;

  /// The answer to the last To do item or Start (a refusal's reason).
  String? _message;
  bool _sending = false;
  StreamSubscription<EngineEvent>? _sub;
  Timer? _debounce;
  int _reloadNumber = 0;

  /// A5: Run's progress line while it works, and its result.
  String? _runProgress;
  String? _runMessage;
  bool _runFailed = false;

  /// A6: the device panel is open.
  bool _devicesOpen = false;
  final _devicesKey = GlobalKey();

  /// A6: opens or closes the device panel; an opened panel is scrolled into view.
  void _toggleDevices() {
    setState(() => _devicesOpen = !_devicesOpen);
    if (!_devicesOpen) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final panel = _devicesKey.currentContext;
      if (panel != null && panel.mounted) {
        Scrollable.ensureVisible(panel, alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd);
      }
    });
  }

  static const _reloadOn = {
    'app_changed',
    'run_started',
    'waiting_for_approval',
    'run_stopped',
    'run_finished',
  };

  @override
  void initState() {
    super.initState();
    _reload();
    _sub = widget.client.events().listen(
      (e) {
        final checksFinished = e.type == 'stage_finished' && e.stage == 'checks' &&
            (_app?.runs.any((run) => run.runId == e.runId) ?? false);
        if (!checksFinished && !_reloadOn.contains(e.type)) return;
        if (e.type == 'app_changed' && e.data['app_id'] != null && e.data['app_id'] != widget.appId) {
          return;
        }
        _debounce?.cancel();
        _debounce = Timer(const Duration(milliseconds: 300), _reload);
      },
      onError: (Object err) {
        if (mounted) setState(() => _error = '$err');
      },
    );
  }

  Future<void> _reload({bool refreshShots = false}) async {
    if (!mounted) return;
    final number = ++_reloadNumber;
    try {
      final app = await widget.client.app(widget.appId);
      if (mounted && number == _reloadNumber) {
        setState(() {
          _app = app;
          _error = null;
        });
        unawaited(_loadShots(app, number, refresh: refreshShots));
      }
    } on EngineRefused catch (e) {
      if (mounted && number == _reloadNumber) setState(() => _error = e.message);
    } on Object catch (err) {
      if (mounted && number == _reloadNumber) setState(() => _error = '$err');
    }
  }

  Future<void> _push(Widget page) async {
    await Navigator.of(context).push(instantRoute<void>((_) => page));
    await _reload();
  }

  Future<void> _openRun(String runId) => _push(RunViewScreen(client: widget.client, runId: runId));

  void _startRequest(WaitingRequest r) async {
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      final runId = await widget.client.startRequest(widget.appId, r.requestId);
      await _reload();
      if (mounted) await _openRun(runId);
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
      await _reload();
    } on Object catch (err) {
      if (mounted) setState(() => _message = '$err');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _openItem(Outstanding item) async {
    setState(() {
      _sending = true;
      _message = null;
    });
    final said = await openOutstanding(context, widget.client, item);
    if (!mounted) return;
    setState(() {
      _sending = false;
      _message = said;
    });
    await _reload();
  }

  void _followUp(AppView app, String kind) =>
      _push(FollowUpPage(client: widget.client, appId: app.appId, appTitle: app.title, kind: kind));

  /// M57 P4 (Jan: "if an app doesn't have an icon, the detail view of the app should offer
  /// to generate one"): the engine draws an icon only in a phone app's icon stage (a run's
  /// round 0, or a redraw at the result approval). For a delivered app without one, a
  /// follow-up is the way: its icon stage draws one because the app has none
  /// (`icons.keep_existing`), its cost booked and capped as any run's, after the spec is
  /// approved. The page opens with the request written; nothing starts until Send.
  void _makeIcon(AppView app) => _push(
    FollowUpPage(
      client: widget.client,
      appId: app.appId,
      appTitle: app.title,
      kind: 'feature',
      initialText: makeIconRequest,
      requiresImageModel: true,
    ),
  );

  /// M57 P4: offered for a delivered phone app with no icon of the factory's.
  bool _offersIcon(AppView app) => app.isDelivered && _iconRun(app) == null && _phoneRun(app) != null;

  void _pitch(AppView app) =>
      _push(PitchScreen(client: widget.client, appId: app.appId, appTitle: app.title, startIfNone: true));

  Future<void> _run(AppRun run) async {
    setState(() {
      _runMessage = null;
      _runFailed = false;
      _runProgress = run.isWeb ? 'Opening the app in your browser…' : 'Looking for the App Factory emulator…';
    });
    String? message;
    var failed = false;
    try {
      if (run.isWeb) {
        message = await (widget.openWeb ?? openDeliveredPage)(run.path!);
        failed = message != null;
      } else {
        final list = await widget.client.devices();
        final emulator = list?.devices.where((d) => d.factory).firstOrNull;
        if (emulator == null) {
          message = noEmulatorWords;
          failed = true;
        } else {
          if (mounted) {
            setState(
              () => _runProgress =
                  'Starting the App Factory emulator with a window and installing the app. This can '
                  'take a few minutes.',
            );
          }
          // Jan, 12 December: Run just runs. The factory's emulator holds no data of his,
          // so an app built before M28 replaces the other one there without asking.
          final r = await widget.client.install(run.runId!, emulator.id, replace: true);
          (message, failed) = _installWords(r, emulator);
        }
      }
    } on Object catch (e) {
      message = e is EngineRefused ? e.message : '$e';
      failed = true;
    }
    if (!mounted) return;
    setState(() {
      _runProgress = null;
      _runMessage = message;
      _runFailed = failed;
    });
  }

  (String, bool) _installWords(InstallResult r, Device d) {
    final name = d.factory ? 'the ${d.name}' : d.name;
    if (r.installed) return ('Installed on $name. The app is starting.', false);
    if (r.asksToReplace) {
      return (
        '${r.reason ?? 'This replaces another app on the emulator.'} Use Install on your phone '
            'and choose the App Factory emulator to install and replace it.',
        true,
      );
    }
    return ('Not started on $name: ${r.reason ?? 'no reason given'}.', true);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _sub?.cancel();
    super.dispose();
  }

  static String _capital(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);

  Widget _requestRow(WaitingRequest w) => ListTile(
    key: Key('request-${w.requestId}'),
    dense: true,
    contentPadding: EdgeInsets.zero,
    leading: const Icon(Icons.phone_android),
    // From a voice transcript: plain text, one line.
    title: Text('${runKindWords(w.kind)}: ${w.title}', maxLines: 1, overflow: TextOverflow.ellipsis),
    subtitle: w.reportedOn == null || w.reportedOn!.isEmpty ? null : Text('asked on ${w.reportedOn}'),
    trailing: FilledButton(
      key: Key('start-request-${w.requestId}'),
      onPressed: _sending ? null : () => _startRequest(w),
      child: const Text('Start'),
    ),
  );

  /// A button with its (i) right after it.
  Widget _withHelp(Widget button, HelpTopic topic) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Flexible(child: button),
      const SizedBox(width: 2),
      HelpTip(topic),
    ],
  );

  /// The delivered phone run: from `run`, else (an older engine) the delivered run of a
  /// phone app.
  String? _phoneRun(AppView app) {
    final run = app.run;
    if (run != null && run.isPhone) return run.runId;
    return app.target == flutterTarget ? app.deliveredRun : null;
  }

  RunSummary? _deliveredSummary(AppView app) {
    final id = app.deliveredRun;
    return app.runs.where((r) => r.runId == id).firstOrNull ??
        app.runs.where((r) => r.status == 'delivered').firstOrNull;
  }

  /// Older engines may report the icon from an unfinished follow-up. Once there is a
  /// delivered version, only its icon belongs on the app page.
  String? _iconRun(AppView app) {
    final delivered = app.deliveredRun ?? _phoneRun(app) ?? _deliveredSummary(app)?.runId;
    return delivered == null || app.iconRun == delivered ? app.iconRun : null;
  }

  // --- M57 P1: the glass pane ---

  /// M57 P1: the back arrow (on a pushed page), a thin divider and the app's name, as a
  /// run's view draws its header (run_view.dart, `_header`).
  Widget _header(BuildContext context, AppView? app) {
    final pushed = ModalRoute.of(context)?.impliesAppBarDismissal ?? false;
    final text = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        ConstrainedBox(
          key: const Key('app-header'),
          constraints: const BoxConstraints(minHeight: headerHeight),
          child: Row(
            children: [
              if (pushed) ...[
                const BackButton(key: Key('ribbon-back')),
                const SizedBox(width: 4),
                Container(width: 1, height: 40, color: GlassColors.edge),
                const SizedBox(width: 12),
              ],
              // The title comes from the idea or the spec: plain text, in full.
              Expanded(
                child: Text(app?.title ?? 'App', key: const Key('ribbon-title'), style: text.titleLarge),
              ),
            ],
          ),
        ),
        const Divider(height: 24, thickness: 1, color: GlassColors.edge),
      ],
    );
  }

  /// M57 P1: Details / Runs, a segmented pill on the glass.
  Widget _switch() => Align(
    alignment: Alignment.centerLeft,
    child: FittedBox(
      fit: BoxFit.scaleDown,
      alignment: Alignment.centerLeft,
      child: SegmentedPill<AppPaneView>(
        key: const Key('app-switch'),
        onGlass: true,
        selected: _showing,
        onSelected: (v) => setState(() => _showing = v),
        segments: const [
          PillSegment(AppPaneView.details, 'Details', key: Key('show-details')),
          PillSegment(AppPaneView.runs, 'Runs', key: Key('show-runs'), help: HelpTopic.appRuns),
        ],
      ),
    ),
  );

  /// M57 P1: everything you can do on the app: the state, the switch, To do, the
  /// follow-ups and Pitch, Run and Install on your phone.
  List<Widget> _pane(AppView app, ThemeData theme) {
    final colors = theme.colorScheme;
    final waitingIds = {for (final w in app.waiting) w.requestId};
    // A request the engine lists as outstanding is shown once, as its row with Start.
    final items = [
      for (final i in app.outstanding)
        if (!(i.kind == 'request' && waitingIds.contains(i.requestId))) i,
    ];
    return [
      // M29 (Jan, 12 December): the state as a chip in the app's colour.
      Row(
        children: [
          StatusChip(
            key: const Key('app-state'),
            color: appColor(state: app.state, outstanding: app.outstanding.length),
            label: _capital(appStateWords(app.state)),
          ),
        ],
      ),
      const SizedBox(height: 16),
      _switch(),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            _error!,
            key: const Key('error'),
            style: TextStyle(color: colors.error),
          ),
        ),
      const DocumentHeading('To do', help: HelpTopic.appTodo),
      if (items.isEmpty && app.waiting.isEmpty)
        Text('Nothing waits for you here.', style: TextStyle(color: colors.onSurfaceVariant)),
      for (final i in items)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Align(
            alignment: Alignment.centerLeft,
            child: OutstandingButton(
              key: Key('app-todo-${i.id}'),
              item: i,
              showDetail: false,
              onPressed: _sending ? null : () => _openItem(i),
            ),
          ),
        ),
      for (final w in app.waiting) _requestRow(w),
      if (_message != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            _message!,
            key: const Key('app-message'),
            style: TextStyle(color: colors.error),
          ),
        ),
      const DocumentHeading('Ask for a feature or a fix', help: HelpTopic.appFollowUp),
      if (!app.isDelivered)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Text(
            'Possible once the app is delivered and no build is running.',
            style: TextStyle(color: colors.onSurfaceVariant),
          ),
        ),
      Wrap(
        spacing: 16,
        runSpacing: 8,
        children: [
          _withHelp(
            FilledButton.icon(
              key: const Key('feature'),
              onPressed: app.isDelivered ? () => _followUp(app, 'feature') : null,
              icon: const Icon(Icons.add),
              label: const Text('Add a feature'),
            ),
            HelpTopic.addFeature,
          ),
          _withHelp(
            OutlinedButton.icon(
              key: const Key('fix'),
              onPressed: app.isDelivered ? () => _followUp(app, 'fix') : null,
              icon: const Icon(Icons.bug_report_outlined),
              label: const Text('Report a bug'),
            ),
            HelpTopic.reportBug,
          ),
          if (app.isDelivered)
            _withHelp(
              OutlinedButton.icon(
                key: const Key('pitch'),
                onPressed: () => _pitch(app),
                icon: const Icon(Icons.slideshow_outlined),
                label: Text(app.pitch?.isDrawing == true ? 'Pitch (drawing…)' : 'Pitch'),
              ),
              HelpTopic.pitch,
            ),
        ],
      ),
      if (_offersIcon(app)) ...[
        const DocumentHeading('Icon'),
        Text('This app has no icon of its own yet.', style: TextStyle(color: colors.onSurfaceVariant)),
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerLeft,
          child: _withHelp(
            OutlinedButton.icon(
              key: const Key('make-icon'),
              onPressed: () => _makeIcon(app),
              icon: const Icon(Icons.brush_outlined),
              label: const Text('Make an icon'),
            ),
            HelpTopic.makeIcon,
          ),
        ),
      ],
      ..._paneEnd(app, theme),
    ];
  }

  /// A5, A6: Run and Install on your phone, at the pane's end.
  List<Widget> _paneEnd(AppView app, ThemeData theme) {
    // The delivered version stays runnable while a follow-up builds (M19 P2).
    final run = app.run;
    final phoneRun = _phoneRun(app);
    if (run == null && phoneRun == null) return const [];
    final colors = theme.colorScheme;
    return [
      const DocumentHeading('Try it'),
      Wrap(
        spacing: 16,
        runSpacing: 8,
        children: [
          if (run != null)
            _withHelp(
              FilledButton.icon(
                key: const Key('run'),
                onPressed: _runProgress == null ? () => _run(run) : null,
                icon: const Icon(Icons.play_arrow),
                label: const Text('Run'),
              ),
              HelpTopic.runApp,
            ),
          if (phoneRun != null)
            _withHelp(
              OutlinedButton.icon(
                key: const Key('install-phone'),
                onPressed: _toggleDevices,
                icon: Icon(_devicesOpen ? Icons.expand_less : Icons.phone_android),
                label: const Text('Install on your phone'),
              ),
              HelpTopic.installOnPhone,
            ),
        ],
      ),
      if (_runProgress != null) ...[
        const SizedBox(height: 8),
        Text(_runProgress!, key: const Key('run-progress')),
        const SizedBox(height: 4),
        const LinearProgressIndicator(),
      ],
      if (_runMessage != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            _runMessage!,
            key: const Key('run-message'),
            style: TextStyle(color: _runFailed ? colors.error : null),
          ),
        ),
      if (phoneRun != null && _devicesOpen)
        Padding(
          key: _devicesKey,
          padding: const EdgeInsets.only(top: 16),
          child: TryOnDevice(key: ValueKey(phoneRun), runId: phoneRun, isPhone: true, client: widget.client),
        ),
    ];
  }

  // --- M57 P2: Details ---

  /// M57 P2: the app's title and icon, its description (the overview's TL;DR and happy
  /// path), the facts, and up to [maxShots] screenshots (none: no gallery).
  Widget _details(AppView app, ThemeData theme, List<RunSummary> runs) {
    final style = DocumentStyle(theme);
    final iconRun = _iconRun(app) ?? _phoneRun(app);
    final overview = app.overview;
    final delivered = app.isDelivered ? _deliveredSummary(app) : null;
    final head = app.head;
    final title = Text(app.title, key: const Key('app-title'), style: style.title);
    return SingleChildScrollView(
      key: const Key('app-details'),
      primary: false,
      padding: const EdgeInsets.all(32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (iconRun == null)
            title
          else
            LayoutBuilder(
              builder: (context, box) {
                final icon = AppIcon(key: ValueKey(iconRun), client: widget.client, runId: iconRun, redraw: false);
                return box.maxWidth < 300
                    ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [icon, title])
                    : Row(children: [icon, Expanded(child: title)]);
              },
            ),
          const DocumentHeading('Description', help: HelpTopic.appOverview),
          if (overview == null)
            Text(
              'No description yet: it comes with the spec.',
              key: const Key('app-no-description'),
              style: TextStyle(color: theme.colorScheme.onSurfaceVariant),
            )
          else ...[
            Text(overview.summary, key: const Key('app-description')),
            if (overview.happyPath.length >= 2) ...[const SizedBox(height: 12), HappyPathStrip(overview)],
          ],
          if (_shots.isNotEmpty) ...[
            const DocumentHeading('Screenshots'),
            Wrap(
              key: const Key('app-screenshots'),
              spacing: 16,
              runSpacing: 16,
              children: [
                for (final (i, b) in _shots.indexed)
                  ClipRRect(
                    borderRadius: BorderRadius.circular(12),
                    child: Image.memory(
                      b,
                      key: Key('app-screenshot-$i'),
                      height: screenshotHeight,
                      fit: BoxFit.contain,
                      gaplessPlayback: true,
                      errorBuilder: (_, _, _) => const SizedBox.shrink(),
                    ),
                  ),
              ],
            ),
          ],
          const DocumentHeading('About this app', help: HelpTopic.appFacts),
          Text('Kind of app: ${targetWords(app.target)}', key: const Key('app-target')),
          Text(
            delivered == null ? 'Delivered: not yet' : 'Delivered: ${shortDate(delivered.updatedAt)}',
            key: const Key('app-delivered-at'),
          ),
          Text('Total cost: ${totalCost(runs).label}', key: const Key('app-total-cost')),
          Text(
            head == null || head.isEmpty
                ? 'Not delivered yet'
                : 'Delivered version: ${head.length > 7 ? head.substring(0, 7) : head}',
            key: const Key('app-head'),
          ),
        ],
      ),
    );
  }

  /// M57 P2: the screenshots' height in the gallery.
  static const double screenshotHeight = 360;

  /// M57 P2: at most this many screenshots, from this many runs, newest first.
  static const int maxShots = 3;

  /// The checks' rounds the screenshot route serves (one digit).
  static const int _rounds = 10;

  /// The engine updates each run's timestamp when a checks stage finishes.
  List<(String, DateTime)>? _shotsFor;
  List<Uint8List> _shots = const [];

  /// Each run's latest checks screenshot, newest run first, at most [maxShots]. Failed
  /// reads leave the revision uncached so the next refresh can retry them.
  Future<void> _loadShots(AppView app, int number, {required bool refresh}) async {
    final runs = sortRuns(app.runs, RunColumn.started, ascending: false);
    final revision = [for (final run in runs) (run.runId, run.updatedAt)];
    if (!refresh && listEquals(revision, _shotsFor)) return;
    _shotsFor = null;
    var failed = false;
    Future<Uint8List?> read(String id, int round) async {
      try {
        return await widget.client.screenshot(id, round);
      } on Object {
        failed = true;
        return null;
      }
    }

    final found = <Uint8List>[];
    for (final run in runs) {
      if (found.length >= maxShots) break;
      final rounds = await Future.wait([
        for (var n = _rounds - 1; n >= 0; n--) read(run.runId, n),
      ]);
      if (!mounted || number != _reloadNumber) return;
      final latest = rounds.whereType<Uint8List>().firstOrNull;
      if (latest != null) found.add(latest);
    }
    if (!failed) _shotsFor = revision;
    setState(() => _shots = found);
  }

  // --- M57 P3: Runs ---

  RunColumn _sortBy = RunColumn.started;
  bool _ascending = false;

  void _sort(RunColumn c) => setState(() {
    if (_sortBy == c) {
      _ascending = !_ascending;
    } else {
      _sortBy = c;
      _ascending = c.ascendingFirst;
    }
  });

  /// M57 P3: the app's runs as the Runs tab's table; a row opens the run. M9 L5: each
  /// run's precedents after its title.
  Widget _runs(AppView app, List<RunSummary> runs) {
    if (runs.isEmpty) return const Center(child: Text('No runs yet.', key: Key('app-no-runs')));
    final iconRun = _iconRun(app) ?? _phoneRun(app);
    return RunsTable(
      key: const Key('app-runs-table'),
      runs: sortRuns(runs, _sortBy, ascending: _ascending),
      sortBy: _sortBy,
      ascending: _ascending,
      onSort: _sort,
      onOpen: _openRun,
      rowKeyPrefix: 'app-run',
      note: (r) => builtOnWords(r.precedents),
      icon: (_) => AppThumb(client: widget.client, iconRun: iconRun, size: 32),
    );
  }

  AppPaneView _showing = AppPaneView.details;

  @override
  Widget build(BuildContext context) {
    final app = _app;
    final theme = Theme.of(context);
    final runs = [...?app?.runs]..sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return FactoryScaffold(
      title: app?.title ?? 'App',
      onRefresh: () => _reload(refreshShots: true),
      // M57 P1: the back arrow and the app's name sit at the top of the glass pane.
      ownHeader: true,
      body: LayoutBuilder(
        builder: (context, box) {
          final margin = DocumentStyle.pageMargin(box.maxWidth);
          final pane = SingleChildScrollView(
            key: const Key('app-pane-scroll'),
            primary: false,
            padding: const EdgeInsets.fromLTRB(12, 12, 24, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _header(context, app),
                if (app != null)
                  Padding(
                    padding: const EdgeInsets.only(left: 12),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _pane(app, theme)),
                  ),
              ],
            ),
          );
          final Widget sheet;
          if (app == null) {
            sheet = Center(
              child: _error == null
                  ? const CircularProgressIndicator()
                  : Text(
                      _error!,
                      key: const Key('error'),
                      style: TextStyle(color: theme.colorScheme.error),
                    ),
            );
          } else {
            sheet = _showing == AppPaneView.details
                ? Builder(
                    // Inside the white sheet: its theme's dark text, the document's body size.
                    builder: (context) => DefaultTextStyle.merge(
                      style: DocumentStyle.of(context).body,
                      child: _details(app, Theme.of(context), runs),
                    ),
                  )
                : _runs(app, runs);
          }
          // M25 R4, as a run's view: the document's body text on both halves.
          return DefaultTextStyle.merge(
            style: DocumentStyle.of(context).body,
            child: Padding(
              padding: EdgeInsets.fromLTRB(margin, 0, margin, margin),
              child: GlassWindow(
                paneWidth: appPaneWidth(box.maxWidth),
                paneKey: const Key('app-pane'),
                sheetKey: const Key('app-sheet'),
                pane: pane,
                sheet: sheet,
              ),
            ),
          );
        },
      ),
    );
  }
}

/// M57 P4: the follow-up request "Make an icon" writes for Jan to send.
const makeIconRequest = 'Give the app its own launcher icon. Change nothing else in the app.';

/// M57 P1: what the white sheet of an app's page shows.
enum AppPaneView { details, runs }

/// M57 P1: the app page's glass pane: a run's pane width (run_view.dart), wider where the
/// window has room, so the buttons and To do keep their lines.
double appPaneWidth(double width) => (width * 0.26).clamp(min(runPaneWidth(width), paneWidthFor(width)), 480.0);
