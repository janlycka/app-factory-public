// Source: Idea to Repo, lib/settings/settings.dart (commit f6dc56b). Changed for App Factory.
// Where the ideas go, the GitHub token, the model that shapes new ideas, and
// the dictation language, all set at first start: nothing is built in. The
// token and the model key are kept in Android's encrypted storage; the rest
// is a small JSON file in the app's private storage.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';

/// Where the model that shapes ideas runs: OpenRouter, or an own server
/// behind an OpenAI-style API.
enum ModelServerKind {
  openRouter,
  own;

  /// The value in `settings.json`.
  String get json => switch (this) {
    openRouter => 'openrouter',
    own => 'own',
  };

  static ModelServerKind fromJson(Object? value) =>
      value == 'own' ? own : openRouter;
}

class AppSettings {
  const AppSettings({
    this.ideasRepo = '',
    this.checkedRepo = '',
    this.gitHubToken = '',
    this.server = ModelServerKind.openRouter,
    this.serverUrl = '',
    this.modelKey = '',
    this.model = '',
    this.dictationLanguage = 'en',
  });

  /// `owner/name` of the ideas repository; '' until set.
  final String ideasRepo;

  /// The repository that last passed Check; '' otherwise.
  final String checkedRepo;

  /// A fine-grained token for [ideasRepo]; kept in secure storage only.
  final String gitHubToken;

  /// Where the model runs.
  final ModelServerKind server;

  /// An own server's OpenAI-style base URL; '' for OpenRouter.
  final String serverUrl;

  /// The model server's key; secure storage only; optional for an own
  /// server.
  final String modelKey;

  /// The model id; '' until set.
  final String model;

  /// What the mic listens for: en, de, fr or cs (Whisper codes).
  final String dictationLanguage;

  static const dictationLanguages = {
    'en': 'English',
    'de': 'German',
    'fr': 'French',
    'cs': 'Czech',
  };

  /// The owner in [ideasRepo]; '' when it is not `owner/name`.
  String get ideasOwner => _split(ideasRepo).$1;

  /// The name in [ideasRepo]; '' when it is not `owner/name`.
  String get ideasName => _split(ideasRepo).$2;

  static (String, String) _split(String repo) {
    final parts = repo.trim().split('/');
    if (parts.length == 2 && parts.every((p) => p.isNotEmpty)) {
      return (parts[0], parts[1]);
    }
    return ('', '');
  }

  /// What is still to be set, in plain words; empty when complete.
  List<String> get missing => [
    if (ideasRepo.trim().isEmpty) 'the ideas repository',
    if (gitHubToken.trim().isEmpty) 'the GitHub token',
    if (ideasRepo.trim().isEmpty || checkedRepo != ideasRepo.trim())
      'the repository check',
    if (model.trim().isEmpty) 'the model',
    if (server == ModelServerKind.openRouter && modelKey.trim().isEmpty)
      'the OpenRouter key',
    if (server == ModelServerKind.own && serverUrl.trim().isEmpty)
      "the server's address",
  ];

  /// Everything needed to send an idea is set.
  bool get complete => missing.isEmpty;

  /// A copy with the fields given. A new repository or token clears the
  /// check unless a new one is given ([guarded]); a new server kind or
  /// address clears the model key unless a new one is given.
  AppSettings copyWith({
    String? ideasRepo,
    String? checkedRepo,
    String? gitHubToken,
    ModelServerKind? server,
    String? serverUrl,
    String? modelKey,
    String? model,
    String? dictationLanguage,
  }) => guarded(
    this,
    AppSettings(
      ideasRepo: ideasRepo ?? this.ideasRepo,
      checkedRepo: checkedRepo ?? this.checkedRepo,
      gitHubToken: gitHubToken ?? this.gitHubToken,
      server: server ?? this.server,
      serverUrl: serverUrl ?? this.serverUrl,
      modelKey: modelKey ?? this.modelKey,
      model: model ?? this.model,
      dictationLanguage: dictationLanguage ?? this.dictationLanguage,
    ),
  );

