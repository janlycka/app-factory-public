// Source: Idea to Repo, lib/github/ideas_repo.dart (commit f6dc56b). Changed for App Factory.
// The ideas repository's ideas.db: pulled from branch `main`, and changed by
// committing a new ideas.db straight to it, through GitHub's git data API
// (no git on the phone).
//
// Pull: the branch's head, its tree, and the blob of ideas.db, downloaded
// only when it changed since last time (kept with its blob id).
//
// Change: the change is made on the newest ideas.db, then a blob, a tree, a
// commit, and the branch moved to it. If something else committed in
// between, the branch refuses to move and the change starts over from the
// new head. Nothing is force-pushed.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import '../ideas/bug.dart';
import '../ideas/idea.dart';
import '../ideas/ideas_db.dart';
import '../new_idea/spec_markdown.dart';
import 'github_api.dart';

class IdeasRepo {
  IdeasRepo({
    required GitHubApi api,
    required this.cache,
    required this.owner,
    required this.repo,
    this.now = DateTime.now,
  }) : api = api.forRepo('$owner/$repo');

  static const dbPath = 'ideas.db';

  /// Only ever branch `main`: the engine reads `main` (ADR-020 section 5).
  static const branch = 'main';

  /// The API, bound to this repository: nothing else is reachable.
  final GitHubApi api;

  /// The clock for the dates written (`logged_on`, `reported_on`).
  final DateTime Function() now;

  /// Where the last pulled ideas.db is kept.
  final Directory cache;
  final String owner;
  final String repo;

  String get fullName => '$owner/$repo';

  String _path(String rest) => 'repos/$owner/$repo/$rest';

  /// The copy of ideas.db from the last pull or change.
  File get cachedDb => File('${cache.path}/$dbPath');

  Directory get temp => Directory('${cache.path}/tmp');

  String get _hint =>
      'does the token have access to $fullName, with Contents: read and write?';

  /// The newest ideas.db, downloaded only when it changed.
  Future<Uint8List> pull() async {
    api.requireToken();
    final head = await _head();
    final tree = await _treeOf(head);
    return _db(_blobIn(tree.entries));
  }

  /// The largest spec sent: the engine skips an idea whose spec is above
  /// 1 MB (ADR-020 section 5).
  static const maxSpecBytes = 900 * 1024;

  /// Refuses a spec above [maxSpecBytes].
  static void checkSpecSize(String markdown) {
    if (utf8.encode(markdown).length > maxSpecBytes) {
      throw const GitHubException(
        'The idea is too long to send (over 900 KB). Shorten it first.',
      );
    }
  }

  /// Commits an empty ideas.db (the `ideas` and `bugs` tables, no rows) on
  /// `main`, which has none yet. Stops, committing nothing, when `main` has
  /// an ideas.db by then: an existing one is never replaced.
  Future<void> createIdeasDb() async {
    await _commit((_, _) async {
      return _Edit(
        db: await emptyIdeasDb(temp: temp),
        message: 'Set up ideas.db',
      );
    }, create: true);
  }

  /// Adds [idea] to ideas.db, and its spec, [markdown] of the idea as added
  /// (with its id and path), in the same commit. Never overwrites a file:
  /// a path already in the repo gets another slug.
  Future<Idea> add(NewIdea idea, String Function(Idea added) markdown) async {
    final result = await _commit((db, tree) async {
      final all = await api.get(_path('git/trees/${tree.sha}?recursive=1'));
      final paths = {
        for (final e in all['tree'] as List)
          if (e case {'path': final String p}) p,
      };
      final (changed, added) = await addIdea(
        db,
        idea,
        today: todayString(now()),
        temp: temp,
        takenPaths: paths,
      );
      final spec = markdown(added);
      checkSpecSize(spec);
      return _Edit(
        db: changed,
        files: {added.path: spec},
        message: 'Add ${added.id} ${added.title} to ${added.folder}',
        result: added,
      );
    });
    return result!.edit.result!;
  }

