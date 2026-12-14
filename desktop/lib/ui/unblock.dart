// M60 (docs/milestones/M60.criteria.md, Jan 14 December): a stopped run is no longer stuck
// on the line. Fix & restart resumes it at the stage that stopped it (the engine's
// `POST /runs/{id}/resume`; finished, paid steps are not repeated), raising the cap that
// stopped it when that was the reason. Delete asks first, naming the run, then discards it
// (`POST /runs/{id}/discard`): off the line and the lists, nothing erased, its app stays.
// Used by the production line's red badge (B2) and a stopped run's page (B3).
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'dashboard_screen.dart' show runTitle;
import 'document_dialog.dart';
import 'document_page.dart';
import 'glass.dart';
import 'words.dart';

/// Delete's red: deep enough to read on the pearl and the white sheet (the theme's error
/// red is pale under the glass's theme).
const deleteRed = Color(0xFFB3261E);

/// The run statuses a person can restart or delete: stopped at a stage, or interrupted.
bool canUnblock(String status) => status == 'stopped' || status == 'interrupted';

/// The caps whose stop a restart can lift by raising the cap (`caps.raised`).
const capStops = {'cap:steps', 'cap:time', 'cap:cost', 'cap:retries'};

/// The run's own name: its request or idea's first line, at most 80 characters.
String runName(RunSummary r) {
  final line = runTitle(r, const []).split('\n').first.trim();
  return line.length > 80 ? '${line.substring(0, 79)}…' : line;
}

/// What Fix & restart will do, in one or two plain sentences.
String restartWords(RunSummary r, String stage) {
  final reason = r.stopReason ?? '';
  if (r.status == 'interrupted') {
    return 'Restart goes on at $stage, where the run was cut off. Finished steps are not run again.';
  }
  if (capStops.contains(reason)) {
    return 'Restart raises that limit by half and runs $stage again. Finished steps are not run '
        'again.';
  }
  if (reason == 'spec-rejected') {
    return 'Restart opens the spec again: edit it there, then approve it.';
  }
  if (reason == 'workspace changed outside the factory') {
    return "Put the app's folder back as it was (or commit your change), then restart: $stage "
        'runs again.';
  }
  return 'Fix what the reason names first (a setup, a builder, a check), then restart: $stage '
      'runs again. Finished steps are not run again.';
}

/// B3: asks, then restarts [r] at [stage]; true when the engine took it. A refusal is
/// thrown as the engine's [EngineRefused]. [stageRows] is the run's stage count as shown:
/// a raise names that stop and its cap, so the engine refuses it after a later stop
/// (review F5).
Future<bool> restartRun(
  BuildContext context,
  EngineClient client,
  RunSummary r,
  String stage, {
  required int stageRows,
}) async {
  final go = await showDialog<bool>(
    context: context,
    builder: (_) => _RestartDialog(run: r, stage: stage),
  );
  if (go == null) return false;
  final raise = go && capStops.contains(r.stopReason);
  await client.resume(r.runId, raiseCap: raise, cap: raise ? r.stopReason : null, stageRows: raise ? stageRows : null);
  return true;
}

class _RestartDialog extends StatefulWidget {
  const _RestartDialog({required this.run, required this.stage});

  final RunSummary run;
  final String stage;

  @override
  State<_RestartDialog> createState() => _RestartDialogState();
}

class _RestartDialogState extends State<_RestartDialog> {
  bool _raise = true;

  @override
  Widget build(BuildContext context) {
    final r = widget.run;
    final cap = capStops.contains(r.stopReason);
    return DocumentDialog(
      title: 'Fix & restart',
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('confirm-restart'),
          onPressed: () => Navigator.of(context).pop(cap ? _raise : false),
          child: const Text('Restart'),
        ),
      ],
      children: [
        Text(
          runName(r),
          key: const Key('restart-run-name'),
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        const DocumentHeading('Where it stopped'),
        Text(widget.stage, key: const Key('restart-stage')),
        const DocumentHeading('Why'),
        Text(
          r.status == 'interrupted' ? 'The engine stopped while it ran.' : stopWhy(r.stopReason),
          key: const Key('restart-reason'),
        ),
        const DocumentHeading('What restart does'),
        Text(restartWords(r, widget.stage), key: const Key('restart-words')),
        if (cap)
          CheckboxListTile(
            key: const Key('raise-cap'),
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: _raise,
            onChanged: (v) => setState(() => _raise = v ?? false),
            title: const Text('Raise the limit by half'),
          ),
      ],
    );
  }
}

