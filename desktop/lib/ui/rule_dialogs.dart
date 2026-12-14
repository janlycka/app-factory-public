// Dialogs for rule decisions (ADR-003 section 6): a reason (Reject, Retire) and the edit
// form (the fields an edit may set, then approve). M27 S3: each is a [DocumentDialog], and
// the rule dialog (a rule with everything its page offers) is here too, as tall as the rule.
// M32 (Jan, 12 December; docs/milestones/M32.criteria.md): its counts and fields as tables,
// its nearest rules as chips in their status's colours that open their rule.
// M37 B2 (docs/milestones/M37.criteria.md): in the dialog a chip opens its rule in the same
// dialog, with a back arrow to the rule before ([RuleDialog]).
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import '../engine/details_models.dart';
import '../engine/engine_client.dart';
import 'card_words.dart';
import 'dates.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'help.dart';
import 'status_colors.dart';
import 'words.dart';

/// Asks for a reason; returns it trimmed, or null on Cancel. The confirm button stays
/// disabled while the reason is blank.
class ReasonDialog extends StatefulWidget {
  const ReasonDialog({super.key, required this.title, required this.confirmLabel, required this.keyPrefix, this.help});

  final String title;
  final String confirmLabel;

  /// "reject" gives the keys `reject-reason` and `reject-confirm`.
  final String keyPrefix;

  /// M23 H3: an (i) after the title with this topic's help.
  final HelpTopic? help;

  @override
  State<ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<ReasonDialog> {
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ok = _reason.text.trim().isNotEmpty;
    return DocumentDialog(
      title: widget.title,
      help: widget.help,
      width: 560,
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: Key('${widget.keyPrefix}-confirm'),
          onPressed: ok ? () => Navigator.of(context).pop(_reason.text.trim()) : null,
          child: Text(widget.confirmLabel),
        ),
      ],
      children: [
        TextField(
          key: Key('${widget.keyPrefix}-reason'),
          controller: _reason,
          autofocus: true,
          maxLines: 3,
          minLines: 1,
          decoration: const InputDecoration(labelText: 'Why (needed)'),
          onChanged: (_) => setState(() {}),
        ),
      ],
    );
  }
}

/// Control characters (newline, tab, ...) that the engine refuses in one-line rule fields
/// (rulebook.py `_CONTROL`). Each run becomes one space.
final _controlRun = RegExp(r'[\x00-\x1f\x7f]+');

String oneLine(String text) => text.replaceAll(_controlRun, ' ');

/// Turns typed or pasted newlines, tabs and other control characters into spaces.
class OneLineFormatter extends TextInputFormatter {
  const OneLineFormatter();

  @override
  TextEditingValue formatEditUpdate(TextEditingValue oldValue, TextEditingValue newValue) {
    if (!_controlRun.hasMatch(newValue.text)) return newValue;
    final end = newValue.selection.end.clamp(0, newValue.text.length);
    final caret = oneLine(newValue.text.substring(0, end)).length;
    return TextEditingValue(
      text: oneLine(newValue.text),
      selection: TextSelection.collapsed(offset: caret),
    );
  }
}

/// What the edit form returns: the changed fields and the reason.
class RuleEdit {
  const RuleEdit(this.fields, this.reason);
  final Map<String, Object?> fields;
  final String reason;
}

/// Edit a proposed rule, then approve it. Only changed fields are sent; an emptied text
/// field is sent as null. `reason` (the user's words) cannot be edited; the reason asked
/// for here is the reason for the edit.
class EditRuleDialog extends StatefulWidget {
  const EditRuleDialog({super.key, required this.rule});
  final Rule rule;

  @override
  State<EditRuleDialog> createState() => _EditRuleDialogState();
}

class _EditRuleDialogState extends State<EditRuleDialog> {
  late final Map<String, String> _initial = {
    'principle': widget.rule.principle,
    'applies_when': widget.rule.appliesWhen ?? '',
    'check': widget.rule.check ?? '',
    'counter_example': widget.rule.counterExample ?? '',
    'priority_note': widget.rule.priorityNote ?? '',
    'example': widget.rule.exampleLines.join('\n'),
  };
  late final Map<String, TextEditingController> _text = {
    for (final e in _initial.entries) e.key: TextEditingController(text: e.value),
  };
  final _reason = TextEditingController();
  late String? _scope = widget.rule.scope;
  late String _checkableFrom = widget.rule.checkableFrom;

  static const _labels = {
    'principle': 'Principle',
    'applies_when': 'Applies when',
    'example': 'Example',
    'counter_example': 'Counter-example',
    'check': 'Pattern that marks a violation in the code',
    'priority_note': 'Priority note',
  };

  /// The engine keeps every other text field on one line.
  static const _multiLine = {'example'};

