// Source: Idea to Repo, test/refiner_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:app_factory_phone/ideas/bug.dart';
import 'package:app_factory_phone/ideas/idea.dart';
import 'package:app_factory_phone/llm/model_server.dart';
import 'package:app_factory_phone/settings/settings.dart';
import 'package:app_factory_phone/new_idea/idea_draft.dart';
import 'package:app_factory_phone/new_idea/idea_refiner.dart';
import 'package:app_factory_phone/new_idea/spec_markdown.dart';

import 'fake_openrouter.dart';

const shelf = Idea(
  id: 'idea-028',
  name: 'Cloud Shelf',
  slug: 'cloud-shelf',
  folder: 'personal',
  path: 'personal/cloud-shelf.md',
  summary: 'Splits a dump into tasks.',
  status: IdeaStatus.pending,
  loggedOn: '2026-11-10',
  updatedOn: '2026-11-10',
);

void main() {
  Map<String, Object?>? sent;

  IdeaRefiner refiner(Map<String, Object?> answer, {String key = 'k'}) =>
      IdeaRefiner(
        model: 'some/model',
        apiKey: key,
        client: MockClient((r) async {
          sent = jsonDecode(r.body) as Map<String, Object?>;
          expect(r.headers['Authorization'], 'Bearer k');
          return http.Response(
            jsonEncode({
              'choices': [
                {
                  'message': {'content': jsonEncode(answer)},
                },
              ],
            }),
            200,
          );
        }),
      );

  const answer = {
    'name': 'Tea Timer',
    'slug': 'tea-timer',
    'folder': 'personal',
    'pitch': 'An app that counts down for tea.',
    'summary': 'The person wants a tea timer.',
    'missing': ['Which platform?', ' ', 'Who is it for?'],
    'related': [
      {'id': 'idea-028', 'why': 'both list things'},
      {'id': 'idea-999', 'why': 'made up'},
    ],
  };

  test('the answer becomes a draft; unknown related ids are dropped', () async {
    final d = await refiner(answer).refine('a tea timer', known: [shelf]);
    expect(d.name, 'Tea Timer');
    expect(d.folder, 'personal');
    expect(d.missing, ['Which platform?', 'Who is it for?']);
    expect(d.related.single.id, 'idea-028');
    // Strict JSON, and the catalog in the prompt.
    final format = sent!['response_format'] as Map;
    expect((format['json_schema'] as Map)['strict'], isTrue);
    final system = ((sent!['messages'] as List).first as Map)['content'];
    expect(system, contains('idea-028 Cloud Shelf: Splits a dump'));
  });

  test('fields set by hand are kept, and told to the AI', () async {
    final d = await refiner(
      answer,
    ).refine('a tea timer', edits: {'name': 'Steeper', 'folder': 'throwaway'});
    expect(d.name, 'Steeper');
    expect(d.folder, 'throwaway');
    final system = ((sent!['messages'] as List).first as Map)['content'];
    expect(system, contains('- name: Steeper'));
  });

  test('no key, no text: said plainly, nothing sent', () async {
    sent = null;
    await expectLater(
      refiner(answer, key: ' ').refine('x'),
      throwsA(
        isA<RefineException>().having(
          (e) => e.message,
          'message',
          RefineException.noKey,
        ),
      ),
    );
    await expectLater(
      refiner(answer).refine('  '),
      throwsA(isA<RefineException>()),
    );
    expect(sent, isNull);
  });

  test('the spec markdown', () {
    const idea = Idea(
      id: 'idea-050',
      name: 'Tea Timer',
      displayName: 'Tea Timer',
      slug: 'tea-timer',
      folder: 'throwaway',
      path: 'throwaway/tea-timer.md',
      summary: 'An app that counts down for tea.',
      status: IdeaStatus.pending,
      loggedOn: '2026-11-25',
      updatedOn: '2026-11-25',
    );
    const draft = IdeaDraft(
      name: 'Tea Timer',
      slug: 'tea-timer',
      folder: 'throwaway',
      pitch: 'An app that counts down for tea.',
      summary: 'The person wants a tea timer.',
      missing: ['Which platform?'],
      related: [RelatedIdea(id: 'idea-028', why: 'both list things')],
    );
    final md = specMarkdown(
      idea,
      draft,
      words: 'a tea timer\nfor green tea',
      known: [shelf],
    );
    expect(
      md,
      startsWith('# Tea Timer\n\n> An app that counts down for tea.\n'),
    );
    expect(md, contains('- **Ledger id:** idea-050'));
    expect(md, contains('- **Logged:** 25 Nov 2026'));
    expect(md, contains('- **Status:** Open.'));
    expect(
      md,
      contains('[Cloud Shelf](../personal/cloud-shelf.md) (idea-028)'),
    );
    expect(md, contains('## Still open\n'));
    expect(md, contains('- Which platform?'));
    expect(md, contains('> a tea timer\n> for green tea\n'));
    expect(md, contains('## In their words\n'));
  });

  group('shaping (C10)', () {
    const bugAnswer = {
      'title': 'Count resets',
      'description': 'The count goes back to zero after a restart.',
      'missing': ['Which screen?'],
    };

    test('a fix and a feature give a title and a description', () async {
      final fake = FakeOpenRouter([bugAnswer, bugAnswer]);
      final r = IdeaRefiner(
        model: 'some/model',
        server: ModelServer.fromSettings(complete, client: fake.client),
      );
      final fix = await r.refineBug(
        'the count resets',
        idea: shelf,
        spec: '# Cloud Shelf',
      );
      expect(fix.title, 'Count resets');
      expect(fix.description, startsWith('The count goes back'));
      expect(fix.missing, ['Which screen?']);
      final feature = await r.refineBug(
        'a chart please',
        idea: shelf,
        spec: '# Cloud Shelf',
        kind: BugKind.feature,
        edits: {'title': 'A chart of cups'},
      );
      expect(feature.title, 'A chart of cups');
      expect(feature.description, isNotEmpty);
    });

    test(
      'an incomplete model setting: a plain message, nothing sent',
      () async {
        final fake = FakeOpenRouter([answer, answer, answer]);
        for (final s in [
          complete.copyWith(model: ''),
          complete.copyWith(modelKey: ''),
          complete.copyWith(server: ModelServerKind.own, serverUrl: ''),
          complete.copyWith(
            server: ModelServerKind.own,
            serverUrl: 'http://example.com/v1',
          ),
        ]) {
          final r = IdeaRefiner.fromSettings(s, client: fake.client);
          await expectLater(
            r.refine('a tea timer'),
            throwsA(
              isA<RefineException>().having(
                (e) => e.message,
                'message',
                isNotEmpty,
              ),
            ),
          );
          await expectLater(
            r.refineBug('it resets', idea: shelf, spec: ''),
            throwsA(isA<RefineException>()),
          );
        }
        expect(fake.requests, isEmpty);
      },
    );

    test(
      'no prompt of the three requests says he, his, him or a man',
      () async {
        final fake = FakeOpenRouter([answer, bugAnswer, bugAnswer]);
        final r = IdeaRefiner.fromSettings(complete, client: fake.client);
        await r.refine(
          'a tea timer',
          known: [shelf],
          edits: {'name': 'Steeper'},
        );
        await r.refineBug(
          'it resets',
          idea: shelf,
          spec: '# Cloud Shelf',
          edits: {'title': 'Resets'},
        );
        await r.refineBug(
          'a chart',
          idea: shelf,
          spec: '# Cloud Shelf',
          kind: BugKind.feature,
          edits: {'title': 'Chart'},
        );
        expect(fake.bodies, hasLength(3));
        final gendered = RegExp(
          r'\b(he|his|him|himself)\b',
          caseSensitive: false,
        );
        for (final body in fake.bodies) {
          final messages = body['messages']! as List;
          expect(messages, hasLength(2));
          for (final m in messages) {
            final text = (m as Map)['content'] as String;
            expect(gendered.firstMatch(text)?.group(0), isNull, reason: text);
            expect(text.toLowerCase(), isNot(contains('a man')));
            expect(text, isNot(contains('Jan')));
          }
        }
      },
    );
  });
}

const complete = AppSettings(
  ideasRepo: 'someone/ideas-test',
  checkedRepo: 'someone/ideas-test',
  gitHubToken: 'github_pat_canary1',
  model: 'some/model',
  modelKey: 'sk-or-canary1',
);
