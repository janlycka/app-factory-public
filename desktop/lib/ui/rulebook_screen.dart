// The Rulebook (D10): every rule, filtered by scope and by status; a rule's detail with
// its status history; Retire (with a reason) on an approved rule. Rule text comes from
// the engine and is shown as plain data. Each rule shows its card (ADR-018 section 2.3):
// where it came from and in how many apps it was applied or overridden.
//
// M26 D2 (docs/milestones/M26.criteria.md, ADR-027 sections 3 and 4): a search bar against
// `GET /search/rules` (the status of the current filter), the rules as ~420 px cards in
// columns, the filters in the ribbon, and a rule opening in a dialog that holds the same
// [RuleDetailView] as the rule's page.
// M27 C1, C2 (docs/milestones/M27.criteria.md, ADR-028): cards of one height (every slot
// at most its lines, ellipsized), each in its rule's colour (ruleColor), the legend under
// the search bar.
// M33 (Jan, 12 December; docs/milestones/M33.criteria.md): the rules under one heading per
// scope.
// M37 B1, B3 (docs/milestones/M37.criteria.md): the rules straight on the navy page, each
// card tinted glass in its rule's colour with three lines (rule_cards.dart); a New rule
// button at the bottom left opens the form (new_rule_dialog.dart), and the rule it saves
// waits in To-dos under Requests.
// M52 R1, R2 (Jan, 13 December; docs/milestones/M52.criteria.md): Runs' window (M48): a
// glass pane (the search, the scope and status filters, New rule) and a white sheet with
// the rules as a sortable table; Status and Scope are two of its columns.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import '../engine/search_models.dart';
import 'apps_screen.dart' show paneWidthFor;
import 'card_grid.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'new_rule_dialog.dart';
import 'ribbon.dart';
import 'sortable_table.dart';
import 'rule_dialogs.dart';
import 'status_colors.dart';
import 'words.dart';

/// The scope filter's value for "no scope yet".
const _noScope = '';

/// A rule card's width in the Rulebook and the Inbox (D2, D3).
const ruleCardWidth = 420.0;

/// D2, D3: the rules matching [q] (of [status]), best first: the engine's answer, or,
/// without a search route or when it fails, the rules whose own text holds every word.
Future<({List<String> ids, String? mode, String? note})> searchRules(
    RuleSearch? search, String q, String? status, List<Rule> rules) async {
  List<String> local() => localMatches(
      q,
      [for (final r in rules) if (status == null || r.status == status) r],
      (r) => r.id,
      (r) => [r.id, r.principle, r.reason, r.appliesWhen ?? ''].join(' '));
  try {
    final result = await search?.call(q, status: status);
    if (result == null) return (ids: local(), mode: null, note: null);
    return (ids: result.ids, mode: result.mode, note: null);
  } on Object catch (e) {
    return (ids: local(), mode: null, note: searchFailedWords(e is EngineRefused ? e.message : e, 'the rules whose text matches'));
  }
}

class RulebookScreen extends StatefulWidget {
  const RulebookScreen({super.key, required this.client, this.onChanged, this.search});

  final EngineClient client;

  /// Called after a decision went through.
  final VoidCallback? onChanged;

  /// The engine's rule search (`GET /search/rules`); null, or an answer of null: the
  /// rules' own text is searched here.
  final RuleSearch? search;

  @override
  State<RulebookScreen> createState() => _RulebookScreenState();
}

class _RulebookScreenState extends State<RulebookScreen> {
  List<Rule>? _rules;
  String? _error;
  String? _scope; // null: every scope; _noScope: no scope yet
  String? _status; // null: every status
  String _query = '';
  List<String>? _matches; // null: no search
  String? _searchMode;
  String? _searchNote;
  int _searchNumber = 0;
  String? _saved; // B3: the line after a rule was saved

  @override
  void initState() {
    super.initState();
    _reload();
  }

