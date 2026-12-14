// Source: Idea to Repo, lib/ideas/catalog.dart (commit f6dc56b). Changed for App Factory.
// The list of ideas on screen, and what can be sent from it: a new idea, and
// a fix or a feature for an idea's app. The app does not look at GitHub to
// tell an idea's status: ideas.db says.
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../github/github_api.dart';
import '../github/ideas_repo.dart';
import '../new_idea/idea_draft.dart';
import '../new_idea/spec_markdown.dart';
import 'bug.dart';
import 'idea.dart';
import 'ideas_db.dart';

/// Everything the catalog needs from GitHub, so tests can stand in for it.
abstract interface class IdeasBackend {
  /// The ideas from the last pull, if any (no network).
  Future<List<Idea>?> cached();

  /// The newest ideas.
  Future<List<Idea>> pull();

  /// Adds [idea] to ideas.db with its spec ([markdown] of the idea as
  /// added), in one commit; the idea added and the ideas as they are now.
  Future<(Idea, List<Idea>)> add(NewIdea idea, String Function(Idea) markdown);

  /// The text of an idea's spec in the ideas repository.
  Future<String> readSpec(Idea idea);

  /// Adds a fix (or, by [kind], a feature) for [idea]'s app to ideas.db's
  /// `bugs` table and [section] to its spec (none for a feature), in one
  /// commit; the row and the ideas now.
  Future<(Bug, List<Idea>)> reportBug(
    Idea idea, {
    required String title,
    required String description,
    String? section,
    BugKind kind = BugKind.bug,
  });

  /// The rows of the `bugs` table (as last pulled).
  Future<List<Bug>> bugs();

  /// M55 C2: the app icons of [ids] (delivered ideas) that the ideas repo
  /// holds; [fresh]: read from GitHub, else the cached copies. Writes
  /// nothing to GitHub.
  Future<Map<String, Uint8List>> icons(
    Iterable<String> ids, {
    required bool fresh,
  });
}

class GitHubBackend implements IdeasBackend {
  GitHubBackend({required this.ideas});

  final IdeasRepo ideas;

  Future<List<Idea>> _read(Uint8List db) => readIdeas(db, temp: ideas.temp);

  @override
  Future<List<Idea>?> cached() async {
    final file = ideas.cachedDb;
    if (!await file.exists()) return null;
    try {
      return await _read(await file.readAsBytes());
    } on Object {
      return null;
    }
  }

  @override
  Future<List<Idea>> pull() async => _read(await ideas.pull());

  @override
  Future<(Idea, List<Idea>)> add(
    NewIdea idea,
    String Function(Idea) markdown,
  ) async {
    final added = await ideas.add(idea, markdown);
    return (added, await pull());
  }

  @override
  Future<String> readSpec(Idea idea) => ideas.readText(idea.path);

  @override
  Future<Map<String, Uint8List>> icons(
    Iterable<String> ids, {
    required bool fresh,
  }) async => {
    for (final id in ids)
      id: ?await (fresh ? ideas.readIcon(id) : ideas.cachedIcon(id)),
  };

  @override
  Future<(Bug, List<Idea>)> reportBug(
    Idea idea, {
    required String title,
    required String description,
    String? section,
    BugKind kind = BugKind.bug,
  }) async {
    final bug = await ideas.reportBug(
      idea,
      title: title,
      description: description,
      section: section,
      kind: kind,
    );
    return (bug, await pull());
  }

  @override
  Future<List<Bug>> bugs() => ideas.bugs();
}

class Catalog extends ChangeNotifier {
  Catalog(this._backend, {this.now = DateTime.now, this.onReadOnly});

  /// Built at each use: the token and repository may change in Settings.
  final IdeasBackend Function() _backend;

  /// The clock for the dates written into a fix's spec section.
  final DateTime Function() now;

  /// Called when GitHub refused a write because the token may only read
  /// (e.g. to clear the stored repository check).
  final Future<void> Function()? onReadOnly;

  List<Idea>? _ideas;

  /// All at the start: searching usually comes straight away.
  IdeaFilter _filter = IdeaFilter.all;
  String _query = '';
  bool _loading = false;
  String? _error;
  DateTime? _pulledAt;

