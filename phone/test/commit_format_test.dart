// The commit of an idea (M17 C8, ADR-020 section 5): exactly what the
// engine's intake reads, on main, never forced.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sqlite3/sqlite3.dart';

import 'fake_github.dart';
import 'fixtures.dart';

DateTime clock() => DateTime(2026, 12, 9, 10);

const draft = IdeaDraft(
  name: 'Tea Counter',
  slug: 'tea-counter',
  folder: 'throwaway',
  pitch: 'An app that counts cups of tea.',
  summary: 'The person wants to count the cups of tea they drink.',
);

final specPath = RegExp(r'^(personal|portfolio|throwaway)/[a-z0-9-]+\.md$');

void main() {
  late Directory dir;
  late FakeGitHub gh;
  late IdeasRepo ideas;
  late Catalog catalog;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('commit_format_test');
    gh = FakeGitHub(smallDb(dir), name: 'ideas-test');
    ideas = IdeasRepo(
      api: GitHubApi(token: 'tok', client: gh.client),
      cache: Directory('${dir.path}/cache'),
      owner: 'someone',
      repo: 'ideas-test',
      now: clock,
    );
    catalog = Catalog(() => GitHubBackend(ideas: ideas), now: clock);
  });
  tearDown(() => dir.deleteSync(recursive: true));

  /// The rows of [db]'s `ideas` table.
  List<Map<String, Object?>> rows(Uint8List db) {
    final f = File('${dir.path}/look.db')..writeAsBytesSync(db);
    final d = sqlite3.open(f.path);
    try {
      return [
        for (final r in d.select('SELECT * FROM ideas ORDER BY rowid'))
          {for (final c in r.keys) c: r[c]},
      ];
    } finally {
      d.close();
      f.deleteSync();
    }
  }

  /// Paths whose blob differs between main's tree now and [before].
  Set<String> changed(Map<String, Uint8List> before) {
    final now = gh.files();
    return {
      for (final p in {...before.keys, ...now.keys})
        if (before[p] == null || now[p] == null || !_same(before[p]!, now[p]!))
          p,
    };
  }

  test('one commit on main, changing exactly ideas.db and the spec', () async {
    final before = gh.files();
    final head = gh.head;
    final added = await catalog.add(draft, words: 'count my tea\nper day');
    expect(gh.commits[gh.head]!['parents'], [head]);
    expect(gh.messages, hasLength(1));
    expect(changed(before), {'ideas.db', 'throwaway/tea-counter.md'});

    final row = rows(gh.db).last;
    expect(row['id'], 'idea-005');
    expect(added.id, 'idea-005');
    expect(row['status'], 'pending');
    expect(row['folder'], 'throwaway');
    expect(row['path'], 'throwaway/tea-counter.md');
    expect(specPath.hasMatch(row['path']! as String), isTrue);
    expect(row['path'] as String, startsWith('${row['folder']}/'));
    expect(row['name'], 'Tea Counter');
    expect(row['display_name'], 'Tea Counter');
    expect(row['logged_on'], '2026-12-09');

    final spec = gh.fileText('throwaway/tea-counter.md')!;
    expect(
      spec,
      contains('- **Logged:** 9 Dec 2026, from the App Factory phone app'),
    );
    final headings = [
      for (final l in spec.split('\n'))
        if (l.startsWith('## ')) l,
    ];
    expect(headings.last, '## In their words');
    expect(spec, isNot(contains('His words')));
    expect(spec.trimRight(), endsWith('> count my tea\n> per day'));
  });

  test('the first idea in an empty ideas.db is idea-001', () async {
    final empty = await emptyIdeasDb(temp: dir);
    gh = FakeGitHub(empty, name: 'ideas-test');
    ideas = IdeasRepo(
      api: GitHubApi(token: 'tok', client: gh.client),
      cache: Directory('${dir.path}/cache2'),
      owner: 'someone',
      repo: 'ideas-test',
      now: clock,
    );
    final added = await ideas.add(
      const NewIdea(
        name: 'Tea Counter',
        slug: '',
        folder: 'throwaway',
        pitch: 'x',
      ),
      (_) => '# Tea Counter\n',
    );
    expect(added.id, 'idea-001');
  });

  test('reserved and taken names get another slug', () async {
    gh.commitFilesElsewhere({
      'portfolio/sky-lamp.md': Uint8List.fromList(utf8.encode('# Sky Lamp\n')),
    });
    Future<String> slugOf(String name, String folder) async {
      final added = await ideas.add(
        NewIdea(name: name, slug: '', folder: folder, pitch: 'x'),
        (i) => '# ${i.title}\n',
      );
      expect(specPath.hasMatch(added.path), isTrue, reason: added.path);
      return added.slug;
    }

    expect(await slugOf('Readme', 'personal'), 'readme-2');
    expect(await slugOf('CLAUDE', 'portfolio'), 'claude-2');
    expect(await slugOf('agents', 'throwaway'), 'agents-2');
    expect(await slugOf('Rocket Garden', 'portfolio'), 'rocket-garden-2');
    expect(await slugOf('Sky Lamp', 'throwaway'), 'sky-lamp-2');
    expect(uniqueSlug('README', {}), 'readme-2');
    expect(uniqueSlug('x' * 80, {}).length, 60);
  });

  test('a spec above 900 KB is refused before any request', () async {
    final words = 'tea ' * (240 * 1024);
    await expectLater(
      catalog.add(draft, words: words),
      throwsA(
        isA<GitHubException>().having(
          (e) => e.message,
          'message',
          contains('900 KB'),
        ),
      ),
    );
    expect(gh.requests, isEmpty);
  });

  test('main moved in between: started over from the new head', () async {
    final other = smallDb(dir);
    gh.beforeMove = () => gh.commitElsewhere(other);
    await catalog.add(draft, words: 'count my tea');
    final elsewhere = gh.commits[gh.head]!['parents']! as List;
    expect(elsewhere, hasLength(1));
    expect(elsewhere.single, isNot('c0'));
    expect(gh.messages, hasLength(2)); // the first commit never landed
    for (final r in gh.requests.where((r) => r.method == 'PATCH')) {
      expect(jsonDecode(r.body)['force'], isFalse);
    }
  });

  test('up to four tries, then it says so, never forced', () async {
    // Something else commits before every move of the branch.
    var moves = 0;
    final other = smallDb(dir);
    final moving = MockClient((r) async {
      if (r.method == 'PATCH') {
        moves++;
        gh.commitElsewhere(other);
      }
      final copy = http.Request(r.method, r.url)
        ..headers.addAll(r.headers)
        ..bodyBytes = r.bodyBytes;
      return http.Response.fromStream(await gh.client.send(copy));
    });
    ideas = IdeasRepo(
      api: GitHubApi(token: 'tok', client: moving),
      cache: Directory('${dir.path}/cache'),
      owner: 'someone',
      repo: 'ideas-test',
      now: clock,
    );
    await expectLater(
      catalog.add(draft, words: 'count my tea'),
      throwsA(
        isA<GitHubException>().having(
          (e) => e.message,
          'message',
          contains('keeps changing'),
        ),
      ),
    );
    expect(moves, 4);
    final patches = gh.requests.where((r) => r.method == 'PATCH').toList();
    expect(patches, hasLength(4));
    for (final r in patches) {
      expect(jsonDecode(r.body)['force'], isFalse);
      expect(r.url.path, endsWith('/git/refs/heads/main'));
    }
  });
}

bool _same(Uint8List a, Uint8List b) {
  if (a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}
