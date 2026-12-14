// M37 B3 (docs/milestones/M37.criteria.md): the New rule form. Principle, reason, applies
// when, an example, scope, group and checked from; the principle, the reason and the scope
// are needed. It sends the rule to `POST /rules`: the engine stores it `proposed` with
// `source: hand` under an id it makes (hard rule 8: only a person's approval in To-dos makes
// it approved), and the form closes with the rule. A field the engine refuses (422) is
// marked on the field and named in a line above the buttons; the form stays open.
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'document_dialog.dart';
import 'document_page.dart';
import 'help.dart';
import 'rule_dialogs.dart' show OneLineFormatter, oneLine;
import 'words.dart';

/// The form's fields as the engine names them, with their labels.
const newRuleLabels = {
  'principle': 'Principle',
  'reason': 'Reason',
  'applies_when': 'Applies when',
  'example': 'An example',
  'group': 'Group',
  'scope': 'Scope',
  'checkable_from': 'Checked from',
};

/// Opens the form; completes with the rule the engine stored, or null on Cancel.
Future<Rule?> showNewRuleDialog(BuildContext context, EngineClient client) =>
    showDialog<Rule>(context: context, builder: (_) => NewRuleDialog(client: client));

class NewRuleDialog extends StatefulWidget {
  const NewRuleDialog({super.key, required this.client});

  final EngineClient client;

  @override
  State<NewRuleDialog> createState() => _NewRuleDialogState();
}

class _NewRuleDialogState extends State<NewRuleDialog> {
  // The dialog owns its controllers (house style: never disposed while it animates out).
  final _text = {
    for (final f in const ['principle', 'reason', 'applies_when', 'example']) f: TextEditingController(),
  };
  String? _group;
  String? _scope;
  String _checkableFrom = 'diff';
  bool _sending = false;
  String? _message;
  Set<String> _refused = const {};

  static const _multiLine = {'reason', 'example'};

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  String _value(String field) {
    final raw = _text[field]!.text;
    return (_multiLine.contains(field) ? raw : oneLine(raw)).trim();
  }

  bool get _ready => _value('principle').isNotEmpty && _value('reason').isNotEmpty && _scope != null;

  List<String> get _scopes => switch (_group) {
        'taste' => tasteScopes,
        'house' => houseScopes,
        _ => allScopes,
      };

  void _setGroup(String? group) => setState(() {
        _group = group;
        if (_scope != null && !_scopes.contains(_scope)) _scope = null;
      });

  void _setScope(String? scope) => setState(() {
        _scope = scope;
        if (scope != null) _group = houseScopes.contains(scope) ? 'house' : 'taste';
      });

  Future<void> _save() async {
    setState(() {
      _sending = true;
      _message = null;
      _refused = const {};
    });
    String? optional(String f) => _value(f).isEmpty ? null : _value(f);
    try {
      final rule = await widget.client.createRule(
        principle: _value('principle'),
        reason: _value('reason'),
        scope: _scope!,
        appliesWhen: optional('applies_when'),
        example: optional('example'),
        group: _group,
        checkableFrom: _checkableFrom,
      );
      if (mounted) Navigator.of(context).pop(rule);
    } on EngineRefused catch (e) {
      if (!mounted) return;
      final named = {for (final f in e.fields) f.split('.').last}..retainAll(newRuleLabels.keys);
      setState(() {
        _refused = named;
        _message = e.statusCode == 422
            ? 'The engine did not accept '
                '${named.isEmpty ? 'the rule' : named.map((f) => newRuleLabels[f]!.toLowerCase()).join(', ')}. '
                'Check what you typed.'
            : e.message;
      });
    } on Object catch (e) {
      if (mounted) setState(() => _message = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  String? _error(String field) => _refused.contains(field) ? 'Not accepted' : null;

  Widget _field(String name, {required String label, int maxLines = 1, String? hint}) => TextField(
        key: Key('new-rule-${name.replaceAll('_', '-')}'),
        controller: _text[name],
        maxLines: maxLines,
        minLines: 1,
        keyboardType: _multiLine.contains(name) ? TextInputType.multiline : TextInputType.text,
        inputFormatters: _multiLine.contains(name) ? null : const [OneLineFormatter()],
        decoration: InputDecoration(labelText: label, hintText: hint, errorText: _error(name)),
        onChanged: (_) => setState(() {}),
      );

  static Widget _withHelp(HelpTopic topic, Widget field) => Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [Expanded(child: field), const SizedBox(width: 4), HelpTip(topic)],
      );

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    const gap = SizedBox(height: DocumentStyle.paragraph);
    return DocumentDialog(
      key: const Key('new-rule-dialog'),
      title: 'New rule',
      width: 640,
      actions: [
        TextButton(
          key: const Key('new-rule-cancel'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const Key('new-rule-save'),
          onPressed: _ready && !_sending ? _save : null,
          child: const Text('Save as proposed'),
        ),
      ],
      children: [
        Text(
          'It is saved as proposed and waits in To-dos under Requests; '
          'it is used once you approve it there.',
          style: style.note,
        ),
        gap,
        _field('principle', label: 'Principle (needed)', maxLines: 2, hint: 'Buttons say what they do'),
        gap,
        _field('reason', label: 'Reason (needed)', maxLines: 3, hint: 'Why it matters to you'),
        gap,
        _field('applies_when', label: 'Applies when', hint: 'a screen has buttons'),
        gap,
        _field('example', label: 'An example', maxLines: 3),
        gap,
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: DropdownButtonFormField<String?>(
              key: const Key('new-rule-group'),
              initialValue: _group,
              decoration: InputDecoration(labelText: 'Group', errorText: _error('group')),
              items: [
                const DropdownMenuItem(value: null, child: Text('any group')),
                for (final g in const ['taste', 'house']) DropdownMenuItem(value: g, child: Text(groupWords(g))),
              ],
              onChanged: _setGroup,
            ),
          ),
          const SizedBox(width: 16),
          Expanded(
            child: _withHelp(
              HelpTopic.ruleScope,
              DropdownButtonFormField<String>(
                // Rebuilt when the group narrows the list, so the shown value is one of it.
                key: Key('new-rule-scope-${_group ?? 'any'}'),
                initialValue: _scope,
                decoration: InputDecoration(labelText: 'Scope (needed)', errorText: _error('scope')),
                items: [for (final s in _scopes) DropdownMenuItem(value: s, child: Text(s))],
                onChanged: _setScope,
              ),
            ),
          ),
        ]),
        gap,
        _withHelp(
          HelpTopic.ruleCheckedFrom,
          DropdownButtonFormField<String>(
            key: const Key('new-rule-checkable-from'),
            initialValue: _checkableFrom,
            decoration: InputDecoration(labelText: 'Checked from', errorText: _error('checkable_from')),
            items: [
              for (final v in checkableFromValues) DropdownMenuItem(value: v, child: Text(checkableWords(v))),
            ],
            onChanged: (v) => setState(() => _checkableFrom = v ?? _checkableFrom),
          ),
        ),
        if (_message != null) ...[
          gap,
          Text(_message!, key: const Key('new-rule-message'), style: style.body.copyWith(color: style.colors.error)),
        ],
      ],
    );
  }
}
