// Source: Idea to Repo, lib/ideas/ideas_db.dart (commit f6dc56b). Changed for App Factory.
// Reads and changes the bytes of the ideas repository's ideas.db: the
// `ideas` table, and the `bugs` table of fixes and features asked for. App
// Factory's engine reads both.
import 'dart:io';
import 'dart:typed_data';

import 'package:sqlite3/sqlite3.dart';

import 'bug.dart';
import 'idea.dart';

/// Every idea in [db], newest first.
Future<List<Idea>> readIdeas(Uint8List db, {required Directory temp}) =>
    _withFile(db, temp, (database, _) async {
      // pending_update is in some older ideas.db files; read when there.
      final hasPending = database
          .select('PRAGMA table_info(ideas)')
          .any((c) => c['name'] == 'pending_update');
      final rows = database.select(
        'SELECT id, name, display_name, slug, folder, path, summary, status, '
        'merged_into, repo_url, logged_on, updated_on, note, ledger_label, '
        '${hasPending ? 'pending_update' : 'NULL AS pending_update'} '
        'FROM ideas',
      );
      final ideas = [
        for (final r in rows)
          Idea(
            id: r['id'] as String,
            name: r['name'] as String,
            displayName: r['display_name'] as String?,
            slug: r['slug'] as String,
            folder: r['folder'] as String,
            path: r['path'] as String,
            summary: r['summary'] as String,
            status: IdeaStatus.fromDb(r['status'] as String?),
            mergedInto: r['merged_into'] as String?,
            repoUrl: r['repo_url'] as String?,
            loggedOn: r['logged_on'] as String,
            updatedOn: r['updated_on'] as String,
            note: r['note'] as String?,
            ledgerLabel: r['ledger_label'] as String?,
            pendingUpdate: r['pending_update'] as String?,
          ),
      ];
      ideas.sort((a, b) {
        final byDate = b.loggedOn.compareTo(a.loggedOn);
        return byDate != 0 ? byDate : b.id.compareTo(a.id);
      });
      return ideas;
    });

/// Runs [body] on a copy of [db] in [temp], deleted afterwards.
Future<T> _withFile<T>(
  Uint8List db,
  Directory temp,
  Future<T> Function(Database database, File file) body,
) async {
  await temp.create(recursive: true);
  final file = File(
    '${temp.path}/ideas-${DateTime.now().microsecondsSinceEpoch}.db',
  );
  await file.writeAsBytes(db, flush: true);
  final database = sqlite3.open(file.path);
  try {
    return await body(database, file);
  } finally {
    // Closing twice is harmless; body may have closed it to read the file.
    database.close();
    for (final f in [
      file,
      File('${file.path}-journal'),
      File('${file.path}-wal'),
      File('${file.path}-shm'),
    ]) {
      if (await f.exists()) await f.delete();
    }
  }
}

/// Today as `YYYY-MM-DD`, in local time.
String todayString([DateTime? now]) {
  final d = now ?? DateTime.now();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.year}-${two(d.month)}-${two(d.day)}';
}

/// A new idea, before it has an id.
class NewIdea {
  const NewIdea({
    required this.name,
    required this.slug,
    required this.folder,
    required this.pitch,
  });

  final String name;

  /// Wanted slug; made unique on adding.
  final String slug;

  /// personal, portfolio or throwaway.
  final String folder;

  /// The one-line pitch (the `summary` column, shown in the README tables).
  final String pitch;
}

/// The next free `idea-NNN` among [ids].
String nextIdeaId(Iterable<String> ids) {
  var max = 0;
  for (final id in ids) {
    final n = RegExp(r'^idea-(\d+)$').firstMatch(id)?.group(1);
    if (n != null && int.parse(n) > max) max = int.parse(n);
  }
  return 'idea-${(max + 1).toString().padLeft(3, '0')}';
}

/// File names the engine never reads as a spec (hard rule 6): taken.
const reservedSlugs = {'readme', 'claude', 'agents'};

