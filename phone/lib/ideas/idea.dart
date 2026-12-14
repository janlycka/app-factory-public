// Source: Idea to Repo, lib/ideas/idea.dart (commit f6dc56b). Changed for App Factory.
/// One row of the ideas repo's `ideas` table.
enum IdeaStatus {
  pending('pending', 'Pending'),
  inProgress('in_progress', 'In progress'),
  done('done', 'Done'),
  merged('merged', 'Merged');

  const IdeaStatus(this.db, this.label);

  /// The value in the database's `status` column.
  final String db;
  final String label;

  static IdeaStatus fromDb(String? value) =>
      values.firstWhere((s) => s.db == value, orElse: () => IdeaStatus.pending);
}

class Idea {
  const Idea({
    required this.id,
    required this.name,
    required this.slug,
    required this.folder,
    required this.path,
    required this.summary,
    required this.status,
    required this.loggedOn,
    required this.updatedOn,
    this.displayName,
    this.mergedInto,
    this.repoUrl,
    this.note,
    this.ledgerLabel,
    this.pendingUpdate,
  });

  /// `idea-049`, `wish-014`, …
  final String id;
  final String name;
  final String? displayName;
  final String slug;

  /// personal, portfolio or throwaway.
  final String folder;

  /// The spec's path in the ideas repo, e.g. `personal/cloud-shelf.md`.
  final String path;
  final String summary;
  final IdeaStatus status;
  final String? mergedInto;
  final String? repoUrl;

  /// `YYYY-MM-DD`.
  final String loggedOn;
  final String updatedOn;
  final String? note;
  final String? ledgerLabel;

  /// A spec update its project has not absorbed yet ("2026-11-26: Report
  /// bug button"), in some older ideas.db files. Read, never written.
  final String? pendingUpdate;

  String get title =>
      (displayName?.trim().isNotEmpty ?? false) ? displayName!.trim() : name;

  String get label =>
      (ledgerLabel?.trim().isNotEmpty ?? false) ? ledgerLabel!.trim() : id;

  /// The spec's file name, e.g. `cloud-shelf.md`.
  String get fileName => path.split('/').last;

  /// Merged ideas count as done: their work goes on in another idea.
  bool get isDone => status == IdeaStatus.done || status == IdeaStatus.merged;

  /// Every word of [query] must match. A `#word` matches the folder
  /// (`#personal`, `#port` for portfolio); other words match the id, name,
  /// slug, pitch or note.
  bool matches(String query) {
    final words = query.trim().toLowerCase().split(RegExp(r'\s+'));
    final text = [
      id,
      name,
      displayName ?? '',
      slug,
      summary,
      note ?? '',
    ].join('\n').toLowerCase();
    for (final w in words) {
      if (w.isEmpty) continue;
      if (w.startsWith('#')) {
        if (!folder.startsWith(w.substring(1))) return false;
      } else if (!text.contains(w)) {
        return false;
      }
    }
    return true;
  }
}

/// What the list shows.
enum IdeaFilter {
  // All first: it is the default, and the one to come back to.
  all('All'),
  pending('Pending'),
  inProgress('In progress'),
  done('Done');

  const IdeaFilter(this.label);
  final String label;

  bool accepts(Idea idea) => switch (this) {
    pending => idea.status == IdeaStatus.pending,
    inProgress => idea.status == IdeaStatus.inProgress,
    done => idea.isDone,
    all => true,
  };
}
