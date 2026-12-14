// The golden of the phone's output (M17 C11, ADR-020 section 5): the real
// code writes a set-up repository, an idea, a feature and a fix; after each,
// the files at main's head are compared with test/golden/intake/<state>/,
// ideas.db as ideas.sql. The engine's test_m17_phone_intake.py feeds the
// same files to its intake. UPDATE_GOLDENS=1 rewrites them.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/github/repo_setup.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/catalog.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/llm/model_server.dart';
import 'package:app_factory_phone/new_idea/idea_refiner.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_github.dart';
import 'fake_openrouter.dart';

DateTime clock() => DateTime(2026, 12, 9, 10);

const token = 'github_pat_canary1';
const golden = 'test/golden/intake';
final update = Platform.environment['UPDATE_GOLDENS'] == '1';

const ideaWords =
    "I'd like an app that counts my cups of tea.\n"
    'Just one number per day, and it should start at zero each morning.';
const featureWords = 'Show a small chart of the last seven days.';
const fixWords =
    "The count goes back to zero when I close the app, it shouldn't.";

const replies = <Map<String, Object?>>[
  {
    'name': 'Tea Counter',
    'slug': 'tea-counter',
    'folder': 'throwaway',
    'pitch': 'An app that counts the cups of tea drunk each day.',
    'summary':
        'The person wants an app that counts their cups of tea: one number '
        'per day, starting at zero each morning.',
    'missing': ['Which platform?'],
    'related': <Object>[],
  },
  {
    'title': 'Chart of the last seven days',
    'description':
        'The person wants a small chart of the cups of the last seven days.',
    'missing': <String>[],
  },
  {
    'title': 'Count resets when the app closes',
    'description':
        "The count goes back to zero when the person closes the app; they "
        'expected it to stay until the next morning.',
    'missing': ['Which phone?'],
  },
];

void main() {
  late Directory dir;
  late FakeGitHub gh;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('intake_golden_test');
    gh = FakeGitHub.readmeOnly(name: 'ideas-test')..token = token;
  });
  tearDown(() => dir.deleteSync(recursive: true));

  /// main's files as the golden holds them: ideas.db as ideas.sql.
  Future<Map<String, String>> state() async => {
    for (final e in gh.files().entries)
      if (e.key == IdeasRepo.dbPath)
        'ideas.sql': await dumpSql(e.value, temp: dir)
      else
        e.key: utf8.decode(e.value),
  };

  /// Compares [files] with the golden [name], or writes it.
  void matches(String name, Map<String, String> files) {
    final folder = Directory('$golden/$name');
    if (update) {
      if (folder.existsSync()) folder.deleteSync(recursive: true);
      for (final f in files.entries) {
        File('${folder.path}/${f.key}')
          ..createSync(recursive: true)
          ..writeAsStringSync(f.value);
      }
      return;
    }
    expect(folder.existsSync(), isTrue, reason: '$name: no golden yet');
    final stored = {
      for (final f in folder.listSync(recursive: true).whereType<File>())
        f.path.substring(folder.path.length + 1): f.readAsStringSync(),
    };
    expect(stored.keys.toSet(), files.keys.toSet(), reason: name);
    for (final f in files.entries) {
      expect(f.value, stored[f.key], reason: '$name/${f.key}');
    }
  }

  test('set up, an idea, a feature, a fix: the files on main', () async {
    final ideas = IdeasRepo(
      api: GitHubApi(token: token, client: gh.client),
      cache: Directory('${dir.path}/cache'),
      owner: 'someone',
      repo: 'ideas-test',
      now: clock,
    );
    final catalog = Catalog(() => GitHubBackend(ideas: ideas), now: clock);
    final model = FakeOpenRouter(replies);
    final refiner = IdeaRefiner(
      model: 'some/model',
      server: ModelServer(
        kind: ModelServerKind.openRouter,
        key: 'sk-or-canary1',
        model: 'some/model',
        client: model.client,
      ),
    );

    // 1. The repository set up: README.md and an empty ideas.db.
    final setup = RepoSetup(ideas);
    expect(await setup.check(), RepoState.noIdeasDb);
    await setup.createIdeasDb();
    final s1 = await state();
    expect(s1.keys.toSet(), {'README.md', 'ideas.sql'});
    expect(s1['ideas.sql'], isNot(contains('INSERT')));
    matches('1-setup', s1);

    // 2. An idea, shaped and sent.
    final draft = await refiner.refine(ideaWords);
    expect(draft.name, 'Tea Counter');
    expect(draft.folder, 'throwaway');
    final idea = await catalog.add(draft, words: ideaWords);
    expect(idea.id, 'idea-001');
    final s2 = await state();
    expect(s2.keys.toSet(), {
      'README.md',
      'ideas.sql',
      'throwaway/tea-counter.md',
    });
    final spec = s2['throwaway/tea-counter.md']!;
    expect(spec, contains('- **Logged:** 9 Dec 2026, from the App Factory'));
    expect(
      s2['ideas.sql'],
      contains(
        "INSERT INTO ideas VALUES ('idea-001', 'Tea Counter', 'tea-counter', "
        "'throwaway', 'throwaway/tea-counter.md',",
      ),
    );
    expect(s2['ideas.sql'], contains("'pending', NULL, NULL, '2026-12-09'"));
    matches('2-idea', s2);

    // 3. A feature: a bugs row; the spec as it was.
    final feature = await refiner.refineBug(
      featureWords,
      idea: idea,
      spec: await catalog.readSpec(idea),
      kind: BugKind.feature,
    );
    await catalog.reportBug(
      idea,
      feature,
      kind: BugKind.feature,
      words: featureWords,
    );
    final s3 = await state();
    expect(s3['throwaway/tea-counter.md'], spec);
    expect(
      s3['ideas.sql'],
      contains(
        "INSERT INTO bugs VALUES (1, 'idea-001', 'Chart of the last seven "
        "days', ",
      ),
    );
    expect(
      s3['ideas.sql'],
      contains("'2026-12-09', 'open', NULL, 'feature');"),
    );
    matches('3-feature', s3);

    // 4. A fix: a bugs row, and a dated section appended to the spec.
    final fix = await refiner.refineBug(
      fixWords,
      idea: idea,
      spec: await catalog.readSpec(idea),
    );
    await catalog.reportBug(idea, fix, kind: BugKind.bug, words: fixWords);
    final s4 = await state();
    final fixed = s4['throwaway/tea-counter.md']!;
    expect(fixed, startsWith(spec.trimRight()));
    expect(
      fixed.substring(spec.trimRight().length),
      startsWith('\n\n## Bug (9 Dec 2026): Count resets when the app closes'),
    );
    expect(
      s4['ideas.sql'],
      contains(
        "INSERT INTO bugs VALUES (2, 'idea-001', 'Count resets when the app "
        "closes', ",
      ),
    );
    expect(s4['ideas.sql'], contains("'2026-12-09', 'open', NULL, 'bug');"));
    matches('4-fix', s4);

    // Every statement ends with ';', and the text with a newline.
    for (final s in [s1, s2, s3, s4]) {
      expect(s['ideas.sql'], endsWith(';\n'));
    }
    expect(model.requests, hasLength(3));
    expect(gh.requests.where((r) => r.method == 'PUT'), isEmpty);
  });

  test('dumpSql: the value forms', () {
    expect(sqlValue(null), 'NULL');
    expect(sqlValue(3), '3');
    expect(sqlValue(1.5), '1.5');
    expect(sqlValue("it's\nhere"), "'it''s\nhere'");
    expect(sqlValue(Uint8List.fromList([1, 255])), "X'01ff'");
  });
}
