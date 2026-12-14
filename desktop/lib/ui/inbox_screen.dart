// The Inbox (D9): rules proposed from corrections, waiting for a human decision. Approve
// (needs a scope), Edit then approve, or Reject (needs a reason) — ADR-003 section 6.
// Rule text comes from the engine and is shown as plain data.
//
// M26 D3 (docs/milestones/M26.criteria.md, ADR-027 section 3): the search of the Rulebook
// (status proposed) and the rules as ~420 px cards in as many columns as fit.
// M27 I1, C1, C2 (docs/milestones/M27.criteria.md, ADR-028): each proposed rule as a small
// document: the principle as its title, short headed parts (Applies when, Why, From the
// correction), Approve, Edit and Reject at its foot; every card the same height, in the
// "needs you" colour, the legend under the search bar.
// M36 T1 (docs/milestones/M36.criteria.md): the page is To-dos. Two columns side by side:
// To-dos (every outstanding item, as the Dashboard's To do list shows them, each with its
// one-click button) and Requests (the proposed rules as above). Under 1100 px they stack.
// M58 T1-T3 (docs/milestones/M58.criteria.md, Jan: "a glass left pane with the search bar
// inside and then a single list of todos. each request should be covered by one of the
// todos and marked "request" - clicking it would open a dialog window detailing the request
// and the actionable options"): one window as Runs (GlassWindow): the search on the glass
// pane, one list of to-dos on the white sheet, each a pearl row. Each proposed rule is one
// to-do marked "Request" (in the feed's place of its rule item, the others after); a click
// opens [RequestDialog] with the rule's parts and Approve, Edit and Reject.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import '../engine/search_models.dart';
import 'apps_screen.dart' show paneWidthFor;
import 'card_grid.dart' show PanelRule, SearchBarRow;
import 'dashboard_screen.dart' show outstandingVerb, pearlRow;
import 'dates.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'notifications.dart';
import 'outstanding_actions.dart';
import 'ribbon.dart';
import 'rulebook_screen.dart' show searchRules;
import 'rule_dialogs.dart';
import 'runs_screen.dart' show prefixMatches;
import 'words.dart';

/// T2: the tag on a request's to-do.
const requestTag = 'Request';

/// One to-do of the list: an outstanding item, or a proposed rule (a request).
typedef TodoEntry = ({Outstanding? item, Rule? rule});

/// T2: the one list: the feed's items in order, a rule's item replaced by its request when
/// the rule is among [rules]; the requests no item names come after.
List<TodoEntry> todoEntries(List<Outstanding> items, List<Rule> rules) {
  final byId = {for (final r in rules) r.id: r};
  final used = <String>{};
  final out = <TodoEntry>[];
  for (final i in items) {
    final rule = i.kind == 'rule' ? byId[i.ruleId] : null;
    if (rule != null) {
      if (used.add(rule.id)) out.add((item: i, rule: rule));
    } else {
      out.add((item: i, rule: null));
    }
  }
  for (final r in rules) {
    if (!used.contains(r.id)) out.add((item: null, rule: r));
  }
  return out;
}

