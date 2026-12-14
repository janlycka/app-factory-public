// Source: Idea to Repo, test/live_test.dart (commit f6dc56b). Changed for App Factory.
// Read-only, against a real ideas repository of your own. Skipped unless
// LIVE=1 is set as well as both values, so a token in the environment never
// makes `just check` call GitHub:
//   LIVE=1 GITHUB_TOKEN=... IDEAS_REPO=owner/name flutter test test/live_test.dart
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/github/github_api.dart';
import 'package:app_factory_phone/github/ideas_repo.dart';
import 'package:app_factory_phone/ideas/ideas_db.dart';

void main() {
  final token = Platform.environment['GITHUB_TOKEN'] ?? '';
  final repo = Platform.environment['IDEAS_REPO'] ?? '';

  test(
    'pulls and reads the real ideas.db',
    () async {
      final dir = Directory.systemTemp.createTempSync('live_test');
      addTearDown(() => dir.deleteSync(recursive: true));
      final ideas = IdeasRepo(
        api: GitHubApi(token: token),
        cache: dir,
        owner: repo.split('/').first,
        repo: repo.split('/').last,
      );
      final all = await readIdeas(await ideas.pull(), temp: dir);
      // ignore: avoid_print
      print('${all.length} ideas');
      if (all.isNotEmpty) {
        expect(await ideas.readText(all.first.path), isNotEmpty);
      }
    },
    skip:
        Platform.environment['LIVE'] != '1' ||
            token.isEmpty ||
            !repo.contains('/')
        ? 'Set LIVE=1, GITHUB_TOKEN and IDEAS_REPO'
        : false,
  );
}
