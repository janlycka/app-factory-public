// M56 (docs/milestones/M56.criteria.md, ADR-033): marking a delivered app's idea done in the
// ideas repo, as the engine's `GET` and `POST /runs/{id}/mark-done` send it. Loose: a
// malformed field is null, never a throw.

/// The question "Mark the idea done in the ideas repo" of one run, and its result.
class MarkDoneStatus {
  const MarkDoneStatus({this.state, this.ideaId, this.repo, this.error, this.commit});

  factory MarkDoneStatus.fromJson(Map<String, dynamic> j) {
    String? s(Object? v) => v is String && v.isNotEmpty ? v : null;
    return MarkDoneStatus(
      state: s(j['state']),
      ideaId: s(j['idea_id']),
      repo: s(j['repo']),
      error: s(j['error']),
      commit: s(j['commit']),
    );
  }

  /// `asked`, `offered` (a run delivered before M56), `writing`, `done`, `failed`,
  /// `declined`; null: the run did not come from the configured ideas repo.
  final String? state;
  final String? ideaId;
  final String? repo;

  /// Why the last write failed (a fixed, short reason).
  final String? error;
  final String? commit;

  /// The question can be answered now.
  bool get open => state == 'asked' || state == 'offered' || state == 'failed';

  /// One line for the run's page; null when there is nothing to say.
  String? get line {
    final idea = ideaId ?? 'The idea';
    final where = repo == null ? 'the ideas repo' : repo!;
    return switch (state) {
      'done' => commit == null
          ? '$idea is done in $where (it already was).'
          : '$idea marked done in $where (commit ${commit!.substring(0, commit!.length < 7 ? commit!.length : 7)}).',
      'declined' => '$idea was not marked done in $where.',
      'failed' => 'Marking $idea done in $where failed: ${error ?? 'no reason given'}. You can approve it again.',
      'writing' => 'Marking $idea done in $where…',
      'asked' || 'offered' => 'Waiting for your answer: mark $idea done in $where?',
      _ => null,
    };
  }
}