class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key, required this.client, this.onChanged, this.search, this.feed});

  /// M36 T1: the page's title (the rail's label is To-dos too).
  static const title = 'To-dos';

  /// The heading of one part of a request.
  static const appliesHeading = 'Applies when';
  static const whyHeading = 'Why';
  static const correctionHeading = 'From the correction';

  final EngineClient client;

  /// The engine's rule search, asked with status proposed; null, or an answer of null:
  /// the rules' own text is searched here.
  final RuleSearch? search;

  /// Called after a decision went through (the app refreshes its count).
  final VoidCallback? onChanged;

  /// M36 T1: the outstanding items (the shell's, as the Dashboard has them). Null: the
  /// shell's from [RibbonScope], else the page reads them itself.
  final OutstandingFeed? feed;

  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> {
  List<Rule>? _rules;
  String? _message;
  String _query = '';
  List<String>? _matches; // the rules' ids the search found; null: no search
  String? _searchMode;
  String? _searchNote;
  int _searchNumber = 0;

  OutstandingFeed? _ownFeed;
  bool _opening = false;
  String? _todoMessage;

  OutstandingFeed get _feed =>
      widget.feed ?? RibbonScope.maybeOf(context)?.feed ?? (_ownFeed ??= _readOwnFeed());

  OutstandingFeed _readOwnFeed() {
    final feed = OutstandingFeed(client: widget.client);
    unawaited(feed.refresh());
    return feed;
  }

  @override
  void initState() {
    super.initState();
    _reload();
  }

  @override
  void dispose() {
    _ownFeed?.dispose();
    super.dispose();
  }

  Future<void> _reload() async {
    try {
      final rules = await widget.client.rules(status: 'proposed');
      if (mounted) setState(() => _rules = rules);
    } on Object catch (e) {
      if (mounted) setState(() => _message = e is EngineRefused ? e.message : '$e');
    }
  }

  Future<void> _search(String q) async {
    final number = ++_searchNumber;
    if (q.trim().isEmpty) {
      setState(() {
        _query = '';
        _matches = null;
        _searchMode = null;
        _searchNote = null;
      });
      return;
    }
    // The other to-dos filter at once; the rules when the engine has answered.
    setState(() => _query = q);
    final r = await searchRules(widget.search, q, 'proposed', _rules ?? const []);
    if (!mounted || number != _searchNumber) return;
    setState(() {
      _matches = r.ids;
      _searchMode = r.mode;
      _searchNote = r.note;
    });
  }

  /// A to-do that is not a request: opens its page as the Dashboard does. A rule's item
  /// whose rule is not among the requests says so.
  Future<void> _openItem(Outstanding item) async {
    if (item.kind == 'rule') {
      setState(() => _todoMessage = 'This rule is not among the requests. Reload the list.');
      return;
    }
    setState(() {
      _opening = true;
      _todoMessage = null;
    });
    final scope = RibbonScope.maybeOf(context);
    final message = scope != null
        ? await scope.openItem(context, item)
        : await openOutstanding(context, widget.client, item);
    if (!mounted) return;
    setState(() {
      _opening = false;
      _todoMessage = message;
    });
    unawaited(_feed.refresh());
    unawaited(_reload());
  }

  /// T3: a request's dialog. A decision that went through leaves the list.
  Future<void> _openRequest(Rule r) async {
    setState(() => _todoMessage = null);
    await showDialog<void>(
      context: context,
      builder: (_) => RequestDialog(rule: r, decide: (decision, {reason, fields}) => _decide(r, decision, reason: reason, fields: fields)),
    );
  }

  /// Sends a decision; null when it went through, else the sentence to show.
  Future<String?> _decide(Rule r, String decision, {String? reason, Map<String, Object?>? fields}) async {
    final feed = _feed;
    try {
      await widget.client.decideRule(r.id, decision, reason: reason, fields: fields);
    } on EngineRefused catch (e) {
      return e.message;
    } on Object catch (e) {
      return '$e';
    }
    feed.markRuleDecided(r.id);
    if (mounted) widget.onChanged?.call();
    return null;
  }

  bool _shown(TodoEntry e) {
    if (_query.isEmpty) return true;
    if (e.rule case final r?) {
      final matches = _matches;
      return matches == null
          ? prefixMatches(_query, [r.id, r.principle, r.reason, r.appliesWhen ?? ''].join(' '))
          : matches.contains(r.id);
    }
    final i = e.item!;
    return prefixMatches(_query, [i.title, i.detail, outstandingVerb(i.kind)].join(' '));
  }

  /// While the engine's search answers, the requests found take the places of requests in
  /// the list in its order, best first (M26 D3); the other to-dos keep theirs.
  List<TodoEntry> _ranked(List<TodoEntry> shown) {
    final matches = _matches;
    if (matches == null) return shown;
    final rank = {for (final (i, id) in matches.indexed) id: i};
    final requests = [for (final e in shown) if (e.rule != null) e]
      ..sort((a, b) => (rank[a.rule!.id] ?? 1 << 30).compareTo(rank[b.rule!.id] ?? 1 << 30));
    var next = 0;
    return [for (final e in shown) e.rule == null ? e : requests[next++]];
  }

  /// T2: the small "Request" tag.
  Widget _tag(String ruleId) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      key: Key('request-tag-$ruleId'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: colors.primary.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Text(requestTag,
          style: TextStyle(color: colors.primary, fontSize: 13, fontWeight: FontWeight.w700)),
    );
  }

  Widget _requestRow(TodoEntry e) {
    final r = e.rule!;
    void open() => _openRequest(r);
    return pearlRow(LayoutBuilder(
      builder: (context, box) {
        // Give the title the full tile width when the icon, tag and button would crowd it.
        final compact = box.maxWidth < 320;
        final tag = _tag(r.id);
        final title = Text(r.principle, maxLines: compact ? 3 : 1, overflow: TextOverflow.ellipsis);
        final subtitle = Text(
          ['Scope: ${r.scope ?? 'no scope yet'}', sourceWords(r)].join('   ·   '),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        );
        final decide = GlassButton(
          key: Key(e.item == null ? 'todo-rule-${r.id}' : 'todo-${e.item!.id}'),
          onPressed: open,
          child: Text(outstandingVerb('rule')),
        );
        return ListTile(
          key: Key('rule-${r.id}'),
          contentPadding: compact ? EdgeInsets.zero : null,
          leading: compact ? null : const Icon(Icons.rule),
          title: compact ? title : Row(children: [tag, const SizedBox(width: 10), Expanded(child: title)]),
          subtitle: compact
              ? Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    subtitle,
                    const SizedBox(height: DocumentStyle.paragraph),
                    Wrap(
                      spacing: DocumentStyle.paragraph,
                      runSpacing: DocumentStyle.paragraph,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [tag, decide],
                    ),
                  ],
                )
              : subtitle,
          onTap: open,
          trailing: compact ? null : decide,
        );
      },
    ));
  }

  Widget _itemRow(Outstanding i) => pearlRow(ListTile(
        key: Key('todo-row-${i.id}'),
        leading: Icon(outstandingIcon(i.kind)),
        title: Text(i.title),
        subtitle: i.detail.isEmpty && i.since == null
            ? null
            : Text(
                [if (i.detail.isNotEmpty) i.detail, if (i.since case final since?) shortDate(since)].join('   ·   '),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
              ),
        onTap: _opening ? null : () => _openItem(i),
        trailing: GlassButton(
          key: Key('todo-${i.id}'),
          onPressed: _opening ? null : () => _openItem(i),
          child: Text(outstandingVerb(i.kind)),
        ),
      ));

  /// The sheet's heading: "To-dos", how many, its (i).
  Widget _heading(int? count) {
    final doc = DocumentStyle.of(context);
    final colors = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Row(children: [
        Flexible(child: Text('To-dos', maxLines: 1, style: doc.heading)),
        if (count != null && count > 0) ...[
          const SizedBox(width: 10),
          Container(
            key: const Key('todo-count'),
            padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 2),
            decoration: BoxDecoration(
              color: colors.primary.withValues(alpha: 0.12),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text('$count',
                style: doc.note.copyWith(
                  fontWeight: FontWeight.w700,
                  color: colors.primary,
                  fontFeatures: const [FontFeature.tabularFigures()],
                )),
          ),
        ],
        const SizedBox(width: 4),
        const HelpTip(HelpTopic.todoList),
      ]),
    );
  }

  /// T1: the glass pane: the search with what it found, then how many requests wait.
  Widget _pane(int requests) => SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SearchBarRow(
              onChanged: _search,
              hint: 'Search the to-dos',
              mode: _searchMode,
              note: _searchNote,
            ),
            const PanelRule(),
            Row(children: [
              Expanded(
                child: Text(
                  requests == 0
                      ? 'No requests wait.'
                      : requests == 1
                          ? '1 to-do is a request: a rule your correction suggested.'
                          : '$requests to-dos are requests: rules your corrections suggested.',
                  key: const Key('requests-line'),
                ),
              ),
              const SizedBox(width: 4),
              const HelpTip(HelpTopic.requests),
            ]),
          ],
        ),
      );

  Widget _sheet(OutstandingFeed feed, List<Rule>? rules, double width) {
    final items = feed.items;
    final error = Theme.of(context).colorScheme.error;
    final all = todoEntries(items ?? const [], rules ?? const []);
    final shown = _ranked([for (final e in all) if (_shown(e)) e]);
    final loading = (items == null && feed.error == null) || (rules == null && _message == null);
    return ListView(
      key: const Key('todo-list'),
      padding: EdgeInsets.symmetric(
        horizontal: width < 320 ? DocumentStyle.section / 2 : DocumentStyle.section,
        vertical: DocumentStyle.section,
      ),
      children: [
        _heading(all.length),
        if (loading) const LinearProgressIndicator(),
        if (!loading && all.isEmpty)
          const Text('Nothing to do. When a run needs you (a spec to answer, a result to '
              'approve) or a correction suggests a rule, it shows here and on the bell.',
              key: Key('no-todos')),
        if (all.isNotEmpty && shown.isEmpty) const Text('No to-do matches.', key: Key('no-match')),
        for (final e in shown) e.rule == null ? _itemRow(e.item!) : _requestRow(e),
        if (feed.error case final e?)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text('Could not read the list: $e', style: TextStyle(color: error)),
          ),
        if (_message case final m?)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text('Could not read the requests: $m', key: const Key('message'), style: TextStyle(color: error)),
          ),
        if (_todoMessage case final m?)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(m, key: const Key('todo-message'), style: TextStyle(color: error)),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final feed = _feed;
    return FactoryScaffold(
      title: InboxScreen.title,
      help: HelpTopic.todos,
      onRefresh: () {
        _reload();
        unawaited(_feed.refresh());
        if (_query.isNotEmpty) _search(_query);
      },
      // T1: one window as Runs: the glass pane left, the white sheet right, its top at the
      // title bar's bottom; the side and bottom margins stay.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: LayoutBuilder(
          builder: (context, box) => ListenableBuilder(
            listenable: feed,
            builder: (context, _) {
              final rules = _rules?.where((r) => !feed.isRuleDecided(r.id)).toList();
              final paneWidth = paneWidthFor(box.maxWidth);
              return GlassWindow(
                paneWidth: paneWidth,
                paneKey: const Key('todos-panel'),
                sheetKey: const Key('page-sheet'),
                pane: _pane(rules?.length ?? 0),
                sheet: _sheet(feed, rules, box.maxWidth - paneWidth),
              );
            },
          ),
        ),
      ),
    );
  }
}