  /// The idea being worked on, and how far along.
  String? _busyId;
  String? _busyStep;

  /// Null until the first read (cache or pull).
  List<Idea>? get all => _ideas;

  /// The fixes and features in ideas.db, oldest first.
  List<Bug> get bugs => _bugs;
  List<Bug> _bugs = const [];

  /// M55 C2: the app icons of delivered ideas, by idea id.
  Map<String, Uint8List> _icons = const {};

  /// [idea]'s app icon (PNG bytes) when it is done and the ideas repo holds
  /// one; null: the status dot as before.
  Uint8List? iconOf(Idea idea) =>
      idea.status == IdeaStatus.done ? _icons[idea.id] : null;

  Iterable<String> get _doneIds => [
    for (final i in _ideas ?? const <Idea>[])
      if (i.status == IdeaStatus.done) i.id,
  ];

  /// Reads the icons; a failure leaves the ones there are (the dot shows).
  Future<void> _readIcons(IdeasBackend backend, {required bool fresh}) async {
    try {
      final read = await backend.icons(_doneIds, fresh: fresh);
      if (fresh || _icons.isEmpty) _icons = read;
    } on Object {
      // No icon is no error: the status dot stands in.
    }
  }

  /// [idea]'s fixes and features, newest first.
  List<Bug> bugsOf(Idea idea) => [
    for (final b in _bugs.reversed)
      if (b.ideaId == idea.id) b,
  ];

  IdeaFilter get filter => _filter;
  String get query => _query;
  bool get loading => _loading;
  String? get error => _error;
  DateTime? get pulledAt => _pulledAt;
  String? get busyId => _busyId;
  String? get busyStep => _busyStep;
  bool get busy => _busyId != null;

  /// The categories (folders) shown; empty means all.
  Set<String> get folders => Set.unmodifiable(_folders);
  final _folders = <String>{};

  /// The folders in ideas.db, in a fixed order.
  List<String> get allFolders {
    const order = ['personal', 'portfolio', 'throwaway'];
    final present = {for (final i in _ideas ?? const <Idea>[]) i.folder};
    return [
      ...order.where(present.contains),
      ...(present.difference(order.toSet()).toList()..sort()),
    ];
  }

  void toggleFolder(String folder) {
    if (!_folders.remove(folder)) _folders.add(folder);
    notifyListeners();
  }

  bool _inFolders(Idea i) => _folders.isEmpty || _folders.contains(i.folder);

  List<Idea> get shown => [
    for (final i in _ideas ?? const <Idea>[])
      if (_filter.accepts(i) && _inFolders(i) && i.matches(_query)) i,
  ];

  /// How many [f] would show, in the chosen folders.
  int count(IdeaFilter f) => (_ideas ?? const <Idea>[])
      .where((i) => f.accepts(i) && _inFolders(i) && i.matches(_query))
      .length;

  /// How many [folder] has, with the status filter chosen.
  int countFolder(String folder) => (_ideas ?? const <Idea>[])
      .where(
        (i) => i.folder == folder && _filter.accepts(i) && i.matches(_query),
      )
      .length;

  Idea? byId(String id) {
    for (final i in _ideas ?? const <Idea>[]) {
      if (i.id == id) return i;
    }
    return null;
  }

  set filter(IdeaFilter f) {
    _filter = f;
    notifyListeners();
  }

  set query(String q) {
    _query = q;
    notifyListeners();
  }

  /// Every idea again: no search, no category, All.
  void showAll() {
    _query = '';
    _folders.clear();
    _filter = IdeaFilter.all;
    notifyListeners();
  }

  /// The last copy at once, then the newest.
  Future<void> start() async {
    final backend = _backend();
    final cached = await backend.cached();
    if (cached != null && _ideas == null) {
      _ideas = cached;
      await _readIcons(backend, fresh: false);
      notifyListeners();
    }
    await refresh();
  }

