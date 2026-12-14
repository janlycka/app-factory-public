// M26 U1/U2 (docs/milestones/M26.criteria.md, ADR-027 section 1): one frame for every
// screen. M37 S1 (docs/milestones/M37.criteria.md): the ribbon is retired. A top-level tab
// shows no bar and no title; a page opened on top keeps a back arrow and its title at the
// top left of its content; a page's own controls sit there too.
// M42 H2–H4 (docs/milestones/M42.criteria.md, ADR-032): the window's title bar is the
// app's own ([FactoryTitleBar], title_bar.dart), drawn by the outermost frame of every
// page across the window's top: the title, then the cloud, Refresh, the bell and the
// page's (i) left of the window buttons. The in-page cluster and the Dashboard sidebar's
// top row are gone; the rail starts under the bar.
//
// How a page uses it: build a [FactoryScaffold] instead of Scaffold + AppBar.
//
//     FactoryScaffold(
//       title: 'Apps',                     // shown when the page is opened on top
//       help: HelpTopic.appsList,          // the (i) in the title bar
//       actions: [myToggle, myButton],     // the page's controls, top left of its content
//       onRefresh: _reload,                // what Refresh reloads on this page
//       body: ...,
//     )
//
// The rest comes from the shell. [HomeShell] puts a [RibbonScope] above its own navigator,
// so every screen it shows or pushes (approvals, the app page, a run...) finds the bell's
// feed and the connection refresh there. It also hands every one of them its navigation
// rail ([ShellRail], M27 S1), left of the page, on pushed screens too. A screen pumped
// alone (tests) draws its title and the title bar without bell or rail.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/models.dart';
import 'app_theme.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';
import 'notifications.dart';
import 'title_bar.dart';

/// What the shell gives every ribbon below it: the outstanding items for the bell, how to
/// open one, and the part of Refresh that is not the page's own (the engine's info for the
/// banner, the outstanding items, the Inbox count).
class RibbonScope extends InheritedWidget {
  const RibbonScope({
    super.key,
    required this.feed,
    required this.openItem,
    required this.refreshConnection,
    required super.child,
  });

  final OutstandingFeed feed;

  /// Opens an outstanding item from a screen; returns a refusal to show in the panel.
  final Future<String?> Function(BuildContext context, Outstanding item) openItem;

  /// Re-reads what the shell keeps (called by every Refresh, after the page's own reload).
  final VoidCallback refreshConnection;

  static RibbonScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<RibbonScope>();

  @override
  bool updateShouldNotify(RibbonScope old) =>
      feed != old.feed || openItem != old.openItem || refreshConnection != old.refreshConnection;
}

/// The shell's navigation rail, for every screen below the shell's navigator (M27 S1): the
/// rail page and every pushed screen draw it under the ribbon, left of their body. The
/// shell builds it for the screen asking, so its selection follows that screen's section.
/// A [railFor] of null hides it (the start-up checklist, a screen inside another one).
class ShellRail extends InheritedWidget {
  const ShellRail({super.key, required this.railFor, this.generation = 0, required super.child});

  final Widget Function(BuildContext context)? railFor;

  /// A new value rebuilds the screens below (the shell's state changed).
  final int generation;

  static Widget? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<ShellRail>()?.railFor?.call(context);

  @override
  bool updateShouldNotify(ShellRail old) => railFor != old.railFor || generation != old.generation;
}

/// M34 T3 (Jan, 12 December): the shell's side rail, drawn from the [NavigationRail] the
/// shell builds (its destinations, selection and taps; the icons keep their `nav-*` keys).
/// The selected tab has the main view's navy and white, bold words, and no edge on its
/// right, so it runs into the main view; its left corners are rounded [radius]. The tab
/// above it curves into the navy at its bottom-right corner and the tab below at its
/// top-right; the space below the last tab does the same when that tab is selected.
///
/// M36 R1 (docs/milestones/M36.criteria.md): the rail is the shared glass ([GlassPanel]) on
/// the navy, cut away where the selected tab and its curves are ([RailGlassClipper]), so
/// the navy shows there. Tabs are [tabHeight] tall and start at the top (M37 S1: no ribbon
/// above them). M37 R2: the glass's light edge traces the selected tab ([RailEdgePainter]).
class FactoryRail extends StatelessWidget {
  const FactoryRail({
    super.key,
    required this.destinations,
    required this.selectedIndex,
    this.onDestinationSelected,
    this.lead = top,
  });

