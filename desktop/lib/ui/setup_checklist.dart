import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'ribbon.dart';
import 'settings_screen.dart';

/// The rows the engine fills from a background probe: null means not answered yet.
const probeRows = {'browser', 'flutter'};

/// After a Refresh, while a probe row is null, `GET /setup` is read again this often, for
/// at most [setupPollFor].
const setupPollEvery = Duration(seconds: 3);
const setupPollFor = Duration(seconds: 60);

/// M23 H3: each row's (i), by the engine's item id; a row the desktop does not know has
/// none.
const setupHelp = {
  'model': HelpTopic.setupModel,
  'ideas': HelpTopic.setupIdeas,
  'token': HelpTopic.setupToken,
  'browser': HelpTopic.setupBrowser,
  'phone': HelpTopic.setupPhone,
  'outside': HelpTopic.setupOutside,
  'flutter': HelpTopic.setupFlutter,
};

/// The setup checklist as its own page: the start-up gate (no app yet and a part not set
/// up) and the fallback where no shell can open Settings. M63 T1: Settings shows the same
/// checklist in its glass pane ([SetupChecklistView] with `onGlass`).
class SetupChecklistScreen extends StatelessWidget {
  const SetupChecklistScreen({
    super.key,
    required this.client,
    this.initial,
    required this.onOpenModelSettings,
    required this.onContinue,
    this.onOpenConnection,
  });

  final EngineClient client;
  final SetupStatus? initial;
  final VoidCallback onOpenModelSettings;
  final VoidCallback onContinue;

  /// Opens Settings' Connection section, to fix a wrong engine address or token (M26: the
  /// ribbon has no connection button any more); null hides the button.
  final VoidCallback? onOpenConnection;

  @override
  Widget build(BuildContext context) {
    return FactoryScaffold(
      title: 'Setup checklist',
      // M34 T1: on the navy page in one light sheet.
      onSheet: true,
      help: HelpTopic.setupChecklist,
      body: SafeArea(
        child: Align(
          alignment: Alignment.topLeft,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: SetupChecklistView(
              client: client,
              initial: initial,
              onOpenModelSettings: onOpenModelSettings,
              onContinue: onContinue,
              onOpenConnection: onOpenConnection,
            ),
          ),
        ),
      ),
    );
  }
}

/// The checklist's rows, Refresh and its actions. On its page: one row per part with its
/// state, a sheet's list. M63 T1, [onGlass]: in Settings' glass pane, the parts stacked one
/// line each (a green tick when set up, an amber "!" when not), each with its (i), what to
/// do under a part that is not set up, then Refresh and Connection to the engine.
class SetupChecklistView extends StatefulWidget {
  const SetupChecklistView({
    super.key,
    required this.client,
    this.initial,
    required this.onOpenModelSettings,
    this.onContinue,
    this.onOpenConnection,
    this.onGlass = false,
  });

  final EngineClient client;
  final SetupStatus? initial;
  final VoidCallback onOpenModelSettings;

  /// "Continue to App Factory"; null hides it (Settings' pane: there is nothing to leave).
  final VoidCallback? onContinue;
  final VoidCallback? onOpenConnection;
  final bool onGlass;

  /// M63 T1: a part set up, and one that is not (as the phone's marks).
  static const ready = Color(0xFF3DD68C);
  static const notReady = Color(0xFFF2B33D);

  @override
  State<SetupChecklistView> createState() => _SetupChecklistViewState();
}

class _SetupChecklistViewState extends State<SetupChecklistView> {
  SetupStatus? _status;
  bool _refreshing = false;
  bool _checking = false;
  String? _error;
  String? _testResult;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _status = widget.initial;
    if (_status == null) _refresh();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  bool get _probing =>
      _status?.items.any((i) => probeRows.contains(i.id) && i.ok == null) ??
      false;