  /// D2: the engine's matches (of the status filter's status), best first.
  Future<void> _search(String q) async {
    final number = ++_searchNumber;
    if (q.isEmpty) {
      setState(() {
        _query = '';
        _matches = null;
        _searchMode = null;
        _searchNote = null;
      });
      return;
    }
    final r = await searchRules(widget.search, q, _status, _rules ?? const []);
    if (!mounted || number != _searchNumber) return;
    setState(() {
      _query = q;
      _matches = r.ids;
      _searchMode = r.mode;
      _searchNote = r.note;
    });
  }

  void _setStatus(String? status) {
    setState(() => _status = status);
    if (_query.isNotEmpty) _search(_query);
  }

  Future<void> _reload() async {
    try {
      final rules = await widget.client.rules();
      if (mounted) {
        setState(() {
          _rules = rules;
          _error = null;
        });
      }
    } on Object catch (e) {
      if (mounted) setState(() => _error = e is EngineRefused ? e.message : '$e');
    }
  }

  bool _keep(Rule r) =>
      (_status == null || r.status == _status) &&
      (_scope == null || (r.scope ?? _noScope) == _scope);

  Future<void> _open(Rule r) async {
    await showRuleDialog(context, widget.client, r.id, onChanged: widget.onChanged);
    await _reload();
  }

  /// B3: the New rule form; a saved rule is said in place beside the button.
  Future<void> _newRule() async {
    setState(() => _saved = null);
    final rule = await showNewRuleDialog(context, widget.client);
    if (rule == null || !mounted) return;
    setState(() => _saved = 'Saved as ${rule.id}, proposed. It waits in To-dos under Requests.');
    widget.onChanged?.call();
    await _reload();
    if (_query.isNotEmpty) await _search(_query);
  }