  /// The rail for the shell's [NavigationRail]; [lead] as in the constructor.
  factory FactoryRail.from(NavigationRail rail, {double lead = top}) => FactoryRail(
    key: rail.key,
    lead: lead,
    destinations: rail.destinations,
    selectedIndex: rail.selectedIndex,
    onDestinationSelected: rail.onDestinationSelected,
  );

  final List<NavigationRailDestination> destinations;
  final int? selectedIndex;

  /// The glass above the first tab: [top], plus the title bar's height when the rail runs
  /// up beside the bar to the window's top (M45, Jan).
  final double lead;
  final ValueChanged<int>? onDestinationSelected;

  /// The width the [NavigationRail] and its divider took, so the pages keep their room.
  static const double width = 81;

  /// The glass left of the selected tab.
  static const double inset = 6;

  /// M36 R1: at least 72 px (M34: 60). A window too short for every tab at this height
  /// shares its height among them (never under [minTabHeight]) rather than overflow.
  static const double tabHeight = 76;
  static const double minTabHeight = 56;
  /// M48 R1 (Jan): the Dashboard white cards' radius (was 5 px), so the two stay in step.
  static const Radius radius = Radius.circular(DocumentStyle.radius);

  /// M41 (Jan): glass above the first tab, so the rail reaches the window's top and the
  /// first tab (Dashboard) is level with the production line band (the page's top margin).
  static const double top = 32;

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, box) {
    final fit = box.maxHeight.isFinite && destinations.isNotEmpty
        ? ((box.maxHeight - lead) / destinations.length).floorToDouble()
        : tabHeight;
    return _rail(context, fit.clamp(minTabHeight, tabHeight));
  });

  Widget _rail(BuildContext context, double tabHeight) {
    final theme = Theme.of(context);
    final selected = selectedIndex;
    final label = theme.textTheme.labelMedium!;

    // A stretch of the rail: transparent over the glass; [radius] rounds a corner into the
    // navy (the glass is cut away there).
    Widget cell(Widget? child, {BorderRadius radius = BorderRadius.zero, Color? color}) => Material(
      color: color ?? Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: radius),
      clipBehavior: color == null ? Clip.none : Clip.antiAlias,
      child: child,
    );

    Widget tab(int i) {
      final d = destinations[i];
      final on = i == selected;
      final fg = on ? Colors.white : GlassColors.muted;
      final corner = on
          ? const BorderRadius.horizontal(left: radius)
          : selected != null && i == selected - 1
          ? const BorderRadius.only(bottomRight: radius)
          : selected != null && i == selected + 1
          ? const BorderRadius.only(topRight: radius)
          : BorderRadius.zero;
      final tap = d.disabled || onDestinationSelected == null ? null : () => onDestinationSelected!(i);
      final content = InkWell(
        customBorder: RoundedRectangleBorder(borderRadius: corner),
        onTap: tap,
        child: SizedBox(
          height: tabHeight,
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              IconTheme.merge(
                data: IconThemeData(color: fg, size: 24, weight: on ? 700 : 400),
                child: on ? d.selectedIcon : d.icon,
              ),
              const SizedBox(height: 6),
              DefaultTextStyle.merge(
                style: label.copyWith(color: fg, fontWeight: on ? FontWeight.w700 : FontWeight.w400),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                textAlign: TextAlign.center,
                child: d.label,
              ),
            ],
          ),
        ),
      );
      return KeyedSubtree(
        key: Key('rail-tab-$i'),
        child: Semantics(
          container: true,
          button: true,
          selected: on,
          child: on
              ? Padding(
                  padding: const EdgeInsets.only(left: inset),
                  child: cell(content, radius: corner, color: AppTheme.navy),
                )
              : cell(content, radius: corner),
        ),
      );
    }

    final last = destinations.length - 1;
    return SizedBox(
      key: const Key('rail'),
      width: width,
      child: ColoredBox(
        color: AppTheme.navy,
        child: Stack(
          fit: StackFit.expand,
          children: [
            ClipPath(
              clipper: RailGlassClipper(selected: selected, tabHeight: tabHeight, inset: inset, radius: radius.x, lead: lead),
              child: const GlassPanel(
                padding: EdgeInsets.zero,
                borderRadius: BorderRadius.zero,
                // M48 R2 (Jan): no light edge on the window's sides, only toward the page.
                edge: GlassEdge.right,
                child: SizedBox.expand(),
              ),
            ),
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SizedBox(
                  key: const Key('rail-top'),
                  height: lead,
                  // M45: the strip beside the title bar moves the window too.
                  child: GestureDetector(
                    key: const Key('rail-top-drag'),
                    behavior: HitTestBehavior.translucent,
                    onPanStart: lead > top ? (_) => AppWindow.of(context).startDragging() : null,
                    onDoubleTap: lead > top ? AppWindow.of(context).titleBarDoubleClick : null,
                    child: cell(null, radius: selected == 0 ? const BorderRadius.only(bottomRight: radius) : BorderRadius.zero),
                  ),
                ),
                for (var i = 0; i < destinations.length; i++) tab(i),
                Expanded(
                  key: const Key('rail-end'),
                  child: cell(
                    null,
                    radius: selected == last ? const BorderRadius.only(topRight: radius) : BorderRadius.zero,
                  ),
                ),
              ],
            ),
            // M37 R2: the glass's light edge traces the selected tab's outline, so the tab
            // looks cut out of the glass and open only towards the main view.
            if (selected != null)
              IgnorePointer(
                child: CustomPaint(
                  key: const Key('rail-edge'),
                  painter: RailEdgePainter(selected: selected, tabHeight: tabHeight, inset: inset, radius: radius.x, lead: lead),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// M37 R2 (Jan, 13 December): the glass's 1 px light edge ([GlassColors.edge]) round the
/// selected tab. Down the rail's right edge it curves (the neighbour's [radius] curve) into
/// the tab's top, runs along it, round its top-left corner, down its left side, round the
/// bottom-left corner, along its bottom and curves back into the right edge. Nothing
/// crosses the tab's opening on the right. The line lies half a pixel inside the glass, as
/// the glass's own edge does.
class RailEdgePainter extends CustomPainter {
  const RailEdgePainter({
    required this.selected,
    required this.tabHeight,
    required this.inset,
    required this.radius,
    this.lead = FactoryRail.top,
  });

  final int selected;
  final double tabHeight;
  final double inset;
  final double radius;

  /// The glass above the first tab ([FactoryRail.lead]).
  final double lead;

  /// The line's path for a rail of [size].
  static Path outline(
    Size size, {
    required int selected,
    required double tabHeight,
    required double inset,
    required double radius,
    double lead = FactoryRail.top,
  }) {
    const d = 0.5;
    final w = size.width;
    final r = radius;
    final top = lead + selected * tabHeight;
    final bottom = top + tabHeight;
    Rect circle(double x, double y, double radius) => Rect.fromCircle(center: Offset(x, y), radius: radius);
    final path = Path();
    if (top > 0) {
      path
        ..moveTo(w - d, top - r)
        ..arcTo(circle(w - r, top - r, r - d), 0, math.pi / 2, false);
      path.lineTo(inset + r, top - d);
    } else {
      // The first tab: its top is the window's top; the line starts at its corner.
      path.moveTo(inset + r, top - d);
    }
    return path
      ..arcTo(circle(inset + r, top + r, r + d), -math.pi / 2, -math.pi / 2, false)
      ..lineTo(inset - d, bottom - r)
      ..arcTo(circle(inset + r, bottom - r, r + d), math.pi, -math.pi / 2, false)
      ..lineTo(w - r, bottom + d)
      ..arcTo(circle(w - r, bottom + r, r - d), -math.pi / 2, math.pi / 2, false);
  }

  /// The glass's own edge: [GlassColors.edge], 1 px.
  static Paint get edgePaint => Paint()
    ..style = PaintingStyle.stroke
    ..strokeWidth = 1
    ..color = GlassColors.edge;

  @override
  void paint(Canvas canvas, Size size) => canvas.drawPath(
    outline(size, selected: selected, tabHeight: tabHeight, inset: inset, radius: radius, lead: lead),
    edgePaint,
  );

  @override
  bool shouldRepaint(RailEdgePainter old) =>
      old.selected != selected || old.tabHeight != tabHeight || old.inset != inset || old.radius != radius || old.lead != lead;
}

/// M36 R1: where the rail's glass is: all of it but the selected tab (from [inset] to the
/// right edge, its left corners rounded [radius]) and the two corners of [radius] above and
/// below it on the right, where the neighbours curve into the navy.
class RailGlassClipper extends CustomClipper<Path> {
  const RailGlassClipper({
    required this.selected,
    required this.tabHeight,
    required this.inset,
    required this.radius,
    this.lead = FactoryRail.top,
  });

  final int? selected;
  final double tabHeight;
  final double inset;
  final double radius;

  /// The glass above the first tab ([FactoryRail.lead]).
  final double lead;

  @override
  Path getClip(Size size) {
    final all = Path()..addRect(Offset.zero & size);
    final i = selected;
    if (i == null) return all;
    final top = lead + i * tabHeight;
    final bottom = top + tabHeight;
    final r = Radius.circular(radius);
    final cut = Path()
      ..addRRect(RRect.fromLTRBAndCorners(inset, top, size.width, bottom, topLeft: r, bottomLeft: r));
    // A square of [radius] at the right edge between [y0] and [y0] + [radius], less the
    // circle round [centre]: the navy a neighbour's rounded corner shows.
    Path flare(double y0, Offset centre) => Path.combine(
      PathOperation.difference,
      Path()..addRect(Rect.fromLTWH(size.width - radius, y0, radius, radius)),
      Path()..addOval(Rect.fromCircle(center: centre, radius: radius)),
    );

    if (top > 0) cut.addPath(flare(top - radius, Offset(size.width - radius, top - radius)), Offset.zero);
    cut.addPath(flare(bottom, Offset(size.width - radius, bottom + radius)), Offset.zero);
    return Path.combine(PathOperation.difference, all, cut);
  }

  @override
  bool shouldReclip(RailGlassClipper old) =>
      old.selected != selected || old.tabHeight != tabHeight || old.inset != inset || old.radius != radius || old.lead != lead;
}

/// The tooltip of Refresh (M42: in the title bar, [FactoryTitleBar]).
const refreshTooltip = 'Refresh the connection';

/// M29: the page's name in the ribbon, after the app's title when [crumb] is given:
/// "Speedometer > Approve the result", all three in [style]. The app's title gives way
/// first (an ellipsis); the page's name keeps its own width up to half the room, beyond
/// that both are cut.
class PageName extends StatelessWidget {
  const PageName({super.key, required this.title, required this.titleKey, this.crumb, this.style});

  final String title;
  final Key titleKey;
  final String? crumb;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    Text text(String data, Key key) =>
        Text(data, key: key, maxLines: 1, overflow: TextOverflow.ellipsis, style: style);
    final crumb = this.crumb?.trim() ?? '';
    if (crumb.isEmpty) return text(title, titleKey);
    return LayoutBuilder(builder: (context, box) {
      final painter = TextPainter(
        text: TextSpan(text: title, style: DefaultTextStyle.of(context).style.merge(style)),
        textDirection: Directionality.of(context),
        textScaler: MediaQuery.textScalerOf(context),
        maxLines: 1,
      )..layout();
      final pageWidth = painter.width;
      painter.dispose();
      final page = text(title, titleKey);
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(child: text(crumb, const Key('ribbon-crumb'))),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Text('>', key: const Key('ribbon-crumb-sep'), style: style),
          ),
          if (pageWidth <= box.maxWidth / 2) page else Flexible(child: page),
        ],
      );
    });
  }
}