  static String _key(String field) => 'edit-${field.replaceAll('_', '-')}';

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    _reason.dispose();
    super.dispose();
  }

  Map<String, Object?> _changedFields() {
    final out = <String, Object?>{};
    for (final e in _text.entries) {
      final raw = _multiLine.contains(e.key) ? e.value.text : oneLine(e.value.text);
      final now = raw.trim();
      if (now == _initial[e.key]!.trim()) continue;
      out[e.key] = now.isEmpty ? null : now;
    }
    if (_scope != widget.rule.scope) out['scope'] = _scope;
    if (_checkableFrom != widget.rule.checkableFrom) out['checkable_from'] = _checkableFrom;
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final ok = _text['principle']!.text.trim().isNotEmpty && _scope != null && _reason.text.trim().isNotEmpty;
    Widget field(String name, {int maxLines = 1}) => TextField(
      key: Key(_key(name)),
      controller: _text[name],
      // One-line fields may wrap on screen, but Enter does not add a newline.
      maxLines: maxLines,
      minLines: 1,
      keyboardType: _multiLine.contains(name) ? TextInputType.multiline : TextInputType.text,
      textInputAction: _multiLine.contains(name) ? TextInputAction.newline : TextInputAction.done,
      inputFormatters: _multiLine.contains(name) ? null : const [OneLineFormatter()],
      decoration: InputDecoration(labelText: _labels[name]),
      onChanged: (_) => setState(() {}),
    );
    return DocumentDialog(
      title: 'Edit the rule, then approve it',
      help: HelpTopic.ruleEdit,
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          key: const Key('edit-confirm'),
          onPressed: ok ? () => Navigator.of(context).pop(RuleEdit(_changedFields(), _reason.text.trim())) : null,
          child: const Text('Save and approve'),
        ),
      ],
      children: [
        field('principle', maxLines: 3),
        field('applies_when', maxLines: 2),
        _withHelp(
          HelpTopic.ruleScope,
          DropdownButtonFormField<String>(
            key: const Key('edit-scope'),
            initialValue: _scope,
            decoration: const InputDecoration(labelText: 'Scope (needed to approve)'),
            items: [for (final s in allScopes) DropdownMenuItem(value: s, child: Text(s))],
            onChanged: (v) => setState(() => _scope = v),
          ),
        ),
        _withHelp(
          HelpTopic.ruleCheckedFrom,
          DropdownButtonFormField<String>(
            key: const Key('edit-checkable-from'),
            initialValue: _checkableFrom,
            decoration: const InputDecoration(labelText: 'Checked from'),
            items: [for (final v in checkableFromValues) DropdownMenuItem(value: v, child: Text(checkableWords(v)))],
            onChanged: (v) => setState(() => _checkableFrom = v ?? _checkableFrom),
          ),
        ),
        field('example', maxLines: 3),
        field('counter_example', maxLines: 2),
        field('check'),
        field('priority_note'),
        TextField(
          key: const Key('edit-reason'),
          controller: _reason,
          maxLines: 2,
          minLines: 1,
          decoration: const InputDecoration(labelText: 'Why you changed it (needed)'),
          onChanged: (_) => setState(() {}),
        ),
      ],
    );
  }
}

/// A field with its (i) after it (M23 H3).
Widget _withHelp(HelpTopic topic, Widget field) => Row(
  crossAxisAlignment: CrossAxisAlignment.end,
  children: [
    Expanded(child: field),
    const SizedBox(width: 4),
    HelpTip(topic),
  ],
);

/// Opens rule [ruleId] in a [DocumentDialog] with everything its page offers (M26 D2), as
/// tall as the rule (M27 S3). Completes when the dialog closes. M37 B2: a nearest rule's
/// chip shows that rule in this same dialog, with a back arrow to the rule before; closing
/// closes the one dialog.
Future<void> showRuleDialog(BuildContext context, EngineClient client, String ruleId, {VoidCallback? onChanged}) {
  return showDialog<void>(
    context: context,
    builder: (context) => RuleDialog(client: client, ruleId: ruleId, onChanged: onChanged),
  );
}

/// M37 B2: one dialog that walks from rule to rule. It keeps the rules opened in it as a
/// trail; the back arrow returns to the one before.
class RuleDialog extends StatefulWidget {
  const RuleDialog({super.key, required this.client, required this.ruleId, this.onChanged});

  final EngineClient client;
  final String ruleId;
  final VoidCallback? onChanged;

  @override
  State<RuleDialog> createState() => _RuleDialogState();
}

class _RuleDialogState extends State<RuleDialog> {
  late final List<String> _trail = [widget.ruleId];

  /// M59 (Jan): the rule's description is the dialog's main heading, once it is read.
  final _principles = <String, String>{};

  void _open(String id) {
    if (id == _trail.last) return;
    setState(() => _trail.add(id));
  }