  /// Pulls the newest ideas.db; with [ifOlderThan], only when the last pull
  /// is older than that.
  Future<void> refresh({Duration? ifOlderThan}) async {
    if (_loading || busy) return;
    final last = _pulledAt;
    if (ifOlderThan != null &&
        last != null &&
        DateTime.now().difference(last) < ifOlderThan) {
      return;
    }
    _loading = true;
    _error = null;
    notifyListeners();
    try {
      final backend = _backend();
      _ideas = await backend.pull();
      _bugs = await backend.bugs();
      _pulledAt = DateTime.now();
      await _readIcons(backend, fresh: true);
    } on GitHubException catch (e) {
      _error = e.message;
    } on Object catch (e) {
      _error = 'Could not read ideas.db: $e';
    } finally {
      _loading = false;
      notifyListeners();
    }
  }

  /// The id [_work] runs under while a new idea is being added.
  static const addingId = '(new idea)';

  /// Adds [draft] as a new pending idea, with its spec: [words] is what was
  /// said or typed. Throws [GitHubException].
  Future<Idea> add(IdeaDraft draft, {required String words}) async {
    late Idea added;
    final known = [...?_ideas];
    // Too long to send: refused before any request, with a stand-in for the
    // id and path the commit gives it.
    IdeasRepo.checkSpecSize(
      specMarkdown(
        Idea(
          id: 'idea-000000000',
          name: draft.name.trim(),
          slug: draft.slug,
          folder: draft.folder,
          path: '${draft.folder}/${draft.slug}.md',
          summary: draft.pitch.trim(),
          status: IdeaStatus.pending,
          loggedOn: todayString(now()),
          updatedOn: todayString(now()),
        ),
        draft,
        words: words,
        known: known,
      ),
    );
    await _work(addingId, 'Adding ${draft.name}…', (backend) async {
      final (idea, all) = await backend.add(
        NewIdea(
          name: draft.name.trim(),
          slug: draft.slug,
          folder: draft.folder,
          pitch: draft.pitch.trim(),
        ),
        (idea) => specMarkdown(idea, draft, words: words, known: known),
      );
      added = idea;
      _ideas = all;
    });
    return added;
  }

  /// The text of [idea]'s spec, as context for shaping a fix or a feature.
  Future<String> readSpec(Idea idea) => _backend().readSpec(idea);

  /// Sends a fix for [idea]'s app: into ideas.db's `bugs` table and the
  /// idea's spec (with [words] as said), in one commit. A feature ([kind])
  /// goes into the table only, [words] in its description: the spec, the
  /// idea's description, stays as it is. Throws [GitHubException].
  Future<Bug> reportBug(
    Idea idea,
    BugDraft draft, {
    required BugKind kind,
    required String words,
  }) async {
    late Bug bug;
    final feature = kind == BugKind.feature;
    final today = todayString(now());
    await _work(idea, feature ? 'Sending the feature…' : 'Sending the fix…', (
      backend,
    ) async {
      final (made, all) = await backend.reportBug(
        idea,
        title: draft.title.trim(),
        description: feature
            ? featureDescription(draft, words: words, date: today)
            : draft.description.trim(),
        section: feature ? null : bugSection(draft, words: words, date: today),
        kind: kind,
      );
      bug = made;
      _ideas = all;
      _bugs = await backend.bugs();
    });
    return bug;
  }

  Future<void> _work(
    Object idea,
    String first,
    Future<void> Function(IdeasBackend backend) body,
  ) async {
    if (busy) throw const GitHubException('Something else is still running.');
    _busyId = idea is Idea ? idea.id : '$idea';
    _busyStep = first;
    notifyListeners();
    IdeasBackend? backend;
    try {
      backend = _backend();
      await body(backend);
      _pulledAt = DateTime.now();
    } on FileSystemException catch (e) {
      throw GitHubException('Could not write ideas.db: ${e.message}');
    } on GitHubException catch (e) {
      if (!e.readOnly) rethrow;
      await onReadOnly?.call();
      // The setup page's words for a read-only token (M17 C7).
      final repo = backend is GitHubBackend
          ? backend.ideas.fullName
          : 'the ideas repository';
      throw GitHubException(
        GitHubException.cannotWrite(repo),
        status: e.status,
        reason: e.reason,
      );
    } finally {
      _busyId = null;
      _busyStep = null;
      notifyListeners();
    }
  }
}
