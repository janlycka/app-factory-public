// M42 H2, H3 (docs/milestones/M42.criteria.md, ADR-032): one navy title bar drawn by the
// app, the same on Linux, macOS and Windows. window_manager hides the system's title bar
// ([NativeWindowControls.setUp], from main.dart); the app's bar holds the title
// "App Factory" in its centre and, at the right, the cloud (the server state, its words as
// the tooltip; a click refreshes the connection, M49), the bell and the page's (i), evenly spaced. Right of them on
// Windows and Linux the standard minimise, maximise/restore and close buttons
// (window_manager's caption buttons); on macOS the system's traffic lights stay at the left
// and the bar leaves room for them. Dragging the bar moves the window; a double-click
// maximises or restores it.
//
// Every window call goes through [WindowControls], found with [AppWindow]: the app gives
// the native one, tests a fake, and a page pumped alone gets [WindowControls.none].
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:window_manager/window_manager.dart' as wm;

import 'app_theme.dart';
import 'document_page.dart';
import 'help.dart';
import 'notifications.dart';
import 'ribbon.dart';
import 'scripted_banner.dart';

/// What the title bar asks of the window.
abstract class WindowControls {
  const WindowControls();

  /// Does nothing (a page pumped without the app, a platform with no window).
  static const WindowControls none = _NoWindowControls();

  /// Whether the window is maximised (the maximise button shows restore then).
  ValueListenable<bool> get maximized;

  void minimize();

  /// Maximises the window, or restores it when maximised.
  void toggleMaximize();

  void close();

  /// Starts moving the window with the pointer (a drag on the bar).
  void startDragging();

  /// A double-click on the bar: what the system does there (maximise or restore).
  void titleBarDoubleClick();

  /// Wraps the app (the native one adds resize edges where the system has none).
  Widget frame(Widget child) => child;
}

class _NoWindowControls extends WindowControls {
  const _NoWindowControls();

  static final _never = ValueNotifier(false);

  @override
  ValueListenable<bool> get maximized => _never;
  @override
  void minimize() {}
  @override
  void toggleMaximize() {}
  @override
  void close() {}
  @override
  void startDragging() {}
  @override
  void titleBarDoubleClick() {}
}

/// The app's window through window_manager's native API.
class NativeWindowControls extends WindowControls {
  NativeWindowControls._(this._window) {
    _maximized.value = _window.isMaximized;
    _window.addListener(_changed);
  }

  /// Hides the system's title bar of the app's window (macOS keeps its traffic lights)
  /// and keeps the title "App Factory". Null when there is no window to set up.
  static NativeWindowControls? setUp() {
    final window = wm.WindowManager.instance.getCurrent();
    if (window == null) return null;
    window.title = FactoryTitleBar.title;
    window.titleBarStyle = wm.TitleBarStyle.hidden;
    window.isWindowControlButtonsVisible = defaultTargetPlatform == TargetPlatform.macOS;
    return NativeWindowControls._(window);
  }

  final wm.Window _window;
  final _maximized = ValueNotifier(false);

  void _changed(wm.WindowEvent event) {
    if (event is wm.WindowMaximizedEvent || event is wm.WindowRestoredEvent || event is wm.WindowResizedEvent) {
      _maximized.value = _window.isMaximized;
    }
  }

  @override
  ValueListenable<bool> get maximized => _maximized;

  @override
  void minimize() => _window.minimize();

  @override
  void toggleMaximize() => _window.isMaximized ? _window.unmaximize() : _window.maximize();

  @override
  void close() => _window.close();

  @override
  void startDragging() => _window.startDragging();

  @override
  void titleBarDoubleClick() {
    if (!_window.performTitleBarDoubleClick()) toggleMaximize();
  }

  /// GTK draws no frame round a window without its title bar: the app's edges resize it.
  @override
  Widget frame(Widget child) => defaultTargetPlatform == TargetPlatform.linux
      ? wm.DragToResizeArea(window: _window, child: child)
      : child;
}

/// Hands the window's controls to every title bar below.
class AppWindow extends InheritedWidget {
  const AppWindow({super.key, required this.controls, required super.child});

  final WindowControls controls;

  static WindowControls of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppWindow>()?.controls ?? WindowControls.none;

