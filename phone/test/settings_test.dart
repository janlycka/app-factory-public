// Source: Idea to Repo, test/settings_test.dart (commit f6dc56b). Changed for App Factory.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_phone/settings/settings.dart';

const token = 'github_pat_canary1';
const key = 'sk-or-canary1';

/// Secure storage in memory; [failReads] makes every read throw.
class FakeSecureStorage extends FlutterSecureStorage {
  FakeSecureStorage();

  final values = <String, String>{};
  var failReads = false;

  @override
  Future<String?> read({
    required String key,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (failReads) throw Exception('keystore gone');
    return values[key];
  }

  @override
  Future<void> write({
    required String key,
    required String? value,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (value == null) {
      values.remove(key);
    } else {
      values[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async => values.remove(key);
}

const full = AppSettings(
  ideasRepo: 'someone/ideas-test',
  checkedRepo: 'someone/ideas-test',
  gitHubToken: token,
  model: 'some/model',
  modelKey: key,
);

void main() {
  test('nothing is built in: no repository, token, key or model', () {
    final s = AppSettings.fromJson({});
    expect(s.ideasRepo, isEmpty);
    expect(s.checkedRepo, isEmpty);
    expect(s.gitHubToken, isEmpty);
    expect(s.modelKey, isEmpty);
    expect(s.model, isEmpty);
    expect(s.serverUrl, isEmpty);
    expect(s.server, ModelServerKind.openRouter);
    expect(s.ideasOwner, isEmpty);
    expect(s.ideasName, isEmpty);
    expect(const AppSettings(), s);
  });

  test('settings round-trip; the token and key stay out of the file', () {
    const s = AppSettings(
      ideasRepo: 'someone/ideas',
      checkedRepo: 'someone/ideas',
      server: ModelServerKind.own,
      serverUrl: 'http://192.168.1.20:11434/v1',
      model: 'x/y',
      dictationLanguage: 'fr',
      gitHubToken: token,
      modelKey: key,
    );
    final json = s.toJson();
    expect(json.keys, {
      'ideas_repo',
      'checked_repo',
      'model_server',
      'server_url',
      'model',
      'dictation_language',
    });
    expect(json.values, isNot(contains(token)));
    expect(json.values, isNot(contains(key)));
    final back = AppSettings.fromJson(json);
    expect(back.ideasRepo, 'someone/ideas');
    expect(back.ideasOwner, 'someone');
    expect(back.ideasName, 'ideas');
    expect(back.server, ModelServerKind.own);
    expect(back.serverUrl, 'http://192.168.1.20:11434/v1');
    expect(back.model, 'x/y');
    expect(back.dictationLanguage, 'fr');
    expect(
      AppSettings.fromJson({'dictation_language': 'xx'}).dictationLanguage,
      'en',
    );
    expect(s.toString(), isNot(contains('canary1')));
  });

  group('missing and complete (C6)', () {
    test('nothing saved: everything is missing, in plain words', () {
      const s = AppSettings();
      expect(s.complete, isFalse);
      expect(s.missing, [
        'the ideas repository',
        'the GitHub token',
        'the repository check',
        'the model',
        'the OpenRouter key',
      ]);
    });

    test('an own server needs its address, not a key', () {
      const s = AppSettings(server: ModelServerKind.own);
      expect(s.missing, contains("the server's address"));
      expect(s.missing, isNot(contains('the OpenRouter key')));
      final own = full.copyWith(
        server: ModelServerKind.own,
        serverUrl: 'http://192.168.1.20:11434/v1',
      );
      expect(own.modelKey, isEmpty);
      expect(own.complete, isTrue);
    });

    test('everything set and checked: complete', () {
      expect(full.missing, isEmpty);
      expect(full.complete, isTrue);
    });
  });

  group('what clears what (C6)', () {
    test('a new repository or token clears the check', () {
      final repo = full.copyWith(ideasRepo: 'someone/other');
      expect(repo.checkedRepo, isEmpty);
      expect(repo.complete, isFalse);
      expect(repo.missing, ['the repository check']);
      final tok = full.copyWith(gitHubToken: 'github_pat_canary2');
      expect(tok.checkedRepo, isEmpty);
      expect(tok.complete, isFalse);
      // The same values again change nothing.
      expect(
        full.copyWith(ideasRepo: full.ideasRepo).checkedRepo,
        full.ideasRepo,
      );
    });

    test('a new server kind or address clears the model key', () {
      expect(full.copyWith(server: ModelServerKind.own).modelKey, isEmpty);
      const own = AppSettings(
        server: ModelServerKind.own,
        serverUrl: 'http://192.168.1.20:11434/v1',
        modelKey: key,
      );
      expect(
        own.copyWith(serverUrl: 'http://192.168.1.21:11434/v1').modelKey,
        isEmpty,
      );
      expect(
        own.copyWith(server: ModelServerKind.openRouter).modelKey,
        isEmpty,
      );
      // A new key given with the change is kept.
      expect(
        full.copyWith(server: ModelServerKind.own, modelKey: 'k2').modelKey,
        'k2',
      );
      expect(full.copyWith(model: 'other/model').modelKey, key);
    });

    test(
      'the controller clears them too, whoever built the new value',
      () async {
        final c = SettingsController(MemorySettingsStore(full));
        await c.load();
        await c.update(
          const AppSettings(
            ideasRepo: 'someone/ideas-test',
            checkedRepo: 'someone/ideas-test',
            gitHubToken: 'github_pat_canary2',
            server: ModelServerKind.own,
            serverUrl: 'http://10.0.0.2/v1',
            model: 'some/model',
            modelKey: key,
          ),
        );
        expect(c.value.checkedRepo, isEmpty);
        expect(c.value.modelKey, isEmpty);
        expect(c.value.complete, isFalse);
      },
    );
  });

  group('checks on what is typed (C6)', () {
    test('a repository not owner/name is refused', () async {
      for (final bad in [
        '',
        'ideas',
        'someone/',
        '/ideas',
        'a/b/c',
        'some one/ideas',
        'https://github.com/someone/ideas',
        'someone/../x',
      ]) {
        expect(AppSettings.repoProblem(bad), isNotNull, reason: bad);
      }
      expect(AppSettings.repoProblem('Some-one_1/ideas.test'), isNull);
      final c = SettingsController(MemorySettingsStore());
      await c.load();
      expect(await c.setIdeasRepo('not a repo'), isNotNull);
      expect(c.value.ideasRepo, isEmpty);
      expect(await c.setIdeasRepo(' someone/ideas-test '), isNull);
      expect(c.value.ideasRepo, 'someone/ideas-test');
    });

    test('only a fine-grained token is taken', () async {
      for (final bad in ['ghp_canary1', 'gho_x', 'tok', '', 'github_pat_']) {
        expect(
          AppSettings.tokenProblem(bad),
          contains('a fine-grained token'),
          reason: bad,
        );
      }
      expect(AppSettings.tokenProblem(token), isNull);
      final c = SettingsController(MemorySettingsStore());
      await c.load();
      expect(
        await c.setGitHubToken('ghp_canary1'),
        contains('a fine-grained token'),
      );
      expect(c.value.gitHubToken, isEmpty);
      expect(await c.setGitHubToken(token), isNull);
      expect(c.value.gitHubToken, token);
    });

    test('no default repository, token, key or address in the code', () {
      final source = File('lib/settings/settings.dart').readAsStringSync();
      expect(source, isNot(contains('github_pat_canary')));
      expect(source, isNot(contains('sk-or-')));
      expect(
        source,
        isNot(
          contains(
            'String.from'
            'Environment',
          ),
        ),
      );
      expect(source, isNot(contains('http://')));
      expect(source, isNot(contains('https://')));
      // The only owner/name in it is the example in a message.
      final repos = RegExp(r"'([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)'")
          .allMatches(source)
          .map((m) => m[1]);
      expect(repos, isEmpty);
    });
  });

  group('never printed (C6)', () {
    test('toString and a failing equals name neither canary', () {
      expect(full.toString(), isNot(contains(token)));
      expect(full.toString(), isNot(contains(key)));
      expect(full.toString(), contains('<set>'));
      expect(const AppSettings().toString(), contains('<not set>'));
      expect(full, equals(full.copyWith()));
      expect(full == full.copyWith(model: 'x'), isFalse);
      expect(full == full.copyWith(gitHubToken: 'github_pat_canary2'), isFalse);
      final other = full.copyWith(dictationLanguage: 'de');
      var failed = false;
      try {
        expect(full, equals(other));
      } on TestFailure catch (e) {
        failed = true;
        expect(e.message, isNot(contains(token)));
        expect(e.message, isNot(contains(key)));
      }
      expect(failed, isTrue);
    });
  });

  group('DeviceSettingsStore (C6)', () {
    late Directory dir;
    late File file;
    late FakeSecureStorage secure;
    late DeviceSettingsStore store;

    setUp(() {
      dir = Directory.systemTemp.createTempSync('settings_test');
      file = File('${dir.path}/settings.json');
      secure = FakeSecureStorage();
      store = DeviceSettingsStore(() async => file, secure);
    });
    tearDown(() => dir.deleteSync(recursive: true));

    test('the token and key go to secure storage only', () async {
      await store.save(full);
      expect(secure.values, {'github_token': token, 'model_key': key});
      final text = utf8.decode(file.readAsBytesSync());
      expect(text, isNot(contains(token)));
      expect(text, isNot(contains(key)));
      expect((jsonDecode(text) as Map).keys.toSet(), {
        'ideas_repo',
        'checked_repo',
        'model_server',
        'server_url',
        'model',
        'dictation_language',
      });
      expect(await store.load(), full);
      // Removed: deleted from secure storage.
      await store.save(full.copyWith(modelKey: ''));
      expect(secure.values.keys, ['github_token']);
    });

    test('a secure-storage read that throws loads as not set', () async {
      await store.save(full);
      secure.failReads = true;
      final s = await store.load();
      expect(s.gitHubToken, isEmpty);
      expect(s.modelKey, isEmpty);
      expect(s.ideasRepo, 'someone/ideas-test');
    });

    for (final (what, content) in [
      ('bad JSON', '{"ideas_repo": '),
      ('a wrong type', jsonEncode({...full.toJson(), 'model': 3})),
      ('a missing field', jsonEncode({...full.toJson()}..remove('model'))),
      ('not an object', '[]'),
      (
        'an unknown server',
        jsonEncode({...full.toJson(), 'model_server': 'x'}),
      ),
    ]) {
      test('an unreadable settings.json ($what) is moved aside', () async {
        await store.save(full);
        file.writeAsStringSync(content);
        final s = await store.load();
        expect(s.ideasRepo, isEmpty);
        expect(s.model, isEmpty);
        expect(s.gitHubToken, token);
        expect(s.modelKey, key);
        expect(file.existsSync(), isFalse);
        expect(File('${file.path}.bad').readAsStringSync(), content);
      });
    }
  });
}
