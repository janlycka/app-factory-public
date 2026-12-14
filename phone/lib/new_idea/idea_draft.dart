// Source: Idea to Repo, lib/new_idea/idea_draft.dart (commit f6dc56b). Changed for App Factory.
/// What the AI made of what was said: an idea ready to be added, and what it
/// still lacks. Nothing here blocks adding it.
class IdeaDraft {
  const IdeaDraft({
    required this.name,
    required this.slug,
    required this.folder,
    required this.pitch,
    required this.summary,
    this.missing = const [],
    this.related = const [],
  });

  /// Short, like the other ideas' names ("Cloud Shelf").
  final String name;

  /// `cloud-shelf`.
  final String slug;

  /// personal, portfolio or throwaway.
  final String folder;

  /// One line, for the README tables.
  final String pitch;

  /// A paragraph or two: what was said, put in order, nothing invented.
  final String summary;

  /// Important things not said yet ("Which platform?"). Flagged, never
  /// blocking.
  final List<String> missing;

  /// Existing ideas it overlaps with.
  final List<RelatedIdea> related;

  static const folders = ['personal', 'portfolio', 'throwaway'];

  IdeaDraft copyWith({
    String? name,
    String? slug,
    String? folder,
    String? pitch,
    String? summary,
  }) => IdeaDraft(
    name: name ?? this.name,
    slug: slug ?? this.slug,
    folder: folder ?? this.folder,
    pitch: pitch ?? this.pitch,
    summary: summary ?? this.summary,
    missing: missing,
    related: related,
  );
}

class RelatedIdea {
  const RelatedIdea({required this.id, required this.why});

  /// `idea-028`.
  final String id;

  /// How they overlap, in a few words.
  final String why;
}

/// A fix or a feature for an idea's app, as shaped from what was said.
class BugDraft {
  const BugDraft({
    required this.title,
    required this.description,
    this.missing = const [],
  });

  /// A short title, like an issue's: "Pasted text has no confirm".
  final String title;

  /// What goes wrong, in the third person: where, what they did, what
  /// happened, what they expected. Nothing invented.
  final String description;

  /// What a developer would still need to know (how to make it happen,
  /// which screen); never blocks the report.
  final List<String> missing;

  BugDraft copyWith({String? title, String? description}) => BugDraft(
    title: title ?? this.title,
    description: description ?? this.description,
    missing: missing,
  );
}
