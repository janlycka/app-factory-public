// App Factory's desktop app: a client of the engine's local API (ADR-002 section 10).
//
// Connection (Settings' Connection section, M26): base URL from the settings field, FACTORY_API_URL or http://127.0.0.1:8765;
// token from the settings field, FACTORY_API_TOKEN, $FACTORY_DATA_DIR/api-token or
// <repo>/data/api-token. FACTORY_DESKTOP_LOG=1 logs every received event to stderr.
//
// M42 (ADR-032): window_manager hides the system's title bar before the first frame; the
// app draws its own (ui/title_bar.dart), with the window's controls from [AppWindow].
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'engine/connection.dart';
import 'engine/engine_client.dart';
import 'engine/http_engine_client.dart';
import 'speech/speech_input.dart';
import 'ui/app_theme.dart';
import 'ui/home_shell.dart';
import 'ui/notifications.dart';
import 'ui/routes.dart';
import 'ui/scripted_banner.dart';
import 'ui/title_bar.dart';
import 'ui/view_level.dart';

typedef ClientFactory = EngineClient Function(ConnectionSettings settings);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final window = NativeWindowControls.setUp() ?? WindowControls.none;
  final settings = ConnectionSettings.resolve(
    env: Platform.environment,
    startDirs: [Directory.current.path, File(Platform.resolvedExecutable).parent.path],
  );
  final log = Platform.environment['FACTORY_DESKTOP_LOG'] == '1';
  if (log) stderr.writeln('app-factory: ${settings.baseUrl}, token from ${settings.tokenSource}');
  runApp(AppFactoryApp(
    initial: settings,
    systemNotifier: SystemNotifier(),
    window: window,
    // M53 M1: New idea's mic, Whisper on this computer (the phone's dictation).
    speech: WhisperSpeechInput(),
    clientFactory: (s) => HttpEngineClient(
      Uri.parse(s.baseUrl),
      s.token,
      onEvent: log ? (e) => stderr.writeln('app-factory event ${e.seq} ${e.type} ${e.stage ?? '-'}') : null,
    ),
  ));
}

class AppFactoryApp extends StatefulWidget {
  const AppFactoryApp({
    super.key,
    required this.initial,
    required this.clientFactory,
    this.preferencesPath,
    this.systemNotifier,
    this.window = WindowControls.none,
    this.speech,
  });

  /// New idea's dictation (M53 M1); null: no mic (tests).
  final SpeechInput? speech;

  /// The window the title bar moves, maximises and closes (M42); none in tests.
  final WindowControls window;

  final ConnectionSettings initial;
  final ClientFactory clientFactory;
  final String? preferencesPath;

  /// System notifications for new outstanding items (M23 S4); null: none (tests).
  final SystemNotifier? systemNotifier;

  @override
  State<AppFactoryApp> createState() => _AppFactoryAppState();
}

class _AppFactoryAppState extends State<AppFactoryApp> {
  late ConnectionSettings _settings = widget.initial;
  late EngineClient _client = widget.clientFactory(_settings);
  final _navigator = GlobalKey<NavigatorState>();
  final _infoRefresh = InfoRefresh();
  late final _preferences = ViewPreferences(widget.preferencesPath);
  late DesktopView _view = _preferences.read();
  late bool _notify = _preferences.readSystemNotifications();
  late bool _dark = _preferences.readDarkMode();
  bool _reconnected = false;

  void _setView(DesktopView level) {
    _preferences.write(level);
    setState(() => _view = level);
  }

  /// M64 D1: dark mode, kept and applied at once.
  void _setDark(bool on) {
    _preferences.writeDarkMode(on);
    setState(() => _dark = on);
  }

  void _setNotify(bool on) {
    _preferences.writeSystemNotifications(on);
    setState(() => _notify = on);
  }

  /// Settings' Connection section pressed Connect: a new client for the new address and
  /// token. The shell starts again with it, at Settings' Connection section.
  void _connect(ConnectionSettings result) {
    final old = _client;
    setState(() {
      _settings = result;
      _client = widget.clientFactory(result);
      _reconnected = true;
    });
    old.close();
  }

  @override
  void dispose() {
    _client.close();
    _infoRefresh.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'App Factory',
      navigatorKey: _navigator,
      // M23 S1: screens change without animation. M34: the navy theme (app_theme.dart).
      // M64: dark mode turns the sheets ink (AppTheme.dark).
      theme: _dark
          ? AppTheme.dark(pageTransitionsTheme: noPageTransitions)
          : AppTheme.light(pageTransitionsTheme: noPageTransitions),
      builder: (context, child) => widget.window.frame(AppWindow(
        controls: widget.window,
        child: ViewLevel(
          level: _view,
          preferences: _preferences,
          // M27: the mode shows as a chip in every screen's ribbon, not as a bar above it.
          child: EngineModeScope(client: _client, refresh: _infoRefresh, child: child ?? const SizedBox()),
        ),
      )),
      home: HomeShell(
        key: ObjectKey(_client),
        client: _client,
        onViewChanged: _setView,
        onModelSettingsChanged: _infoRefresh.changed,
        systemNotifier: widget.systemNotifier,
        systemNotifications: _notify,
        onSystemNotificationsChanged: _setNotify,
        darkMode: _dark,
        onDarkModeChanged: _setDark,
        connection: _settings,
        onConnect: _connect,
        openAtConnection: _reconnected,
        speech: widget.speech,
      ),
    );
  }
}
