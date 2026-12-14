// Source: Idea to Repo, test/bugs_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/spec_markdown.dart';
import 'package:sqlite3/sqlite3.dart';

import 'fixtures.dart';

void main() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('bugs'));
  tearDown(() => dir.deleteSync(recursive: true));

  test('no bugs table yet: no bugs; adding one makes it', () async {
    final db = smallDb(dir);
    expect(await readBugs(db, temp: dir), isEmpty);
    final (bytes, bug) = await addBug(
      db,
      'idea-003',
      title: 'Timer never rings',
      description: 'When he sets a timer, it never rings.',
      today: '2026-11-26',
      temp: dir,
    );
    expect(bug.id, 1);
    final back = await readBugs(bytes, temp: dir);
    expect(back.single.title, 'Timer never rings');
    expect(back.single.status, BugStatus.open);
    expect(back.single.reportedOn, '2026-11-26');
    final idea = (await readIdeas(
      bytes,
      temp: dir,
    )).firstWhere((i) => i.id == 'idea-003');
    expect(idea.updatedOn, '2026-11-26');
    expect(
      () => addBug(
        bytes,
        'idea-999',
        title: 'x',
        description: 'y',
        today: '2026-11-26',
        temp: dir,
      ),
      throwsStateError,
    );
  });

  test(
    'a feature: an older table gets a kind column; its rows stay bugs',
    () async {
      final file = File('${dir.path}/k.db')..writeAsBytesSync(smallDb(dir));
      // An older table, without kind, with a bug in it.
      sqlite3.open(file.path)
        ..execute('''
CREATE TABLE bugs (
  id INTEGER PRIMARY KEY,
  idea_id TEXT NOT NULL REFERENCES ideas(id),
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  reported_on TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open', 'synced', 'fixed')),
  synced_to_repo_on TEXT
)''')
        ..execute(
          "INSERT INTO bugs (idea_id, title, description, reported_on, status) "
          "VALUES ('idea-001', 'Old bug', 'x', '2026-11-26', 'synced')",
        )
        ..close();
      final db = file.readAsBytesSync();
      expect((await readBugs(db, temp: dir)).single.kind, BugKind.bug);
      final (bytes, made) = await addBug(
        db,
        'idea-001',
        title: 'Glow at night',
        description: 'He wants the rockets to glow.',
        today: '2026-11-30',
        temp: dir,
        kind: BugKind.feature,
      );
      expect(made.kind, BugKind.feature);
      final back = await readBugs(bytes, temp: dir);
      expect(
        [for (final b in back) (b.title, b.kind)],
        [('Old bug', BugKind.bug), ('Glow at night', BugKind.feature)],
      );
    },
  );

  test('a feature\'s description: the request, open points, their words', () {
    final d = featureDescription(
      const BugDraft(
        title: 'Clear button in search',
        description: 'He wants a clear button in the search bar.',
        missing: ['On every screen?'],
      ),
      words: 'add an x\nto clear it',
      date: '2026-11-30',
    );
    expect(d, startsWith('He wants a clear button in the search bar.\n'));
    expect(d, contains('Not said yet:\n\n- On every screen?'));
    expect(d, contains('typed into the app on 30 Nov 2026:'));
    expect(d, endsWith('> add an x\n> to clear it'));
  });

  test('pending_update is read when the column is there', () async {
    final db = smallDb(dir);
    expect(
      (await readIdeas(db, temp: dir)).every((i) => i.pendingUpdate == null),
      isTrue,
    );
    final file = File('${dir.path}/p.db')..writeAsBytesSync(db);
    final conn = sqlite3.open(file.path)
      ..execute('ALTER TABLE ideas ADD COLUMN pending_update TEXT')
      ..execute(
        "UPDATE ideas SET pending_update = '2026-11-26: In colour' "
        "WHERE id = 'idea-001'",
      );
    conn.close();
    final ideas = await readIdeas(file.readAsBytesSync(), temp: dir);
    expect(
      ideas.firstWhere((i) => i.id == 'idea-001').pendingUpdate,
      '2026-11-26: In colour',
    );
  });

  test('the spec section: its shape, the words quoted', () {
    final section = bugSection(
      const BugDraft(
        title: 'Pasted text has no confirm',
        description: 'When he pastes an email, nothing confirms.',
        missing: ['Which screen?'],
      ),
      words: 'paste\nno button',
      date: '2026-11-26',
    );
    expect(
      section,
      startsWith(
        '## Bug (26 Nov 2026): Pasted text has no confirm\n\n'
        'When he pastes an email, nothing confirms.\n',
      ),
    );
    expect(section, contains('Not said yet:\n\n- Which screen?'));
    expect(section, endsWith('> paste\n> no button'));
  });
}
