// Source: Idea to Repo, test/github_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';

import 'fake_github.dart';
import 'fixtures.dart';

void main() {
  late Directory dir;
  late FakeGitHub gh;
  late IdeasRepo ideas;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('github_test');
    gh = FakeGitHub(smallDb(dir));
    final api = GitHubApi(token: 'tok', client: gh.client);
    ideas = IdeasRepo(
      api: api,
      cache: Directory('${dir.path}/cache'),
      owner: 'someone',
      repo: 'ideas',
    );
  });
  tearDown(() => dir.deleteSync(recursive: true));

  Future<Idea> idea(String id) async =>
      (await readIdeas(gh.db, temp: dir)).firstWhere((i) => i.id == id);

  group('ideas repo', () {
    test('pulls ideas.db once, then from the cache until it changes', () async {
      expect(await ideas.pull(), gh.db);
      await ideas.pull();
      expect(gh.dbDownloads, 1);
      gh.commitElsewhere(smallDb(dir));
      await ideas.pull();
      expect(gh.dbDownloads, 2);
      expect(ideas.cachedDb.readAsBytesSync(), gh.db);
    });

    test('a missing token is said plainly', () async {
      final noToken = IdeasRepo(
        api: GitHubApi(token: ' ', client: gh.client),
        cache: dir,
        owner: 'someone',
        repo: 'ideas',
      );
      await expectLater(
        noToken.pull(),
        throwsA(
          isA<GitHubException>().having(
            (e) => e.message,
            'message',
            GitHubException.noToken,
          ),
        ),
      );
    });
  });

  group('adding an idea', () {
    test('ideas.db and the spec go up in one commit', () async {
      final before = gh.head;
      final added = await ideas.add(
        const NewIdea(
          name: 'Kettle Song',
          slug: 'kettle-song',
          folder: 'personal',
          pitch: 'Counts down.',
        ),
        (idea) => '# ${idea.title}\n\n- **Ledger id:** ${idea.id}\n',
      );
      expect(added.id, 'idea-005');
      expect(gh.commits[gh.head]!['parents'], [before]);
      expect(
        gh.messages.single,
        startsWith('Add idea-005 Kettle Song to personal'),
      );
      final tree = gh.trees[gh.commits[gh.head]!['tree']]!;
      expect(
        String.fromCharCodes(gh.blobs[tree['personal/kettle-song.md']]!),
        '# Kettle Song\n\n- **Ledger id:** idea-005\n',
      );
      expect(tree['personal/rocket-garden.md'], 'b-spec', reason: 'kept');
      expect((await idea('idea-005')).status, IdeaStatus.pending);
    });

    test('a spec file already in the repo is never overwritten', () async {
      final added = await ideas.add(
        const NewIdea(
          name: 'Rocket Garden',
          slug: 'rocket-garden',
          folder: 'personal',
          pitch: 'Again.',
        ),
        (idea) => 'new',
      );
      expect(added.path, 'personal/rocket-garden-2.md');
      final tree = gh.trees[gh.commits[gh.head]!['tree']]!;
      expect(tree['personal/rocket-garden.md'], 'b-spec');
    });

    test(
      'when another commit adds one meanwhile, the next id is taken',
      () async {
        final theirs = (await addIdea(
          gh.db,
          const NewIdea(
            name: 'Theirs',
            slug: 'theirs',
            folder: 'personal',
            pitch: 'x',
          ),
          today: '2026-11-25',
          temp: dir,
        )).$1;
        gh.beforeMove = () => gh.commitElsewhere(theirs);
        final added = await ideas.add(
          const NewIdea(
            name: 'Mine',
            slug: 'mine',
            folder: 'personal',
            pitch: 'y',
          ),
          (idea) => idea.id,
        );
        expect(added.id, 'idea-006');
        expect((await idea('idea-005')).title, 'Theirs');
        final tree = gh.trees[gh.commits[gh.head]!['tree']]!;
        expect(
          String.fromCharCodes(gh.blobs[tree['personal/mine.md']]!),
          'idea-006',
        );
      },
    );
  });
}
