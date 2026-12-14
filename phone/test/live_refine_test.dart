// Source: Idea to Repo, test/live_refine_test.dart (commit f6dc56b). Changed for App Factory.
// One real OpenRouter call (it costs money), nothing written. Skipped unless
// LIVE=1 is set as well as the key, so a key in the environment never makes
// `just check` pay:
//   LIVE=1 OPENROUTER_API_KEY=... flutter test test/live_refine_test.dart
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/new_idea/idea_refiner.dart';

void main() {
  final key = Platform.environment['OPENROUTER_API_KEY'] ?? '';
  final model =
      Platform.environment['OPENROUTER_MODEL'] ?? 'anthropic/claude-haiku-5.5';

  test(
    'refines a dictated idea',
    () async {
      final draft = await IdeaRefiner(apiKey: key, model: model).refine(
        'okay so another idea um an app where I can just speak a brain dump '
        'and it splits it into tasks and pushes them to github, maybe call '
        'it dump truck',
      );
      // ignore: avoid_print
      print(
        '${draft.name} | ${draft.slug} | ${draft.folder}\n${draft.pitch}\n'
        '${draft.summary}\nmissing: ${draft.missing}',
      );
      expect(draft.name.toLowerCase(), contains('dump truck'));
      expect(draft.pitch, isNotEmpty);
    },
    skip: Platform.environment['LIVE'] != '1' || key.isEmpty
        ? 'Set LIVE=1 and OPENROUTER_API_KEY'
        : false,
    timeout: const Timeout(Duration(minutes: 2)),
  );
}
