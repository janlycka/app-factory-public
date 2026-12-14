// M23 (Task 4 uses it): opens a delivered web app's index.html in the default browser with
// `xdg-open` (no package). The runner is injectable so tests never start a browser.
import 'dart:io';

import 'notifications.dart' show ProcessRunner;

export 'notifications.dart' show ProcessRunner;

/// Opens [path] with `xdg-open`. Returns null when it started, else a sentence to show in
/// place.
Future<String?> openInBrowser(String path, {ProcessRunner? run}) async {
  final runner = run ?? ((exe, args) => Process.run(exe, args));
  try {
    final result = await runner('xdg-open', [path]);
    if (result.exitCode == 0) return null;
    return 'Could not open $path (xdg-open ended with ${result.exitCode}).';
  } on ProcessException {
    return 'Could not open $path: xdg-open is not installed.';
  }
}