  /// Refresh: read the checklist, then, while a probe row is null (its probe is running
  /// again), read it every [setupPollEvery] for at most [setupPollFor].
  Future<void> _refreshAndPoll() async {
    _poll?.cancel();
    _poll = null;
    await _refresh();
    if (!mounted || !_probing) return;
    final ticks = setupPollFor.inMilliseconds ~/ setupPollEvery.inMilliseconds;
    _poll = Timer.periodic(setupPollEvery, (timer) async {
      if (!mounted) return timer.cancel();
      if (timer.tick >= ticks) timer.cancel();
      await _refresh();
      if (!mounted || !_probing) timer.cancel();
    });
  }

  Future<void> _refresh() async {
    if (_refreshing) return;
    setState(() {
      _refreshing = true;
      _error = null;
    });
    try {
      final result = await widget.client.setup();
      if (mounted) setState(() => _status = result);
    } on EngineRefused catch (e) {
      if (mounted) {
        setState(
          () => _error = 'Could not read the checklist (HTTP ${e.statusCode}).',
        );
      }
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _refreshing = false);
    }
  }

  Future<void> _checkModel() async {
    if (_refreshing || _checking) return;
    setState(() {
      _checking = true;
      _testResult = 'Testing…';
    });
    final result = await connectionTestWords(widget.client);
    if (!mounted) return;
    setState(() => _testResult = result);
    await _refresh();
    if (mounted) setState(() => _checking = false);
  }

  Widget _row(SetupItem item) {
    final model = item.id == 'model';
    // An optional row with no result does not apply (the token row with a folder source
    // or ideas off), except a probe row, whose null means its probe is still running.
    final notNeeded =
        item.ok == null && item.optional && !probeRows.contains(item.id);
    final (icon, status, color) = switch (item.ok) {
      true => (Icons.check, 'Passed', Colors.green),
      false => (Icons.close, 'Failed', Theme.of(context).colorScheme.error),
      null => (
        Icons.remove,
        notNeeded ? 'Not needed' : 'Waiting for a result',
        Theme.of(context).colorScheme.outline,
      ),
    };
    return ListTile(
      key: Key('setup-${item.id}'),
      leading: Icon(icon, color: color, semanticLabel: status),
      title: Row(children: [
        Flexible(child: Text(item.label)),
        if (setupHelp[item.id] case final topic?) ...[const SizedBox(width: 4), HelpTip(topic)],
      ]),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (notNeeded) const Text('Not needed'),
          if (item.ok == false) ...[
            if (item.todo case final todo?) Text(todo),
            if (item.where == 'settings-model')
              TextButton(
                onPressed: widget.onOpenModelSettings,
                child: const Text('Open Settings'),
              ),
          ],
          if (item.note case final note?) Text(note),
          if (model && _testResult != null) Text(_testResult!),
        ],
      ),
      trailing: model
          ? OutlinedButton(
              onPressed: _refreshing || _checking ? null : _checkModel,
              child: const Text('Check'),
            )
          : null,
    );
  }

  /// A text button on the glass whose words line up with the text above it.
  static final _flush = TextButton.styleFrom(
    padding: const EdgeInsets.symmetric(horizontal: 2),
    minimumSize: const Size(0, 36),
    alignment: Alignment.centerLeft,
  );

  /// M63 T1: a part on the glass: one line (its mark, its name, its (i), and Check on the
  /// model's), then, when it is not set up, what to do, indented under the name.
  Widget _glassRow(SetupItem item) {
    final model = item.id == 'model';
    final notNeeded = item.ok == null && item.optional && !probeRows.contains(item.id);
    final (icon, status, color) = switch (item.ok) {
      true => (Icons.check_circle, 'Passed', SetupChecklistView.ready),
      false => (Icons.error, 'Failed', SetupChecklistView.notReady),
      null => (Icons.remove_circle_outline, notNeeded ? 'Not needed' : 'Waiting for a result', GlassColors.faint),
    };
    final small = DocumentStyle.of(context).body.copyWith(color: GlassColors.muted, fontSize: 13.5);
    final lines = <Widget>[
      if (notNeeded) Text('Not needed', style: small),
      if (item.ok == false) ...[
        if (item.todo case final todo?) Text(todo, style: small),
        if (item.where == 'settings-model')
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
              style: _flush,
              onPressed: widget.onOpenModelSettings,
              child: const Text('Open Settings'),
            ),
          ),
      ],
      if (item.note case final note?) Text(note, style: small),
      if (model && _testResult != null) Text(_testResult!, key: const Key('setup-test-result'), style: small),
    ];
    return Padding(
      key: Key('setup-${item.id}'),
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(icon, size: 20, color: color, semanticLabel: status),
              const SizedBox(width: 10),
              Expanded(
                child: Row(
                  children: [
                    Flexible(
                      child: Text(item.label, style: DocumentStyle.of(context).body.copyWith(color: GlassColors.text)),
                    ),
                    if (setupHelp[item.id] case final topic?) ...[const SizedBox(width: 4), HelpTip(topic, dense: true)],
                  ],
                ),
              ),
              if (model)
                TextButton(
                  key: const Key('setup-check'),
                  onPressed: _refreshing || _checking ? null : _checkModel,
                  child: const Text('Check'),
                ),
            ],
          ),
          if (lines.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 30, top: 2),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: lines),
            ),
        ],
      ),
    );
  }

  /// M63 T1: the checklist in Settings' glass pane.
  Widget _glass(BuildContext context) {
    final status = _status;
    final style = DocumentStyle.of(context);
    return Column(
      key: const Key('setup-pane'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Text('Setup', style: style.minorHeading.copyWith(color: GlassColors.text)),
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.setupChecklist),
          ],
        ),
        const SizedBox(height: 6),
        if (_refreshing) const LinearProgressIndicator(minHeight: 2),
        if (_error case final error?)
          Text(error, key: const Key('setup-error'), style: style.body.copyWith(color: SetupChecklistView.notReady)),
        if (status == null && !_refreshing && _error == null)
          Text('This engine does not have a setup checklist.', style: style.body.copyWith(color: GlassColors.muted)),
        for (final item in status?.items ?? const <SetupItem>[]) _glassRow(item),
        const SizedBox(height: 8),
        Wrap(
          spacing: 4,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                OutlinedButton(
                  key: const Key('setup-refresh'),
                  onPressed: _refreshing || _checking ? null : _refreshAndPoll,
                  child: const Text('Refresh'),
                ),
                const SizedBox(width: 4),
                const HelpTip(HelpTopic.setupRefresh, dense: true),
              ],
            ),
            if (widget.onOpenConnection case final open?)
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Flexible(
                    child: TextButton(
                      key: const Key('open-connection'),
                      style: _flush,
                      onPressed: open,
                      child: const Text('Connection to the engine…'),
                    ),
                  ),
                  const HelpTip(HelpTopic.settingsConnection, dense: true),
                ],
              ),
            if (widget.onContinue case final go?)
              TextButton(onPressed: go, child: const Text('Continue to App Factory')),
          ],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.onGlass) return _glass(context);
    final status = _status;
    return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_refreshing) const LinearProgressIndicator(),
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      if (_error case final error?)
                        Text(
                          error,
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.error,
                          ),
                        ),
                      if (status == null && !_refreshing && _error == null)
                        const Text(
                          'This engine does not have a setup checklist.',
                        ),
                      for (final item in status?.items ?? const <SetupItem>[])
                        _row(item),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                  child: Wrap(
                    spacing: 12,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      if (widget.onContinue case final go?)
                        FilledButton(
                          onPressed: go,
                          child: const Text('Continue to App Factory'),
                        ),
                      OutlinedButton(
                        onPressed: _refreshing || _checking
                            ? null
                            : _refreshAndPoll,
                        child: const Text('Refresh'),
                      ),
                      const HelpTip(HelpTopic.setupRefresh),
                      if (widget.onOpenConnection case final open?) ...[
                        TextButton(
                          key: const Key('open-connection'),
                          onPressed: open,
                          child: const Text('Connection to the engine…'),
                        ),
                        const HelpTip(HelpTopic.settingsConnection),
                      ],
                    ],
                  ),
                ),
              ],
    );
  }
}
