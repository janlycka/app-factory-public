// Source: Idea to Repo, lib/new_idea/idea_refiner.dart (commit f6dc56b). Changed for App Factory.
// Turns what was said or typed into an idea for the catalog, by asking an
// LLM for strict JSON (a schema the answer must follow), with flags for
// what is missing instead of questions: the idea can always be added as it
// is.
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../ideas/bug.dart';
import '../ideas/idea.dart';
import '../llm/model_server.dart';
import '../settings/settings.dart';
import 'idea_draft.dart';

/// Refining failed; [message] is safe to show.
class RefineException implements Exception {
  const RefineException(this.message);
  final String message;

  static const noKey = ModelServer.noKey;

  @override
  String toString() => 'RefineException: $message';
}

class IdeaRefiner {
  /// [server] runs the model; without one, OpenRouter with [apiKey].
  IdeaRefiner({
    String apiKey = '',
    http.Client? client,
    required this.model,
    ModelServer? server,
    this.timeout = const Duration(seconds: 45),
  }) : server =
           server ??
           ModelServer(
             kind: ModelServerKind.openRouter,
             key: apiKey,
             model: model,
             client: client,
             timeout: timeout,
           );

  /// The server, key and model as set; nothing built in.
  factory IdeaRefiner.fromSettings(AppSettings s, {http.Client? client}) =>
      IdeaRefiner(
        model: s.model.trim(),
        server: ModelServer.fromSettings(s, client: client),
      );

  /// Where the model runs, with its key.
  final ModelServer server;
  final String model;
  final Duration timeout;

  /// [text] as an idea. [known] are the ideas already in the catalog, to
  /// flag overlaps; [edits] are the fields the person changed by hand,
  /// which the AI keeps.
  Future<IdeaDraft> refine(
    String text, {
    List<Idea> known = const [],
    Map<String, String> edits = const {},
  }) async {
    if (text.trim().isEmpty) {
      throw const RefineException('Say or type the idea first.');
    }
    _ready();
    final content = await _post(_requestBody(text, known, edits));
    return _draftFrom(content, known, edits);
  }

  /// Throws when the model setting is incomplete; nothing is sent.
  void _ready() {
    final problem = server.problem;
    if (problem != null) throw RefineException(problem);
  }

  /// The answer's text; the server's own reason when it fails.
  Future<String> _post(Map<String, Object?> body) async {
    try {
      return await server.complete(body);
    } on ModelServerException catch (e) {
      throw RefineException(e.message);
    }
  }

  /// [text] (a bug the person noticed in [idea]'s project, or by [kind] a
  /// feature they want in it) as a bug report or feature request, with the
  /// idea's [spec] for context. [edits] are fields they set by hand.
  Future<BugDraft> refineBug(
    String text, {
    required Idea idea,
    required String spec,
    Map<String, String> edits = const {},
    BugKind kind = BugKind.bug,
  }) async {
    final feature = kind == BugKind.feature;
    if (text.trim().isEmpty) {
      throw RefineException(
        feature
            ? 'Say or type what to add first.'
            : 'Say or type what goes wrong first.',
      );
    }
    _ready();
    final shown = spec.length <= 8000
        ? spec
        : '${spec.substring(0, 6000)}\n\n[…]';
    final kept = [for (final e in edits.entries) '- ${e.key}: ${e.value}'];
    final content = await _post({
      'model': model,
      'messages': [
        {
          'role': 'system',
          'content':
              '''
${feature ? _featureRules(idea) : _bugRules(idea)}
${kept.isEmpty ? '' : '\nThe person set these by hand; keep them exactly:\n${kept.join('\n')}\n'}
The spec:
$shown''',
        },
        {'role': 'user', 'content': text},
      ],
      'response_format': {
        'type': 'json_schema',
        'json_schema': {'name': 'bug', 'strict': true, 'schema': _bugSchema},
      },
    });
    final Map<String, dynamic> json;
    try {
      json = jsonDecode(content) as Map<String, dynamic>;
    } catch (_) {
      throw const RefineException('The AI answer was not valid JSON.');
    }
    try {
      return BugDraft(
        title: (edits['title'] ?? json['title'] as String).trim(),
        description: (edits['description'] ?? json['description'] as String)
            .trim(),
        missing: [
          for (final m in json['missing'] as List<Object?>)
            if (m is String && m.trim().isNotEmpty) m.trim(),
        ].take(3).toList(),
      );
    } catch (_) {
      throw const RefineException('The AI answer was missing fields.');
    }
  }

  static String _bugRules(Idea idea) =>
      '''
The person is reporting a bug in the project of one of their logged
ideas, "${idea.title}" (${idea.id}). Its spec is below, for context only.
The report may be dictated (expect transcription slips) and in any
language; write in English.
Rules:
- title: a short issue title, at most about 8 words, saying what is wrong
  ("Pasted text has no confirm"), not what to do.
- description: one short paragraph, about "the person" in the third person
  ("When the person ..., ..."): where it happens, what they did, what
  happened, and what they expected, as far as they said. Do not invent
  steps or causes; where they are unsure, say so.
- missing: only what a developer would really need and was not said
  (how to make it happen, which screen, what was expected); short
  questions, at most 3; an empty list when it is clear enough.''';

