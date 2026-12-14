// Setting up the ideas repository (M17 C7, ADR-020 sections 3 and 5): Check,
// and the empty ideas.db committed on main through the git data API.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/github/repo_setup.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sqlite3/sqlite3.dart';

import 'fake_github.dart';
import 'fixtures.dart';

const token = 'github_pat_canary1';
const refusedWrite = 'Resource not accessible by personal access token';

void main() {
  late Directory dir;
  late FakeGitHub gh;
  late SettingsController settings;

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('repo_setup_test');
    gh = FakeGitHub.readmeOnly(name: 'ideas-test')..token = token;
    settings = SettingsController(
      MemorySettingsStore(
        const AppSettings(ideasRepo: 'someone/ideas-test', gitHubToken: token),
      ),
    );
    await settings.load();
  });
  tearDown(() => dir.deleteSync(recursive: true));

  RepoSetup setup({String t = token}) => RepoSetup(
    IdeasRepo(
      api: GitHubApi(token: t, client: gh.client),
      cache: Directory('${dir.path}/cache'),
      owner: 'someone',
      repo: 'ideas-test',
    ),
    settings: settings,
  );

  /// The tables of [db] and how many rows each has.
  Map<String, int> tables(Uint8List db) {
    final f = File('${dir.path}/look-${db.length}.db')..writeAsBytesSync(db);
    final d = sqlite3.open(f.path);
    try {
      return {
        for (final r in d.select(
          "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name",
        ))
          r['name'] as String:
              d.select('SELECT COUNT(*) AS n FROM "${r['name']}"').single['n']
                  as int,
      };
    } finally {
      d.close();
      f.deleteSync();
    }
  }

  group('check', () {
    test('a repository GitHub does not show: notFound', () async {
      gh.exists = false;
      final s = setup();
      expect(await s.check(), RepoState.notFound);
      expect(s.message, contains('not found, or the token cannot see it'));
      expect(settings.value.checkedRepo, isEmpty);
    });

    test('no main branch: notFound, with the README note', () async {
      gh.hasMain = false;
      final s = setup();
      expect(await s.check(), RepoState.notFound);
      expect(s.message, contains('main branch with a first commit'));
      expect(s.message, contains('README'));
    });

    test('a token that cannot push: readOnly', () async {
      gh.canPush = false;
      final s = setup();
      expect(await s.check(), RepoState.readOnly);
      expect(s.message, contains('token cannot write'));
    });

    test('a read-only fine-grained token whose user may push: readOnly, '
        'found by one empty blob', () async {
      // permissions.push shows the user's role, not the token's grant.
      gh = FakeGitHub(smallDb(dir), name: 'ideas-test')
        ..token = token
        ..canWrite = false;
      await settings.update(
        settings.value.copyWith(checkedRepo: 'someone/ideas-test'),
      );
      final s = setup();
      expect(await s.check(), RepoState.readOnly);
      expect(
        s.message,
        contains('The token cannot write to someone/ideas-test'),
      );
      expect(settings.value.checkedRepo, isEmpty);
      final writes = [
        for (final r in gh.requests)
          if (r.method != 'GET') '${r.method} ${r.url.path}',
      ];
      expect(writes, ['POST /repos/someone/ideas-test/git/blobs']);
      expect(jsonDecode(gh.requests.last.body), {
        'content': '',
        'encoding': 'base64',
      });
      expect(gh.head, 'c0', reason: 'nothing committed');
    });

    test('the write probe is one empty blob, and nothing else', () async {
      final s = setup();
      expect(await s.check(), RepoState.noIdeasDb);
      final writes = [
        for (final r in gh.requests)
          if (r.method != 'GET') '${r.method} ${r.url.path}',
      ];
      expect(writes, ['POST /repos/someone/ideas-test/git/blobs']);
      expect(gh.head, 'c0');
    });

    test('a check for a token replaced meanwhile stores nothing', () async {
      gh = FakeGitHub(smallDb(dir), name: 'ideas-test')..token = token;
      final s = setup();
      // The token is replaced while Check runs.
      final running = s.check();
      await settings.setGitHubToken('github_pat_canary2');
      expect(await running, RepoState.ready);
      expect(settings.value.checkedRepo, isEmpty);
      expect(settings.value.gitHubToken, 'github_pat_canary2');
    });

    test('a check for a repository changed meanwhile stores nothing', () async {
      gh = FakeGitHub(smallDb(dir), name: 'ideas-test')..token = token;
      final s = setup();
      final running = s.check();
      await settings.setIdeasRepo('someone/other');
      expect(await running, RepoState.ready);
      expect(settings.value.checkedRepo, isEmpty);
    });

    for (final (status, reason) in [
      (401, 'Bad credentials'),
      (403, 'Forbidden'),
    ]) {
      test(
        'a check GitHub refuses ($status) clears the stored check',
        () async {
          await settings.update(
            settings.value.copyWith(checkedRepo: 'someone/ideas-test'),
          );
          gh.failNextWith['GET repos/someone/ideas-test'] = (status, reason);
          final s = setup();
          await expectLater(s.check(), throwsA(isA<GitHubException>()));
          expect(settings.value.checkedRepo, isEmpty);
          expect(s.state, RepoState.notFound);
          expect(s.message, contains(reason));
        },
      );
    }

    test('main without ideas.db: noIdeasDb', () async {
      final s = setup();
      expect(await s.check(), RepoState.noIdeasDb);
      expect(settings.value.checkedRepo, isEmpty);
    });

    test('main with ideas.db: ready, and the check is stored', () async {
      gh = FakeGitHub(smallDb(dir), name: 'ideas-test')..token = token;
      final s = setup();
      expect(await s.check(), RepoState.ready);
      expect(settings.value.checkedRepo, 'someone/ideas-test');
      expect(settings.value.missing, isNot(contains('the repository check')));
    });

    test('a classic token: notFineGrained, nothing sent', () async {
      gh.token = 'ghp_canary1';
      final s = setup(t: 'ghp_canary1');
      expect(await s.check(), RepoState.notFineGrained);
      expect(s.message, contains('a fine-grained token'));
      expect(gh.requests, isEmpty);
    });
  });

  group('createIdeasDb', () {
    test('one commit on main adds exactly an empty ideas.db', () async {
      final s = setup();
      expect(await s.check(), RepoState.noIdeasDb);
      gh.requests.clear();
      await s.createIdeasDb();
      expect(gh.files().keys.toSet(), {'README.md', 'ideas.db'});
      expect(gh.fileText('README.md'), '# ideas-test\n');
      expect(tables(gh.db), {'bugs': 0, 'ideas': 0});
      expect(gh.commits[gh.head]!['parents'], ['c0']);
      expect(gh.messages, [
        'Set up ideas.db\n\nFrom the App Factory phone app.',
      ]);
      final writes = [
        for (final r in gh.requests)
          if (r.method != 'GET') '${r.method} ${r.url.path}',
      ];
      expect(writes, [
        'POST /repos/someone/ideas-test/git/blobs',
        'POST /repos/someone/ideas-test/git/trees',
        'POST /repos/someone/ideas-test/git/commits',
        'PATCH /repos/someone/ideas-test/git/refs/heads/main',
      ]);
      final patch = gh.requests.last;
      expect(jsonDecode(patch.body)['force'], isFalse);
      expect(s.state, RepoState.ready);
      expect(settings.value.checkedRepo, 'someone/ideas-test');
      // The engine reads both tables with their columns.
      final f = File('${dir.path}/new.db')..writeAsBytesSync(gh.db);
      final d = sqlite3.open(f.path);
      final ideas = [
        for (final c in d.select('PRAGMA table_info(ideas)')) c['name'],
      ];
      final bugs = [
        for (final c in d.select('PRAGMA table_info(bugs)')) c['name'],
      ];
      d.close();
      expect(ideas, [
        'id',
        'name',
        'slug',
        'folder',
        'path',
        'summary',
        'status',
        'merged_into',
        'repo_url',
        'logged_on',
        'updated_on',
        'note',
        'display_name',
        'ledger_label',
        'rank',
        'sort_order',
      ]);
      expect(bugs, [
        'id',
        'idea_id',
        'title',
        'description',
        'reported_on',
        'status',
        'synced_to_repo_on',
        'kind',
      ]);
    });

    test('main moved and has ideas.db now: stops, commits nothing', () async {
      final s = setup();
      expect(await s.check(), RepoState.noIdeasDb);
      final theirs = await emptyIdeasDb(temp: dir);
      gh.beforeMove = () => gh.commitFilesElsewhere({'ideas.db': theirs});
      await expectLater(
        s.createIdeasDb(),
        throwsA(
          isA<GitHubException>().having(
            (e) => e.message,
            'message',
            contains('the repository already has ideas.db'),
          ),
        ),
      );
      final elsewhere = gh.head;
      expect(gh.commits[elsewhere]!['parents'], ['c0']);
      expect(gh.db, theirs);
    });

    test('a write refused for a read-only token: readOnly', () async {
      final s = setup();
      expect(await s.check(), RepoState.noIdeasDb);
      // As if it had passed before: the refused write clears it.
      await settings.update(
        settings.value.copyWith(checkedRepo: 'someone/ideas-test'),
      );
      gh.failNextWith['POST repos/someone/ideas-test/git/blobs'] = (
        403,
        refusedWrite,
      );
      Object? error;
      try {
        await s.createIdeasDb();
      } on GitHubException catch (e) {
        error = e;
      }
      expect(s.state, RepoState.readOnly);
      expect(s.message, contains('token cannot write'));
      expect((error! as GitHubException).message, s.message);
      expect(settings.value.checkedRepo, isEmpty);
      expect(gh.head, 'c0');
    });
  });

  test('no PUT is ever sent', () async {
    final s = setup();
    await s.check();
    await s.createIdeasDb();
    await s.check();
    expect(gh.requests, isNotEmpty);
    expect(gh.requests.where((r) => r.method == 'PUT'), isEmpty);
    expect(gh.requests.where((r) => r.method == 'DELETE'), isEmpty);
  });
}
