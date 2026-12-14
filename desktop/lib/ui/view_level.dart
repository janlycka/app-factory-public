import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'usage_chart.dart' show UsageMode;

enum DesktopView { easy, full }

/// M26 P3: Apps as a list of cards or as a grid of icons; M57 V1: or as a table.
enum AppsLayout { list, grid, table }

class ViewLevel extends InheritedWidget {
  const ViewLevel({super.key, required this.level, this.preferences, required super.child});

  final DesktopView level;

  /// The desktop's settings file, for the screens that keep a choice of their own (the
  /// Apps layout); null: nothing is kept (a screen pumped alone).
  final ViewPreferences? preferences;

  static ViewPreferences? preferencesOf(BuildContext context) =>
      context.getInheritedWidgetOfExactType<ViewLevel>()?.preferences;

  static DesktopView of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<ViewLevel>()?.level ??
      DesktopView.full;

  @override
  bool updateShouldNotify(ViewLevel oldWidget) =>
      oldWidget.level != level || oldWidget.preferences != preferences;
}

class ViewPreferences {
  ViewPreferences([String? path]) : _file = File(path ?? _defaultPath());

  final File _file;

  static String _defaultPath() {
    final xdg = Platform.environment['XDG_CONFIG_HOME'];
    final home = Platform.environment['HOME'] ?? Directory.current.path;
    final config = xdg == null || xdg.isEmpty ? '$home/.config' : xdg;
    return '$config/app-factory/desktop.json';
  }

  /// The file's settings; empty when it is missing or unreadable.
  Map<String, Object?> _all() {
    try {
      final json = jsonDecode(_file.readAsStringSync());
      if (json is Map) return json.cast<String, Object?>();
    } on FileSystemException {
      // No file yet.
    } on FormatException {
      // Unreadable: the defaults.
    }
    return {};
  }

  DesktopView read() => _all()['viewLevel'] == 'full' ? DesktopView.full : DesktopView.easy;

  /// M23 S4: "System notifications", on unless switched off.
  bool readSystemNotifications() => _all()['systemNotifications'] != false;

  void write(DesktopView level) => _write('viewLevel', level.name);

  /// M26 P3: the Apps layout, a list unless the grid was chosen.
  AppsLayout readAppsLayout() =>
      AppsLayout.values.where((l) => l.name == _all()['appsLayout']).firstOrNull ?? AppsLayout.list;

  void writeAppsLayout(AppsLayout layout) => _write('appsLayout', layout.name);

  /// M39 T3: the Dashboard's trend tiles, Per run unless Per week was chosen. The M35
  /// names carry over: 'cumulative' is Per run, 'discrete' Per week.
  UsageMode readUsageMode() => switch (_all()['usageMode']) {
        'perWeek' || 'discrete' => UsageMode.perWeek,
        _ => UsageMode.perRun,
      };

  void writeUsageMode(UsageMode mode) => _write('usageMode', mode.name);

  void writeSystemNotifications(bool on) => _write('systemNotifications', on);

  /// M64 D1: dark mode, off unless switched on.
  bool readDarkMode() => _all()['darkMode'] == true;

  void writeDarkMode(bool on) => _write('darkMode', on);

  /// Changes one setting and keeps the others.
  void _write(String key, Object value) {
    final settings = {..._all(), key: value};
    final parent = _file.parent;
    parent.createSync(recursive: true);
    // Write the small file in one turn and replace it only after the write succeeds.
    final temporary = parent.createTempSync('.desktop-');
    try {
      File('${temporary.path}/desktop.json')
        ..writeAsStringSync(jsonEncode(settings), flush: true)
        ..renameSync(_file.path);
    } finally {
      temporary.deleteSync(recursive: true);
    }
  }
}