  void _back() => setState(_trail.removeLast);

  @override
  Widget build(BuildContext context) {
    final id = _trail.last;
    final style = DocumentStyle.of(context);
    return DocumentDialog(
      key: const Key('rule-dialog'),
      title: _principles[id] ?? 'Rule $id',
      width: DocumentStyle.textSheet,
      closeKey: const Key('rule-dialog-close'),
      children: [
        if (_trail.length > 1)
          Padding(
            padding: const EdgeInsets.only(bottom: DocumentStyle.paragraph),
            child: Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: const Key('rule-dialog-back'),
                onPressed: _back,
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                  foregroundColor: style.colors.primary,
                ),
                icon: const Icon(Icons.arrow_back, size: 18),
                label: Text('Back to rule ${_trail[_trail.length - 2]}'),
              ),
            ),
          ),
        RuleDetailView(
          key: ValueKey(id),
          client: widget.client,
          ruleId: id,
          onChanged: widget.onChanged,
          onOpenRule: _open,
          inDialog: true,
          onLoaded: (r) {
            if (_principles[id] != r.principle) setState(() => _principles[id] = r.principle);
          },
        ),
      ],
    );
  }
}

/// One rule with every field, its nearest rules, its status history and Retire (approved)
/// or Edit (proposed) at its foot: the body of the rule's page and of its dialog (D2). In
/// a dialog ([inDialog]) it is a column as tall as its text; on a page, a document page.
class RuleDetailView extends StatefulWidget {
  const RuleDetailView({
    super.key,
    required this.client,
    required this.ruleId,
    this.onChanged,
    this.onOpenRule,
    this.inDialog = false,
    this.onLoaded,
  });

  final EngineClient client;
  final String ruleId;
  final VoidCallback? onChanged;

  /// M37 B2: shows a nearest rule in the same dialog; null (the rule's page): a chip opens
  /// that rule's dialog.
  final ValueChanged<String>? onOpenRule;
  final bool inDialog;

  /// M59: told the rule once it is read (the dialog makes its description the heading).
  final ValueChanged<Rule>? onLoaded;

  @override
  State<RuleDetailView> createState() => RuleDetailViewState();
}

