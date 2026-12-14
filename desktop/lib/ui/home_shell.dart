// The app's navigation (D11, D12; M7 D1; M23 S2): Dashboard (the start screen), Production
// (M34 D7), New idea,
// Apps, Runs (full view only), Inbox (with the count of proposed rules), Rulebook and
// Settings (the model server). M26 U1: one frame (ribbon.dart) on every screen, the rail
// left of it; the shell keeps its own navigator so pushed screens get the bell too. M37 S1:
// no ribbon. M42: the cloud, Refresh and the bell sit in the app's title bar
// (title_bar.dart) on every page. M27 S1:
// pushed screens get the rail too, selected at their section (a run: Runs; an app, its
// approvals, pitch and follow-ups: Apps; a rule: Rulebook; the checklist: Settings; any
// other: the section it was opened from); a rail item pops back to the shell first.
// The count polls `GET /rules?status=proposed` every 5 s and at once on a `rule_proposed`
// event (ADR-003 section 13.11).
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/connection.dart';
import '../engine/engine_client.dart';
import '../speech/speech_input.dart';
import '../engine/models.dart';
import 'app_view.dart';
import 'approve_result.dart';
import 'approve_spec.dart';
import 'apps_screen.dart';
import 'dashboard_screen.dart';
import 'follow_up_page.dart';
import 'inbox_screen.dart';
import 'new_idea_screen.dart';
import '../speech/speech_setup.dart';
import 'notifications.dart';
import 'outstanding_actions.dart';
import 'pitch_view.dart';
import 'production_screen.dart';
import 'ribbon.dart';
import 'rulebook_screen.dart';
import 'run_view.dart';
import 'runs_screen.dart';
import 'settings_screen.dart';
import 'setup_checklist.dart';
import 'view_level.dart';
import 'routes.dart';

const inboxPollEvery = Duration(seconds: 5);

enum _Page { dashboard, production, newIdea, apps, runs, inbox, rulebook, settings }