/// T3: a request in a [DocumentDialog]: the full principle, its scope and
/// source, the parts a request card showed (Applies when, Why, From the correction, the
/// nearest rules), and Approve (needs a scope), Edit and Reject (needs a reason). A decision
/// that went through closes it; a refusal shows here and it stays.
class RequestDialog extends StatefulWidget {
  const RequestDialog({super.key, required this.rule, required this.decide});

  final Rule rule;

  /// Sends a decision; null when it went through, else the sentence to show.
  final Future<String?> Function(String decision, {String? reason, Map<String, Object?>? fields}) decide;

  @override
  State<RequestDialog> createState() => _RequestDialogState();
}

class _RequestDialogState extends State<RequestDialog> {
  bool _sending = false;
  String? _message;

  Future<void> _send(String decision, {String? reason, Map<String, Object?>? fields}) async {
    final route = ModalRoute.of(context);
    setState(() {
      _sending = true;
      _message = null;
    });
    final message = await widget.decide(decision, reason: reason, fields: fields);
    if (!mounted || route == null || !route.isActive) return;
    if (message == null) {
      if (route.isCurrent) {
        route.navigator?.pop();
      } else {
        route.navigator?.removeRoute(route);
      }
      return;
    }
    setState(() {
      _sending = false;
      _message = message;
    });
  }

