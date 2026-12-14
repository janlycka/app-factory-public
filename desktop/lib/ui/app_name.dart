// M29 (Jan, 12 December): the app's title for the ribbon's breadcrumb on a screen for one
// app or run ("App Factory | Speedometer > Approve the result"), read from the engine's
// `GET /apps/{id}`. Unknown (no app id, an older engine, an error): none, and the ribbon
// shows the page's name alone, as before.
import 'package:flutter/widgets.dart';

import '../engine/engine_client.dart';

/// Loads [appName] once per app id; the screen's ribbon shows it as its crumb.
mixin AppNameLoader<T extends StatefulWidget> on State<T> {
  String? appName;
  String? _loadedFor;

  Future<void> loadAppName(EngineClient client, String? appId) async {
    if (appId == null || appId.isEmpty || appId == _loadedFor) return;
    _loadedFor = appId;
    String? name;
    try {
      name = (await client.app(appId)).title.trim();
    } on Object {
      name = null;
    }
    if (!mounted || name == null || name.isEmpty) return;
    setState(() => appName = name);
  }
}
