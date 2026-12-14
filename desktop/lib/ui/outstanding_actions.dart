// M23 (docs/milestones/M23.criteria.md S3, S4, S6; ADR-026 section 1): an outstanding item
// opens its page in one click, the same way from the dashboard, the bell, the Apps list and
// (Task 4) the app page. The one mapping from an item's kind to its page is
// [openOutstanding].
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'inbox_screen.dart';
import 'mark_done.dart';
import 'pitch_view.dart';
import 'routes.dart';
import 'run_view.dart';
import 'setup_checklist.dart';

/// An icon per kind of item.
IconData outstandingIcon(String kind) => switch (kind) {
  'spec' => Icons.description_outlined,
  'result' => Icons.fact_check_outlined,
  'resume' => Icons.play_arrow,
  'request' => Icons.phone_android,
  'rule' => Icons.rule,
  'pitch' => Icons.slideshow_outlined,
  'setup' => Icons.checklist,
  'mark_done' => Icons.task_alt,
  _ => Icons.circle_outlined,
};

/// Opens [item]'s page:
/// - `spec`, `result`: the approval page itself (the run's view is read first; a run no
///   longer waiting there opens the run instead);
/// - `resume`: resumes the run, then opens it;
/// - `request`: starts the request, then opens the new run;
/// - `rule`: the Inbox, where the rule is decided;
/// - `pitch`: the app's pitch viewer;
/// - `mark_done`: the question "Mark the idea done in the ideas repo" (M56, ADR-033);
/// - `setup`: M63 T1: Settings, whose glass pane holds the checklist ([onOpenSetup]); without
///   one, the checklist's own page ([onOpenModelSettings] for its model server link; without
///   that, the link closes the checklist).
///
/// Returns a sentence to show in place when the engine refused or could not be reached,
/// else null. Completes when the opened page closes.
Future<String?> openOutstanding(
  BuildContext context,
  EngineClient client,
  Outstanding item, {
  VoidCallback? onOpenModelSettings,
  VoidCallback? onOpenSetup,
}) async {
  final navigator = Navigator.of(context);
  Future<void> open(Widget page) => navigator.push(instantRoute<void>((_) => page));
  Future<void> openRun(String runId) => open(RunViewScreen(client: client, runId: runId));
  try {
    switch (item.kind) {
      case 'spec' || 'result':
        final runId = item.runId;
        if (runId == null) return _missing;
        final view = await client.run(runId);
        await open(approvalScreen(client, view) ?? RunViewScreen(client: client, runId: runId));
      case 'resume':
        final runId = item.runId;
        if (runId == null) return _missing;
        await client.resume(runId);
        await openRun(runId);
      case 'request':
        final appId = item.appId, requestId = item.requestId;
        if (appId == null || requestId == null) return _missing;
        await openRun(await client.startRequest(appId, requestId));
      case 'rule':
        await open(InboxScreen(client: client));
      case 'pitch':
        final appId = item.appId;
        if (appId == null) return _missing;
        await open(PitchScreen(client: client, appId: appId, appTitle: item.detail));
      case 'mark_done':
        final runId = item.runId;
        if (runId == null) return _missing;
        return await showMarkDoneDialog(context, client, runId, detail: item.detail);
      case 'setup' when onOpenSetup != null:
        onOpenSetup();
      case 'setup':
        await navigator.push(instantRoute<void>((context) => SetupChecklistScreen(
          client: client,
          onOpenModelSettings: () {
            Navigator.of(context).pop();
            onOpenModelSettings?.call();
          },
          onContinue: () => Navigator.of(context).pop(),
        )));
      default:
        return 'This App Factory does not know how to open "${item.title}". Update it.';
    }
    return null;
  } on EngineRefused catch (e) {
    return e.message;
  } on Object catch (e) {
    return '$e';
  }
}

const _missing = 'The engine sent this item without the run or app it points to. Reload.';

/// One item as a button: its icon, title and detail. [onPressed] null: disabled.
class OutstandingButton extends StatelessWidget {
  const OutstandingButton({
    super.key,
    required this.item,
    required this.onPressed,
    this.showDetail = true,
    this.dense = false,
  });

  final Outstanding item;
  final VoidCallback? onPressed;

  /// The Apps list leaves the app's name out: the row already says it.
  final bool showDetail;

  /// M26 P3: less padding, for the buttons on an app card's line.
  final bool dense;

  @override
  Widget build(BuildContext context) => FilledButton.tonalIcon(
    onPressed: onPressed,
    style: dense
        ? FilledButton.styleFrom(
            visualDensity: VisualDensity.compact,
            padding: const EdgeInsets.symmetric(horizontal: 12),
          )
        : null,
    icon: Icon(outstandingIcon(item.kind), size: 18),
    label: Text(showDetail ? item.label : item.title, maxLines: 1, overflow: TextOverflow.ellipsis),
  );
}