  Future<void> _reject() async {
    final reason = await showDialog<String>(
      context: context,
      builder: (_) => const ReasonDialog(
          title: 'Reject this rule', confirmLabel: 'Reject', keyPrefix: 'reject', help: HelpTopic.ruleReject),
    );
    if (reason != null) await _send('reject', reason: reason);
  }

  Future<void> _edit() async {
    final edit = await showDialog<RuleEdit>(context: context, builder: (_) => EditRuleDialog(rule: widget.rule));
    if (edit != null) await _send('edit', reason: edit.reason, fields: edit.fields);
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.rule;
    final doc = DocumentStyle.of(context);
    final examples = r.exampleLines;
    List<Widget> part(String heading, String text) => [DocumentHeading(heading), Text(text)];
    return DocumentDialog(
      key: const Key('request-dialog'),
      title: 'Decide on a rule',
      help: HelpTopic.ruleDecision,
      closeKey: const Key('request-close'),
      actions: [
        OutlinedButton(
          key: Key('reject-${r.id}'),
          onPressed: _sending ? null : _reject,
          child: const Text('Reject'),
        ),
        OutlinedButton(
          key: Key('edit-${r.id}'),
          onPressed: _sending ? null : _edit,
          child: const Text('Edit'),
        ),
        FilledButton(
          key: Key('approve-${r.id}'),
          onPressed: _sending || r.scope == null ? null : () => _send('approve'),
          child: const Text('Approve'),
        ),
      ],
      children: [
        Text(r.principle, style: doc.dialogTitle),
        const SizedBox(height: DocumentStyle.paragraph),
        Text('$requestTag: a rule your correction suggested. It counts only after you approve it.',
            style: doc.note),
        const SizedBox(height: DocumentStyle.paragraph),
        Text('Scope: ${r.scope ?? 'no scope yet'}   ·   ${sourceWords(r)}', style: doc.note),
        ...part(InboxScreen.appliesHeading, r.appliesWhen ?? 'not said'),
        ...part(InboxScreen.whyHeading, r.reason),
        ...part(InboxScreen.correctionHeading, examples.isEmpty ? 'not recorded' : examples.join('\n')),
        const SizedBox(height: DocumentStyle.section),
        Text(
          r.nearest.isEmpty
              ? 'Nearest rules: none'
              : 'Nearest rules: ${[for (final n in r.nearest) '${n.id} (${n.status}): ${n.principle}'].join('; ')}',
          key: Key('nearest-${r.id}'),
        ),
        if (r.scope == null)
          Padding(
            padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
            child: Text('Give it a scope with Edit before you approve it.', style: doc.note),
          ),
        if (_message case final m?)
          Padding(
            padding: const EdgeInsets.only(top: DocumentStyle.paragraph),
            child: Text(m, key: const Key('message'), style: TextStyle(color: doc.colors.error)),
          ),
      ],
    );
  }
}