  static String _featureRules(Idea idea) =>
      '''
The person wants a feature added to the project of one of their logged
ideas, "${idea.title}" (${idea.id}), often an app already built. Its spec
is below, for context only: the feature is filed on its own, not merged
into the spec. The request may be dictated (expect transcription slips)
and in any language; write in English.
Rules:
- title: a short issue title, at most about 8 words, saying what to add
  ("Filter in the keys list", "Clear button in search").
- description: one short paragraph, about "the person" in the third person
  ("The person wants ..."): what they want, where in the app, and why or
  how they would use it, as far as they said. Do not invent details or a
  design they did not ask for; where they are unsure, say so.
- missing: only what a developer would really need and was not said
  (which screen, how it should behave); short questions, at most 3; an
  empty list when it is clear enough.''';

  static const _bugSchema = {
    'type': 'object',
    'additionalProperties': false,
    'required': ['title', 'description', 'missing'],
    'properties': {
      'title': {'type': 'string'},
      'description': {'type': 'string'},
      'missing': {
        'type': 'array',
        'items': {'type': 'string'},
      },
    },
  };

  Map<String, Object?> _requestBody(
    String text,
    List<Idea> known,
    Map<String, String> edits,
  ) {
    final catalog = [
      for (final i in known)
        if (i.status != IdeaStatus.merged) '- ${i.id} ${i.title}: ${i.summary}',
    ].join('\n');
    final kept = [for (final e in edits.entries) '- ${e.key}: ${e.value}']
        .join('\n');
    return {
      'model': model,
      'messages': [
        {
          'role': 'system',
          'content':
              '''
You turn a person's spoken or typed note into one entry for their catalog
of project ideas; write about them as "the person" or "they", never by
name. The note may be dictated (expect transcription slips) and in any
language; always write the entry in English.
Rules:
- name: short, like a product name. If the note names it ("let's call it
  X"), use that name exactly.
- slug: the name in lowercase-kebab-case.
- folder: "personal" for a tool or project for their own use or interest
  (the usual case); "portfolio" for something to show employers or
  clients; "throwaway" for a quick experiment or exercise. Personal when
  unsure.
- pitch: one line, in the catalog's style: "An app that ...", "A tool
  that ...", at most about 30 words.
- summary: one or two short paragraphs, in the third person ("The person
  wants ..."), of what was said, in order and cleaned up. Do not invent
  features, platforms or decisions that were not stated; where the note
  was unsure, say so.
- missing: only what is important and not yet said, each a short question
  (at most 4): what it is or does, who it is for, the platform, where its
  data comes from or goes, what "done" looks like. An empty list when
  nothing important is missing. Never ask about names or folders.
- related: existing ideas from the catalog below that overlap clearly
  (the same tool, or a large shared part), each with a few words on how.
  An empty list when none do.
${kept.isEmpty ? '' : '\nThe person set these by hand; keep them exactly:\n$kept\n'}
The catalog so far:
${catalog.isEmpty ? '(empty)' : catalog}''',
        },
        {'role': 'user', 'content': text},
      ],
      'response_format': {
        'type': 'json_schema',
        'json_schema': {'name': 'idea', 'strict': true, 'schema': _schema},
      },
    };
  }

  static const _schema = {
    'type': 'object',
    'additionalProperties': false,
    'required': [
      'name',
      'slug',
      'folder',
      'pitch',
      'summary',
      'missing',
      'related',
    ],
    'properties': {
      'name': {'type': 'string'},
      'slug': {'type': 'string'},
      'folder': {'type': 'string', 'enum': IdeaDraft.folders},
      'pitch': {'type': 'string'},
      'summary': {'type': 'string'},
      'missing': {
        'type': 'array',
        'items': {'type': 'string'},
      },
      'related': {
        'type': 'array',
        'items': {
          'type': 'object',
          'additionalProperties': false,
          'required': ['id', 'why'],
          'properties': {
            'id': {'type': 'string'},
            'why': {'type': 'string'},
          },
        },
      },
    },
  };

  IdeaDraft _draftFrom(
    String content,
    List<Idea> known,
    Map<String, String> edits,
  ) {
    final Map<String, dynamic> json;
    try {
      json = jsonDecode(content) as Map<String, dynamic>;
    } catch (_) {
      throw const RefineException('The AI answer was not valid JSON.');
    }
    try {
      final ids = {for (final i in known) i.id};
      String field(String key) => edits[key] ?? (json[key] as String).trim();
      final name = field('name');
      final folder = field('folder');
      return IdeaDraft(
        name: name.isEmpty ? 'Untitled idea' : name,
        slug: (json['slug'] as String).trim(),
        folder: IdeaDraft.folders.contains(folder) ? folder : 'personal',
        pitch: field('pitch'),
        summary: (json['summary'] as String).trim(),
        missing: [
          for (final m in json['missing'] as List<Object?>)
            if (m is String && m.trim().isNotEmpty) m.trim(),
        ].take(4).toList(),
        related: [
          for (final r in json['related'] as List<Object?>)
            if (r case {'id': final String id, 'why': final String why}
                when ids.contains(id.trim()))
              RelatedIdea(id: id.trim(), why: why.trim()),
        ],
      );
    } catch (_) {
      throw const RefineException('The AI answer was missing fields.');
    }
  }
}