class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key,
    required this.client,
    this.connection,
    this.onConnect,
    this.openAtConnection = false,
    this.onViewChanged,
    this.onModelSettingsChanged,
    this.systemNotifier,
    this.systemNotifications = true,
    this.onSystemNotificationsChanged,
    this.darkMode = false,
    this.onDarkModeChanged,
    this.speech,
  });

  /// M64 D1: Settings' "Dark mode" switch; null hides it.
  final bool darkMode;
  final ValueChanged<bool>? onDarkModeChanged;

  final EngineClient client;

  /// New idea's dictation (M53 M1); null: no mic (tests that do not need one).
  final SpeechInput? speech;

  /// Shows new outstanding items as system notifications; null: none (tests).
  final SystemNotifier? systemNotifier;

  /// The "System notifications" setting.
  final bool systemNotifications;

  /// Called when Settings' "System notifications" switch changes; null hides the switch.
  final ValueChanged<bool>? onSystemNotificationsChanged;

  /// Called after the model server settings were saved or reset (the banner re-reads).
  final VoidCallback? onModelSettingsChanged;
  final ValueChanged<DesktopView>? onViewChanged;

  /// The engine's address and token, shown in Settings' Connection section (M26: no
  /// longer a ribbon button); with [onConnect], which makes a new client from new ones.
  final ConnectionSettings? connection;
  final ValueChanged<ConnectionSettings>? onConnect;

  /// Start at Settings' Connection section (the shell after a Connect).
  final bool openAtConnection;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  late _Page _page = widget.openAtConnection ? _Page.settings : _Page.dashboard;
  late final OutstandingFeed _feed = OutstandingFeed(
    client: widget.client,
    notifier: widget.systemNotifier,
    notify: () => widget.systemNotifications,
  );

  /// The shell's own navigator: every screen pushed from the shell lands here, below the
  /// [RibbonScope], so its ribbon has the bell too (M26 U1).
  final _navigator = GlobalKey<NavigatorState>();
  int _generation = 0;
  late final Future<SetupStatus?> _startup;
  late bool _leftStartupChecklist = widget.openAtConnection;

  /// The start-up decision failed because the engine did not answer: the first apps load
  /// that succeeds decides instead, once.
  bool _undecided = false;
  bool _deciding = false;
  SetupStatus? _lateSetup;
  Object? _modelVisit;
  bool _openAtModel = false;
  late bool _atConnection = widget.openAtConnection;

  /// The rail badge's number. M36 T1: the proposed rules (requests) plus the outstanding
  /// items besides rules (a proposed rule is an item too; counted once).
  int _proposed = 0;
  int _proposedRules = 0;
  Timer? _poll;
  StreamSubscription<EngineEvent>? _sub;

  /// M59 (Jan): "the voice model should check presence and offer download upon app launch …
  /// the download of the voice model shouldn't impede interacting in the app, navigating around".
  /// The shell keeps the speech setup, so a download goes on whichever page is open.
  late final SpeechSetup? speechSetup = widget.speech == null ? null : SpeechSetup(widget.speech!);

  /// At launch: when the model is missing, offer the download once (after the start-up
  /// checklist, which goes first when it opens).
  Future<void> _offerSpeechModel() async {
    final setup = speechSetup;
    if (setup == null) return;
    final checklist = await _startup;
    if (checklist != null || !mounted) return;
    if (await setup.check() || !mounted) return;
    await setup.offer(context);
  }

  @override
  void initState() {
    super.initState();
    HardwareKeyboard.instance.addHandler(_cycleTabs);
    _startup = _initialChecklist();
    WidgetsBinding.instance.addPostFrameCallback((_) => unawaited(_offerSpeechModel()));
    _feed.start();
    _feed.addListener(_recount);
    _count();
    _poll = Timer.periodic(inboxPollEvery, (_) => _count());
    _sub = widget.client.events().listen(
      (e) {
        if (e.type == 'rule_proposed') _count();
      },
      onError: (Object _) {}, // Apps and Runs show connection errors.
    );
  }

  Future<SetupStatus?> _initialChecklist() async {
    try {
      if ((await widget.client.apps()).isNotEmpty || !mounted) return null;
      final setup = await widget.client.setup();
      return setup?.complete == false ? setup : null;
    } on EngineUnreachable {
      // Not up yet: Apps shows the error, and its first load that succeeds decides.
      _undecided = true;
      return null;
    } on Object {
      // Apps shows the error. The checklist can be opened from Settings.
      return null;
    }
  }

  /// Apps loaded its list: when the start-up decision is still open, make it now (no app
  /// and an incomplete checklist opens the checklist). Never made twice.
  Future<void> _appsLoaded(List<AppSummary> apps) async {
    if (!_undecided || _deciding) return;
    if (apps.isNotEmpty) {
      _undecided = false;
      return;
    }
    _deciding = true;
    try {
      final setup = await widget.client.setup();
      _undecided = false;
      if (mounted && setup?.complete == false) {
        setState(() {
          _lateSetup = setup;
          _leftStartupChecklist = false;
        });
      }
    } on EngineUnreachable {
      // Down again: the next load that succeeds decides.
    } on Object {
      _undecided = false;
    } finally {
      _deciding = false;
    }
  }

  /// M48 K2 (Jan, "good when I present"): Ctrl+Tab and PageDown (with or without Ctrl) go
  /// to the next tab, Ctrl+Shift+Tab and PageUp to the one before, round from the last to
  /// the first. Plain Tab keeps moving the focus; in a text field a plain PageDown or PageUp
  /// stays the field's. A pushed page is left, as a click on the rail does.
  bool _cycleTabs(KeyEvent event) {
    if (event is! KeyDownEvent && event is! KeyRepeatEvent) return false;
    final keys = HardwareKeyboard.instance;
    // A slide show keeps its keys (PageDown, PageUp turn its slides).
    if (keys.isAltPressed || keys.isMetaPressed || !mounted || PitchPresentScreen.showing > 0) return false;
    final key = event.logicalKey;
    final ctrl = keys.isControlPressed;
    final page = key == LogicalKeyboardKey.pageDown
        ? 1
        : key == LogicalKeyboardKey.pageUp
        ? -1
        : 0;
    final step = ctrl && key == LogicalKeyboardKey.tab ? (keys.isShiftPressed ? -1 : 1) : page;
    if (step == 0) return false;
    if (!ctrl && page != 0 && _typing()) return false;
    final pages = _destinations(ViewLevel.of(context) == DesktopView.full).keys.toList();
    final now = pages.contains(_page) ? _page : _Page.dashboard;
    final next = pages[(pages.indexOf(now) + step + pages.length) % pages.length];
    _navigator.currentState?.popUntil((route) => route.isFirst);
    _select(next);
    return true;
  }

  /// Whether the focus is in a text field.
  static bool _typing() {
    final focus = FocusManager.instance.primaryFocus?.context;
    return focus != null &&
        (focus.widget is EditableText || focus.findAncestorWidgetOfExactType<EditableText>() != null);
  }

  void _select(_Page page, {bool openAtModel = false, bool openAtConnection = false}) {
    setState(() {
      _leftStartupChecklist = true;
      _page = page;
      _modelVisit = openAtModel || openAtConnection ? Object() : null;
      _openAtModel = openAtModel;
      _atConnection = openAtConnection;
    });
  }

  /// From any screen: back to the shell, then Settings at the model server.
  void _openModelSettings() {
    _navigator.currentState?.popUntil((route) => route.isFirst);
    _select(_Page.settings, openAtModel: true);
  }

  /// Opens an item from any screen's bell (the ribbon's [RibbonScope.openItem]).
  Future<String?> _openItem(BuildContext context, Outstanding item) async {
    final message = await openOutstanding(context, widget.client, item,
        onOpenModelSettings: _openModelSettings, onOpenSetup: _openSetup);
    if (mounted) {
      unawaited(_feed.refresh());
      unawaited(_count());
    }
    return message;
  }

  /// The shell's part of every Refresh: the engine's info (the banner), the outstanding
  /// items and the Inbox count. The page reloads its own data first.
  void _refreshConnection() {
    widget.onModelSettingsChanged?.call();
    unawaited(_feed.refresh());
    unawaited(_count());
  }

  /// M63 T1: "the checklist" from any screen (the Dashboard's or the bell's Finish the
  /// setup): back to the shell, then Settings, whose glass pane holds the checklist.
  void _openSetup() {
    _navigator.currentState?.popUntil((route) => route.isFirst);
    setState(() {
      _leftStartupChecklist = true;
      _page = _Page.settings;
      _modelVisit = Object();
      _openAtModel = false;
      _atConnection = false;
    });
  }

  Future<void> _count() async {
    try {
      final rules = await widget.client.rules(status: 'proposed');
      if (mounted) {
        _proposedRules = rules.length;
        _recount();
      }
    } on Object {
      // No answer: keep the last count; the screens show the error.
    }
  }

  /// M36 T1: the badge counts the requests and the to-dos besides rules.
  void _recount() {
    final todos = [
      for (final i in _feed.items ?? const <Outstanding>[])
        if (i.kind != 'rule') i,
    ];
    final n = _proposedRules + todos.length;
    if (mounted && n != _proposed) setState(() => _proposed = n);
  }

  @override
  void dispose() {
    HardwareKeyboard.instance.removeHandler(_cycleTabs);
    _feed.removeListener(_recount);
    _poll?.cancel();
    _sub?.cancel();
    _feed.dispose();
    speechSetup?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final generation = _generation++;
    return RibbonScope(
      feed: _feed,
      openItem: _openItem,
      refreshConnection: _refreshConnection,
      child: _ShellState(
        shell: this,
        generation: generation,
        child: ShellRail(
          railFor: _railFor,
          generation: generation,
          child: Navigator(key: _navigator, onGenerateRoute: (_) => instantRoute<void>((_) => const _ShellBody())),
        ),
      ),
    );
  }

  /// M27 S1: the section of the screen at [context]: its nearest screen the shell knows,
  /// else null (the rail page, or a screen with no section of its own).
  static _Page? _sectionOf(BuildContext context, {required bool full}) {
    _Page? found;
    context.visitAncestorElements((element) {
      final widget = element.widget;
      found = switch (widget) {
        RunViewScreen() => full ? _Page.runs : _Page.apps,
        AppViewScreen() ||
        ApproveSpecScreen() ||
        ApproveResultScreen() ||
        PitchScreen() ||
        FollowUpPage() => _Page.apps,
        RuleDetailScreen() => _Page.rulebook,
        SetupChecklistScreen() => _Page.settings,
        _ => null,
      };
      return found == null && widget is! HomeShell;
    });
    return found;
  }

  /// The rail for the screen at [context] (the rail page or a pushed screen).
  Widget _railFor(BuildContext context) {
    final full = ViewLevel.of(context) == DesktopView.full;
    final destinations = _destinations(full);
    final section = _sectionOf(context, full: full) ?? _page;
    final selected = destinations.containsKey(section) ? section : _Page.dashboard;
    return NavigationRail(
      selectedIndex: destinations.keys.toList().indexOf(selected),
      labelType: NavigationRailLabelType.all,
      onDestinationSelected: (i) {
        _navigator.currentState?.popUntil((route) => route.isFirst);
        _select(destinations.keys.elementAt(i));
      },
      destinations: destinations.values.toList(),
    );
  }

  /// What the shell's first route shows: the start-up wait, the start-up checklist or the
  /// rail with the selected page.
  Widget _content(BuildContext context) {
    return FutureBuilder<SetupStatus?>(
      future: _startup,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const ShellRail(
            railFor: null,
            child: FactoryScaffold(
              title: '',
              body: Center(child: CircularProgressIndicator()),
            ),
          );
        }
        final setup = _lateSetup ?? snapshot.data;
        if (!_leftStartupChecklist && setup != null) {
          return ShellRail(
            railFor: null,
            child: SetupChecklistScreen(
              client: widget.client,
              initial: setup,
              onOpenConnection: widget.onConnect == null ? null : () => _select(_Page.settings, openAtConnection: true),
              onOpenModelSettings: () => _select(_Page.settings, openAtModel: true),
              onContinue: () => _select(_Page.dashboard),
            ),
          );
        }
        return _shell(context);
      },
    );
  }

  Map<_Page, NavigationRailDestination> _destinations(bool full) {
    return {
      _Page.dashboard: const NavigationRailDestination(
        icon: Icon(Icons.dashboard_outlined, key: Key('nav-dashboard')),
        label: Text('Dashboard'),
      ),
      // M34 D7: every app on the production line.
      _Page.production: const NavigationRailDestination(
        icon: Icon(Icons.precision_manufacturing_outlined, key: Key('nav-production')),
        label: Text('Production'),
      ),
      _Page.newIdea: const NavigationRailDestination(
        icon: Icon(Icons.lightbulb_outline, key: Key('nav-new-idea')),
        label: Text('New idea'),
      ),
      _Page.apps: const NavigationRailDestination(
        icon: Icon(Icons.apps, key: Key('nav-apps')),
        label: Text('Apps'),
      ),
      if (full)
        _Page.runs: const NavigationRailDestination(
          icon: Icon(Icons.play_circle_outline, key: Key('nav-runs')),
          label: Text('Runs'),
        ),
      _Page.inbox: NavigationRailDestination(
        icon: Badge(
          key: const Key('inbox-count'),
          isLabelVisible: _proposed > 0,
          label: Text('$_proposed'),
          child: const Icon(Icons.checklist, key: Key('nav-inbox')),
        ),
        // M36 T1: Inbox is called To-dos; the key stays.
        label: const Text('To-dos'),
      ),
      _Page.rulebook: const NavigationRailDestination(
        icon: Icon(Icons.menu_book_outlined, key: Key('nav-rulebook')),
        label: Text('Rulebook'),
      ),
      _Page.settings: const NavigationRailDestination(
        icon: Icon(Icons.tune, key: Key('nav-settings')),
        label: Text('Settings'),
      ),
    };
  }

  Widget _shell(BuildContext context) {
    final destinations = _destinations(ViewLevel.of(context) == DesktopView.full);
    final selected = destinations.containsKey(_page) ? _page : _Page.dashboard;
    final page = switch (selected) {
      // M42 H4: the cloud, Refresh and the bell are in the title bar, as on every page.
      _Page.dashboard => DashboardScreen(
        client: widget.client,
        feed: _feed,
        onLoaded: _appsLoaded,
        onNewIdea: () => _select(_Page.newIdea),
        onOpenModelSettings: _openModelSettings,
        onOpenSetup: _openSetup,
        // M34: Show all opens the tab; the production line's band opens Production.
        onShowInbox: () => _select(_Page.inbox),
        onShowApps: () => _select(_Page.apps),
        // The easy view has no Runs tab: no target there.
        onShowRuns: destinations.containsKey(_Page.runs) ? () => _select(_Page.runs) : null,
        onOpenProduction: () => _select(_Page.production),
      ),
      _Page.production => ProductionScreen(client: widget.client),
      _Page.newIdea => NewIdeaScreen(client: widget.client, speech: widget.speech, setup: speechSetup),
      _Page.apps => AppsScreen(
        client: widget.client,
        onLoaded: _appsLoaded,
        onOpenModelSettings: _openModelSettings,
        search: widget.client.searchApps,
      ),
      _Page.runs => RunsScreen(client: widget.client),
      _Page.inbox => InboxScreen(
        client: widget.client,
        // M36 T1: the To-dos column shows the shell's items, as the Dashboard does.
        feed: _feed,
        onChanged: _count,
        search: widget.client.searchRules,
      ),
      _Page.rulebook => RulebookScreen(client: widget.client, onChanged: _count, search: widget.client.searchRules),
      _Page.settings => SettingsScreen(
        key: ObjectKey(_modelVisit),
        client: widget.client,
        onChanged: widget.onModelSettingsChanged,
        openAtModel: _modelVisit != null && !_atConnection && _openAtModel,
        openAtConnection: _atConnection,
        connection: widget.connection,
        onConnect: widget.onConnect,
        onViewChanged: widget.onViewChanged,
        systemNotifications: widget.systemNotifications,
        onSystemNotificationsChanged: widget.onSystemNotificationsChanged,
        darkMode: widget.darkMode,
        onDarkModeChanged: widget.onDarkModeChanged,
      ),
    };
    // The page draws its frame and the rail ([ShellRail]) left of it.
    return page;
  }
}

/// Hands the shell's state to its first route, which sits below the shell's navigator and
/// so is not rebuilt with the shell by itself: a new [generation] rebuilds it.
class _ShellState extends InheritedWidget {
  const _ShellState({required this.shell, required this.generation, required super.child});

  final _HomeShellState shell;
  final int generation;

  @override
  bool updateShouldNotify(_ShellState old) => generation != old.generation;
}

class _ShellBody extends StatelessWidget {
  const _ShellBody();

  @override
  Widget build(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_ShellState>()!.shell._content(context);
}
