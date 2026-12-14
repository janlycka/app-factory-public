// Source: Idea to Repo, lib/ui/home_screen.dart (commit f6dc56b). Changed for App Factory.
import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../ideas/bug.dart';
import '../ideas/catalog.dart';
import '../ideas/idea.dart';
import '../settings/first_start_screen.dart';
import '../settings/settings.dart';
import '../new_idea/drafts.dart';
import '../new_idea/new_idea_screen.dart';
import '../speech/speech_setup.dart';
import 'idea_screen.dart';
import 'kit.dart';
import 'settings_screen.dart';
import 'status_chip.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.catalog,
    required this.settings,
    this.newIdea,
    this.drafts,
    this.speech,
    this.setupTools,
  });

  final Catalog catalog;
  final SettingsController settings;

  /// New ideas kept on the phone; null: no drafts.
  final Drafts? drafts;

  /// The mic permission and the speech model, asked for at start; null:
  /// no dictation.
  final SpeechSetup? speech;

  /// The new-idea screen (also for a fix or a feature); [openSettings]
  /// opens Settings from it.
  final NewIdeaBuilder? newIdea;

  /// Check and Test connection, for the setup page and Settings.
  final SetupTools? setupTools;

  static const addKey = Key('add-idea');

  /// The add button's size (M55 F1): 84 px tall, 2.25 times as wide.
  static const addSize = Size(189, 84);

  /// Its corners: the white card's (M55 F2).
  static const addRadius = 16.0;
  static const setUpKey = Key('set-up');

  /// M50: the glass card above the list, the status switcher in it, the
  /// white card holding the list, and the Drafts chip.
  static const topKey = Key('ideas-top');
  static const filterKey = Key('ideas-filter');
  static const listKey = Key('ideas-list');
  static const draftsKey = Key('ideas-drafts');

  /// The Open after "Added …" (the rows have Open buttons too).
  static const addedOpenKey = Key('added-open');

  /// A #folder chip.
  static Key folderKey(String folder) => Key('folder-$folder');

  /// A row's Open / Fix / View button.
  static Key actionKey(String id) => Key('idea-action-$id');

  /// A delivered idea's app icon, as its row's tile (M55 C2).
  static Key iconKey(String id) => Key('idea-icon-$id');

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late final AppLifecycleListener _lifecycle;
  final _search = TextEditingController();
  NewIdeaResult? _lastIdeaResult;

  Catalog get _catalog => widget.catalog;

  @override
  void initState() {
    super.initState();
    // Back in the app: ideas may have changed in the repository meanwhile.
    _lifecycle = AppLifecycleListener(
      onResume: () => _catalog.refresh(ifOlderThan: const Duration(minutes: 1)),
    );
    // The mic permission and the speech model, asked for now rather than
    // at the first press of the mic.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(widget.speech?.atStart(context, showBanner: false));
    });
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _search.dispose();
    super.dispose();
  }

  Future<void> _openSettings() => _openPage(
    SettingsScreen(
      settings: widget.settings,
      speech: widget.speech,
      tools: widget.setupTools,
    ),
  );

  Future<void> _openSetUp() => _openPage(
    FirstStartScreen(settings: widget.settings, tools: widget.setupTools),
  );

  Future<void> _openPage(Widget page) async {
    final before = widget.settings.value.ideasRepo;
    await Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (_) => page),
    );
    // A new token or repo: read again.
    if (widget.settings.value.ideasRepo != before ||
        _catalog.error != null ||
        _catalog.all == null) {
      await _catalog.refresh();
    }
  }

  /// The drafts are listed instead of the ideas.
  var _showDrafts = false;

  List<SavedDraft> get _drafts => widget.drafts?.all ?? const [];

  Future<void> _add({SavedDraft? resume}) async {
    setState(() => _lastIdeaResult = null);
    final result = await openNewIdea(
      context,
      widget.newIdea!(_openSettings, resume: resume),
    );
    if (!mounted) return;
    setState(() {
      _lastIdeaResult = result;
      if (_drafts.isEmpty || result?.sent != null) _showDrafts = false;
    });
    if (result?.sent == null) return;
    _search.clear();
    _catalog
      ..query = ''
      ..filter = IdeaFilter.all;
  }

  void _open(Idea idea) {
    setState(() => _lastIdeaResult = null);
    // Not back into the search field on return: Android would bring the
    // keyboard up again over the list (bug, 30 Nov 2026: "only five
    // entries, and it won't scroll").
    FocusManager.instance.primaryFocus?.unfocus();
    _push(idea);
  }

  void _showAll() {
    _search.clear();
    _catalog.showAll();
  }

  void _push(Idea idea) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => IdeaScreen(
        id: idea.id,
        catalog: _catalog,
        settings: widget.settings,
        speech: widget.speech,
        request: widget.newIdea == null
            ? null
            : (target, {required report, listen = false}) => widget.newIdea!(
                _openSettings,
                target: target,
                report: report,
                listen: listen,
              ),
      ),
    ),
  );

  /// The row's Fix (M50 I2): the fix page, as the details page's "Send a
  /// fix" opens it. Without a new-idea screen, the details page instead.
  Future<void> _fix(Idea idea) async {
    if (widget.newIdea == null) return _open(idea);
    setState(() => _lastIdeaResult = null);
    FocusManager.instance.primaryFocus?.unfocus();
    await openNewIdea(
      context,
      widget.newIdea!(_openSettings, target: idea, report: BugKind.bug),
    );
  }

  /// The search field on glass: a light translucent pill.
  Widget _searchField() {
    final pill = OutlineInputBorder(
      borderRadius: BorderRadius.circular(24),
      borderSide: const BorderSide(color: Color(0x40FFFFFF)),
    );
    return TextField(
      controller: _search,
      onChanged: (q) {
        widget.speech?.dismissSuccess();
        _catalog.query = q;
      },
      style: const TextStyle(color: OnNavy.text, fontSize: 16),
      cursorColor: OnNavy.text,
      decoration: InputDecoration(
        hintText: 'Search ideas, or #personal',
        hintStyle: const TextStyle(color: OnNavy.faint),
        prefixIcon: const Icon(Icons.search, color: OnNavy.muted),
        filled: true,
        fillColor: const Color(0x1FFFFFFF),
        border: pill,
        enabledBorder: pill,
        focusedBorder: pill.copyWith(
          borderSide: const BorderSide(color: Color(0x80FFFFFF)),
        ),
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(vertical: 12),
        suffixIcon: _catalog.query.isEmpty
            ? null
            : IconButton(
                tooltip: 'Clear',
                color: OnNavy.muted,
                icon: const Icon(Icons.clear),
                onPressed: () {
                  _search.clear();
                  _catalog.query = '';
                },
              ),
      ),
    );
  }

  /// The search, switcher and chips above the list, in one glass card (M50
  /// I1); the title and its icons sit in the bar above it.
  Widget _top(List<SavedDraft> drafts, bool showDrafts) {
    String label(IdeaFilter f) {
      final name = f == IdeaFilter.inProgress ? 'Started' : f.label;
      return _catalog.all == null ? name : '$name ${_catalog.count(f)}';
    }

    final folders = _catalog.allFolders.length > 1
        ? _catalog.allFolders
        : const <String>[];
    return GlassCard(
      key: HomeScreen.topKey,
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: EdgeInsets.zero,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _searchField(),
                const SizedBox(height: 12),
                Switcher<IdeaFilter?>(
                  key: HomeScreen.filterKey,
                  height: 36,
                  segments: [for (final f in IdeaFilter.values) (f, label(f))],
                  selected: showDrafts ? null : _catalog.filter,
                  onChanged: (f) {
                    setState(() => _showDrafts = false);
                    _catalog.filter = f!;
                  },
                ),
                if (folders.isNotEmpty || drafts.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        for (final f in folders) ...[
                          _GlassChip(
                            key: HomeScreen.folderKey(f),
                            label: '#$f ${_catalog.countFolder(f)}',
                            selected: _catalog.folders.contains(f),
                            onTap: () => _catalog.toggleFolder(f),
                          ),
                          const SizedBox(width: 8),
                        ],
                        if (drafts.isNotEmpty)
                          _GlassChip(
                            key: HomeScreen.draftsKey,
                            icon: Icons.bookmark_outline,
                            label: 'Drafts ${drafts.length}',
                            selected: showDrafts,
                            onTap: () => setState(() => _showDrafts = true),
                          ),
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// The list inside the white card: drafts, ideas, or what stands for
  /// them (loading, empty, no match).
  Widget _list(List<SavedDraft> drafts, bool showDrafts, bool narrowed) {
    final ideas = _catalog.shown;
    const gap = SizedBox(height: 10);
    const pad = EdgeInsets.fromLTRB(12, 0, 12, 88);
    if (showDrafts) {
      return ListView.separated(
        padding: pad,
        itemCount: drafts.length,
        separatorBuilder: (_, _) => gap,
        itemBuilder: (context, i) => _DraftTile(
          draft: drafts[i],
          onTap: widget.newIdea == null ? null : () => _add(resume: drafts[i]),
          onDelete: () => widget.drafts!.remove(drafts[i].id),
        ),
      );
    }
    if (_catalog.all == null) {
      return ListView(
        children: [
          if (!_catalog.loading && _catalog.error == null)
            const _Empty('No ideas yet.'),
        ],
      );
    }
    if (ideas.isEmpty) {
      return ListView(
        children: [
          if (narrowed)
            _Narrowed(
              shown: 0,
              total: _catalog.all!.length,
              onShowAll: _showAll,
            ),
          _Empty(
            _catalog.query.isEmpty
                ? 'Nothing ${_catalog.filter.label.toLowerCase()}.'
                : 'No match for "${_catalog.query}".',
          ),
        ],
      );
    }
    return ListView.separated(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: pad,
      itemCount: ideas.length + (narrowed ? 1 : 0),
      separatorBuilder: (_, n) =>
          narrowed && n == 0 ? const SizedBox.shrink() : gap,
      itemBuilder: (context, n) {
        if (narrowed && n == 0) {
          return _Narrowed(
            shown: ideas.length,
            total: _catalog.all!.length,
            onShowAll: _showAll,
          );
        }
        final idea = ideas[narrowed ? n - 1 : n];
        return _IdeaTile(
          idea: idea,
          icon: _catalog.iconOf(idea),
          busy: _catalog.busyId == idea.id,
          onTap: () => _open(idea),
          onFix: () => _fix(idea),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([
        _catalog,
        widget.settings,
        ?widget.drafts,
        ?widget.speech,
      ]),
      builder: (context, _) {
        final drafts = _drafts;
        final showDrafts = _showDrafts && drafts.isNotEmpty;
        // Some ideas hidden by the search, a category or a status: said
        // at the top of the list, with a way back to all of them.
        final narrowed =
            !showDrafts &&
            _catalog.all != null &&
            _catalog.shown.length < _catalog.all!.length;
        const onNavy = TextStyle(color: OnNavy.text);
        final page = NavyPage(
          appBar: navyBar(
            title: 'App Factory',
            actions: [
              IconButton(
                tooltip: 'Refresh',
                onPressed: _catalog.loading ? null : _catalog.refresh,
                icon: const Icon(Icons.refresh),
              ),
              IconButton(
                tooltip: 'Settings',
                onPressed: _openSettings,
                icon: const Icon(Icons.settings_outlined),
              ),
            ],
          ),
          floatingActionButton: widget.newIdea == null
              ? null
              // M55 F1: "New Idea" beside a + 1.5 times the old one (36 px),
              // 1.5 times the old height (84 px), 2.25 times as wide as tall.
              // M55 F2: the top glass card's look (fill, glows, edge) and the
              // white card's radius, without the shadow.
              : SizedBox(
                  key: HomeScreen.addKey,
                  width: HomeScreen.addSize.width,
                  height: HomeScreen.addSize.height,
                  child: Opacity(
                    opacity: _catalog.busy ? 0.55 : 1,
                    child: GlassCard(
                      radius: HomeScreen.addRadius,
                      shadow: false,
                      padding: EdgeInsets.zero,
                      child: Material(
                        type: MaterialType.transparency,
                        child: InkWell(
                          borderRadius: BorderRadius.circular(
                            HomeScreen.addRadius,
                          ),
                          onTap: _catalog.busy ? null : _add,
                          child: Semantics(
                            button: true,
                            child: const Padding(
                              padding: EdgeInsets.symmetric(horizontal: 16),
                              // A large text size shrinks the words, never
                              // cuts them.
                              child: Center(
                                child: FittedBox(
                                  fit: BoxFit.scaleDown,
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Icon(
                                        Icons.add,
                                        size: 36,
                                        color: OnNavy.text,
                                      ),
                                      SizedBox(width: 8),
                                      Text(
                                        'New Idea',
                                        style: TextStyle(
                                          color: OnNavy.text,
                                          fontSize: 19,
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
          child: SafeArea(
            bottom: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _top(drafts, showDrafts),
                  SizedBox(
                    height: 4,
                    child: _catalog.loading
                        ? const LinearProgressIndicator(
                            minHeight: 2,
                            color: OnNavy.text,
                            backgroundColor: Colors.transparent,
                          )
                        : null,
                  ),
                  if (widget.speech?.message case final message?)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(4, 4, 4, 4),
                      child: Semantics(
                        liveRegion: true,
                        child: Text(message, style: onNavy),
                      ),
                    ),
                  if (widget.settings.value.missing case final missing
                      when missing.isNotEmpty)
                    _SetUpLine(missing: missing, onSetUp: _openSetUp),
                  if (_lastIdeaResult?.sent case final idea?)
                    Padding(
                      padding: const EdgeInsets.only(left: 4),
                      child: Row(
                        children: [
                          Expanded(
                            child: Semantics(
                              liveRegion: true,
                              child: Text(
                                'Added ${idea.id} ${idea.title}',
                                style: onNavy,
                              ),
                            ),
                          ),
                          TextButton(
                            key: HomeScreen.addedOpenKey,
                            style: TextButton.styleFrom(
                              foregroundColor: OnNavy.text,
                            ),
                            onPressed: () => _open(idea),
                            child: const Text('Open'),
                          ),
                        ],
                      ),
                    )
                  else if (_lastIdeaResult?.savedDraft == true &&
                      drafts.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(4, 4, 4, 4),
                      child: Semantics(
                        liveRegion: true,
                        child: const Text(
                          'Kept as a draft on this phone.',
                          style: onNavy,
                        ),
                      ),
                    ),
                  if (_catalog.error case final error?)
                    _ErrorBanner(
                      message: error,
                      stale: _catalog.all != null,
                      onRetry: _catalog.refresh,
                      onSettings: _openSettings,
                    ),
                  const SizedBox(height: 8),
                  Expanded(
                    child: WhiteCard(
                      key: HomeScreen.listKey,
                      padding: EdgeInsets.zero,
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            _ListHeader(
                              title: showDrafts ? 'Drafts' : 'Ideas',
                              count: showDrafts
                                  ? drafts.length
                                  : _catalog.all == null
                                  ? null
                                  : _catalog.shown.length,
                            ),
                            Expanded(
                              child: RefreshIndicator(
                                onRefresh: _catalog.refresh,
                                child: _list(drafts, showDrafts, narrowed),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
        return Listener(
          onPointerUp: (_) => widget.speech?.dismissSuccess(),
          child: page,
        );
      },
    );
  }
}

/// What is still to be set before ideas can be sent, with a way to the
/// setup page.
class _SetUpLine extends StatelessWidget {
  const _SetUpLine({required this.missing, required this.onSetUp});

  final List<String> missing;
  final VoidCallback onSetUp;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      padding: const EdgeInsets.fromLTRB(12, 4, 4, 4),
      decoration: BoxDecoration(
        color: scheme.secondaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              'Set up: ${missing.join(', ')}',
              style: TextStyle(color: scheme.onSecondaryContainer),
            ),
          ),
          TextButton(
            key: HomeScreen.setUpKey,
            onPressed: onSetUp,
            child: const Text('Set up'),
          ),
        ],
      ),
    );
  }
}

/// A chip on glass: an outline pill, filled light when chosen.
class _GlassChip extends StatelessWidget {
  const _GlassChip({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.icon,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final color = selected ? navy : OnNavy.muted;
    final radius = BorderRadius.circular(16);
    return Semantics(
      button: true,
      selected: selected,
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: radius,
          onTap: onTap,
          child: Container(
            height: 32,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            decoration: BoxDecoration(
              borderRadius: radius,
              color: selected ? Switcher.pillOnGlass : null,
              border: Border.all(
                color: selected ? Switcher.pillOnGlass : Switcher.outline,
              ),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 16, color: color),
                  const SizedBox(width: 4),
                ],
                Text(
                  label,
                  style: TextStyle(
                    color: color,
                    fontSize: 13.5,
                    fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The white card's heading: "Ideas" (or "Drafts") and how many are shown.
class _ListHeader extends StatelessWidget {
  const _ListHeader({required this.title, required this.count});

  final String title;
  final int? count;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 14, 16, 10),
    child: Row(
      children: [
        Expanded(
          child: Text(
            title,
            style: const TextStyle(
              color: OnWhite.ink,
              fontSize: 18,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
        if (count case final n?)
          Text(
            '$n',
            style: const TextStyle(color: OnWhite.faint, fontSize: 13.5),
          ),
      ],
    ),
  );
}

class _DraftTile extends StatelessWidget {
  const _DraftTile({required this.draft, this.onTap, required this.onDelete});

  final SavedDraft draft;
  final VoidCallback? onTap;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final at = draft.savedAt.toLocal();
    String two(int n) => n.toString().padLeft(2, '0');
    final when =
        '${at.year}-${two(at.month)}-${two(at.day)} '
        '${two(at.hour)}:${two(at.minute)}';
    return PearlRow(
      onTap: onTap,
      padding: const EdgeInsets.fromLTRB(14, 10, 4, 10),
      child: Row(
        children: [
          const Icon(Icons.bookmark_outline, color: OnWhite.muted),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  draft.title,
                  style: const TextStyle(
                    color: OnWhite.ink,
                    fontSize: 16,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                if (draft.pitch.isNotEmpty)
                  Text(
                    draft.pitch,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: OnWhite.muted),
                  ),
                Text(
                  'Draft · ${draft.folder ?? 'not refined yet'} · saved $when',
                  style: const TextStyle(color: OnWhite.faint, fontSize: 12.5),
                ),
              ],
            ),
          ),
          IconButton(
            tooltip: 'Delete draft',
            color: OnWhite.muted,
            icon: const Icon(Icons.delete_outline),
            onPressed: onDelete,
          ),
        ],
      ),
    );
  }
}

class _Narrowed extends StatelessWidget {
  const _Narrowed({
    required this.shown,
    required this.total,
    required this.onShowAll,
  });

  final int shown;
  final int total;
  final VoidCallback onShowAll;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(left: 4),
    child: Row(
      children: [
        Expanded(
          child: Text(
            'Showing $shown of $total',
            style: const TextStyle(color: OnWhite.muted, fontSize: 13),
          ),
        ),
        TextButton(
          style: TextButton.styleFrom(foregroundColor: navy),
          onPressed: onShowAll,
          child: const Text('Show all'),
        ),
      ],
    ),
  );
}

/// One idea (M50 I2): the title; a dot in the status's colour, the status
/// and the date; on the right the next step the phone can take.
class _IdeaTile extends StatelessWidget {
  const _IdeaTile({
    required this.idea,
    this.icon,
    required this.busy,
    required this.onTap,
    required this.onFix,
  });

  final Idea idea;

  /// The app's icon (M55 C2): the row's tile, left of the title.
  final Uint8List? icon;
  final bool busy;
  final VoidCallback onTap;
  final VoidCallback onFix;

  @override
  Widget build(BuildContext context) {
    final (action, onAction) = switch (idea.status) {
      IdeaStatus.pending || IdeaStatus.inProgress => ('Open', onTap),
      IdeaStatus.done => ('Fix', onFix),
      IdeaStatus.merged => ('View', onTap),
    };
    const muted = TextStyle(color: OnWhite.muted, fontSize: 13.5);
    return PearlRow(
      onTap: onTap,
      child: Row(
        children: [
          if (icon case final png?) ...[
            AppIconTile(key: HomeScreen.iconKey(idea.id), png: png),
            const SizedBox(width: 12),
          ],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  idea.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: OnWhite.ink,
                    fontSize: 16.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 4),
                Row(
                  children: [
                    StatusDot(status: idea.status),
                    const SizedBox(width: 6),
                    Text(idea.status.label, style: muted),
                    const Text('  ·  ', style: muted),
                    Flexible(
                      child: Text(
                        shortDate(idea.loggedOn),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: muted,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          if (busy)
            const SizedBox.square(
              dimension: 20,
              child: CircularProgressIndicator(strokeWidth: 2, color: navy),
            )
          else
            NavyButton(
              key: HomeScreen.actionKey(idea.id),
              label: action,
              height: 36,
              onPressed: onAction,
            ),
        ],
      ),
    );
  }
}

class _ErrorBanner extends StatelessWidget {
  const _ErrorBanner({
    required this.message,
    required this.stale,
    required this.onRetry,
    required this.onSettings,
  });

  final String message;

  /// An older list is still shown.
  final bool stale;
  final VoidCallback onRetry;
  final VoidCallback onSettings;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 4, 16, 4),
      padding: const EdgeInsets.fromLTRB(12, 8, 4, 4),
      decoration: BoxDecoration(
        color: scheme.errorContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            stale ? '$message\nShowing the last copy.' : message,
            style: TextStyle(color: scheme.onErrorContainer),
          ),
          Row(
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              TextButton(onPressed: onSettings, child: const Text('Settings')),
              TextButton(onPressed: onRetry, child: const Text('Retry')),
            ],
          ),
        ],
      ),
    );
  }
}

class _Empty extends StatelessWidget {
  const _Empty(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.all(48),
    child: Center(
      child: Text(text, style: const TextStyle(color: OnWhite.muted)),
    ),
  );
}