  @override
  bool updateShouldNotify(AppWindow old) => controls != old.controls;
}

/// The navy bar across the window's top (key `title-bar`), drawn by the outermost
/// [FactoryScaffold] of every page.
class FactoryTitleBar extends StatelessWidget {
  const FactoryTitleBar({super.key, required this.onRefresh, this.onBell, this.help, this.besideRail = false});

  static const String title = 'App Factory';
  static const double height = 40;

  /// The room the macOS traffic lights take at the bar's left.
  static const double trafficLights = 80;

  /// Each button's width; the gap between two.
  static const double slot = 40;
  static const double gap = 4;

  /// Refresh: the page's reload, then the shell's.
  final VoidCallback onRefresh;

  /// Opens or closes the bell's panel; null: no bell (no shell above the page).
  final VoidCallback? onBell;

  /// The page's (i), last.
  final HelpTopic? help;

  /// M45: the rail runs up beside the bar, so the macOS traffic lights sit over the rail's
  /// glass, not in the bar.
  final bool besideRail;

  @override
  Widget build(BuildContext context) {
    final window = AppWindow.of(context);
    final mac = defaultTargetPlatform == TargetPlatform.macOS;
    final scope = RibbonScope.maybeOf(context);
    final items = <Widget>[
      // M49 C1 (Jan): the cloud is the Refresh button; no separate Refresh icon.
      ModeChip(onPressed: onRefresh),
      if (scope != null) NotificationBell(feed: scope.feed, onPressed: onBell ?? () {}),
      if (help case final topic?) HelpTip(topic, size: 20),
    ];
    // Each in a slot of the same width, so the icons' centres are evenly spaced whatever
    // the button's own size (the (i) is smaller than an icon button).
    final buttons = Row(
      key: const Key('title-bar-actions'),
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < items.length; i++) ...[
          if (i > 0) const SizedBox(width: gap),
          SizedBox(width: slot, child: Center(child: items[i])),
        ],
      ],
    );
    final light = AppTheme.onNavy(Theme.of(context)).colorScheme.onSurface;
    return SizedBox(
      key: const Key('title-bar'),
      height: height,
      // OnPage: the navy page's theme, so the buttons are light on navy as they were on
      // the page.
      child: OnPage(
        child: ColoredBox(
          color: AppTheme.navy,
          child: Stack(
            fit: StackFit.expand,
            children: [
              // Under everything: the empty bar moves the window.
              GestureDetector(
                key: const Key('title-bar-drag'),
                behavior: HitTestBehavior.opaque,
                onPanStart: (_) => window.startDragging(),
                onDoubleTap: window.titleBarDoubleClick,
              ),
              Center(
                child: IgnorePointer(
                  child: Text(
                    title,
                    key: const Key('title-bar-title'),
                    maxLines: 1,
                    style: Theme.of(context).textTheme.titleSmall?.copyWith(color: light, fontWeight: FontWeight.w600),
                  ),
                ),
              ),
              Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (mac && !besideRail) const SizedBox(key: Key('title-bar-traffic-lights'), width: trafficLights),
                  const Spacer(),
                  Center(child: buttons),
                  SizedBox(width: mac ? 8 : 12),
                  if (!mac) _WindowButtons(window: window),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Windows and Linux: minimise, maximise or restore, and close, in the Windows style.
class _WindowButtons extends StatelessWidget {
  const _WindowButtons({required this.window});

  final WindowControls window;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      wm.WindowCaptionButton.minimize(
        key: const Key('window-minimize'),
        brightness: Brightness.dark,
        onPressed: window.minimize,
      ),
      ValueListenableBuilder(
        valueListenable: window.maximized,
        builder: (context, maximized, _) => maximized
            ? wm.WindowCaptionButton.unmaximize(
                key: const Key('window-restore'),
                brightness: Brightness.dark,
                onPressed: window.toggleMaximize,
              )
            : wm.WindowCaptionButton.maximize(
                key: const Key('window-maximize'),
                brightness: Brightness.dark,
                onPressed: window.toggleMaximize,
              ),
      ),
      wm.WindowCaptionButton.close(
        key: const Key('window-close'),
        brightness: Brightness.dark,
        onPressed: window.close,
      ),
    ],
  );
}
