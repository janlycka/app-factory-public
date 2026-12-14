// M23 S4 (docs/milestones/M23.criteria.md, ADR-026 sections 1 and 2): what is outstanding,
// kept fresh for the whole shell ([OutstandingFeed]: on the engine's events and every
// 15 s), the bell with its count and panel ([NotificationBell]), and system notifications
// through `notify-send` ([SystemNotifier]) for items new in this session.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'help.dart';
import 'outstanding_actions.dart';

/// How often the list is read without an event.
const outstandingPollEvery = Duration(seconds: 15);

/// More new items than this at once give one notification that counts them.
const notifyEachUpTo = 3;

typedef ProcessRunner = Future<ProcessResult> Function(String executable, List<String> arguments);

/// Desktop notifications through `notify-send` (no package, ADR-026 section 2). Whether it
/// is installed is asked once (`which notify-send`); a failure to show one is ignored.
class SystemNotifier {
  SystemNotifier({ProcessRunner? run}) : _run = run ?? ((exe, args) => Process.run(exe, args));

  final ProcessRunner _run;
  Future<bool>? _available;

  Future<bool> get available => _available ??= () async {
    try {
      return (await _run('which', ['notify-send'])).exitCode == 0;
    } on Object {
      return false;
    }
  }();

  Future<void> show(String title, String detail) async {
    if (!await available) return;
    try {
      await _run('notify-send', ['-a', 'App Factory', title, detail]);
    } on Object {
      // A notification that cannot be shown changes nothing: the bell still counts it.
    }
  }

  /// One notification per item, or one that counts them when there are many.
  Future<void> showItems(List<Outstanding> items) async {
    if (items.isEmpty) return;
    if (items.length > notifyEachUpTo) {
      await show('${items.length} things to do', 'Open App Factory to see them.');
      return;
    }
    for (final i in items) {
      await show(i.title, i.detail);
    }
  }
}

/// The outstanding items for the whole shell: read at start, on every engine event (at
/// most once a second) and every [outstandingPollEvery]. Items whose id was not seen
/// before in this session go to [notifier] when [notify] says so, once each.
class OutstandingFeed extends ChangeNotifier {
  OutstandingFeed({required this.client, this.notifier, bool Function()? notify})
    : _notify = notify ?? (() => true);

  final EngineClient client;
  final SystemNotifier? notifier;
  final bool Function() _notify;

  List<Outstanding>? _items;
  String? _error;
  final Set<String> _seen = {};
  final Set<String> _decidedRules = {};
  int _load = 0;
  bool _disposed = false;
  Timer? _poll;
  Timer? _soon;
  StreamSubscription<EngineEvent>? _sub;

  /// Null before the first answer.
  List<Outstanding>? get items => _items;

  /// Why the last read failed; null after one that worked. The last list is kept.
  String? get error => _error;

  int get count => _items?.length ?? 0;

  bool isRuleDecided(String? ruleId) => _decidedRules.contains(ruleId);

  /// A confirmed decision supersedes any copy of the rule in the cached feed.
  void markRuleDecided(String ruleId) {
    if (_disposed || !_decidedRules.add(ruleId)) return;
    if (_items case final items?) _items = _withoutDecidedRules(items);
    notifyListeners();
    unawaited(refresh());
  }

  List<Outstanding> _withoutDecidedRules(List<Outstanding> items) => [
    for (final item in items)
      if (item.kind != 'rule' || !isRuleDecided(item.ruleId)) item,
  ];

  void start() {
    refresh();
    _poll = Timer.periodic(outstandingPollEvery, (_) => refresh());
    _sub = client.events().listen(
      (_) => _soon ??= Timer(const Duration(seconds: 1), () {
        _soon = null;
        refresh();
      }),
      onError: (Object _) {}, // the screens show connection errors
    );
  }

  /// Reads the list now. A read that finishes after a later one started is dropped.
  Future<void> refresh() async {
    final load = ++_load;
    try {
      final response = await client.outstanding();
      if (_disposed || load != _load) return;
      final items = _withoutDecidedRules(response);
      final fresh = [for (final i in items) if (_seen.add(i.id)) i];
      _items = items;
      _error = null;
      notifyListeners();
      if (fresh.isNotEmpty && _notify()) unawaited(notifier?.showItems(fresh));
    } on Object catch (e) {
      if (_disposed || load != _load) return;
      _error = e is EngineRefused ? e.message : '$e';
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _poll?.cancel();
    _soon?.cancel();
    _sub?.cancel();
    super.dispose();
  }
}

/// The bell with the count; a tap opens or closes [panel] below it.
class NotificationBell extends StatelessWidget {
  const NotificationBell({super.key, required this.feed, required this.onPressed});

  final OutstandingFeed feed;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: feed,
    builder: (context, _) {
      final n = feed.count;
      return IconButton(
        key: const Key('bell'),
        tooltip: n == 0 ? 'Nothing to do' : (n == 1 ? '1 thing to do' : '$n things to do'),
        onPressed: onPressed,
        icon: Badge(
          key: const Key('bell-count'),
          isLabelVisible: n > 0,
          label: Text('$n'),
          child: Icon(n > 0 ? Icons.notifications_active_outlined : Icons.notifications_none),
        ),
      );
    },
  );
}

/// The bell's panel: every item, one click each, and the last read's error.
class NotificationPanel extends StatelessWidget {
  const NotificationPanel({
    super.key,
    required this.feed,
    required this.onOpen,
    this.message,
  });

  final OutstandingFeed feed;
  final ValueChanged<Outstanding> onOpen;

  /// The last opening's refusal, shown in place.
  final String? message;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListenableBuilder(
      listenable: feed,
      builder: (context, _) {
        final items = feed.items;
        return Material(
          key: const Key('bell-panel'),
          elevation: 6,
          borderRadius: BorderRadius.circular(8),
          color: theme.colorScheme.surfaceContainerLowest,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440, maxHeight: 520),
            child: ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.symmetric(vertical: 8),
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
                  child: Row(
                    children: [
                      Text('To do', style: theme.textTheme.titleMedium),
                      const SizedBox(width: 4),
                      const HelpTip(HelpTopic.bell),
                    ],
                  ),
                ),
                if (feed.error case final error?)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
                    child: Text('Could not read the list: $error',
                        key: const Key('bell-error'),
                        style: TextStyle(color: theme.colorScheme.error)),
                  ),
                if (message case final m?)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
                    child: Text(m,
                        key: const Key('bell-message'),
                        style: TextStyle(color: theme.colorScheme.error)),
                  ),
                if (items == null && feed.error == null)
                  const Padding(padding: EdgeInsets.all(16), child: LinearProgressIndicator()),
                if (items != null && items.isEmpty)
                  const Padding(
                    padding: EdgeInsets.fromLTRB(16, 0, 16, 12),
                    child: Text('Nothing to do. New approvals and stopped runs show here.'),
                  ),
                for (final i in items ?? const <Outstanding>[])
                  ListTile(
                    key: Key('bell-item-${i.id}'),
                    leading: Icon(outstandingIcon(i.kind)),
                    title: Text(i.title),
                    subtitle: i.detail.isEmpty
                        ? null
                        : Text(i.detail, maxLines: 2, overflow: TextOverflow.ellipsis),
                    onTap: () => onOpen(i),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