/// A screen with the ribbon: what every page builds instead of Scaffold + AppBar.
class FactoryScaffold extends StatefulWidget {
  const FactoryScaffold({
    super.key,
    required this.title,
    required this.body,
    this.titleKey,
    this.titleLeading,
    this.crumb,
    this.help,
    this.actions = const [],
    this.onRefresh,
    this.backgroundColor,
    this.floatingActionButton,
    this.onSheet = false,
    this.ownHeader = false,
  });

  /// The page's name, first in the ribbon. Plain text, one line; empty shows none.
  final String title;

  /// The title's key, when a test or another screen looks for it (default `ribbon-title`).
  final Key? titleKey;

  /// Drawn before the title (the result approval's app icon); the ribbon grows to fit it.
  final Widget? titleLeading;

  /// M29 (Jan, 12 December): the app this screen is for, before the page's name:
  /// "Speedometer > Approve the result". Null or empty: the name alone.
  final String? crumb;

  /// The page's (i), right of its title.
  final HelpTopic? help;

  /// The page's own controls, right-aligned, before Refresh and the bell.
  final List<Widget> actions;

  /// What Refresh reloads on this page; the shell's own refresh runs after it.
  final VoidCallback? onRefresh;

  final Widget body;
  final Color? backgroundColor;
  final Widget? floatingActionButton;

