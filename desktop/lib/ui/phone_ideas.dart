// Ideas pulled from the phone (ADR-007 section 6), on Apps and Runs. M26 P1: on Apps the
// status line and Check now sit in the ribbon ([PhoneIdeasStatus], compact) and the new
// ideas stay on the page ([PhoneIdeasNew]); both read one [PhoneIdeasController]. M29
// (Jan, 12 December): Runs the same way (it kept both together on the page before).
// M41 L1 (docs/milestones/M41.criteria.md): on Runs the line and Check now sit in the glass
// column ([PhoneIdeasStatus], stacked): the line wraps, Check now under it.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'help.dart';
import 'words.dart';

/// The ideas' state, Check now and Start, shared by the status line and the new ideas.
class PhoneIdeasController extends ChangeNotifier {
  PhoneIdeasController({required this.client, required this.onChanged}) {
    reload();
    _sub = client.events().listen(
      (event) {
        if (!_reloadOn.contains(event.type)) return;
        _debounce?.cancel();
        _debounce = Timer(const Duration(milliseconds: 300), reload);
      },
      onError: (Object _) {
        // The screen reports connection errors from the event stream.
      },
    );
  }

  final EngineClient client;

  /// Check now and Start can add a run or an app to the screen's list.
  Future<void> Function() onChanged;

  IdeasStatus? ideas;
  String? note;
  String? error;
  bool polling = false;
  bool starting = false;
  int _loadNumber = 0;
  bool _disposed = false;
  StreamSubscription<EngineEvent>? _sub;
  Timer? _debounce;

  static const _reloadOn = {
    'idea_received',
    'run_started',
    'stage_started',
    'waiting_for_approval',
    'run_stopped',
    'run_finished',
  };

  bool get busy => polling || starting;

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _debounce?.cancel();
    _sub?.cancel();
    super.dispose();
  }

  Future<void> reload() async {
    final load = ++_loadNumber;
    try {
      final fresh = await client.ideas();
      if (_disposed || load != _loadNumber) return;
      ideas = fresh;
      error = null;
    } on Object catch (err) {
      if (_disposed || load != _loadNumber) return;
      error = '$err';
    }
    _changed();
  }

  Future<void> checkNow() async {
    polling = true;
    note = null;
    _changed();
    String? message;
    try {
      final fresh = await client.pollIdeas();
      if (!_disposed) ideas = fresh;
    } on EngineRefused catch (e) {
      message = e.statusCode == 409
          ? 'Not checked: a check is already running.'
          : 'The check failed (${e.error}).';
    } on Object catch (err) {
      message = '$err';
    }
    await _reloadAfterAction();
    polling = false;
    note = message;
    _changed();
  }

  Future<void> startIdea(PhoneIdea idea) async {
    starting = true;
    note = null;
    _changed();
    String? message;
    try {
      await client.startIdea(idea.ideaId);
    } on EngineRefused catch (e) {
      message = switch (e.statusCode) {
        409 => 'Idea ${idea.ideaId} has already started.',
        404 => 'The engine does not know idea ${idea.ideaId}.',
        _ => 'Could not start idea ${idea.ideaId} (${e.error}).',
      };
    } on Object catch (err) {
      message = '$err';
    }
    await _reloadAfterAction();
    starting = false;
    note = message;
    _changed();
  }

  Future<void> _reloadAfterAction() async {
    if (_disposed) return;
    await Future.wait([reload(), onChanged()]);
  }

  /// "Ideas from the phone: on, last checked 12:04 · starts runs by itself", or "off".
  String line() {
    final i = ideas;
    if (i == null || !i.enabled) return 'Ideas from the phone: off';
    final String state;
    if (i.lastError != null) {
      state = 'on, but the last check failed: ${i.lastError}';
    } else if (i.lastPollAt != null) {
      final t = i.lastPollAt!.toLocal();
      String two(int n) => n.toString().padLeft(2, '0');
      state = 'on, last checked ${two(t.hour)}:${two(t.minute)}';
    } else {
      state = 'on, not checked yet';
    }
    return 'Ideas from the phone: $state${i.autostart ? '  ·  starts runs by itself' : ''}';
  }
}

