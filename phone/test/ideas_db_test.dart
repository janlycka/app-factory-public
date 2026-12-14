// Source: Idea to Repo, test/ideas_db_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';

import 'fixtures.dart';

void main() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('ideas_db_test'));
  tearDown(() => dir.deleteSync(recursive: true));

  test('reads every idea, newest first', () async {
    final ideas = await readIdeas(smallDb(dir), temp: dir);
    expect(ideas.map((i) => i.id), [
      'idea-004',
      'idea-003',
      'idea-002',
      'idea-001',
    ]);
    final merged = ideas.firstWhere((i) => i.id == 'idea-002');
    expect(merged.status, IdeaStatus.merged);
    expect(merged.mergedInto, 'idea-004');
    expect(merged.isDone, isTrue);
    expect(ideas.first.repoUrl, 'https://github.com/me/new-listener');
    expect(ideas.last.fileName, 'rocket-garden.md');
  });

  test('filters', () async {
    final ideas = await readIdeas(smallDb(dir), temp: dir);
    List<String> ids(IdeaFilter f) => [
      for (final i in ideas)
        if (f.accepts(i)) i.id,
    ];
    expect(ids(IdeaFilter.pending), ['idea-001']);
    expect(ids(IdeaFilter.inProgress), ['idea-004']);
    expect(ids(IdeaFilter.done), ['idea-003', 'idea-002']);
    expect(ids(IdeaFilter.all), hasLength(4));
    expect(ideas.where((i) => i.matches('TEA')).single.id, 'idea-003');
    // Hashtags match the folder; every word must match.
    List<String> found(String q) => [
      for (final i in ideas)
        if (i.matches(q)) i.id,
    ];
    expect(found('#throwaway'), ['idea-003']);
    expect(found('#pers'), ['idea-004', 'idea-002', 'idea-001']);
    expect(found('#personal listens'), ['idea-004', 'idea-002']);
    expect(found('#portfolio'), isEmpty);
  });

  test('today', () {
    expect(todayString(DateTime(2026, 3, 7)), '2026-03-07');
  });

  group('adding', addingTests);
}

void addingTests() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('ideas_db_add'));
  tearDown(() => dir.deleteSync(recursive: true));

  test('next id, unique slug', () {
    expect(nextIdeaId(['idea-001', 'wish-014', 'idea-049']), 'idea-050');
    expect(nextIdeaId([]), 'idea-001');
    expect(uniqueSlug('Idea to Repo!', {}), 'idea-to-repo');
    expect(
      uniqueSlug('tea-timer', {'tea-timer', 'tea-timer-2'}),
      'tea-timer-3',
    );
    expect(uniqueSlug('  ', {}), 'idea');
  });

  test('a new idea: pending, next id, last in order, own path', () async {
    final (db, added) = await addIdea(
      smallDb(dir),
      const NewIdea(
        name: 'Tea Timer',
        slug: 'tea-timer',
        folder: 'personal',
        pitch: 'Counts down for tea, again.',
      ),
      today: '2026-11-25',
      temp: dir,
      takenPaths: {'personal/tea-timer-2.md'},
    );
    expect(added.id, 'idea-005');
    expect(added.slug, 'tea-timer-3', reason: 'taken in the db and the repo');
    expect(added.path, 'personal/tea-timer-3.md');
    final row = (await readIdeas(
      db,
      temp: dir,
    )).firstWhere((i) => i.id == 'idea-005');
    expect(row.status, IdeaStatus.pending);
    expect(row.title, 'Tea Timer');
    expect(row.summary, 'Counts down for tea, again.');
    expect(row.loggedOn, '2026-11-25');
    expect(row.label, 'idea-005');
  });
}