  /// [next] as it may follow [before]: when the repository or the token
  /// changed and the check did not, the check is cleared (it was for the
  /// old pair); when the server kind or address changed and the key did
  /// not, the key is cleared, so a key never travels to another server.
  static AppSettings guarded(AppSettings before, AppSettings next) {
    final repoOrToken =
        next.ideasRepo.trim() != before.ideasRepo.trim() ||
        next.gitHubToken.trim() != before.gitHubToken.trim();
    final serverMoved =
        next.server != before.server ||
        next.serverUrl.trim() != before.serverUrl.trim();
    final clearCheck =
        repoOrToken &&
        next.checkedRepo == before.checkedRepo &&
        next.checkedRepo.isNotEmpty;
    final clearKey =
        serverMoved &&
        next.modelKey == before.modelKey &&
        next.modelKey.isNotEmpty;
    if (!clearCheck && !clearKey) return next;
    return AppSettings(
      ideasRepo: next.ideasRepo,
      checkedRepo: clearCheck ? '' : next.checkedRepo,
      gitHubToken: next.gitHubToken,
      server: next.server,
      serverUrl: next.serverUrl,
      modelKey: clearKey ? '' : next.modelKey,
      model: next.model,
      dictationLanguage: next.dictationLanguage,
    );
  }

  static final _repoPattern = RegExp(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$');

  /// Why [repo] cannot be the ideas repository; null when it can
  /// (`owner/name`, as the engine's intake reads it).
  static String? repoProblem(String repo) =>
      _repoPattern.hasMatch(repo.trim()) && !repo.contains('..')
      ? null
      : 'The repository must be owner/name, like someone/ideas.';

  /// Why [token] is refused; null when it is a fine-grained token. A
  /// classic token reaches every repository of its account.
  static String? tokenProblem(String token) =>
      token.trim().startsWith('github_pat_') &&
          token.trim().length > 'github_pat_'.length
      ? null
      : 'Use a fine-grained token (it starts with github_pat_): '
            'a classic token reaches every repository.';

  /// Everything but the token and the key.
  Map<String, Object?> toJson() => {
    'ideas_repo': ideasRepo,
    'checked_repo': checkedRepo,
    'model_server': server.json,
    'server_url': serverUrl,
    'model': model,
    'dictation_language': dictationLanguage,
  };

  factory AppSettings.fromJson(
    Map<String, Object?> json, {
    String token = '',
    String modelKey = '',
  }) => AppSettings(
    ideasRepo: json['ideas_repo'] as String? ?? '',
    checkedRepo: json['checked_repo'] as String? ?? '',
    gitHubToken: token,
    server: ModelServerKind.fromJson(json['model_server']),
    serverUrl: json['server_url'] as String? ?? '',
    modelKey: modelKey,
    model: json['model'] as String? ?? '',
    dictationLanguage: switch (json['dictation_language']) {
      final String l when dictationLanguages.containsKey(l) => l,
      _ => 'en',
    },
  );

  /// Compares the token and the key too, but never prints them.
  @override
  bool operator ==(Object other) =>
      other is AppSettings &&
      other.ideasRepo == ideasRepo &&
      other.checkedRepo == checkedRepo &&
      other.gitHubToken == gitHubToken &&
      other.server == server &&
      other.serverUrl == serverUrl &&
      other.modelKey == modelKey &&
      other.model == model &&
      other.dictationLanguage == dictationLanguage;

  @override
  int get hashCode => Object.hash(
    ideasRepo,
    checkedRepo,
    gitHubToken,
    server,
    serverUrl,
    modelKey,
    model,
    dictationLanguage,
  );

  /// Never prints the token or the key.
  @override
  String toString() =>
      'AppSettings(ideasRepo: $ideasRepo, checkedRepo: $checkedRepo, '
      'gitHubToken: ${gitHubToken.isEmpty ? '<not set>' : '<set>'}, '
      'server: ${server.json}, serverUrl: $serverUrl, '
      'modelKey: ${modelKey.isEmpty ? '<not set>' : '<set>'}, '
      'model: $model, dictationLanguage: $dictationLanguage)';
}

abstract interface class SettingsStore {
  Future<AppSettings> load();
  Future<void> save(AppSettings settings);
}

class DeviceSettingsStore implements SettingsStore {
  DeviceSettingsStore(
    this._file, [
    this._secure = const FlutterSecureStorage(),
  ]);

