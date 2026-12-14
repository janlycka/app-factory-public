// Source: Idea to Repo, lib/new_idea/drafts.dart (commit f6dc56b). Changed for App Factory.
// Drafts: a new idea started but not added yet, kept on the phone only
// (drafts.json in the app's private storage), never in the ideas repo.
// Opening one goes back to the new-idea screen with its
// words and the name, category and pitch as they were; → adds it as any
// new idea, and the draft goes.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

class SavedDraft {
  const SavedDraft({
    required this.id,
    required this.words,
    required this.savedAt,
    this.name = '',
    this.folder,
    this.pitch = '',
    this.edits = const {},
  });

  /// When it was first saved, in ms: the same draft keeps it.
  final String id;

  /// Everything said or typed.
  final String words;
  final DateTime savedAt;

  /// As the AI last made them (or as set by hand).
  final String name;
  final String? folder;
  final String pitch;

  /// The fields set by hand, kept through every refine.
  final Map<String, String> edits;

  /// The name, or else the first words.
  String get title {
    if (name.trim().isNotEmpty) return name.trim();
    final w = words.trim().replaceAll(RegExp(r'\s+'), ' ');
    return w.length <= 40 ? w : '${w.substring(0, 40)}…';
  }

  Map<String, Object?> toJson() => {
    'id': id,
    'words': words,
    'saved_at': savedAt.toUtc().toIso8601String(),
    'name': name,
    'folder': folder,
    'pitch': pitch,
    'edits': edits,
  };

  static SavedDraft? fromJson(Object? json) {
    if (json is! Map || json['id'] is! String || json['words'] is! String) {
      return null;
    }
    return SavedDraft(
      id: json['id'] as String,
      words: json['words'] as String,
      savedAt:
          DateTime.tryParse('${json['saved_at']}') ??
          DateTime.fromMillisecondsSinceEpoch(0),
      name: json['name'] as String? ?? '',
      folder: json['folder'] as String?,
      pitch: json['pitch'] as String? ?? '',
      edits: {
        for (final e in ((json['edits'] as Map?) ?? const {}).entries)
          '${e.key}': '${e.value}',
      },
    );
  }
}

abstract interface class DraftStore {
  Future<List<SavedDraft>> load();
  Future<void> save(List<SavedDraft> drafts);
}

class FileDraftStore implements DraftStore {
  FileDraftStore([Future<File> Function()? file])
    : _file =
          file ??
          (() async => File(
            '${(await getApplicationSupportDirectory()).path}/drafts.json',
          ));

  final Future<File> Function() _file;

  @override
  Future<List<SavedDraft>> load() async {
    final f = await _file();
    if (!await f.exists()) return [];
    try {
      final json = jsonDecode(await f.readAsString());
      return [
        for (final d in json is List ? json : const []) ?SavedDraft.fromJson(d),
      ];
    } on FormatException {
      return [];
    }
  }

  @override
  Future<void> save(List<SavedDraft> drafts) async {
    final f = await _file();
    await f.parent.create(recursive: true);
    await f.writeAsString(jsonEncode([for (final d in drafts) d.toJson()]));
  }
}

class MemoryDraftStore implements DraftStore {
  List<SavedDraft> saved = [];

  @override
  Future<List<SavedDraft>> load() async => List.of(saved);

  @override
  Future<void> save(List<SavedDraft> drafts) async => saved = List.of(drafts);
}

/// The drafts, newest first.
class Drafts extends ChangeNotifier {
  Drafts(this._store);

  final DraftStore _store;
  List<SavedDraft> _all = const [];

  List<SavedDraft> get all => _all;

  Future<void> load() async {
    _all = (await _store.load())
      ..sort((a, b) => b.savedAt.compareTo(a.savedAt));
    notifyListeners();
  }

  /// Saves [draft], replacing the one with its id.
  Future<void> put(SavedDraft draft) async {
    _all = [draft, ..._all.where((d) => d.id != draft.id)];
    notifyListeners();
    await _store.save(_all);
  }

  Future<void> remove(String id) async {
    if (!_all.any((d) => d.id == id)) return;
    _all = [..._all.where((d) => d.id != id)];
    notifyListeners();
    await _store.save(_all);
  }
}
