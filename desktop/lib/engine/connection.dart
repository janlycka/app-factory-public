// Where the app finds the engine and its token (D1).
import 'dart:io';

const defaultBaseUrl = 'http://127.0.0.1:8765';

class ConnectionSettings {
  const ConnectionSettings({required this.baseUrl, required this.token, required this.tokenSource});

  final String baseUrl;
  final String token;

  /// Where the token came from, in plain words ("the settings field", a file path, ...).
  final String tokenSource;

  /// Reads the settings. The token comes from, in order: [typedToken] (the settings
  /// field), `FACTORY_API_TOKEN`, `$FACTORY_DATA_DIR/api-token`, or `<repo>/data/api-token`
  /// where `<repo>` is the first folder above one of [startDirs] that holds
  /// `engine/pyproject.toml`. The URL comes from [typedUrl], `FACTORY_API_URL` or the default.
  static ConnectionSettings resolve({
    String? typedUrl,
    String? typedToken,
    required Map<String, String> env,
    required List<String> startDirs,
    String? Function(String path)? readFile,
    bool Function(String path)? exists,
  }) {
    final read = readFile ?? _readFile;
    final has = exists ?? (p) => File(p).existsSync();
    final url = (typedUrl?.trim().isNotEmpty ?? false)
        ? typedUrl!.trim()
        : (env['FACTORY_API_URL']?.trim().isNotEmpty ?? false)
            ? env['FACTORY_API_URL']!.trim()
            : defaultBaseUrl;

    if (typedToken != null && typedToken.trim().isNotEmpty) {
      return ConnectionSettings(baseUrl: url, token: typedToken.trim(), tokenSource: 'the settings field');
    }
    final envToken = env['FACTORY_API_TOKEN']?.trim() ?? '';
    if (envToken.isNotEmpty) {
      return ConnectionSettings(baseUrl: url, token: envToken, tokenSource: 'FACTORY_API_TOKEN');
    }
    final candidates = <String>[
      if (env['FACTORY_DATA_DIR']?.trim().isNotEmpty ?? false)
        '${env['FACTORY_DATA_DIR']!.trim()}/api-token',
      for (final dir in startDirs)
        if (findRepoRoot(dir, has) case final root?) '$root/data/api-token',
    ];
    for (final path in candidates) {
      final text = read(path)?.trim() ?? '';
      if (text.isNotEmpty) {
        return ConnectionSettings(baseUrl: url, token: text, tokenSource: path);
      }
    }
    return ConnectionSettings(baseUrl: url, token: '', tokenSource: 'none found');
  }

  /// The first folder at or above [start] that holds `engine/pyproject.toml`.
  static String? findRepoRoot(String start, bool Function(String path) exists) {
    var dir = Directory(start).absolute.path;
    while (true) {
      if (exists('$dir/engine/pyproject.toml')) return dir;
      final parent = Directory(dir).parent.path;
      if (parent == dir) return null;
      dir = parent;
    }
  }

  static String? _readFile(String path) {
    try {
      return File(path).readAsStringSync();
    } on FileSystemException {
      return null;
    }
  }
}