/// [wanted] made a valid slug, and unique among [taken] (`-2`, `-3`, …).
/// `readme`, `claude` and `agents` count as taken.
String uniqueSlug(String wanted, Set<String> taken) {
  var base = wanted
      .toLowerCase()
      .replaceAll(RegExp(r'[^a-z0-9]+'), '-')
      .replaceAll(RegExp(r'^-+|-+$'), '');
  if (base.isEmpty) base = 'idea';
  if (base.length > 60) {
    base = base.substring(0, 60).replaceAll(RegExp(r'-+$'), '');
  }
  bool used(String s) => taken.contains(s) || reservedSlugs.contains(s);
  var slug = base;
  for (var n = 2; used(slug); n++) {
    slug = '$base-$n';
  }
  return slug;
}

/// [db] with [idea] added as a pending row: the next `idea-NNN`, a unique
/// slug, its spec's path, logged [today], last in the order.
Future<(Uint8List, Idea)> addIdea(
  Uint8List db,
  NewIdea idea, {
  required String today,
  required Directory temp,
  Set<String> takenPaths = const {},
}) => _withFile(db, temp, (database, file) async {
  const folders = {'personal', 'portfolio', 'throwaway'};
  if (!folders.contains(idea.folder)) {
    throw ArgumentError('Unknown folder ${idea.folder}.');
  }
  final rows = database.select('SELECT id, slug, path FROM ideas');
  final id = nextIdeaId([for (final r in rows) r['id'] as String]);
  final taken = {
    for (final r in rows) r['slug'] as String,
    for (final r in rows) _stem(r['path'] as String),
    for (final p in takenPaths) _stem(p),
  };
  final slug = uniqueSlug(idea.slug.isEmpty ? idea.name : idea.slug, taken);
  final path = '${idea.folder}/$slug.md';
  final order =
      (database
              .select('SELECT COALESCE(MAX(sort_order), 0) AS m FROM ideas')
              .single['m']
          as int) +
      1;
  database.execute(
    'INSERT INTO ideas (id, name, slug, folder, path, summary, status, '
    'logged_on, updated_on, display_name, ledger_label, sort_order) '
    "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
    [
      id,
      idea.name,
      slug,
      idea.folder,
      path,
      idea.pitch,
      today,
      today,
      idea.name,
      id,
      order,
    ],
  );
  database.close();
  return (
    await file.readAsBytes(),
    Idea(
      id: id,
      name: idea.name,
      displayName: idea.name,
      slug: slug,
      folder: idea.folder,
      path: path,
      summary: idea.pitch,
      status: IdeaStatus.pending,
      loggedOn: today,
      updatedOn: today,
      ledgerLabel: id,
    ),
  );
});

/// `personal/x.md` → `x`.
String _stem(String path) =>
    path.split('/').last.replaceFirst(RegExp(r'\.md$'), '');

// ---- a new ideas.db, and its text -------------------------------------------

/// The `ideas` table, as in the ideas repositories the engine reads.
const _createIdeas = '''
CREATE TABLE ideas (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  slug TEXT NOT NULL,
  folder TEXT NOT NULL CHECK (folder IN ('personal','portfolio','throwaway')),
  path TEXT NOT NULL,
  summary TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','in_progress','done','merged')),
  merged_into TEXT,
  repo_url TEXT,
  logged_on TEXT NOT NULL,
  updated_on TEXT NOT NULL,
  note TEXT,
  display_name TEXT,
  ledger_label TEXT,
  rank TEXT,
  sort_order INTEGER NOT NULL
)''';

/// A new ideas.db: the `ideas` and `bugs` tables, no rows. The engine's
/// first poll of it fixes both its baselines at 0, so the first idea and
/// the first request arrive (ADR-020 section 5).
Future<Uint8List> emptyIdeasDb({required Directory temp}) async {
  await temp.create(recursive: true);
  final file = File(
    '${temp.path}/new-${DateTime.now().microsecondsSinceEpoch}.db',
  );
  final database = sqlite3.open(file.path);
  try {
    database.execute(_createIdeas);
    database.execute(_createBugs.replaceFirst(' IF NOT EXISTS', ''));
  } finally {
    database.close();
  }
  try {
    return await file.readAsBytes();
  } finally {
    await file.delete();
  }
}