  /// M34 T1: the body draws straight on the page (a list screen): it goes in one light
  /// [PageSheet] on the navy. Without it the body is a document page or draws its own sheets.
  final bool onSheet;

  /// M48 V2 (Jan): the body draws the back arrow and the page's name itself (an opened
  /// run, at the top of its glass pane): no header above the body. Off for every other page.
  final bool ownHeader;

  @override
  State<FactoryScaffold> createState() => _FactoryScaffoldState();
}

class _FactoryScaffoldState extends State<FactoryScaffold> {
  bool _panelOpen = false;
  String? _panelMessage;

  void _togglePanel() => setState(() {
    _panelOpen = !_panelOpen;
    _panelMessage = null;
    _bellRight = _panelOpen ? _findBellRight() : null;
  });

  /// The page's stack, to place the panel under the bell.
  final _stackKey = GlobalKey();

  /// M42 H4: the panel opens under the title bar at the right, its right edge under the
  /// bell's: the bell's distance from the stack's right edge when the panel opened.
  double? _bellRight;

  double? _findBellRight() {
    final stack = _stackKey.currentContext?.findRenderObject() as RenderBox?;
    if (stack == null) return null;
    double? found;
    void visit(Element e) {
      if (found != null) return;
      final box = e.renderObject;
      if (e.widget.key == const Key('bell') && box is RenderBox && box.hasSize) {
        final at = box.localToGlobal(Offset.zero, ancestor: stack);
        found = stack.size.width - (at.dx + box.size.width);
        return;
      }
      e.visitChildren(visit);
    }

    _stackKey.currentContext?.visitChildElements(visit);
    return found;
  }

