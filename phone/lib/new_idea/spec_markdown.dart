// Source: Idea to Repo, lib/new_idea/spec_markdown.dart (commit f6dc56b). Changed for App Factory.
// The spec file of an idea added from the app (e.g. personal/x.md): title,
// pitch, a list of facts, then the summary, what is still open, and the
// words as said. App Factory's engine reads the whole file as the idea.
import '../ideas/idea.dart';
import 'idea_draft.dart';

const _months = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/// `2026-11-25` → `25 Nov 2026`.
String longDate(String iso) {
  final d = DateTime.tryParse(iso);
  if (d == null) return iso;
  return '${d.day} ${_months[d.month - 1]} ${d.year}';
}

/// The markdown for [idea] (as added, with its id and path), from [draft]
/// and [words], what was said or typed. [known] resolves related ideas'
/// names and paths.
String specMarkdown(
  Idea idea,
  IdeaDraft draft, {
  required String words,
  List<Idea> known = const [],
}) {
  final related = [
    for (final r in draft.related)
      if (known.where((i) => i.id == r.id).firstOrNull case final other?)
        '[${other.title}](${_relative(idea.path, other.path)}) '
            '(${other.id}): ${r.why}',
  ];
  final logged = longDate(idea.loggedOn);
  final b = StringBuffer()
    ..writeln('# ${idea.title}')
    ..writeln()
    ..writeln('> ${idea.summary}')
    ..writeln()
    ..writeln('- **Ledger id:** ${idea.id}')
    ..writeln('- **Logged:** $logged, from the App Factory phone app')
    ..writeln('- **Status:** Open.')
    ..writeln('- **Repo:** None on file.');
  if (related.isNotEmpty) {
    b.writeln('- **Related:** ${related.join('; ')}');
  }
  b
    ..writeln()
    ..writeln('## Summary')
    ..writeln()
    ..writeln(draft.summary.trim());
  if (draft.missing.isNotEmpty) {
    b
      ..writeln()
      ..writeln('## Still open')
      ..writeln()
      ..writeln('Flagged by the app when it was logged; not answered yet.')
      ..writeln();
    for (final m in draft.missing) {
      b.writeln('- $m');
    }
  }
  b
    ..writeln()
    ..writeln('## In their words')
    ..writeln()
    ..writeln('As said or typed into the app on $logged:')
    ..writeln();
  for (final line in words.trim().split('\n')) {
    b.writeln(line.trim().isEmpty ? '>' : '> ${line.trim()}');
  }
  return b.toString();
}

/// [to] relative to the folder of [from]: `personal/a.md`, `personal/b.md`
/// → `b.md`; `personal/a.md`, `portfolio/c.md` → `../portfolio/c.md`.
String _relative(String from, String to) {
  final fromDir = from.contains('/')
      ? from.substring(0, from.lastIndexOf('/'))
      : '';
  final toDir = to.contains('/') ? to.substring(0, to.lastIndexOf('/')) : '';
  final name = to.split('/').last;
  if (fromDir == toDir) return name;
  return '${fromDir.isEmpty ? '' : '../'}$to';
}

/// A bug reported in the app, as a section for the idea's spec, in the
/// shape "## Bug (26 Nov 2026): Pasted text has no confirm".
String bugSection(
  BugDraft draft, {
  required String words,
  required String date,
}) {
  final day = longDate(date);
  final b = StringBuffer()
    ..writeln('## Bug ($day): ${draft.title.trim()}')
    ..writeln()
    ..writeln(draft.description.trim());
  if (draft.missing.isNotEmpty) {
    b
      ..writeln()
      ..writeln('Not said yet:')
      ..writeln();
    for (final m in draft.missing) {
      b.writeln('- $m');
    }
  }
  b
    ..writeln()
    ..writeln('In their words, as said or typed into the app on $day:')
    ..writeln();
  for (final line in words.trim().split('\n')) {
    b.writeln(line.trim().isEmpty ? '>' : '> ${line.trim()}');
  }
  return b.toString().trimRight();
}

/// A feature request's description, as filed in the idea's repo: what to
/// add, what is not said yet, and [words] as said. It goes into ideas.db's
/// `bugs` table only, never into the spec.
String featureDescription(
  BugDraft draft, {
  required String words,
  required String date,
}) {
  final b = StringBuffer()..writeln(draft.description.trim());
  if (draft.missing.isNotEmpty) {
    b
      ..writeln()
      ..writeln('Not said yet:')
      ..writeln();
    for (final m in draft.missing) {
      b.writeln('- $m');
    }
  }
  b
    ..writeln()
    ..writeln(
      'In their words, as said or typed into the app on ${longDate(date)}:',
    )
    ..writeln();
  for (final line in words.trim().split('\n')) {
    b.writeln(line.trim().isEmpty ? '>' : '> ${line.trim()}');
  }
  return b.toString().trimRight();
}

/// [spec] with [section] appended after everything in it. When the pitch
/// changed, the pitch line under the title (`> …`) is updated, but only if
/// it still reads exactly [oldPitch]; nothing else is rewritten.
String appendSection(
  String spec,
  String section, {
  required String oldPitch,
  String? newPitch,
}) {
  var text = spec;
  if (newPitch != null && newPitch != oldPitch) {
    final lines = text.split('\n');
    for (var i = 0; i < lines.length && i < 6; i++) {
      if (lines[i].trim() == '> ${oldPitch.trim()}') {
        lines[i] = '> $newPitch';
        break;
      }
    }
    text = lines.join('\n');
  }
  return '${text.trimRight()}\n\n${section.trimRight()}\n';
}