/// B2, B3: asks, naming the run, then discards it; true when it was discarded. A refusal
/// is thrown as the engine's [EngineRefused].
Future<bool> deleteRun(BuildContext context, EngineClient client, RunSummary r, {String? appTitle}) async {
  final app = appTitle?.trim() ?? '';
  final ok = await showDialog<bool>(
    context: context,
    builder: (context) => DocumentDialog(
      title: 'Delete this run?',
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Cancel')),
        FilledButton(
          key: const Key('confirm-delete'),
          style: FilledButton.styleFrom(backgroundColor: deleteRed),
          onPressed: () => Navigator.of(context).pop(true),
          child: const Text('Delete'),
        ),
      ],
      children: [
        if (app.isNotEmpty) Text(app, style: const TextStyle(fontWeight: FontWeight.w600)),
        Text(runName(r), key: const Key('delete-run-name')),
        const SizedBox(height: 12),
        const Text(
          'It leaves the production line and the lists. Its record, trace and files stay on '
          'disk, and its app stays.',
        ),
      ],
    ),
  );
  if (ok != true) return false;
  await client.discard(r.runId);
  return true;
}

/// A blocked run in the badge's list: the run, its app's name and where it stopped.
typedef BlockedRun = ({RunSummary run, String app, String stage});

/// B2: the runs behind a red badge, each with Fix & restart and Delete.
/// [onOpenRun] opens a run's page (Fix & restart closes this first); [onDeleted] is told of
/// each run deleted here, so the line can drop it at once.
class BlockedRunsDialog extends StatefulWidget {
  const BlockedRunsDialog({
    super.key,
    required this.client,
    required this.title,
    required this.runs,
    required this.onOpenRun,
    required this.onDeleted,
  });

  final EngineClient client;
  final String title;
  final List<BlockedRun> runs;
  final ValueChanged<String> onOpenRun;
  final ValueChanged<String> onDeleted;

  @override
  State<BlockedRunsDialog> createState() => _BlockedRunsDialogState();
}

class _BlockedRunsDialogState extends State<BlockedRunsDialog> {
  late final List<BlockedRun> _runs = [...widget.runs];
  String? _error;

  Future<void> _delete(BlockedRun b) async {
    setState(() => _error = null);
    try {
      if (!await deleteRun(context, widget.client, b.run, appTitle: b.app)) return;
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _error = e.message);
      return;
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
      return;
    }
    widget.onDeleted(b.run.runId);
    if (!mounted) return;
    setState(() => _runs.removeWhere((x) => x.run.runId == b.run.runId));
    if (_runs.isEmpty) Navigator.of(context).pop();
  }

  void _fix(BlockedRun b) {
    Navigator.of(context).pop();
    widget.onOpenRun(b.run.runId);
  }

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    return DocumentDialog(
      title: widget.title,
      closeKey: const Key('blocked-close'),
      children: [
        for (final b in _runs)
          Padding(
            key: Key('blocked-${b.run.runId}'),
            padding: const EdgeInsets.only(bottom: 12),
            child: PearlCard(
              padding: const EdgeInsets.fromLTRB(16, 12, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    b.app,
                    style: style.body.copyWith(color: PearlCard.text, fontWeight: FontWeight.w600),
                  ),
                  Text(runName(b.run), style: style.body.copyWith(color: PearlCard.muted, fontSize: 14)),
                  const SizedBox(height: 6),
                  Text(
                    'Stopped at ${b.stage}: ${stopWhy(b.run.stopReason)}',
                    key: Key('blocked-reason-${b.run.runId}'),
                    style: style.body.copyWith(color: PearlCard.text, fontSize: 14),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      TextButton(
                        key: Key('delete-${b.run.runId}'),
                        onPressed: () => _delete(b),
                        style: TextButton.styleFrom(foregroundColor: deleteRed),
                        child: const Text('Delete'),
                      ),
                      const SizedBox(width: 8),
                      GlassButton(
                        key: Key('fix-${b.run.runId}'),
                        onPressed: () => _fix(b),
                        child: const Text('Fix & restart'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        if (_error != null)
          Text(
            _error!,
            key: const Key('blocked-error'),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
      ],
    );
  }
}