  Future<void> _open(RibbonScope scope, Outstanding item) async {
    setState(() => _panelOpen = false);
    final message = await scope.openItem(context, item);
    if (!mounted || message == null) return;
    setState(() {
      _panelOpen = true;
      _panelMessage = message;
    });
  }

  void _refresh(RibbonScope? scope) {
    widget.onRefresh?.call();
    scope?.refreshConnection();
  }

  @override
  Widget build(BuildContext context) {
    final scope = RibbonScope.maybeOf(context);
    final rail = ShellRail.maybeOf(context);
    final pushed = ModalRoute.of(context)?.impliesAppBarDismissal ?? false;
    // M42: the outermost frame draws the title bar; a screen inside another draws none.
    final outermost = !_InFrame.of(context);
    // M37 S1: no ribbon. A top-level tab shows no title (its rail tab names it); a page
    // opened on top, or one with no rail (the start-up checklist, a page pumped alone),
    // shows its back arrow and title at the top left of its content.
    final showTitle = pushed || rail == null;
    final hasHeader = !widget.ownHeader && (pushed || showTitle || widget.actions.isNotEmpty);
    // The header is built under [OnPage], so its title takes the navy page's light text.
    final header = hasHeader
        ? Builder(builder: (context) => _header(context, pushed: pushed, showTitle: showTitle, titleHelp: !outermost))
        : null;
    // M34 T1: every page's main view is navy; what a body draws straight on it takes the
    // page's theme, and a list screen's body sits in one light sheet.
    Widget content = OnPage(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ?header,
          Expanded(child: widget.onSheet ? PageSheet(child: widget.body) : widget.body),
        ],
      ),
    );
    // M42 H2: the title bar across the window's top. M45 (Jan): with a rail, the bar spans
    // the main view only and the rail runs up beside it to the window's top.
    final bar = outermost
        ? FactoryTitleBar(
            onRefresh: () => _refresh(scope),
            onBell: scope == null ? null : _togglePanel,
            help: widget.help,
            besideRail: rail != null,
          )
        : null;
    if (rail != null) {
      // M34 T3: no divider; the rail's selected tab runs into the main view. M36 R1: navy
      // behind both, so the rail's glass blurs navy, not the frame's grey.
      content = ColoredBox(
        color: AppTheme.navy,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (rail is NavigationRail)
              // M46 T3 (Jan): the Dashboard tab's top at the bar's bottom, level with the sidebar's.
              FactoryRail.from(rail, lead: bar == null ? FactoryRail.top : FactoryTitleBar.height)
            else
              rail,
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ?bar,
                  Expanded(
                    // M35 (Jan): the main view's corners are square again.
                    child: KeyedSubtree(
                      key: const Key('main-view'),
                      // A screen inside this one draws no second rail.
                      child: ShellRail(railFor: null, child: content),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    if (outermost) {
      // No rail: the bar across the whole window, the page under it.
      if (rail == null) {
        content = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [bar!, Expanded(child: content)],
        );
      }
      final bellRight = _bellRight;
      content = Stack(
        key: _stackKey,
        children: [
          Positioned.fill(child: content),
          if (_panelOpen && scope != null) ...[
            Positioned.fill(
              child: GestureDetector(
                key: const Key('bell-barrier'),
                behavior: HitTestBehavior.opaque,
                onTap: _togglePanel,
              ),
            ),
            Positioned(
              // M42 H4: under the bar, at the right.
              top: FactoryTitleBar.height + 4,
              right: math.max(8, bellRight ?? 8),
              child: NotificationPanel(
                feed: scope.feed,
                message: _panelMessage,
                onOpen: (item) => _open(scope, item),
              ),
            ),
          ],
        ],
      );
    }
    return Scaffold(
      backgroundColor: widget.backgroundColor,
      floatingActionButton: widget.floatingActionButton,
      body: _InFrame(child: content),
    );
  }

  /// The top of the content: the back arrow, the title and the page's own controls. A
  /// page's (i) is in the title bar ([FactoryTitleBar]); a screen inside another, which
  /// draws no title bar, keeps it by its title ([titleHelp]).
  Widget _header(BuildContext context, {required bool pushed, required bool showTitle, required bool titleHelp}) {
    final theme = Theme.of(context);
    final title = showTitle && widget.title.isNotEmpty;
    final left = <Widget>[
      if (pushed) ...[const BackButton(key: Key('ribbon-back')), const SizedBox(width: 4)],
      if (showTitle)
        Flexible(
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              // A fixed size (an app icon): no flex share, so the name keeps its room.
              if (widget.titleLeading case final leading?) ...[
                leading,
                const SizedBox(width: 12),
              ],
              if (title)
                Flexible(
                  child: PageName(
                    crumb: widget.crumb,
                    title: widget.title,
                    titleKey: widget.titleKey ?? const Key('ribbon-title'),
                    style: theme.textTheme.titleLarge,
                  ),
                ),
              if (titleHelp)
                if (widget.help case final topic?) ...[const SizedBox(width: 4), HelpTip(topic)],
            ],
          ),
        ),
      // A page's own controls (the Rulebook's filters) sit in its content; narrower than
      // they need, they scroll sideways.
      if (widget.actions.isNotEmpty) ...[
        if (showTitle) const SizedBox(width: 24),
        Flexible(
          child: SingleChildScrollView(
            key: const Key('ribbon-actions'),
            scrollDirection: Axis.horizontal,
            child: Row(mainAxisSize: MainAxisSize.min, children: widget.actions),
          ),
        ),
      ],
    ];
    return Padding(
      key: const Key('page-header'),
      padding: EdgeInsets.fromLTRB(pushed ? 12 : headerSide, headerTop, headerSide, 0),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: headerHeight),
        child: Row(children: left),
      ),
    );
  }
}

/// Marks what a [FactoryScaffold] frames, so a screen inside it draws no second title bar.
class _InFrame extends InheritedWidget {
  const _InFrame({required super.child});

  static bool of(BuildContext context) => context.getInheritedWidgetOfExactType<_InFrame>() != null;

  @override
  bool updateShouldNotify(_InFrame old) => false;
}

/// The space above the page's header, and at its sides.
const double headerTop = 16;
const double headerSide = 24;

/// The header's least height (an icon button and room round it, the M37 cluster's).
const double headerHeight = 48;
