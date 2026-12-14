// Setting up the ideas repository at first start (ADR-020 section 3): Check
// that the token reaches it and can write, and commit an empty ideas.db on
// `main` when it has none (section 5).
import '../settings/settings.dart';
import 'github_api.dart';
import 'ideas_repo.dart';

/// What Check found.
enum RepoState {
  /// The token can write the repository, and `main` has ideas.db.
  ready,

  /// The token can write the repository, but `main` has no ideas.db yet:
  /// [RepoSetup.createIdeasDb] adds one.
  noIdeasDb,

  /// Not found, or the token cannot see it; or `main` has no first commit.
  notFound,

  /// The token cannot write.
  readOnly,

  /// Not a fine-grained token (`github_pat_…`); nothing was sent.
  notFineGrained,
}

class RepoSetup {
  /// With [settings], a passed check is stored as `checkedRepo`, and a
  /// failed one (or a write GitHub refused) clears it.
  RepoSetup(this.ideas, {this.settings});

  /// The configured repository, its token (through its API) and its clock.
  final IdeasRepo ideas;

  final SettingsController? settings;

  /// The last [check]'s state; null before the first.
  RepoState? get state => _state;
  RepoState? _state;
  String _message = '';

  String get _repo => ideas.fullName;

  String get _readOnly => GitHubException.cannotWrite(_repo);

  /// What the repository is like now. Throws [GitHubException] when GitHub
  /// cannot be asked (no connection, a token GitHub does not know); the
  /// stored check is then cleared, as for any check that did not pass.
  Future<RepoState> check() async {
    final tokenProblem = AppSettings.tokenProblem(ideas.api.token);
    if (tokenProblem != null) {
      return _done(RepoState.notFineGrained, tokenProblem);
    }
    try {
      return await _check();
    } on GitHubException catch (e) {
      await _done(RepoState.notFound, e.message);
      rethrow;
    }
  }

  Future<RepoState> _check() async {
    final api = ideas.api..requireToken();
    final base = 'repos/${ideas.owner}/${ideas.repo}';
    final repo = await api.send('GET', base);
    if (repo.statusCode == 404) {
      return _done(
        RepoState.notFound,
        '$_repo was not found, or the token cannot see it.',
      );
    }
    final info = GitHubApi.json(GitHubApi.check(repo));
    final push = switch (info) {
      {'permissions': {'push': final bool p}} => p,
      _ => false,
    };
    if (!push) return _done(RepoState.readOnly, _readOnly);
    final ref = await api.send('GET', '$base/git/ref/heads/main');
    // 404: no branch main; 409: an empty repository.
    if (ref.statusCode == 404 || ref.statusCode == 409) {
      return _done(
        RepoState.notFound,
        '$_repo needs a main branch with a first commit: '
        'create it on GitHub with a README.',
      );
    }
    final head = switch (GitHubApi.json(GitHubApi.check(ref))) {
      {'object': {'sha': final String sha}} => sha,
      _ => throw const GitHubException('GitHub sent an unreadable branch.'),
    };
    // `permissions.push` shows what the token's user may do (its role), not
    // what a fine-grained token was granted: a read-only token of the owner
    // shows true. One write proves it: an empty blob, which no tree names,
    // so nothing anyone sees changes (ADR-020 section 3).
    final probe = await api.send('POST', '$base/git/blobs', {
      'content': '',
      'encoding': 'base64',
    });
    if (probe.statusCode == 403) {
      try {
        GitHubApi.check(probe);
      } on GitHubException catch (e) {
        if (e.readOnly) return _done(RepoState.readOnly, _readOnly);
        rethrow;
      }
    }
    GitHubApi.check(probe);
    final commit = await api.get('$base/git/commits/$head');
    final treeSha = switch (commit) {
      {'tree': {'sha': final String sha}} => sha,
      _ => throw const GitHubException('GitHub sent an unreadable commit.'),
    };
    final tree = await api.get('$base/git/trees/$treeSha');
    final hasDb = switch (tree) {
      {'tree': final List entries} => entries.any(
        (e) => e is Map && e['path'] == IdeasRepo.dbPath,
      ),
      _ => false,
    };
    return hasDb
        ? _done(RepoState.ready, '$_repo is ready.')
        : _done(
            RepoState.noIdeasDb,
            '$_repo has no ideas.db yet: set this repository up.',
          );
  }

  /// Commits an empty ideas.db on `main`, only after [check] said
  /// [RepoState.noIdeasDb]. A write GitHub refuses for a read-only token
  /// makes the state [RepoState.readOnly] and throws with [message].
  Future<void> createIdeasDb() async {
    if (_state != RepoState.noIdeasDb) {
      throw const GitHubException('Check the repository first.');
    }
    try {
      await ideas.createIdeasDb();
    } on GitHubException catch (e) {
      if (e.readOnly) {
        await _done(RepoState.readOnly, _readOnly);
        throw GitHubException(_readOnly, status: e.status, reason: e.reason);
      }
      rethrow;
    }
    await _done(RepoState.ready, '$_repo is ready.');
  }

  /// A write elsewhere (an idea, a fix) was refused: when GitHub said the
  /// token may not write, the check is cleared and [message] says why.
  /// True when it was that.
  Future<bool> writeRefused(GitHubException e) async {
    if (!e.readOnly) return false;
    await _done(RepoState.readOnly, _readOnly);
    return true;
  }

  /// The last [check]'s state in plain words, for the setup page ("the
  /// token cannot write", the README note when `main` is missing); '' before
  /// the first.
  String get message => _message;

  /// Records [state]; stores or clears `checkedRepo` only while the
  /// settings still name this repository and this token (a check that ran
  /// while either was replaced says nothing about the new ones).
  Future<RepoState> _done(RepoState state, String message) async {
    _state = state;
    _message = message;
    final s = settings;
    if (s != null &&
        s.value.ideasRepo.trim() == _repo &&
        s.value.gitHubToken.trim() == ideas.api.token.trim()) {
      final checked = state == RepoState.ready ? _repo : '';
      if (s.value.checkedRepo != checked) {
        await s.update(s.value.copyWith(checkedRepo: checked));
      }
    }
    return state;
  }
}
