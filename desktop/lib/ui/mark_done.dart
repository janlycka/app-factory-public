// M56 D1, E5 (docs/milestones/M56.criteria.md, ADR-033): the question "Mark the idea done in
// the ideas repo" as a dialog with Approve / Not now (opened from its To do item, on the
// dashboard, the bell or the app's page), and its result as a line on the run's page.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/mark_done_models.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'glass.dart';

/// Opens the question for [runId]; [detail] is the app's title. Returns a sentence to show
/// in place when the engine refused or could not be reached, else null. Completes when the
/// dialog closes.
Future<String?> showMarkDoneDialog(
  BuildContext context,
  EngineClient client,
  String runId, {
  String detail = '',
}) async {
  final said = await showDialog<String>(
    context: context,
    builder: (_) => MarkDoneDialog(client: client, runId: runId, detail: detail),
  );
  return said;
}

/// What the dialog shows for an engine's refusal.
String markDoneRefusal(Object e) => switch (e) {
  EngineRefused(statusCode: 409, :final error) => 'Not marked: $error.',
  EngineRefused r => r.message,
  _ => '$e',
};

class MarkDoneDialog extends StatefulWidget {
  const MarkDoneDialog({super.key, required this.client, required this.runId, this.detail = ''});

  final EngineClient client;
  final String runId;
  final String detail;

  @override
  State<MarkDoneDialog> createState() => _MarkDoneDialogState();
}

class _MarkDoneDialogState extends State<MarkDoneDialog> {
  MarkDoneStatus? _status;
  bool _loading = true;
  bool _busy = false;

  /// The answer's result; set, the dialog shows it with Close.
  MarkDoneStatus? _result;
  String? _error;

  /// The status could not be loaded: the dialog offers Reload, never Approve.
  bool _loadFailed = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _loadFailed = false;
      _error = null;
    });
    try {
      final found = await widget.client.markDone(widget.runId);
      if (mounted) setState(() => _status = found);
    } on Object catch (e) {
      if (mounted) {
        setState(() {
          _status = null;
          _loadFailed = true;
          _error = markDoneRefusal(e);
        });
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  /// Approve and Not now are offered only for a loaded, open question that names the
  /// idea and the repo (review fix: never on generic words after a failed load).
  bool get _answerable {
    final s = _status;
    return !_loading && s != null && s.open && s.ideaId != null && s.repo != null;
  }

  Future<void> _answer(bool approve) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final after = await widget.client.answerMarkDone(widget.runId, approve: approve);
      if (!mounted) return;
      if (!approve) {
        Navigator.of(context).pop();
        return;
      }
      setState(() => _result = after);
    } on Object catch (e) {
      if (mounted) setState(() => _error = markDoneRefusal(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Only when [_answerable]: the idea id and the repo are the engine's.
  String get _question {
    final idea = _status!.ideaId!;
    final repo = _status!.repo!;
    final app = widget.detail.isEmpty ? 'The app' : widget.detail;
    return '$app is delivered. Set $idea to done in ideas.db on $repo and add the app\'s icon '
        'as icons/$idea.png? This is one commit, sent to GitHub. '
        'Not now leaves the ideas repo as it is; the app stays delivered.';
  }

  /// What is shown in place of the question when it cannot be answered now.
  String? get _notOpen {
    if (_loadFailed) return null; // the error says why
    return _status?.line ?? 'This app\'s idea did not come from the ideas repo.';
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final result = _result;
    return DocumentDialog(
      key: const Key('mark-done-dialog'),
      title: 'Mark the idea done in the ideas repo',
      actions: result != null || (!_loading && !_answerable)
          ? [
              if (result == null && _loadFailed)
                TextButton(
                  key: const Key('mark-done-reload'),
                  onPressed: _load,
                  child: const Text('Reload'),
                ),
              GlassButton(
                key: const Key('mark-done-close'),
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('Close'),
              ),
            ]
          : [
              TextButton(
                key: const Key('mark-done-not-now'),
                onPressed: _busy || _loading ? null : () => _answer(false),
                child: const Text('Not now'),
              ),
              GlassButton(
                key: const Key('mark-done-approve'),
                onPressed: _busy || _loading ? null : () => _answer(true),
                child: const Text('Approve'),
              ),
            ],
      children: [
        if (_loading)
          const LinearProgressIndicator()
        else if (result != null)
          Text(result.line ?? 'Done.', key: const Key('mark-done-result'))
        else if (_answerable)
          Text(_question, key: const Key('mark-done-question'))
        else if (_notOpen != null)
          Text(_notOpen!, key: const Key('mark-done-not-open')),
        if (_busy)
          const Padding(
            padding: EdgeInsets.only(top: DocumentStyle.paragraph),
            child: LinearProgressIndicator(key: Key('mark-done-busy')),
          ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
            child: Text(_error!, key: const Key('mark-done-error'), style: TextStyle(color: colors.error)),
          ),
      ],
    );
  }
}

/// The question's result on the run's page: one line, and Answer while it is open. Shows
/// nothing for a run that did not come from the ideas repo (or an engine without the route).
class MarkDoneLine extends StatefulWidget {
  const MarkDoneLine({super.key, required this.client, required this.runId, this.detail = ''});

  final EngineClient client;
  final String runId;
  final String detail;

  @override
  State<MarkDoneLine> createState() => _MarkDoneLineState();
}

class _MarkDoneLineState extends State<MarkDoneLine> {
  MarkDoneStatus? _status;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final found = await widget.client.markDone(widget.runId);
      if (mounted) setState(() => _status = found);
    } on Object {
      // Not shown: the line is extra; the run's page stays as it is.
    }
  }

  Future<void> _open() async {
    await showMarkDoneDialog(context, widget.client, widget.runId, detail: widget.detail);
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final status = _status;
    final line = status?.line;
    if (status == null || line == null) return const SizedBox.shrink();
    final colors = Theme.of(context).colorScheme;
    return Padding(
      key: const Key('mark-done-line'),
      padding: const EdgeInsets.only(top: 12),
      child: Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
        Icon(status.state == 'done' ? Icons.task_alt : Icons.outbox_outlined, size: 18, color: colors.onSurfaceVariant),
        const SizedBox(width: 8),
        Expanded(child: Text(line, key: const Key('mark-done-line-text'))),
        if (status.open) ...[
          const SizedBox(width: 8),
          GlassButton(key: const Key('mark-done-answer'), onPressed: _open, child: const Text('Answer')),
        ],
      ]),
    );
  }
}