/// [db] as text, for the golden test (ADR-020 section 5): the `CREATE`
/// statements, tables by name, each on one line; then one `INSERT` per row,
/// tables by name and rows by rowid. `NULL`, bare integers, reals as Dart
/// prints them, text in single quotes (`'` doubled, newlines kept). Each
/// statement ends with `;`, the text with a newline.
Future<String> dumpSql(Uint8List db, {required Directory temp}) =>
    _withFile(db, temp, (database, _) async {
      final tables = database.select(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name",
      );
      final b = StringBuffer();
      for (final t in tables) {
        final sql = (t['sql'] as String).replaceAll(RegExp(r'\s*\n\s*'), ' ');
        b.writeln('$sql;');
      }
      for (final t in tables) {
        final name = t['name'] as String;
        final quoted = '"${name.replaceAll('"', '""')}"';
        for (final row in database.select(
          'SELECT * FROM $quoted ORDER BY rowid',
        )) {
          final values = [for (final v in row.values) sqlValue(v)];
          b.writeln('INSERT INTO $name VALUES (${values.join(', ')});');
        }
      }
      return b.toString();
    });

/// One value as SQL text.
String sqlValue(Object? v) => switch (v) {
  null => 'NULL',
  int() => '$v',
  double() => '$v',
  String() => "'${v.replaceAll("'", "''")}'",
  List<int>() =>
    "X'${v.map((x) => x.toRadixString(16).padLeft(2, '0')).join()}'",
  _ => throw ArgumentError('No SQL text for ${v.runtimeType}.'),
};

// ---- bugs ------------------------------------------------------------------

/// The `bugs` table, made here when it is not there yet.
const _createBugs = '''
CREATE TABLE IF NOT EXISTS bugs (
  id INTEGER PRIMARY KEY,
  idea_id TEXT NOT NULL REFERENCES ideas(id),
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  reported_on TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open', 'synced', 'fixed')),
  synced_to_repo_on TEXT,
  kind TEXT NOT NULL DEFAULT 'bug'
)''';

/// Does [database]'s `bugs` table have the `kind` column (older
/// tables have none)?
bool _hasKind(Database database) =>
    database.select('PRAGMA table_info(bugs)').any((r) => r['name'] == 'kind');

/// Every bug in [db], oldest first (none when it has no `bugs` table).
Future<List<Bug>> readBugs(Uint8List db, {required Directory temp}) =>
    _withFile(db, temp, (database, _) async {
      final has = database.select(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'bugs'",
      );
      if (has.isEmpty) return const <Bug>[];
      final kind = _hasKind(database) ? 'kind' : "'bug' AS kind";
      return [
        for (final r in database.select(
          'SELECT id, idea_id, title, description, reported_on, status, '
          'synced_to_repo_on, $kind FROM bugs ORDER BY reported_on, id',
        ))
          Bug(
            id: r['id'] as int,
            ideaId: r['idea_id'] as String,
            title: r['title'] as String,
            description: r['description'] as String,
            reportedOn: r['reported_on'] as String,
            status: BugStatus.fromDb(r['status'] as String?),
            syncedOn: r['synced_to_repo_on'] as String?,
            kind: BugKind.fromDb(r['kind'] as String?),
          ),
      ];
    });

/// [db] with a new open bug (or, by [kind], feature) for [ideaId] (and the
/// idea's `updated_on` set to [today]); the bytes and the bug. A table from
/// before features gets the `kind` column; its rows are bugs.
Future<(Uint8List, Bug)> addBug(
  Uint8List db,
  String ideaId, {
  required String title,
  required String description,
  required String today,
  required Directory temp,
  BugKind kind = BugKind.bug,
}) => _withFile(db, temp, (database, file) async {
  final rows = database.select('SELECT id FROM ideas WHERE id = ?', [ideaId]);
  if (rows.isEmpty) throw StateError('$ideaId is not in ideas.db.');
  database.execute(_createBugs);
  if (!_hasKind(database)) {
    database.execute(
      "ALTER TABLE bugs ADD COLUMN kind TEXT NOT NULL DEFAULT 'bug'",
    );
  }
  database.execute(
    'INSERT INTO bugs (idea_id, title, description, reported_on, status, '
    "kind) VALUES (?, ?, ?, ?, 'open', ?)",
    [ideaId, title, description, today, kind.name],
  );
  final id = database.lastInsertRowId;
  database.execute('UPDATE ideas SET updated_on = ? WHERE id = ?', [
    today,
    ideaId,
  ]);
  database.close();
  return (
    await file.readAsBytes(),
    Bug(
      id: id,
      ideaId: ideaId,
      title: title,
      description: description,
      reportedOn: today,
      status: BugStatus.open,
      kind: kind,
    ),
  );
});
