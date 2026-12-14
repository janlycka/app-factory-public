// Source: Idea to Repo, lib/ideas/bug.dart (commit f6dc56b). Changed for App Factory.
// A fix or a feature asked for in an app built from one of the ideas, kept
// in ideas.db's `bugs` table. This app writes the row; App Factory's engine
// reads it as a fix (kind `bug`) or a feature for the app it built from that
// idea. Nothing is written back, so the phone shows each one as sent.

/// A bug to fix, or a feature to add: the same table. A feature is kept out
/// of the spec, so the idea's description does not drift.
enum BugKind {
  bug,
  feature;

  /// Rows from before the `kind` column are bugs.
  static BugKind fromDb(String? s) =>
      values.firstWhere((v) => v.name == s, orElse: () => bug);
}

enum BugStatus {
  open,
  synced,
  fixed;

  static BugStatus fromDb(String? s) =>
      values.firstWhere((v) => v.name == s, orElse: () => open);

  /// What the phone can say: it sent the row. The engine writes nothing
  /// back, so every status reads the same.
  String get label => 'Sent';
}

class Bug {
  const Bug({
    required this.id,
    required this.ideaId,
    required this.title,
    required this.description,
    required this.reportedOn,
    required this.status,
    this.syncedOn,
    this.kind = BugKind.bug,
  });

  final int id;
  final String ideaId;
  final String title;
  final String description;
  final String reportedOn;
  final BugStatus status;
  final String? syncedOn;
  final BugKind kind;
}