class RuleDetailViewState extends State<RuleDetailView> {
  Rule? _rule;
  String? _message;
  bool _sending = false;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    try {
      final r = await widget.client.rule(widget.ruleId);
      if (!mounted) return;
      setState(() => _rule = r);
      widget.onLoaded?.call(r);
    } on Object catch (e) {
      if (mounted) setState(() => _message = e is EngineRefused ? e.message : '$e');
    }
  }

  Future<void> _retire() async {
    final reason = await showDialog<String>(
      context: context,
      builder: (_) => const ReasonDialog(
        title: 'Retire this rule',
        confirmLabel: 'Retire',
        keyPrefix: 'retire',
        help: HelpTopic.ruleRetire,
      ),
    );
    if (reason == null) return;
    await _decide('retire', reason: reason);
  }

  /// M26 D2: a proposed rule can be edited (then approved) here as in the Inbox.
  Future<void> _edit(Rule r) async {
    final edit = await showDialog<RuleEdit>(
      context: context,
      builder: (_) => EditRuleDialog(rule: r),
    );
    if (edit != null) await _decide('edit', reason: edit.reason, fields: edit.fields);
  }

  Future<void> _decide(String decision, {required String reason, Map<String, Object?>? fields}) async {
    setState(() {
      _sending = true;
      _message = null;
    });
    try {
      await widget.client.decideRule(widget.ruleId, decision, reason: reason, fields: fields);
      widget.onChanged?.call();
      await reload();
    } on EngineRefused catch (e) {
      if (mounted) setState(() => _message = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  List<Widget> _children(BuildContext context) {
    // M44: the sheet's light theme, not the navy page's around this view (its light text
    // was white on the white sheet).
    final style = DocumentStyle(OnPage.sheetTheme(context));
    final r = _rule;
    Widget action(String key, String label, VoidCallback onPressed, HelpTopic help) => Padding(
      padding: EdgeInsets.only(top: widget.inDialog ? DocumentStyle.paragraph : DocumentStyle.section),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.end,
        children: [
          OutlinedButton(key: Key(key), onPressed: _sending ? null : onPressed, child: Text(label)),
          const SizedBox(width: 4),
          HelpTip(help),
        ],
      ),
    );
    return [
      if (_message != null)
        Padding(
          padding: const EdgeInsets.only(bottom: DocumentStyle.paragraph),
          child: Text(
            _message!,
            key: const Key('message'),
            style: style.body.copyWith(color: style.colors.error),
          ),
        ),
      if (r == null && _message == null) const Center(child: CircularProgressIndicator()),
      if (r != null) ...[
        // M59 (Jan): in the dialog the description is the heading; the rule's id goes small here.
        if (widget.inDialog)
          Text(
            'Rule ${r.id}',
            key: const Key('rule-id'),
            style: style.note.copyWith(fontWeight: FontWeight.w700),
          )
        else
          Text(r.principle, style: style.subheading),
        if (r.card case final card?) ...[
          Text(cardSourceWords(card), key: const Key('card-source'), style: style.note),
          const SizedBox(height: DocumentStyle.paragraph),
          _counts(card, style),
        ],
        const SizedBox(height: DocumentStyle.paragraph),
        _fields(r, style),
        if (r.nearest.isNotEmpty) ...[
          const DocumentHeadingWithHelp('Nearest rules', HelpTopic.ruleNearest),
          for (final n in r.nearest) _nearest(context, n),
        ],
        if (r.history.isNotEmpty || !widget.inDialog) ...[
          const DocumentHeadingWithHelp('History', HelpTopic.ruleHistory),
          if (r.history.isEmpty) const Text('No decisions recorded.'),
          for (final h in r.history)
            Text('${shortDateText(h.at)}   ${h.status} (${h.decision}, by ${h.by}): ${h.reason}'),
        ],
        if (r.status == 'approved') action('retire', 'Retire', _retire, HelpTopic.ruleRetire),
        if (r.status == 'proposed') action('edit', 'Edit', () => _edit(r), HelpTopic.ruleEdit),
      ],
    ];
  }

  /// M32 C3: the counts as three columns, the numbers centred under their headings.
  static Widget _counts(RuleCard card, DocumentStyle style) {
    final nothing = card.since == null && card.appliedApps == 0 && card.overriddenApps == 0;
    final values = nothing
        ? const ['not recorded yet', '–', '–']
        : [appsWords(card.appliedApps), '${card.overriddenApps}', '${card.notRecordedApps}'];
    final head = style.note.copyWith(fontWeight: FontWeight.w700);
    const headings = ['Applied in', 'Overridden in', 'Earlier apps not recorded'];
    // M59 (Jan): the three side by side across the width, spaced around.
    return Row(
      key: const Key('card-counts'),
      mainAxisAlignment: MainAxisAlignment.spaceAround,
      children: [
        for (final (i, h) in headings.indexed)
          // Flexible: a narrow dialog wraps a heading rather than overflowing.
          Flexible(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(h, textAlign: TextAlign.center, style: head),
                  const SizedBox(height: 4),
                  Text(values[i], textAlign: TextAlign.center, style: style.body),
                ],
              ),
            ),
          ),
      ],
    );
  }

  /// M32 C2: Reason to the source as a table, the label bold on the left.
  static Widget _fields(Rule r, DocumentStyle style) {
    final bold = style.body.copyWith(fontWeight: FontWeight.w700);
    TableRow row(String label, String value, {TextStyle? valueStyle}) => TableRow(
      children: [
        // M59 (Jan): roomier cells.
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 24, 10),
          child: Text(label, style: bold),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(0, 10, 12, 10),
          child: Text(value, style: valueStyle ?? style.body),
        ),
      ],
    );
    return Table(
      key: const Key('rule-fields'),
      columnWidths: const {0: IntrinsicColumnWidth(), 1: FlexColumnWidth()},
      border: TableBorder(horizontalInside: BorderSide(color: style.colors.outlineVariant)),
      children: [
        row('Reason', r.reason),
        row('Applies when', r.appliesWhen ?? 'not said'),
        for (final line in r.exampleLines) row('Example', line),
        if (r.counterExample != null) row('Counter-example', r.counterExample!),
        row('Scope', r.scope ?? 'no scope yet'),
        row('Group', groupWords(r.group)),
        row('Status', r.status),
        row('Checked from', checkableWords(r.checkableFrom)),
        if (r.check != null) row('Pattern that marks a violation in the code', r.check!),
        if (r.priorityNote != null) row('Priority note', r.priorityNote!),
        row('Source', sourceWords(r)),
      ],
    );
  }

  /// M32 C1: a nearest rule as a chip in its status's colours, its principle beside it.
  /// M37 B2: in a dialog the chip shows that rule in the same dialog; on a page it opens
  /// the rule's dialog.
  Widget _nearest(BuildContext context, RuleRef n) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 3),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Tooltip(
          message: 'Open rule ${n.id}',
          child: InkWell(
            key: Key('nearest-${n.id}'),
            customBorder: const StadiumBorder(),
            onTap: () => widget.onOpenRule != null
                ? widget.onOpenRule!(n.id)
                : showRuleDialog(context, widget.client, n.id, onChanged: widget.onChanged),
            child: StatusChip(color: ruleColor(n.status), label: n.id),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(child: Text(n.principle)),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final children = _children(context);
    if (widget.inDialog) {
      return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
    }
    return DocumentPage(left: children);
  }
}