  factory DeviceSettingsStore.app() => DeviceSettingsStore(() async {
    final dir = await getApplicationSupportDirectory();
    return File('${dir.path}/settings.json');
  });

  static const _tokenKey = 'github_token';
  static const _modelKey = 'model_key';

  final Future<File> Function() _file;
  final FlutterSecureStorage _secure;

  @override
  Future<AppSettings> load() async {
    final token = await _read(_tokenKey);
    final key = await _read(_modelKey);
    final file = await _file();
    final fallback = AppSettings(gitHubToken: token, modelKey: key);
    if (!await file.exists()) return fallback;
    try {
      final json = jsonDecode(await file.readAsString());
      if (!_wellFormed(json)) throw const FormatException('settings.json');
      return AppSettings.fromJson(
        (json as Map).cast<String, Object?>(),
        token: token,
        modelKey: key,
      );
    } on Object {
      // Kept aside, never overwritten by the next save; the secure values
      // stay.
      await _moveAside(file);
      return fallback;
    }
  }

  static const _fields = {
    'ideas_repo',
    'checked_repo',
    'model_server',
    'server_url',
    'model',
    'dictation_language',
  };

  /// Every field there, each a string, the server one the app knows.
  static bool _wellFormed(Object? json) =>
      json is Map &&
      _fields.every((f) => json[f] is String) &&
      const {'openrouter', 'own'}.contains(json['model_server']);

  static Future<void> _moveAside(File file) async {
    try {
      await file.rename('${file.path}.bad');
    } on Object {
      // Nothing more can be done; the next save writes a good file.
    }
  }

  /// A read that fails counts as "not set".
  Future<String> _read(String key) async {
    try {
      return await _secure.read(key: key) ?? '';
    } on Object {
      return '';
    }
  }

  Future<void> _write(String key, String value) => value.isEmpty
      ? _secure.delete(key: key)
      : _secure.write(key: key, value: value);

  @override
  Future<void> save(AppSettings settings) async {
    await _write(_tokenKey, settings.gitHubToken);
    await _write(_modelKey, settings.modelKey);
    final file = await _file();
    await file.parent.create(recursive: true);
    await file.writeAsString(jsonEncode(settings.toJson()));
  }
}

class MemorySettingsStore implements SettingsStore {
  MemorySettingsStore([this.saved = const AppSettings()]);
  AppSettings saved;

  @override
  Future<AppSettings> load() async => saved;

  @override
  Future<void> save(AppSettings settings) async => saved = settings;
}

class SettingsController extends ValueNotifier<AppSettings> {
  SettingsController(this._store) : super(const AppSettings());

  final SettingsStore _store;

  Future<void> load() async => value = await _store.load();

  /// Saves [settings], with the check or the model key cleared when they
  /// belonged to the repository, token or server before
  /// ([AppSettings.guarded]).
  Future<void> update(AppSettings settings) async {
    final next = AppSettings.guarded(value, settings);
    value = next;
    await _store.save(next);
  }

  /// Saves [repo] as the ideas repository; the reason when it is refused.
  Future<String?> setIdeasRepo(String repo) async {
    final problem = AppSettings.repoProblem(repo);
    if (problem != null) return problem;
    await update(value.copyWith(ideasRepo: repo.trim()));
    return null;
  }

  /// Saves [token] as the GitHub token; the reason when it is refused.
  Future<String?> setGitHubToken(String token) async {
    final problem = AppSettings.tokenProblem(token);
    if (problem != null) return problem;
    await update(value.copyWith(gitHubToken: token.trim()));
    return null;
  }
}