  /// B3, M52 R1: the button in the glass pane, the saved line under it.
  Widget _newRuleButton() => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          FilledButton.icon(
            key: const Key('new-rule'),
            onPressed: _newRule,
            icon: const Icon(Icons.add),
            label: const Text('New rule'),
          ),
          if (_saved != null) ...[
            const SizedBox(height: 12),
            Text(_saved!, key: const Key('new-rule-saved')),
          ],
        ],
      );

  /// M52 R1: the filters, one under the other in the glass pane, each (i) right of its
  /// dropdown.
  Widget _filters() {
    Widget line(String label, Widget dropdown, HelpTopic help) => Row(
          children: [
            SizedBox(width: 64, child: Text(label)),
            // At most 180 px; narrower in a narrow pane (the dropdowns are isExpanded).
            Flexible(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 180), child: dropdown)),
            HelpTip(help),
          ],
        );
    return Column(
      key: const Key('rule-filters'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        line(
          'Scope:',
          DropdownButton<String?>(
            key: const Key('filter-scope'),
            value: _scope,
            isDense: true,
            isExpanded: true,
            underline: const SizedBox(),
            items: [
              const DropdownMenuItem(value: null, child: Text('every scope')),
              for (final s in allScopes) DropdownMenuItem(value: s, child: Text(s)),
              const DropdownMenuItem(value: _noScope, child: Text('no scope yet')),
            ],
            onChanged: (v) => setState(() => _scope = v),
          ),
          HelpTopic.rulebookScope,
        ),
        const SizedBox(height: 12),
        line(
          'Status:',
          DropdownButton<String?>(
            key: const Key('filter-status'),
            value: _status,
            isDense: true,
            isExpanded: true,
            underline: const SizedBox(),
            items: [
              const DropdownMenuItem(value: null, child: Text('every status')),
              for (final s in ruleStatuses) DropdownMenuItem(value: s, child: Text(s)),
            ],
            onChanged: _setStatus,
          ),
          HelpTopic.rulebookStatus,
        ),
      ],
    );
  }

  /// R2: the column the table is ordered by, and whether ascending. At first: Scope, in
  /// the scopes' order (as M33's headings had them).
  RuleColumn _sortBy = RuleColumn.scope;
  bool _ascending = true;

  /// R2: a heading's click orders by its column; a second click reverses the order.
  void _sort(RuleColumn c) => setState(() {
        if (_sortBy == c) {
          _ascending = !_ascending;
        } else {
          _sortBy = c;
          _ascending = c.ascendingFirst;
        }
      });

  /// M52 R1: the glass pane: the search, the colours (as Runs' pane), the filters, New rule.
  Widget _panel(List<Rule> shown) => SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SearchBarRow(onChanged: _search, hint: 'Search the rules', mode: _searchMode, note: _searchNote),
            if (shown.isNotEmpty) ...[
              const PanelRule(),
              VerticalLegend(used: {for (final r in shown) ruleColor(r.status).name}),
            ],
            const PanelRule(),
            _filters(),
            const PanelRule(),
            _newRuleButton(),
          ],
        ),
      );

  /// M52 R2: the white sheet: the error, then the table.
  Widget _sheet(BuildContext context, List<Rule> shown) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(_error!, key: const Key('error'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          Expanded(
            child: _rules == null
                ? (_error == null ? const Center(child: CircularProgressIndicator()) : const SizedBox())
                : RulesTable(
                    key: const Key('rules-table'),
                    rules: sortRules(shown, _sortBy, ascending: _ascending),
                    sortBy: _sortBy,
                    ascending: _ascending,
                    onSort: _sort,
                    onOpen: _open,
                  ),
          ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final rules = _rules ?? const <Rule>[];
    final matches = _matches;
    final byId = {for (final r in rules) r.id: r};
    final ordered = matches == null ? rules : [for (final id in matches) ?byId[id]];
    final shown = [for (final r in ordered) if (_keep(r)) r];
    return FactoryScaffold(
      title: 'Rulebook',
      help: HelpTopic.rulebook,
      onRefresh: () {
        _reload();
        if (_query.isNotEmpty) _search(_query);
      },
      // M52 R1 (Jan, as Runs' M48 W1, W2): one window right under the title bar, the glass
      // pane left, the white sheet right; the side and bottom margins stay.
      body: Padding(
        padding: const EdgeInsets.fromLTRB(PageSheet.margin, 0, PageSheet.margin, PageSheet.margin),
        child: LayoutBuilder(
          builder: (context, box) => GlassWindow(
            paneWidth: paneWidthFor(box.maxWidth),
            paneKey: const Key('rules-panel'),
            sheetKey: const Key('page-sheet'),
            pane: _panel(shown),
            sheet: Builder(builder: (context) => _sheet(context, shown)),
          ),
        ),
      ),
    );
  }
}

/// M52 R2: the Rulebook table's columns, left to right.
enum RuleColumn {
  rule('Rule', 6, true),
  status('Status', 2, true),
  scope('Scope', 2, true),
  group('Group', 2, true),
  source('Source', 3, true),
  checkedFrom('Checked from', 3, true),
  uses('Uses', 2, false);

  const RuleColumn(this.heading, this.flex, this.ascendingFirst);

  final String heading;
  final int flex;

  /// The order a first click gives: words A to Z, the uses most first.
  final bool ascendingFirst;
}

/// A rule's scope's place: [allScopes]' order, then a scope the app does not know, then
/// "no scope yet" (as M33's headings).
int _scopeRank(String? scope) {
  if (scope == null) return allScopes.length + 1;
  final i = allScopes.indexOf(scope);
  return i < 0 ? allScopes.length : i;
}

/// R2 Uses: the apps a rule was applied in (its card, ADR-018 section 2.3); "–" without one.
String ruleUsesWords(Rule r) {
  final n = r.card?.appliedApps;
  if (n == null) return '–';
  return n == 1 ? '1 app' : '$n apps';
}

/// M52 R2: [rules] ordered by [by]; ties keep the order they came in (the search's best
/// first, else the rulebook's).
List<Rule> sortRules(List<Rule> rules, RuleColumn by, {required bool ascending}) {
  int text(String a, String b) => a.toLowerCase().compareTo(b.toLowerCase());
  int scope(Rule a, Rule b) {
    final c = _scopeRank(a.scope).compareTo(_scopeRank(b.scope));
    return c != 0 ? c : text(a.scope ?? '', b.scope ?? '');
  }

  int compare(Rule a, Rule b) => switch (by) {
        RuleColumn.rule => text(a.principle, b.principle),
        RuleColumn.status => text(a.status, b.status),
        RuleColumn.scope => scope(a, b),
        RuleColumn.group => text(groupWords(a.group), groupWords(b.group)),
        RuleColumn.source => text(sourceWords(a), sourceWords(b)),
        RuleColumn.checkedFrom => text(checkableWords(a.checkableFrom), checkableWords(b.checkableFrom)),
        RuleColumn.uses => (a.card?.appliedApps ?? -1).compareTo(b.card?.appliedApps ?? -1),
      };
  final indexed = [...rules.indexed];
  indexed.sort((x, y) {
    final c = compare(x.$2, y.$2);
    if (c != 0) return ascending ? c : -c;
    return x.$1.compareTo(y.$1);
  });
  return [for (final (_, r) in indexed) r];
}

/// M52 R2: the rules as a table on the white sheet (Runs' table, sortable_table.dart): one
/// row per rule; a heading orders by its column (an arrow shows the order); a row opens
/// the rule.
class RulesTable extends StatelessWidget {
  const RulesTable({
    super.key,
    required this.rules,
    required this.sortBy,
    required this.ascending,
    required this.onSort,
    required this.onOpen,
  });

  final List<Rule> rules;
  final RuleColumn sortBy;
  final bool ascending;
  final ValueChanged<RuleColumn> onSort;
  final ValueChanged<Rule> onOpen;

  @override
  Widget build(BuildContext context) {
    const plain = SortableTable.plain;
    final theme = Theme.of(context);
    final soft = theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant);
    Widget padded(Widget child) => Padding(padding: const EdgeInsets.only(right: 12), child: child);
    return SortableTable<Rule>(
      keyPrefix: 'rules',
      columns: [for (final c in RuleColumn.values) (name: c.name, heading: c.heading, flex: c.flex)],
      sortBy: sortBy.index,
      ascending: ascending,
      onSort: (i) => onSort(RuleColumn.values[i]),
      rows: rules,
      rowKey: (r) => Key('rule-${r.id}'),
      onOpen: onOpen,
      emptyText: 'No rules match.',
      minWidth: 960,
      cells: (r) => [
        // One line: the principle, its id after it.
        padded(Row(children: [
          // The id whole, the principle cut (the table's minWidth leaves the id room).
          Flexible(child: plain(r.principle, key: Key('rule-principle-${r.id}'))),
          plain('   ·   ${r.id}', key: Key('rule-id-${r.id}'), style: soft),
        ])),
        padded(Row(children: [
          StateDot.of(ruleColor(r.status).stripe, key: Key('rule-dot-${r.id}')),
          const SizedBox(width: 8),
          Flexible(child: plain(r.status, key: Key('rule-status-${r.id}'))),
        ])),
        padded(plain(r.scope ?? 'no scope yet', key: Key('rule-scope-${r.id}'))),
        padded(plain(groupWords(r.group), key: Key('rule-group-${r.id}'))),
        padded(plain(sourceWords(r), key: Key('rule-source-${r.id}'))),
        padded(plain(checkableWords(r.checkableFrom), key: Key('rule-checked-${r.id}'))),
        plain(ruleUsesWords(r), key: Key('rule-uses-${r.id}')),
      ],
    );
  }
}

/// One rule with every field and its status history (`GET /rules/{id}`), as a page.
class RuleDetailScreen extends StatefulWidget {
  const RuleDetailScreen({super.key, required this.client, required this.ruleId, this.onChanged});

  final EngineClient client;
  final String ruleId;
  final VoidCallback? onChanged;

  @override
  State<RuleDetailScreen> createState() => _RuleDetailScreenState();
}

class _RuleDetailScreenState extends State<RuleDetailScreen> {
  final _view = GlobalKey<RuleDetailViewState>();

  @override
  Widget build(BuildContext context) {
    return FactoryScaffold(
      title: 'Rule ${widget.ruleId}',
      onRefresh: () => _view.currentState?.reload(),
      body: RuleDetailView(key: _view, client: widget.client, ruleId: widget.ruleId, onChanged: widget.onChanged),
    );
  }
}