/// "Ideas from the phone: …" with its (i), and Check now with its (i). [compact]: sized to
/// its content for the ribbon, the line cut short (its full text in a tooltip). [stacked]
/// (M41 L1, a narrow column): the whole line, wrapping, and Check now under it.
class PhoneIdeasStatus extends StatelessWidget {
  const PhoneIdeasStatus({super.key, required this.controller, this.compact = false, this.stacked = false});

  final PhoneIdeasController controller;
  final bool compact;
  final bool stacked;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final i = controller.ideas;
        final on = i != null && i.enabled;
        final line = controller.line();
        if (stacked) {
          final check = [
            TextButton.icon(
              key: const Key('check-now'),
              onPressed: controller.busy ? null : controller.checkNow,
              icon: const Icon(Icons.sync),
              label: const Text('Check now'),
            ),
            const HelpTip(HelpTopic.checkNow),
          ];
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 1),
                    child: Icon(Icons.phone_android, size: 18, color: Theme.of(context).colorScheme.outline),
                  ),
                  const SizedBox(width: 8),
                  Flexible(child: Text(line, key: const Key('ideas-line'))),
                  const SizedBox(width: 4),
                  const HelpTip(HelpTopic.phoneIdeas),
                ],
              ),
              if (on) ...[
                const SizedBox(height: 8),
                Row(mainAxisSize: MainAxisSize.min, children: check),
              ],
            ],
          );
        }
        Widget text = Text(line, key: const Key('ideas-line'), maxLines: 1, overflow: TextOverflow.ellipsis);
        // In the ribbon the line gives way first on a narrow window.
        final room = (MediaQuery.sizeOf(context).width - 1000).clamp(120.0, 480.0);
        text = compact
            ? Tooltip(message: line, child: ConstrainedBox(constraints: BoxConstraints(maxWidth: room), child: text))
            : Flexible(child: text);
        return Row(
          mainAxisSize: compact ? MainAxisSize.min : MainAxisSize.max,
          children: [
            Icon(Icons.phone_android, size: 18, color: Theme.of(context).colorScheme.outline),
            const SizedBox(width: 8),
            text,
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.phoneIdeas),
            if (compact) const SizedBox(width: 8) else const Spacer(),
            if (on) ...[
              TextButton.icon(
                key: const Key('check-now'),
                onPressed: controller.busy ? null : controller.checkNow,
                icon: const Icon(Icons.sync),
                label: const Text('Check now'),
              ),
              const HelpTip(HelpTopic.checkNow),
            ],
          ],
        );
      },
    );
  }
}

/// A failed read or check, and the new ideas from the phone with Start on each.
class PhoneIdeasNew extends StatelessWidget {
  const PhoneIdeasNew({super.key, required this.controller, this.indent = 42});

  final PhoneIdeasController controller;

  /// Where the messages start (the page's left margin).
  final double indent;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final fresh = controller.ideas?.newIdeas ?? const <PhoneIdea>[];
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (controller.error case final error?)
              Padding(
                padding: EdgeInsets.fromLTRB(indent, 4, 16, 0),
                child: Text(error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            if (controller.note case final note?)
              Padding(
                padding: EdgeInsets.fromLTRB(indent, 4, 16, 0),
                child: Text(note, key: const Key('ideas-note')),
              ),
            if (fresh.isNotEmpty) ...[
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
                child: Row(children: [
                  Text('New ideas from the phone', style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(width: 4),
                  const HelpTip(HelpTopic.phoneIdeasNew),
                ]),
              ),
              ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 240),
                child: ListView(
                  shrinkWrap: true,
                  children: [
                    for (final idea in fresh)
                      ListTile(
                        key: Key('idea-${idea.ideaId}'),
                        dense: true,
                        // Titles come from voice transcripts: plain text, one line.
                        title: Text(
                          idea.title,
                          key: Key('idea-title-${idea.ideaId}'),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          '${idea.ideaId}'
                          '${idea.receivedAt == null ? '' : '   ·   received ${timeWords(idea.receivedAt!.toIso8601String())}'}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: FilledButton(
                          key: Key('start-idea-${idea.ideaId}'),
                          onPressed: controller.busy ? null : () => controller.startIdea(idea),
                          child: const Text('Start'),
                        ),
                      ),
                  ],
                ),
              ),
              const Divider(),
            ],
          ],
        );
      },
    );
  }
}
