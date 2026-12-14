// M55 D2: the white card's pieces for a fix or a feature, taken out of the
// new idea page (M50) so the idea details page shows the same: the shaped
// fix or feature, what is still open, the set-up line and errors.
import 'package:material_ui/material_ui.dart';

import '../ideas/idea.dart';
import '../ui/kit.dart';
import 'idea_draft.dart';

/// A bug report or feature request: its title and description (editable),
/// what is still open.
class BugCard extends StatelessWidget {
  const BugCard({
    super.key,
    required this.target,
    required this.bug,
    this.feature = false,
    required this.title,
    required this.description,
    required this.enabled,
    required this.onEdit,
    this.showTarget = true,
  });

  static const titleKey = Key('new-idea-bug-title');
  static const descriptionKey = Key('new-idea-bug-description');

  /// The idea's title and id over it (the fix or feature page); the
  /// details page already shows them.
  final bool showTarget;

  final Idea target;
  final BugDraft? bug;
  final bool feature;
  final TextEditingController title;
  final TextEditingController description;
  final bool enabled;
  final void Function(String field, String value) onEdit;

  @override
  Widget build(BuildContext context) {
    final b = bug;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (showTarget) ...[
          Text(
            target.title,
            style: const TextStyle(
              color: OnWhite.ink,
              fontSize: 24,
              fontWeight: FontWeight.w600,
            ),
          ),
          Text(
            [target.id, target.folder].join(' · '),
            style: const TextStyle(color: OnWhite.muted, fontSize: 13),
          ),
          const SizedBox(height: 12),
        ],
        if (b == null)
          Text(
            feature
                ? 'Say or type what to add. It is written up as a feature '
                      'request, kept apart from the spec, in the ideas '
                      'repository.'
                : 'Say or type what goes wrong. It is written up as a fix '
                      'in the ideas repository.',
            style: const TextStyle(
              color: OnWhite.muted,
              fontSize: 15,
              height: 1.4,
            ),
          )
        else ...[
          TextField(
            key: BugCard.titleKey,
            controller: title,
            enabled: enabled,
            style: const TextStyle(color: OnWhite.ink, fontSize: 16),
            decoration: const InputDecoration(
              labelText: 'Title',
              border: OutlineInputBorder(),
            ),
            onChanged: (v) => onEdit('title', v),
          ),
          const SizedBox(height: 12),
          TextField(
            key: BugCard.descriptionKey,
            controller: description,
            enabled: enabled,
            minLines: 2,
            maxLines: 10,
            style: const TextStyle(color: OnWhite.ink, fontSize: 15),
            decoration: InputDecoration(
              labelText: feature ? 'What to add' : 'What goes wrong',
              border: const OutlineInputBorder(),
            ),
            onChanged: (v) => onEdit('description', v),
          ),
          if (b.missing.isNotEmpty) ...[
            const SizedBox(height: 12),
            StillOpen(items: b.missing),
          ],
        ],
      ],
    );
  }
}

/// What important is still missing: flagged amber, never blocking.
class StillOpen extends StatelessWidget {
  const StillOpen({super.key, required this.items});

  static const boxKey = Key('new-idea-missing');
  final List<String> items;

  static const fill = Color(0xFFFDF1DC);
  static const edge = Color(0xFFF0C46A);
  static const ink = Color(0xFF9A5B00);

  @override
  Widget build(BuildContext context) {
    return Container(
      key: StillOpen.boxKey,
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: BoxDecoration(
        color: fill,
        border: Border.all(color: edge),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Padding(
            padding: EdgeInsets.only(top: 2),
            child: Icon(Icons.error_outline, size: 22, color: ink),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Still open',
                  style: TextStyle(color: ink, fontWeight: FontWeight.w600),
                ),
                for (final m in items)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      '• $m',
                      style: const TextStyle(color: ink, fontSize: 15),
                    ),
                  ),
                const SizedBox(height: 6),
                const Text(
                  'Say more to fill these in, or add it as it is: they go '
                  'into the spec as still open.',
                  style: TextStyle(color: ink, fontSize: 12.5),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Sending waits until the settings are complete: what is missing, with a
/// way to Settings. Shown in place.
class SetUpLine extends StatelessWidget {
  const SetUpLine({
    super.key,
    required this.missing,
    required this.draft,
    this.onSettings,
  });

  static const lineKey = Key('new-idea-set-up');

  final List<String> missing;

  /// The idea can be kept as a draft meanwhile.
  final bool draft;
  final VoidCallback? onSettings;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      key: SetUpLine.lineKey,
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
      decoration: BoxDecoration(
        color: scheme.secondaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              'To send, set up: ${missing.join(', ')}.'
              '${draft ? ' Keep it as a draft meanwhile.' : ''}',
              style: TextStyle(color: scheme.onSecondaryContainer),
            ),
          ),
          if (onSettings != null)
            TextButton(onPressed: onSettings, child: const Text('Settings')),
        ],
      ),
    );
  }
}

class ErrorBanner extends StatelessWidget {
  const ErrorBanner({super.key, required this.text, this.action});
  final String text;
  final (String, VoidCallback)? action;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
      decoration: BoxDecoration(
        color: scheme.errorContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(text, style: TextStyle(color: scheme.onErrorContainer)),
          ),
          if (action case (final label, final onTap))
            TextButton(onPressed: onTap, child: Text(label)),
        ],
      ),
    );
  }
}