  /// A bug in [idea]'s project: a row in ideas.db's `bugs` table and
  /// [section] appended to the idea's spec, in one commit. Returns the bug.
  /// A feature ([kind]) has no [section]: the spec is left as it is.
  Future<Bug> reportBug(
    Idea idea, {
    required String title,
    required String description,
    String? section,
    BugKind kind = BugKind.bug,
  }) async {
    late Bug bug;
    await _commit((db, tree) async {
      final old = section == null ? null : await _specIn(idea, tree.sha);
      final (bytes, made) = await addBug(
        db,
        idea.id,
        title: title,
        description: description,
        today: todayString(now()),
        temp: temp,
        kind: kind,
      );
      bug = made;
      return _Edit(
        db: bytes,
        files: {
          if (old != null)
            idea.path: appendSection(old, section!, oldPitch: idea.summary),
        },
        message: kind == BugKind.feature
            ? 'Feature for ${idea.id} ${idea.title}: $title'
            : 'Bug in ${idea.id} ${idea.title}: $title',
      );
    });
    return bug;
  }

  /// The bugs in ideas.db as last pulled.
  Future<List<Bug>> bugs() async {
    if (!await cachedDb.exists()) return const [];
    return readBugs(await cachedDb.readAsBytes(), temp: temp);
  }

  /// The text of [idea]'s spec in the tree [treeSha] (the idea's title and
  /// pitch when the file is not there).
  Future<String> _specIn(Idea idea, String treeSha) async {
    final all = await api.get(_path('git/trees/$treeSha?recursive=1'));
    for (final e in all['tree'] as List) {
      if (e case {'path': final String p, 'sha': final String sha}
          when p == idea.path) {
        return utf8.decode(
          GitHubApi.check(
            await api.send('GET', _path('git/blobs/$sha'), null, {
              'Accept': 'application/vnd.github.raw',
            }),
            hint: _hint,
          ).bodyBytes,
        );
      }
    }
    return '# ${idea.title}\n\n> ${idea.summary}\n';
  }

  /// Makes [edit] on the newest ideas.db and commits it, with any files it
  /// brings; started over when the branch moved in between. With [create],
  /// `main` must have no ideas.db yet and [edit] gets no bytes.
  Future<({String sha, _Edit edit})?> _commit(
    Future<_Edit?> Function(
      Uint8List db,
      ({String sha, List<Object?> entries}) tree,
    )
    edit, {
    bool create = false,
  }) async {
    api.requireToken();
    for (var attempt = 1; ; attempt++) {
      try {
        return await _commitOnce(edit, create: create);
      } on _Moved {
        if (attempt >= 4) {
          throw GitHubException(
            '$fullName keeps changing under the commit. Try again.',
          );
        }
      }
    }
  }

  Future<({String sha, _Edit edit})?> _commitOnce(
    Future<_Edit?> Function(
      Uint8List db,
      ({String sha, List<Object?> entries}) tree,
    )
    edit, {
    required bool create,
  }) async {
    final head = await _head();
    final tree = await _treeOf(head);
    final Uint8List db;
    if (create) {
      if (_hasDb(tree.entries)) {
        throw const GitHubException(
          'Not set up: the repository already has ideas.db.',
        );
      }
      db = Uint8List(0);
    } else {
      db = await _db(_blobIn(tree.entries));
    }
    final made = await edit(db, tree);
    if (made == null) return null;

    final dbBlob = await _blob(made.db);
    final entries = [
      {'path': dbPath, 'mode': '100644', 'type': 'blob', 'sha': dbBlob},
      for (final f in made.files.entries)
        {
          'path': f.key,
          'mode': '100644',
          'type': 'blob',
          'sha': await _blob(utf8.encode(f.value)),
        },
    ];
    final newTree = await api.post(_path('git/trees'), {
      'base_tree': tree.sha,
      'tree': entries,
    });
    final commit = await api.post(_path('git/commits'), {
      'message': '${made.message}\n\nFrom the App Factory phone app.',
      'tree': newTree['sha'],
      'parents': [head],
    });
    final sha = commit['sha'] as String;
    final moved = await api.send('PATCH', _path('git/refs/heads/$branch'), {
      'sha': sha,
      'force': false,
    });
    if (moved.statusCode == 422) throw _Moved();
    GitHubApi.check(moved, hint: _hint);
    await _keep(dbBlob, made.db);
    return (sha: sha, edit: made);
  }

  Future<String> _blob(List<int> bytes) async {
    final r = await api.post(_path('git/blobs'), {
      'content': base64Encode(bytes),
      'encoding': 'base64',
    });
    return r['sha'] as String;
  }

  /// The text of the file at [path] on the branch (an idea's spec).
  Future<String> readText(String path) async {
    api.requireToken();
    final encoded = path.split('/').map(Uri.encodeComponent).join('/');
    final r = await api.send(
      'GET',
      _path('contents/$encoded?ref=$branch'),
      null,
      {'Accept': 'application/vnd.github.raw'},
    );
    return utf8.decode(GitHubApi.check(r, hint: _hint).bodyBytes);
  }

  /// M55 C2: the app icon the factory puts in the ideas repo for a
  /// delivered idea, `icons/<idea-id>.png`; null when there is none. Read
  /// only (a contents GET); kept in the cache for when GitHub cannot be
  /// reached, and dropped there when the repo has none.
  Future<Uint8List?> readIcon(String ideaId) async {
    api.requireToken();
    final file = iconFile(ideaId);
    final r = await api.send(
      'GET',
      _path('contents/icons/${Uri.encodeComponent(ideaId)}.png?ref=$branch'),
      null,
      {'Accept': 'application/vnd.github.raw'},
    );
    if (r.statusCode == 404) {
      if (await file.exists()) await file.delete();
      return null;
    }
    final bytes = GitHubApi.check(r, hint: _hint).bodyBytes;
    await file.parent.create(recursive: true);
    final tmp = File('${file.path}.tmp');
    await tmp.writeAsBytes(bytes, flush: true);
    await tmp.rename(file.path);
    return bytes;
  }

  /// The cached copy of an idea's app icon (from the last [readIcon]).
  File iconFile(String ideaId) =>
      File('${cache.path}/icons/${Uri.encodeComponent(ideaId)}.png');

  /// The cached icon, or null.
  Future<Uint8List?> cachedIcon(String ideaId) async {
    final file = iconFile(ideaId);
    return await file.exists() ? file.readAsBytes() : null;
  }

  Future<String> _head() async {
    final r = await api.send('GET', _path('git/ref/heads/$branch'));
    final ref = (GitHubApi.json(GitHubApi.check(r, hint: _hint)) as Map);
    return (ref['object'] as Map)['sha'] as String;
  }

  Future<({String sha, List<Object?> entries})> _treeOf(String commit) async {
    final c = await api.get(_path('git/commits/$commit'));
    final sha = (c['tree'] as Map)['sha'] as String;
    final tree = await api.get(_path('git/trees/$sha'));
    return (sha: sha, entries: tree['tree'] as List<Object?>);
  }

  static bool _hasDb(List<Object?> entries) =>
      entries.any((item) => item is Map && item['path'] == dbPath);

  String _blobIn(List<Object?> entries) {
    for (final item in entries) {
      if (item case {'path': dbPath, 'sha': final String sha}) return sha;
    }
    throw GitHubException('$dbPath is not on $fullName\'s $branch branch.');
  }

  /// ideas.db with blob id [sha], from the cache when it matches.
  Future<Uint8List> _db(String sha) async {
    final shaFile = File('${cachedDb.path}.sha');
    if (await cachedDb.exists() &&
        await shaFile.exists() &&
        (await shaFile.readAsString()).trim() == sha) {
      return cachedDb.readAsBytes();
    }
    final r = await api.send('GET', _path('git/blobs/$sha'), null, {
      'Accept': 'application/vnd.github.raw',
    });
    final bytes = GitHubApi.check(r, hint: _hint).bodyBytes;
    await _keep(sha, bytes);
    return bytes;
  }

  /// Writes the file before its blob id, each through a temporary file: a
  /// half-written copy is never taken for the real one.
  Future<void> _keep(String sha, Uint8List bytes) async {
    await cache.create(recursive: true);
    final shaFile = File('${cachedDb.path}.sha');
    if (await shaFile.exists()) await shaFile.delete();
    final tmp = File('${cachedDb.path}.tmp');
    await tmp.writeAsBytes(bytes, flush: true);
    await tmp.rename(cachedDb.path);
    await shaFile.writeAsString(sha, flush: true);
  }
}

/// The branch moved between reading and committing.
class _Moved implements Exception {}

/// What a commit changes: ideas.db, other files (path → text), and why.
class _Edit {
  const _Edit({
    required this.db,
    required this.message,
    this.files = const {},
    this.result,
  });

  final Uint8List db;
  final Map<String, String> files;
  final String message;

  /// The idea added, for [IdeasRepo.add].
  final Idea? result;
}
